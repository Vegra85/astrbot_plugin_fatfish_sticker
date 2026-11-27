#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群友退出 + 收和发的群名单分开设（sticker-C7，批次 7）的单测：python tests/test_optout.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；要 Pillow。号码只用编的 5 位以内的数，名字用编的。
- collect.skip_users 里的人、说过「/表情包 别记我」的人：以后发的表情包和话都不记（不进聊天缓存、不算人头、不算接了上一张）
- 进名单的那一刻：库里他已有的用法、「之后谁接了什么」、别人用法里「之前」那几句里他说的、people 里的他都清掉，人数重算；
  已经认好的图照旧能发；还没认、又不够格了的原图删掉
- 只存哈希（lib.hid），不存号码；日志、面板、存档里都没有他的号码；群里的回执不带名字和号码
- 「/表情包 可以记我」能撤销（管理员配置的名单要管理员改）
- collect.groups / serve.groups 为空时跟 basic.groups 一样，两边都填时取交集
"""

import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.conf import in_lists  # noqa: E402
from core.lib import Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2, G3 = "7001", "7002", "7003"
U1, U2, U3, U4 = "10001", "20002", "30003", "40004"
NAME_A, NAME_B, NAME_C = "ABCDEF" * 5 + "AB.png", "BCDEFA" * 5 + "BC.png", "CDEFAB" * 5 + "CD.png"


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def seg(name):
    return {"type": "image", "data": {"file": name, "sub_type": 1, "url": "http://127.0.0.1:9/" + name}}


def say(uid, text="", sticker=None, mid=None, gid=G1, name="阿木"):
    segs = ([{"type": "text", "data": {"text": text}}] if text else []) + ([seg(sticker)] if sticker else [])
    return stub.FakeEvent(gid, uid, text, segs=segs, mid=mid, name=name)


def strings(o):
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in [str(k)] + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


_HASHY = re.compile(r"[0-9a-f]{12}|[0-9a-f]{16}|[0-9a-f]{32}|c[a-z2-7]{20,}")  # 人头哈希、长相指纹、md5、配字区指纹


def raw_ids(obj, ids):
    """obj（存档 / 面板 JSON）的字符串里出现了哪几个号码（时间戳是数字不算；整串是哈希 / 指纹的不算：碰巧连着几个数字不是号码）"""
    texts = [s for s in strings(obj) if not _HASHY.fullmatch(s)]
    return [u for u in ids if any(u in s for s in texts)]


# ═════════════════════════════════════════════════════════════════════════
print("[1 lib.forget_person：他的用法、他接的话、「之前」里他说的、人头都清掉，人数重算]")
lib = Library(min_people=2, clock=lambda: 1_762_600_000.0)
h1, h2, h3 = lib.hid(U1), lib.hid(U2), lib.hid(U3)
a = lib.create(["f:" + NAME_A], "image", {"md5": "a" * 32, "dh": ""})
c1 = lib.make_ctx(G1, h1, ["小橙说的话", "阿木说的话"], "好累", bu=[h2, h1])
lib.use(a, c1)
lib.after(G1, h2, "小橙接了一句")
lib.use(a, lib.make_ctx(G1, h2, ["随便"], "我也累", bu=[h3]))
lib.use(a, lib.make_ctx(G2, h2, [], ""))
lib.set_file(a, a + ".png")
lib.set_learned(a, learned("摸鱼猫", "偷懒"), "model")
b = lib.create(["f:" + NAME_B], "image", {"md5": "b" * 32, "dh": ""})
lib.use(b, lib.make_ctx(G1, h1, [], ""))
lib.use(b, lib.make_ctx(G1, h2, [], ""))
check(lib.people(a) == 2 and lib.get(a)["n"] == 3 and lib.due(b) and c1.get("bu") == [h2, h1], "清之前：两个人用过、3 次；b 够格了；「之前」那两句记着各是谁说的（bu）")
got = lib.forget_person(h2)
ea = lib.get(a)
check(got["uses"] == 3 and set(got["ids"]) == {a, b}, "小橙的 3 次用法作废（a 两次、b 一次）", got)
check(ea["n"] == 1 and ea["groups"] == {G1: 1} and lib.people(a) == 1 and h2 not in ea["people"], "a：次数、本群次数、人数按剩下的算（只剩阿木一次）", (ea["n"], ea["groups"], ea["people"]))
c = ea["ctx"][0]
check(c["before"] == ["阿木说的话"] and c.get("bu") == [h1] and c["after"] == "" and c["au"] == "" and c["said"] == "好累",
      "阿木那次用法里：小橙说的「之前」那句、小橙接的「之后」那句都删了；阿木自己说的留着", c)
check(lib.usable(ea), "已经认好的照旧能发（人数掉到门槛以下也一样）")
check(not lib.due(b) and lib.people(b) == 1, "还没认的 b：只剩一个人，不够格了", lib.people(b))
c3 = lib.make_ctx(G3, h2, [], "")
check(G3 in lib.pending, "（他刚发了一张、在等「之后谁接了什么」）")
lib.forget_person(h2)
check(G3 not in lib.pending, "他在等的那张：不等了")
again = lib.forget_person(h2)
check(again == {"uses": 0, "lines": 0, "ids": []}, "再清一次：什么都不动（幂等）")
check(lib.set_optout(h2) and not lib.set_optout(h2) and lib.optout.get(h2, {}).get("t") is not None, "名单里只存哈希（再加一次 = 没变）")
d = json.loads(json.dumps(lib.dump(), ensure_ascii=False))
check(list(d["optout"]) == [h2] and re.fullmatch(r"[0-9a-f]{12}", h2) and not raw_ids(d, (U1, U2, U3)), "存档里的名单只有 12 位哈希，没有号码", d["optout"])
lib2 = Library()
lib2.load(d)
check(lib2.optout.keys() == {h2} and not lib2.dirty, "存了再读：名单还在（不算「脏了」）")
d["optout"] = {U2: {"t": 1}, "x": "坏了", h3: {"t": "坏了"}}
lib3 = Library()
lib3.load(d)
check(list(lib3.optout) == [h3] and lib3.optout[h3] == {"t": 0}, "存档里写坏了的名单：不像哈希的（包括原号码）扔掉，坏的时间当 0", lib3.optout)
check(lib.set_optout(h2, False) and h2 not in lib.optout and not lib.set_optout(h2, False), "撤销：从名单里拿掉（再撤一次 = 没变）")
rec = Library()
x = rec.create(["f:" + NAME_C], "image", {"md5": "c" * 32, "dh": ""})
rec.use(x, rec.make_ctx(G1, h1, ["第一句", "第二句"], "", bm=["m1", "m2"], bu=[h2, h3]))
rec.recall("m1")
cx = rec.get(x)["ctx"][0]
check(cx["before"] == ["第二句"] and cx.get("bm") == ["m2"] and cx.get("bu") == [h3], "撤回「之前」的一句：bu 跟着删（不错位）", cx)
old = rec.make_ctx(G1, h1, ["没给 bu 的老调用方"], "")
check("bu" not in old, "没给 bu（老调用方）：不写这一项（老单测里的用法记录长得跟以前一样）", old)

print("\n[2 群名单：空 = 跟 basic.groups 一样；两边都填取交集]")
check(in_lists(G1, [], []) and in_lists("7009", [], []), "两边都空：所有群")
check(in_lists(G1, [G1, G2], []) and not in_lists(G3, [G1, G2], []), "只填了总开关：按总开关")
check(in_lists(G2, [], [G2]) and not in_lists(G1, [], [G2]), "只填了收 / 发自己的：按它")
check(in_lists(G2, [G1, G2], [G2, G3]) and not in_lists(G1, [G1, G2], [G2, G3]) and not in_lists(G3, [G1, G2], [G2, G3]),
      "两边都填：取交集（总开关的名单是外边界）")


# ═════════════════════════════════════════════════════════════════════════
async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


async def part_plugin(tmp):
    print("\n[3 「/表情包 别记我」：以后不记，以前的清掉，只存哈希]")
    pl, _m = stub.plugin(tmp, config={"learn": {"daily": 0, "vision_provider_id": "vis"}})
    pl._closed = True
    lib = pl.lib

    async def fake_fetch(ref):
        await asyncio.sleep(0)
        return I.sticker_png(61) if NAME_A in ref else I.sticker_png(62)

    pl.collect.fetch = fake_fetch
    stub.LOGGER.clear()
    await pl.on_group(say(U2, "小橙先说一句", name="小橙"))
    await pl.on_group(say(U1, "我也累", sticker=NAME_A))
    await pl.on_group(say(U2, "哈哈真的", name="小橙"))
    await pl.on_group(say(U2, "", sticker=NAME_A, name="小橙"))
    await drain(pl)
    a = lib.by_key("f:" + NAME_A)
    e = lib.get(a)
    check(lib.people(a) == 2 and lib.due(a) and pl.has_file(e) and any(c.get("au") == lib.hid(U2) for c in e["ctx"]),
          "清之前：两个人发过（够格了、原图存着），小橙接了阿木那张", (lib.people(a), [c.get("after") for c in e["ctx"]]))
    ev = say(U2, "/表情包 别记我", name="小橙")
    await pl.on_group(ev)
    r = await pl.collect.opt_out_cmd(ev, True)
    e = lib.get(a)
    check(r.startswith("（系统提示）好的：以后不记你") and "可以记我" in r and U2 not in r and "小橙" not in r and not fk.find_raw_ids(r),
          "回执：说清楚以后不记、怎么恢复；没有名字和号码", r)
    check(lib.hid(U2) in lib.optout and not raw_ids(lib.dump(), (U2,)), "名单里存的是 lib.hid（哈希），存档里没有他的号码")
    check(lib.people(a) == 1 and lib.hid(U2) not in e["people"] and not any(c.get("u") == lib.hid(U2) or c.get("au") == lib.hid(U2) for c in e["ctx"]),
          "库里他的用法、他接的话、人头都清掉了；人数重算（剩 1 个人）", e["ctx"])
    check(not any("小橙" in x for c in e["ctx"] for x in c.get("before") or []) and not any(x[1] == lib.hid(U2) for x in pl.collect.chat[G1]),
          "阿木那次的「之前在聊」里小橙说的那句也删了；聊天缓存里他的话也删了", [c.get("before") for c in e["ctx"]])
    check(not lib.due(a) and not pl.has_file(e), "那张还没认、又不够格了：原图删掉（下次够格了再下载）")
    logs = stub.LOGGER.text()
    check("别记我" in logs and U2 not in logs and "小橙" not in logs, "日志里只说有人说了别记我（不记名字、号码）", [ln for ln in logs.split("\n") if "别记我" in ln])
    n0 = e["n"]
    await pl.on_group(say(U2, "以后说的话", sticker=NAME_A, name="小橙"))
    await pl.on_group(say(U2, "还是没记吧", name="小橙"))
    await drain(pl)
    check(lib.get(a)["n"] == n0 and lib.people(a) == 1 and not any(x[1] == lib.hid(U2) for x in pl.collect.chat[G1]),
          "以后他发的表情包、说的话都不记（不算次数、不算人头、不进聊天缓存）")
    await pl.on_group(say(U1, "", sticker=NAME_A))
    await pl.on_group(say(U2, "他接的话", name="小橙"))
    check(not any(c.get("au") == lib.hid(U2) for c in lib.get(a)["ctx"]), "他接在别人的表情包后面说的：也不算「之后谁接了什么」")
    snap = pl.panel.snapshot()
    check(snap["counts"]["optout"] == 1 and not raw_ids(snap, (U2, "小橙")),
          "面板：只有「几个人说了别记我」的个数，没有号码、名字", snap["counts"]["optout"])
    st = pl.panel.stats_text()
    check(U2 not in st and "别记我" not in st, "/表情包 统计（群里谁都能看）：不提名单", st)

    print("\n[4 「/表情包 可以记我」：撤销]")
    r = await pl.collect.opt_out_cmd(say(U2, "/表情包 可以记我", name="小橙"), False)
    check("以后照常记" in r and lib.hid(U2) not in lib.optout, "撤销了：从名单里拿掉", r)
    await pl.on_group(say(U2, "", sticker=NAME_A, name="小橙"))
    await drain(pl)
    check(lib.people(a) == 2, "又照常记了（以前清掉的不会回来，这次的算）", lib.people(a))
    r = await pl.collect.opt_out_cmd(say(U2, "/表情包 可以记我", name="小橙"), False)
    check("本来就照常记着" in r, "没说过别记我的再撤：说本来就记着", r)

    print("\n[5 collect.skip_users：配置里填的号 → 一样不记；加进来时清掉他已有的；日志 / 面板里没有号码]")
    await pl.on_group(say(U3, "", sticker=NAME_B, name="阿珍"))
    await pl.on_group(say(U4, "", sticker=NAME_B, name="老王"))
    await drain(pl)
    b = lib.by_key("f:" + NAME_B)
    check(lib.people(b) == 2, "清之前：两个人发过 B", lib.people(b))
    stub.LOGGER.clear()
    pl.config["collect"] = {"skip_users": [U3]}
    pl._configure_lib()
    check(lib.people(b) == 1 and lib.hid(U3) not in lib.get(b)["people"], "配置里加了这个号：库里他已有的马上清掉，人数重算", lib.get(b)["people"])
    check(lib.hid(U3) not in lib.optout, "配置里的名单不往存档里写（只在配置里）")
    await pl.on_group(say(U3, "", sticker=NAME_B, name="阿珍"))
    await drain(pl)
    check(lib.people(b) == 1 and pl.collect.skipped(U3) and not pl.collect.skipped(U4), "以后他发的也不记")
    logs = stub.LOGGER.text()
    check(U3 not in logs and "阿珍" not in logs and "名单" in logs, "日志里只说名单里有人新加进来、清了几处（不打号码）", logs[-300:])
    snap = pl.panel.snapshot()
    check(not raw_ids(snap, (U3,)) and "skip_users" not in json.dumps(snap["config"]), "面板 JSON 里没有这个号（连个数都不回）")
    pl._configure_lib()
    check(lib.people(b) == 1, "配置没变：不重复清")
    r = await pl.collect.opt_out_cmd(say(U3, "/表情包 可以记我", name="阿珍"), False)
    check("管理员配置" in r and U3 not in r and pl.collect.skipped(U3), "他自己说「可以记我」：在管理员配置的名单里，要管理员改", r)
    pl.config["collect"] = {}
    pl._configure_lib()
    check(not pl.collect.skipped(U3), "管理员把他从配置里拿掉：照常记")

    print("\n[6 「/表情包 收」回复的是不想被记的人发的：不收]")
    await pl.collect.opt_out_cmd(say(U4, "/表情包 别记我", name="老王"), True)
    ev = stub.QQEvent(G1, U1, "/表情包 收", segs=[{"type": "reply", "data": {"id": "555"}}, {"type": "text", "data": {"text": "/表情包 收"}}], role="owner")
    ev.bot = stub.FakeBot(msgs={555: {"time": 1, "sender": {"user_id": int(U4)}, "message": [seg(NAME_C)]}})
    n_items = len(lib.items)
    r = await pl.intake.take(ev)
    check("不想被记" in r and len(lib.items) == n_items and U4 not in r, "发图的人说过别记我：群主回复它发「收」也不收", r)

    print("\n[7 收和发的群名单分开设]")
    pl.config["basic"] = {"groups": [G1, G2]}
    pl.config["collect"] = {"groups": [G2, G3]}
    pl.config["serve"] = {}
    check(not pl.collect_on(G1) and pl.collect_on(G2) and not pl.collect_on(G3), "收：总开关 [A, B] ∩ 收 [B, C] = 只在 B 群收")
    check(pl.serve_on(G1) and pl.serve_on(G2) and not pl.serve_on(G3), "发：发的名单空着 = 跟总开关一样（A、B 群发）")
    c0 = lib.get(lib.by_key("f:" + NAME_A))["n"]
    await pl.on_group(say(U1, "", sticker=NAME_A, gid=G1))
    check(lib.get(lib.by_key("f:" + NAME_A))["n"] == c0, "A 群不在收的名单里：发的表情包不记")
    s = lib.create(["f:" + "S" * 32 + ".png"], "image", {"md5": "5" * 4 + "e" * 28, "dh": ""})
    for i in range(2):
        lib.use(s, lib.make_ctx(G1, lib.hid(f"p{i}"), ["上班好累"], ""))
    (pl.img_dir / f"{s}.png").write_bytes(I.sticker_png(70))
    lib.set_file(s, f"{s}.png")
    lib.set_learned(s, learned("瘫倒猫", "上班好累", "上班累的时候"), "model")
    req = stub.ProviderRequest("上班好累")
    await pl.on_llm_req(stub.FakeEvent(G1, U1, "上班好累"), req)
    check(len(req.extra_user_content_parts) == 1, "A 群不收、但照样发：回话时给候选（在斗图群学、在工作群只发不学）")
    pl.config["serve"] = {"groups": [G2]}
    req = stub.ProviderRequest("上班好累")
    await pl.on_llm_req(stub.FakeEvent(G1, U2, "上班好累"), req)
    check(not req.extra_user_content_parts and not pl.serve_on(G1) and pl.serve_on(G2), "发的名单填了 [B]：A 群不给候选（总开关 [A, B] ∩ 发 [B]）")
    pl.config["basic"], pl.config["collect"], pl.config["serve"] = {}, {}, {}
    check(all(pl.collect_on(g) and pl.serve_on(g) for g in (G1, G2, G3)), "都空着：所有群都收、都发（跟以前一样）")
    dump = json.loads("".join(lib.dump_pieces()))
    check(not raw_ids(dump, (U1, U2, U3, U4)), "存档里没有任何人的号码（名单只有哈希）", raw_ids(dump, (U1, U2, U3, U4)))
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_plugin(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
