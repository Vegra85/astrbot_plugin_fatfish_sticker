#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发图（sticker-02：QQ 表情包样式、先发字再补图）+ 让路（sticker-C6）单测：python tests/test_send.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包：QQEvent 像 aiocqhttp 的事件）；要 Pillow。人名、群号、QQ 号都是编的。
- 有字加标记：链里只留字、图记进事件（AFTER），发过只记一次；after_message_sent 补发一次（表情包样式）
- 补发前：被别的插件停掉（is_stopped）、是报错、要让路 → 不补；补发不再查 blocked()（不会被自己刚记的那条挡掉）
- 只剩表情包：图留在链里，发的时候换样式；装了 outputpro（开着图片外显）→ 不换样式，照普通图交给它
- 表情包管理器这一轮也要发图（found_emotions / meme_manager_semantic_selected_ids 不为空）、或者链里已经有别人放的图：
  我们这张不放、不记发过，日志写「让给表情包管理器」，今天的 yielded +1；serve.yield_images = both 照放
- serve.qq_sticker 关掉 / 不是 aiocqhttp / 这一版没有 after_message_sent：老样子（图在同一条里）
- 别的插件的发图工具（send_meme…）发过图：这一轮不再放；流式说完补的那张也走表情包样式、也让路
"""

import asyncio
import base64
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import marker as M  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
PH = lambda i: M.PH_L + str(i) + M.PH_R  # noqa: E731
MC, P, Img = stub.MessageChain, stub.Plain, stub.Image


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stocked(pl, names=("摸鱼猫", "狗头", "摸鱼狗")):
    ids = []
    for i, nm in enumerate(names):
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
            pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(60 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, "意思" + nm, "上班累的时候"), "model")
        ids.append(e)
    return ids


def cands_of(ids):
    return [{"id": e, "name": f"#{i}"} for i, e in enumerate(ids, 1)]


def images(chain):
    return [c for c in chain or [] if isinstance(c, Img)]


def plain(chain):
    return " ".join(c.text for c in chain or [] if isinstance(c, P))


def sticker_seg(pl, eid):
    f = pl.file_path(pl.lib.get(eid))
    return {"type": "image", "data": {"file": "base64://" + base64.b64encode(f.read_bytes()).decode(), "sub_type": 1, "summary": "[动画表情]"}}


def plain_seg(pl, eid):
    f = pl.file_path(pl.lib.get(eid))
    return {"type": "image", "data": {"file": "base64://" + base64.b64encode(f.read_bytes()).decode()}}


def picked(serve, ids, text, gid=G1, uid=U1, pick=0, cls=None):
    """一个模型回完、选了第 pick+1 张的事件（发送前那一步之前的样子）"""
    ev = (cls or stub.QQEvent)(gid, uid, "上班好累 想摸鱼")
    ev.set_extra(serve.CANDS, cands_of(ids))
    ev.set_extra(serve.PICKS, [ids[pick]])
    ev.set_extra(serve.DONE, True)
    ev.set_result(stub.FakeResult([P(text)] if isinstance(text, str) else list(text)))
    return ev


async def respond(ev):
    """像 RespondStage：把结果链（AstrBot 加了引用 / @ 之后的）发出去，再来 after_message_sent"""
    res = ev.get_result()
    if res is not None and res.chain:
        await ev.send(MC(list(res.chain)))


def logs(word):
    return [t for _lv, t in stub.LOGGER.lines if word in t]


async def part_split(tmp):
    print("[1 有字加标记：先发字，图记进事件；after_message_sent 单独补发一次（表情包样式）]")
    pl, _m = stub.plugin(Path(tmp) / "a1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    ev = picked(serve, ids, "我也想摸鱼 " + PH(1))
    key = pl.serve.key(ev)
    stub.LOGGER.clear()
    await pl.on_decorate(ev)
    ch = ev.get_result().chain
    job = ev.get_extra(serve.AFTER)
    check(plain(ch) == "我也想摸鱼" and not images(ch) and all(isinstance(c, P) for c in ch), "链里只留字（图不夹在字里）", ch)
    check(isinstance(job, dict) and job.get("id") == ids[0] and Path(job.get("path", "")).is_file() and not job.get("done"), "要补的那张记进事件（AFTER）", job)
    check(pl.lib.sent_count(key, 600) == 1 and pl.lib.today()["sent"] == 1 and pl.lib.get(ids[0])["sent"] == 1, "放图那一刻就记了一次发过（冷却、上限、统计）", pl.lib.sent.get(key))
    check(ev.sent == [] and any("先发字，再单独补一张" in t for t in logs("发表情包")), "发送前这一步还没发图；日志写「先发字，再单独补一张」", logs("发表情包"))
    await respond(ev)
    await pl.on_sent(ev)
    check(len(ev.sent) == 2 and ev.onebot[0] == [{"type": "text", "data": {"text": "我也想摸鱼"}}], "先发出去的是字", ev.onebot[:1])
    check(ev.onebot[1] == [sticker_seg(pl, ids[0])], "after_message_sent 单独补了一张，是表情包样式（sub_type=1）", ev.onebot[1:])
    check(pl.lib.sent_count(key, 600) == 1 and pl.lib.get(ids[0])["sent"] == 1, "发过还是只记了一次（补发不再记）", pl.lib.sent.get(key))
    check(pl.serve.blocked(ids[0], key) != "", "（这时候再查 blocked，这张在冷却里 —— 补发没查它，所以没被自己刚记的那条挡掉）", pl.serve.blocked(ids[0], key))
    await pl.on_sent(ev)
    check(len(ev.sent) == 2, "after_message_sent 再来一次：不补第二张", len(ev.sent))

    print("\n[2 每个群最多 1 张、刚好用完：补发照样发（补发不查 blocked）]")
    pl2, _m2 = stub.plugin(Path(tmp) / "a2", config={"serve": {"rate_max": 1}})
    ids2 = stocked(pl2)
    ev2 = picked(serve, ids2, "好累 " + PH(1))
    await pl2.on_decorate(ev2)
    k2 = pl2.serve.key(ev2)
    check("1 张" in pl2.serve.blocked(ids2[1], k2) and ev2.get_extra(serve.AFTER), "放图那一刻记了一张：这个群到上限了", pl2.serve.blocked(ids2[1], k2))
    await respond(ev2)
    await pl2.on_sent(ev2)
    check(len(ev2.sent) == 2 and ev2.onebot[1] == [sticker_seg(pl2, ids2[0])], "照样补发了那一张", ev2.onebot)
    await pl2.terminate()

    print("\n[3 不补：被别的插件停掉 / 报错 / 这一轮出错 / 要让路]")
    for why, setup in [
        ("别的插件停掉了这一条（is_stopped）", lambda e: e.stop_event()),
        ("这一条是报错（4.30 的 _llm_error_code）", lambda e: e.set_extra("_llm_error_code", "requestFailed")),
        ("这一条是报错（AstrBot 的报错文案）", lambda e: e.set_result(stub.FakeResult([P("LLM 响应错误: 超时")]))),
        ("这一轮出错了（ERRED）", lambda e: e.set_extra(serve.ERRED, True)),
        ("表情包管理器还有一张没发（meme_manager_pending_images）", lambda e: e.set_extra("meme_manager_pending_images", ["它的图"])),
        ("发出去的那条里已经有别人放的图", lambda e: e.get_result().chain.append(Img(file="file:///other.png", path=""))),
    ]:
        evx = picked(serve, ids, "我也想摸鱼 " + PH(1), gid=G2, uid=U2, pick=1)
        pl.lib.sent.pop(pl.serve.key(evx), None)  # 每一例都从头（冷却不挡）
        await pl.on_decorate(evx)
        n_sent, y0 = len(evx.sent), pl.lib.today()["yielded"]
        setup(evx)
        stub.LOGGER.clear()
        await pl.on_sent(evx)
        check(evx.get_extra(serve.AFTER) and len(evx.sent) == n_sent, f"{why}：不补", (len(evx.sent), [t for _l, t in stub.LOGGER.lines][-2:]))
        if "让" in why or "别人" in why or "表情包管理器" in why:
            check(pl.lib.today()["yielded"] == y0 + 1 and logs("让给表情包管理器"), "  ↳ 记一次让路（today.yielded），日志写「让给表情包管理器」", logs("这一轮不放"))
    pl3, _m3 = stub.plugin(Path(tmp) / "a3", context=stub.FakeContext(config={"provider_settings": {}, "t2i": True}))
    ids3 = stocked(pl3)
    ev3 = picked(serve, ids3, "很长很长的一段话 " + PH(1))
    await pl3.on_decorate(ev3)
    ev3.get_result().chain[:] = [Img(file="file:///t2i.png", path="")]  # AstrBot 的文转图把整条换成了一张图
    await pl3.on_sent(ev3)
    check(len(ev3.sent) == 1 and ev3.onebot[0] == [sticker_seg(pl3, ids3[0])], "开着文转图：发出去那条里的图多半是字转的，不算「别人的图」，照样补", ev3.onebot)
    await pl3.terminate()
    await pl.terminate()


async def part_only(tmp):
    print("\n[4 整条只剩表情包：图留在链里，发的时候换成表情包样式]")
    pl, _m = stub.plugin(Path(tmp) / "b1")
    serve = stub.load("modules.serve_mod")
    qf = stub.load("modules.qqface")
    ids = stocked(pl)
    ev = picked(serve, ids, PH(1))
    await pl.on_decorate(ev)
    ch = ev.get_result().chain
    check(len(images(ch)) == 1 and len(ch) == 1 and not ev.get_extra(serve.AFTER), "图留在链里（RespondStage 的空链校验认 Image），不另外补", ch)
    check(ev.get_extra(qf.OURS) and getattr(ev.send, "fatfish_sticker", False), "标了是我们的图、给 event.send 包了一层")
    await respond(ev)
    check(ev.onebot == [[sticker_seg(pl, ids[0])]], "发出去是表情包样式", ev.onebot)
    ev2 = picked(serve, ids, PH(2), gid=G2, pick=1)
    await pl.on_decorate(ev2)
    ev2.get_result().chain[:0] = [stub.Reply(id="55"), stub.At(qq=U1)]  # AstrBot 发送前加的引用、@（回复时引用 / @ 发送人）
    await respond(ev2)
    check(ev2.onebot[-1][-1] == sticker_seg(pl, ids[1]) and ev2.onebot[-1][0] == {"type": "reply", "data": {"id": "55"}}, "AstrBot 加了引用、@：照样换", ev2.onebot)

    print("\n[5 装了 outputpro（开着「图片外显」）：只剩表情包的那一轮不换样式，照普通图交给它]")
    steps_on = {"pipeline": {"steps": ["summary(图片外显)", "split(分段回复)"]}}
    ctx = stub.FakeContext(stars={"astrbot_plugin_outputpro": stub.star("astrbot_plugin_outputpro", config=steps_on)})
    po, _mp = stub.plugin(Path(tmp) / "b2", context=ctx)
    idp = stocked(po)
    await po.initialize()
    check(po.yields_now() == ["outputpro"], "认出装了 outputpro（让路表）", po.yields_now())
    stub.LOGGER.clear()
    evp = picked(serve, idp, PH(1))
    await po.on_decorate(evp)
    check(len(images(evp.get_result().chain)) == 1 and not evp.get_extra(qf.OURS) and not getattr(evp.send, "fatfish_sticker", False),
          "图照旧留在链里，不标、不包 send（它看到只有一张图会自己发）", evp.extra)
    await respond(evp)
    check(evp.onebot == [[plain_seg(po, idp[0])]] and logs("outputpro"), "（要是它没拦）发出去也是普通图；日志说了交给 outputpro", (evp.onebot, logs("outputpro")))
    evq = picked(serve, idp, "我也想摸鱼 " + PH(2), gid=G2)
    await po.on_decorate(evq)
    check(evq.get_extra(serve.AFTER) and not images(evq.get_result().chain), "有字的那一轮：照样先发字、再单独补（补发不经过它的发送前那一步）", evq.get_result().chain)
    ctx.stars["astrbot_plugin_outputpro"].config = {"pipeline": {"steps": ["split(分段回复)"]}}
    evr = picked(serve, idp, PH(3), gid="7003", pick=2)
    await po.on_decorate(evr)
    await respond(evr)
    check(evr.onebot == [[sticker_seg(po, idp[2])]], "它的「图片外显」没开（读得到它的配置、启用的步骤里没有）：照常换样式", evr.onebot)
    await po.terminate()

    print("\n[6 老样子：serve.qq_sticker 关掉 / 不是 aiocqhttp / 这一版没有 after_message_sent]")
    pn, _mn = stub.plugin(Path(tmp) / "b3", config={"serve": {"qq_sticker": False}})
    idn = stocked(pn)
    evn = picked(serve, idn, "我也想摸鱼 " + PH(1))
    await pn.on_decorate(evn)
    chn = evn.get_result().chain
    check(plain(chn) == "我也想摸鱼" and len(images(chn)) == 1 and not evn.get_extra(serve.AFTER) and not getattr(evn.send, "fatfish_sticker", False),
          "qq_sticker 关掉：图跟字在同一条里（跟以前一样），不包 send", chn)
    evo = picked(serve, idn, PH(2), gid=G2, pick=1)
    await pn.on_decorate(evo)
    await respond(evo)
    check(evo.onebot == [[plain_seg(pn, idn[1])]], "关掉时只剩表情包的那一轮：普通图", evo.onebot)
    await pn.terminate()
    evf = picked(serve, ids, "我也想摸鱼 " + PH(3), gid="7004", cls=stub.FakeEvent)
    await pl.on_decorate(evf)
    check(len(images(evf.get_result().chain)) == 1 and not evf.get_extra(serve.AFTER), "认不出 aiocqhttp 的适配器（老的假事件）：图在字里", evf.get_result().chain)
    pl.after_sent_ok = False
    evg = picked(serve, ids, "好 " + PH(3), gid="7005")
    await pl.on_decorate(evg)
    check(len(images(evg.get_result().chain)) == 1 and not evg.get_extra(serve.AFTER), "这一版 AstrBot 没有 after_message_sent：有字的那一轮图照旧在字里", evg.get_result().chain)
    evh = picked(serve, ids, PH(3), gid="7006", pick=2)
    await pl.on_decorate(evh)
    await respond(evh)
    check(evh.onebot == [[sticker_seg(pl, ids[2])]], "  ↳ 只剩表情包的那一轮照样换样式（用不着 after_message_sent）", evh.onebot)
    pl.after_sent_ok = True
    await pl.terminate()


async def part_yield(tmp):
    print("\n[7 让路（sticker-C6）：表情包管理器这一轮也要发图 / 链里已经有别人放的图]")
    pl, _m = stub.plugin(Path(tmp) / "c1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    for gid, why, setup in [
        ("7011", "found_emotions 不为空", lambda e: e.set_extra("found_emotions", ["happy"])),
        ("7012", "meme_manager_semantic_selected_ids 不为空", lambda e: e.set_extra("meme_manager_semantic_selected_ids", ["m1"])),
        ("7013", "它的工具这一轮直接发过图（meme_manager_direct_send_attempted）", lambda e: e.set_extra("meme_manager_direct_send_attempted", True)),
        ("7014", "链里已经有别人放的图", lambda e: e.get_result().chain.append(Img(file="file:///other.png", path=""))),
    ]:
        ev = picked(serve, ids, "我也想摸鱼 " + PH(1), gid=gid)
        setup(ev)
        key = pl.serve.key(ev)
        y0 = pl.lib.today()["yielded"]
        stub.LOGGER.clear()
        await pl.on_decorate(ev)
        ch = ev.get_result().chain
        ours = [c for c in images(ch) if "file:///other.png" != c.file]
        check(plain(ch) == "我也想摸鱼" and not ours and not ev.get_extra(serve.AFTER), f"{why}：我们这张不放（标记照样擦掉）", ch)
        check(pl.lib.sent_count(key, 600) == 0 and pl.lib.get(ids[0])["sent"] == 0, "  ↳ 不记发过", pl.lib.sent.get(key))
        lg = logs("让给表情包管理器")
        check(pl.lib.today()["yielded"] == y0 + 1 and lg and pl.masker.gid(gid) in lg[-1] and gid not in lg[-1],
              "  ↳ 今天的 yielded +1；日志写「让给表情包管理器」（群写成群#xxxx）", lg)
    ev0 = picked(serve, ids, "我也想摸鱼 " + PH(1), gid="7015")
    ev0.set_extra("found_emotions", [])
    ev0.set_extra("meme_manager_semantic_selected_ids", None)
    await pl.on_decorate(ev0)
    check(ev0.get_extra(serve.AFTER), "它记的是空的（这一轮没选）：照放", ev0.extra.get(serve.AFTER))
    pb, _mb = stub.plugin(Path(tmp) / "c2", config={"serve": {"yield_images": "both"}})
    idb = stocked(pb)
    evb = picked(serve, idb, "我也想摸鱼 " + PH(1))
    evb.set_extra("found_emotions", ["happy"])
    await pb.on_decorate(evb)
    check(evb.get_extra(serve.AFTER) and pb.lib.today()["yielded"] == 0, "serve.yield_images = both（都发）：照放", evb.extra.get(serve.AFTER))
    await respond(evb)
    evb.set_extra("meme_manager_pending_images", ["它的图"])
    await pb.on_sent(evb)
    check(len(evb.sent) == 2, "  ↳ 补发之前也不让", len(evb.sent))
    check(pb.serve.yield_mode() == "both" and pl.serve.yield_mode() == "yield", "yield_mode：默认「我让」")
    pz, _mz = stub.plugin(Path(tmp) / "c3", config={"serve": {"yield_images": "都发"}})
    check(pz.serve.yield_mode() == "both", "中文写法「都发」也认")
    await pz.terminate()
    await pb.terminate()

    print("\n[8 模型用别的插件的发图工具发过图（send_meme / send_sticker…）：这一轮不再放]")
    evt = picked(serve, ids, "给你 " + PH(2), gid="7021")
    kt = pl.serve.key(evt)
    await pl.on_tool_result(evt, SimpleNamespace(name="send_meme"), {"target": "happy"}, '{"ok": true, "status": "sent", "sent_count": 1}')
    check(evt.get_extra(serve.TOOL_MEDIA) is True and pl.lib.sent_count(kt, 600) == 1, "记下「这一轮发过图了」，本群限频记一笔", pl.lib.sent.get(kt))
    await pl.on_decorate(evt)
    check(not images(evt.get_result().chain) and not evt.get_extra(serve.AFTER), "发送前：不放我们的", evt.get_result().chain)
    for res, why in (('{"ok": false, "reason": "没找到"}', "它说没发成（ok=false）"), ("发送失败：图片不存在", "它说失败")):
        evu = picked(serve, ids, "x " + PH(2), gid="7022")
        await pl.on_tool_result(evu, SimpleNamespace(name="send_sticker"), {}, res)
        check(evu.get_extra(serve.TOOL_MEDIA) is None, f"{why}：不算", evu.extra.get(serve.TOOL_MEDIA))
    pb2, _mb2 = stub.plugin(Path(tmp) / "c4", config={"serve": {"yield_images": "both"}})
    evw = stub.QQEvent(G1, U1, "x")
    await pb2.on_tool_result(evw, SimpleNamespace(name="send_meme"), {}, '{"ok": true}')
    check(evw.get_extra(serve.TOOL_MEDIA) is None, "选了「都发」：不管别的插件的工具", evw.extra)
    await pb2.terminate()
    await pl.terminate()


async def part_stream(tmp):
    print("\n[9 流式说完补的那张：也走表情包样式；表情包管理器这一轮也要发图就让]")
    pl, _m = stub.plugin(Path(tmp) / "d1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)

    def stream(*texts):
        async def gen():
            for t in texts:
                await asyncio.sleep(0)
                yield MC([P(t)])
        return gen()

    ev = stub.QQEvent(G1, U1, "上班好累 想摸鱼")
    ev.set_extra("enable_streaming", True)
    await pl.on_llm_req(ev, stub.ProviderRequest("上班好累 想摸鱼"))
    c1 = ev.get_extra(serve.CANDS)[0]["id"]
    await ev.send_streaming(stream("我也想摸鱼[表", "情包:1]"), True)
    check(ev.streamed_text() == "我也想摸鱼" and ev.onebot == [[sticker_seg(pl, c1)]], "说完单独补的那张是表情包样式", ev.onebot)
    ev2 = stub.QQEvent(G2, U2, "上班好累 想摸鱼")
    ev2.set_extra("enable_streaming", True)
    await pl.on_llm_req(ev2, stub.ProviderRequest("上班好累 想摸鱼"))
    ev2.set_extra("found_emotions", ["happy"])
    y0 = pl.lib.today()["yielded"]
    await ev2.send_streaming(stream("好的[表情包:1]"), True)
    check(ev2.sent == [] and pl.lib.today()["yielded"] == y0 + 1 and pl.lib.sent_count(pl.serve.key(ev2), 600) == 0, "表情包管理器这一轮也要发图：不补、不记发过", ev2.sent)
    await pl.terminate()


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(part_split(tmp))
    asyncio.run(part_only(tmp))
    asyncio.run(part_yield(tmp))
    asyncio.run(part_stream(tmp))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
