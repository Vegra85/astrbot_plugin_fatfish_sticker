#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QQ 表情包样式（sticker-02 的 modules/qqface）单测：python tests/test_qqface.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包；QQEvent 照 aiocqhttp 适配器的规矩把组件转成 OneBot 段）。名字、号码都是编的。
- 链里只剩我们那张图（加 @、引用、空白字）：发的时候换成 type=image、file=base64://…、sub_type=1、summary=[动画表情] 的段
- 链里有字 / 有别人的图 / 那张不是我们标过的：不换（普通图）
- 换的过程中出错：原样发普通图；适配器转法不对（试一次就知道）：这个类以后都发普通图
- 包装是幂等的；跟另一层包装（表情包管理器那种）串起来也不出错
- 不是 aiocqhttp、serve.qq_sticker 关掉、组件建不出来：不换
"""

import asyncio
import base64
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, U1 = "7001", "10001"
MC, P, Img, At, Reply = stub.MessageChain, stub.Plain, stub.Image, stub.At, stub.Reply


def sticker_seg(path):
    return {"type": "image", "data": {"file": "base64://" + base64.b64encode(Path(path).read_bytes()).decode(), "sub_type": 1,
                                      "summary": "[动画表情]"}}


def plain_seg(path):
    return {"type": "image", "data": {"file": "base64://" + base64.b64encode(Path(path).read_bytes()).decode()}}


async def main(tmp):
    qf = stub.load("modules.qqface")
    tmp = Path(tmp)
    pic, pic2 = tmp / "a.png", tmp / "b.png"
    pic.write_bytes(I.sticker_png(11))
    pic2.write_bytes(I.sticker_png(12))

    print("[1 组件：不继承 Image，toDict 直接给出 OneBot 段]")
    check(qf.STICKER is not None and qf.WHY == "", "假 AstrBot 上建得出表情包组件", qf.WHY)
    s = qf.STICKER(file="base64://QUJD")
    check(not isinstance(s, Img) and isinstance(s, stub.BaseMessageComponent), "是消息组件、但不是 Image（适配器才会走 toDict，不会把 sub_type 丢掉）")
    check(s.toDict() == {"type": "image", "data": {"file": "base64://QUJD", "sub_type": 1, "summary": "[动画表情]"}}, "toDict：type=image、sub_type=1、summary=[动画表情]", s.toDict())
    check(await s.to_dict() == s.toDict(), "异步的 to_dict 一样")
    check(qf.caps() == {"sticker": True, "why": ""}, "给体检的能力：建得出来", qf.caps())

    print("\n[2 认得出 aiocqhttp 的适配器；先拿它自己的转法试一次]")
    ev = stub.QQEvent(G1, U1, "x")
    check(qf.known(ev) and not qf.known(stub.FakeEvent(G1, U1, "x")), "QQEvent（有 _parse_onebot_json）认得；老的假事件（没有）不认 → 老单测照旧发普通图")
    check(await qf.adapter_ok(ev) and qf._PROBED.get(stub.QQEvent) is True, "试转一次：转出来正好是那一段 → 能用（按类记住）")

    print("\n[3 只剩我们那张图：换成表情包样式]")
    img = Img.fromFileSystem(str(pic))
    qf.mark(ev, img, pic)
    check(qf.wrap_send(ev), "包上了")
    await ev.send(MC([img]))
    check(ev.onebot[-1] == [sticker_seg(pic)], "发出去的段：file=base64://…、sub_type=1、summary=[动画表情]", ev.onebot[-1])
    check(ev.sent[-1].chain[0] is not img and not isinstance(ev.sent[-1].chain[0], Img), "交给适配器的是换过的那一条（原来那条链没动）", ev.sent[-1].chain)
    ev2 = stub.QQEvent(G1, U1, "x")
    img2 = Img.fromFileSystem(str(pic))
    qf.mark(ev2, img2, pic)
    qf.wrap_send(ev2)
    head = [Reply(id="321"), At(qq="10002"), P("  ")]
    await ev2.send(MC(head + [img2]))
    got = ev2.onebot[-1]
    check(got[:3] == [{"type": "reply", "data": {"id": "321"}}, {"type": "at", "data": {"qq": "10002"}}, {"type": "text", "data": {"text": " "}}]
          and got[-1] == sticker_seg(pic), "加了引用、@、空白字：照样换（引用、@ 原样在前面）", got)

    print("\n[4 不换的：有字、有别人的图、不是我们标过的]")
    ev3 = stub.QQEvent(G1, U1, "x")
    img3 = Img.fromFileSystem(str(pic))
    qf.mark(ev3, img3, pic)
    qf.wrap_send(ev3)
    await ev3.send(MC([P("好的"), img3]))
    check(ev3.onebot[-1] == [{"type": "text", "data": {"text": "好的"}}, plain_seg(pic)], "链里有字：不换（普通图）", ev3.onebot[-1])
    other = Img.fromFileSystem(str(pic2))
    await ev3.send(MC([img3, other]))
    check(ev3.onebot[-1] == [plain_seg(pic), plain_seg(pic2)], "链里还有别人的图：不换", ev3.onebot[-1])
    await ev3.send(MC([other]))
    check(ev3.onebot[-1] == [plain_seg(pic2)], "只有一张、但不是我们标过的那张：不换", ev3.onebot[-1])
    await ev3.send(MC([At(qq="10002"), P("嗯")]))
    check(ev3.onebot[-1] == [{"type": "at", "data": {"qq": "10002"}}, {"type": "text", "data": {"text": " "}}, {"type": "text", "data": {"text": "嗯"}}],
          "没有图的消息：原样", ev3.onebot[-1])

    print("\n[5 换的过程中出错：原样发普通图]")
    errs = []
    ev4 = stub.QQEvent(G1, U1, "x")
    img4 = Img.fromFileSystem(str(pic))
    qf.mark(ev4, img4, tmp / "没有这个文件.png")  # 我们自己读图那一步会出错（发普通图用的是 Image 自己的路径，没坏）
    qf.wrap_send(ev4, errs.append)
    await ev4.send(MC([img4]))
    check(ev4.onebot[-1] == [plain_seg(pic)] and len(errs) == 1, "读不到图：这一张照普通图发，出错记一笔（on_error）", (ev4.onebot[-1], errs))

    class OddEvent(stub.QQEvent):
        """以后的 AstrBot 要是按 type == Image 认图（我们的组件也会被当成图去转 base64）"""

        @staticmethod
        async def _from_segment_to_dict(segment):
            if str(getattr(segment, "type", "")).lower() == "image":
                return {"type": "image", "data": {"file": "base64://" + await segment.convert_to_base64()}}
            return segment.toDict()

        @staticmethod
        async def _parse_onebot_json(message_chain):
            return [await OddEvent._from_segment_to_dict(s) for s in message_chain.chain]

    ev5 = OddEvent(G1, U1, "x")
    check(qf.known(ev5), "（没试之前认得这个类）")
    img5 = Img.fromFileSystem(str(pic))
    qf.mark(ev5, img5, pic)
    qf.wrap_send(ev5)
    await ev5.send(MC([img5]))
    check(ev5.onebot[-1] == [plain_seg(pic)] and qf._PROBED.get(OddEvent) is False, "适配器的转法变了（试转就出错）：原样发普通图，记住这个类不行", ev5.onebot[-1])
    check(not qf.known(OddEvent(G1, U1, "x")), "试出过毛病的类：以后直接不认（发送前那一步也不再拆图）")

    print("\n[6 包装：幂等；跟另一层包装串起来]")
    ev6 = stub.QQEvent(G1, U1, "x")
    qf.wrap_send(ev6)
    first = ev6.send
    check(qf.wrap_send(ev6) and ev6.send is first and getattr(first, "fatfish_sticker", False), "再包一次：还是那一层（事件上记了一笔）")
    img6 = Img.fromFileSystem(str(pic))
    qf.mark(ev6, img6, pic)
    await ev6.send(MC([img6]))
    check(len(ev6.sent) == 1 and ev6.onebot[-1] == [sticker_seg(pic)], "发一次就是一条、换一次", ev6.onebot)
    ev7 = stub.QQEvent(G1, U1, "x")
    seen = []
    base = ev7.send

    async def meme_inner(message, *a, **k):  # 表情包管理器先包的那一层（回话请求那一步）：只管它自己挑的图
        seen.append(("inner", [type(c).__name__ for c in message.chain]))
        return await base(message, *a, **k)

    ev7.send = meme_inner
    img7 = Img.fromFileSystem(str(pic))
    qf.mark(ev7, img7, pic)
    qf.wrap_send(ev7)
    inner_then_ours = ev7.send

    async def outer(message, *a, **k):  # 我们之后又有别的插件包了一层
        seen.append(("outer", [type(c).__name__ for c in message.chain]))
        return await inner_then_ours(message, *a, **k)

    ev7.send = outer
    check(qf.wrap_send(ev7) and ev7.send is outer, "别人在我们外面又包了一层：我们不再包（不会包两层）")
    await ev7.send(MC([img7]))
    check([s[0] for s in seen] == ["outer", "inner"] and seen[0][1] == ["Image"] and seen[1][1] == ["QQSticker"],
          "三层串起来：外面的看到的是原来的图，我们换好再交给里面那层（表情包管理器的）", seen)
    check(ev7.onebot[-1] == [sticker_seg(pic)] and len(ev7.sent) == 1, "最后只发了一条、是表情包样式", ev7.onebot)

    print("\n[7 不换：不是 aiocqhttp / serve.qq_sticker 关了 / 组件建不出来]")
    pl, _m = stub.plugin(tmp / "p1")
    check(pl.serve.qq_ready(stub.QQEvent(G1, U1, "x")), "aiocqhttp + 开着 + 认得出适配器：能发成表情包样式")

    class Web(stub.QQEvent):
        def get_platform_name(self):
            return "webchat"

    check(not pl.serve.qq_ready(Web(G1, U1, "x")) and not pl.serve.qq_ready(stub.FakeEvent(G1, U1, "x")), "不是 aiocqhttp / 认不出适配器：不换")
    pl2, _m2 = stub.plugin(tmp / "p2", config={"serve": {"qq_sticker": False}})
    check(not pl2.serve.qq_ready(stub.QQEvent(G1, U1, "x")), "serve.qq_sticker 关掉：不换")
    saved = qf.STICKER
    qf.STICKER = None
    try:
        ev8 = stub.QQEvent(G1, U1, "x")
        img8 = Img.fromFileSystem(str(pic))
        qf.mark(ev8, img8, pic)
        qf.wrap_send(ev8)
        await ev8.send(MC([img8]))
        check(not qf.known(ev8) and ev8.onebot[-1] == [plain_seg(pic)], "组件建不出来（拿不到 BaseMessageComponent 之类）：一律普通图", ev8.onebot[-1])
    finally:
        qf.STICKER = saved

    class NoSend(stub.QQEvent):
        send = None

    check(qf.wrap_send(NoSend(G1, U1, "x")) is False, "事件上没有 send：包不上（返回 False，不报错）")
    await pl.terminate()
    await pl2.terminate()


with tempfile.TemporaryDirectory() as TMP:
    asyncio.run(main(TMP))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
