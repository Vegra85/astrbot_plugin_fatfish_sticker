#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""群友撤回（sticker-C4，统一做法一.2 / 八）的单测：python tests/test_recall.py [插件目录 默认上一层]
不用装 AstrBot（事件是 tests/astrbot_stub.py 的假事件：照 aiocqhttp 适配器，通知也变成一条「群消息」、字是空的）；要 Pillow。
- 通知先到、消息后到，或者消息先到、通知后到：都认得出是撤回
- 撤回表情包那条：这次用法作废，n 和本群次数减 1；这个人没有别的用法就从人数里去掉；够不够格重新算；已经认好的照旧能发
- 撤回一句话：从聊天缓存和各次用法的「之前 / 他说 / 之后」里删掉，认图提示和候选段里都不再出现
- 撤回通知本身（还有戳一戳这些）不进聊天缓存；存档里只有哈希，没有消息编号原文；多号部署时别的号的同号消息不受影响
号码只用编的 5 位以内的数，名字用编的。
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


G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
SCOPE = "napcat:99999|g:7001"
NAME_A, NAME_B, NAME_C = "ABCDEF" * 5 + "AB.png", "BCDEFA" * 5 + "BC.png", "CDEFAB" * 5 + "CD.png"


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def seg(name):
    return {"type": "image", "data": {"file": name, "sub_type": 1, "url": "http://127.0.0.1:9/" + name}}


def say(uid, text="", sticker=None, mid=None, gid=G1, self_id="99999"):
    segs = ([{"type": "text", "data": {"text": text}}] if text else []) + ([seg(sticker)] if sticker else [])
    return stub.FakeEvent(gid, uid, text, segs=segs, mid=mid, self_id=self_id)


def recall(uid, mid, gid=G1, operator=None, self_id="99999"):
    return stub.notice_event(gid, uid, "group_recall", mid=mid, operator=operator, self_id=self_id)


def strings(o):
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in [str(k)] + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


# ═════════════════════════════════════════════════════════════════════════
print("[1 fishkit 认撤回通知（照 NapCat 的 group_recall）]")
n = recall(U2, 502)
r = fk.recall_of(n)
check(fk.notice_of(n) is not None and r and r["message_id"] == "502" and r["group_id"] == G1 and r["scope"] == SCOPE,
      "撤回通知：被撤回的是哪条（message_id）、哪个群、范围「平台:机器人号|g:群号」", r)
check(fk.message_id_of(n) == "" and fk.message_id_of(say(U1, "x", mid=501)) == "501", "通知自己的编号是随机的：不拿来比；消息的编号照常拿得到")
check(fk.recall_scope(say(U1, "x", mid=501)) == SCOPE, "消息算出来的范围跟撤回通知的一样（对得上号）")
check(fk.recall_of(stub.notice_event(G1, U1, "notify", sub_type="poke", target_id=99999)) is None, "戳一戳不是撤回")


async def part_plugin(tmp):
    pl, _m = stub.plugin(tmp, config={"learn": {"daily": 0, "vision_provider_id": "vis"}})
    pl._closed = True
    lib = pl.lib

    async def fake_fetch(ref):
        await asyncio.sleep(0)
        return I.sticker_png(61)

    pl.collect.fetch = fake_fetch
    a = lib.create(["f:" + NAME_A], "image", {"md5": "a" * 32, "dh": ""})
    (pl.img_dir / f"{a}.png").write_bytes(I.sticker_png(60))
    lib.set_file(a, f"{a}.png")
    lib.set_learned(a, learned("摸鱼猫", "表示自己在偷懒", "上班累的时候"), "model")

    print("\n[2 消息先到、通知后到：撤回表情包那条 → 这次用法作废]")
    await pl.on_group(say(U1, "好累", sticker=NAME_A, mid=501))
    await pl.on_group(say(U2, "", sticker=NAME_A, mid=502))
    e = lib.get(a)
    check(e["n"] == 2 and lib.people(a) == 2 and e["groups"].get(G1) == 2, "两个人各发了一次：2 次、2 个人", (e["n"], lib.people(a), e["groups"]))
    ms = [c.get("m") for c in e["ctx"]]
    check(ms == [pl.collect.mid_hash(SCOPE, "501"), pl.collect.mid_hash(SCOPE, "502")] and all(re.fullmatch(r"[0-9a-f]{12}", x) for x in ms),
          "每次用法记着消息编号的短哈希（lib.hid(范围|编号)，12 位）", ms)
    await pl.on_group(recall(U2, 502))
    e = lib.get(a)
    check(e["n"] == 1 and e["groups"].get(G1) == 1 and lib.people(a) == 1 and lib.hid(U2) not in e["people"],
          "小橙撤回了他那条：n 和本群次数减 1；他没有别的用法 → 从人数里去掉", (e["n"], e["groups"], e["people"]))
    check(len(e["ctx"]) == 1 and e["ctx"][0].get("m") == ms[0], "那次用法（连同前后的话）从用法记录里拿掉了")
    check(lib.usable(e) and not lib.due(a), "已经认好的照旧能发（人数掉到门槛以下也不重认、不再花钱）")
    check(lib.log and lib.log[-1]["kind"] == "recall" and "那次不算" in lib.log[-1]["text"] and not fk.find_raw_ids(lib.log[-1]["text"]),
          "面板「最近」记一笔（只有编号和人数，没有号码）", lib.log[-1:])
    await pl.on_group(say(U1, "", sticker=NAME_A, mid=503))
    await pl.on_group(recall(U1, 503))
    check(lib.people(a) == 1 and lib.hid(U1) in lib.get(a)["people"] and lib.get(a)["n"] == 1, "阿木撤回了他的第二次：他还有第一次 → 照样算一个人", lib.get(a)["people"])

    print("\n[3 通知先到、消息后到：这条当没发过]")
    chat0 = len(pl.collect.chat[G1])
    await pl.on_group(recall(U3, 701))
    check(len(pl.collect.chat[G1]) == chat0, "撤回通知本身不进聊天缓存")
    await pl.on_group(say(U3, "先撤回的话", sticker=NAME_A, mid=701))
    check(lib.get(a)["n"] == 1 and lib.hid(U3) not in lib.get(a)["people"] and len(pl.collect.chat[G1]) == chat0,
          "消息后到：认得出已经撤回了 → 不记用法、不进聊天缓存", (lib.get(a)["n"], [x[2] for x in pl.collect.chat[G1]]))
    await pl.on_group(stub.notice_event(G1, U1, "notify", sub_type="poke", target_id=99999))
    await pl.on_group(stub.notice_event(G1, U1, "group_increase", sub_type="approve"))
    check(len(pl.collect.chat[G1]) == chat0, "戳一戳、进群这些通知也不进聊天缓存（以前会塞一行空的）", [x[2] for x in pl.collect.chat[G1]])

    print("\n[4 够不够格重新算：还没认的那张，撤回以后不够 2 个人了]")
    b = lib.create(["f:" + NAME_B], "image", {"md5": "b" * 32, "dh": ""})
    await pl.on_group(say(U1, "", sticker=NAME_B, mid=601))
    await pl.on_group(say(U2, "", sticker=NAME_B, mid=602))
    await drain(pl)
    check(lib.due(b) and lib.get(b)["file"] and (pl.img_dir / lib.get(b)["file"]).exists(), "两个人发了：够格了，原图存下来排着认（每天认 0 张：不调模型）", lib.get(b))
    await pl.on_group(recall(U2, 602))
    check(not lib.due(b) and lib.people(b) == 1 and not lib.get(b)["file"] and not list(pl.img_dir.glob(f"{b}.*")),
          "小橙撤回了：只剩 1 个人 → 不该认了；还没认的那张，存着的原图删掉（下次够格了再下载）", lib.get(b))

    print("\n[5 撤回一句话：从聊天缓存、各次用法的「之前 / 他说 / 之后」里删掉]")
    await pl.on_group(say(U1, "这句发错群了别看", mid=801))
    await pl.on_group(say(U2, "确实很累", sticker=NAME_A, mid=802))
    await pl.on_group(say(U3, "哈哈哈太真实", mid=803))
    c = lib.get(a)["ctx"][-1]
    check("这句发错群了别看" in c["before"] and c["said"] == "确实很累" and c["after"] == "哈哈哈太真实" and c.get("am") and c.get("bm"),
          "撤回之前：「之前」「他说」「之后」都记着（各带一个哈希）", c)
    loc0 = lib.local(a, G1)
    check(any("发错群" in s for s in loc0["snips"]), "（撤回之前，候选段的「发之前在聊」里有这句）", loc0)
    await pl.on_group(recall(U1, 801))
    await pl.on_group(recall(U3, 803))
    c = lib.get(a)["ctx"][-1]
    lines = [x[2] for x in pl.collect.chat[G1]]
    check("这句发错群了别看" not in c["before"] and c["after"] == "" and not c.get("am") and c["said"] == "确实很累",
          "撤回之后：「之前」里那句、「之后」那句都删了（没撤回的「他说」还在）", c)
    check(not any("发错群" in x or "哈哈哈太真实" in x for x in lines), "聊天缓存里也删了（不再当查询词）", lines)
    ul = "\n".join(lib.usage_lines(a))
    check("发错群" not in ul and "哈哈哈太真实" not in ul and "确实很累" in ul, "给看图模型的真人用法里没有它们了", ul)
    check(not any("发错群" in s for s in lib.local(a, G1)["snips"]), "「发之前在聊」里也没有了", lib.local(a, G1))
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    req = stub.ProviderRequest("上班好累 想摸鱼")
    await pl.on_llm_req(ev, req)
    block = "\n".join(getattr(x, "text", "") for x in req.extra_user_content_parts)
    check(block and "摸鱼猫" in block and "发错群" not in block and "哈哈哈太真实" not in block, "给对话模型的候选段里也不再出现", block[-300:])
    pl.context.reply = "名字：摸鱼猫\n意思：偷懒\n收不收：收\n把握：80"
    pl.config["learn"]["daily"] = 5  # 复查：「每天最多认几张」填 0 时面板上的「重新认」也不调模型 —— 这里要看提示，先调成 5
    pl._configure_lib()
    lib.redo(a)
    await pl.learn.learn(a, admin=True)
    vp = pl.context.llm_calls[-1]["prompt"] if pl.context.llm_calls else ""
    check(vp and "发错群" not in vp and "哈哈哈太真实" not in vp, "重新认时给看图模型的提示里也没有", vp[-300:])
    await pl.on_group(say(U2, "", mid=804))
    await pl.on_group(recall(U2, 802))
    check(all(cc.get("m") != pl.collect.mid_hash(SCOPE, "802") for cc in lib.get(a)["ctx"]) and "确实很累" not in "\n".join(lib.usage_lines(a)),
          "撤回的是带字的表情包那条：这次用法连同「他说」一起作废")

    print("\n[6 下载的这会儿撤回了：不记这一次]")
    gate = asyncio.Event()

    async def slow_fetch(ref):
        await gate.wait()
        return I.sticker_png(62)

    pl.collect.fetch = slow_fetch
    await pl.on_group(say(U1, "", sticker=NAME_C, mid=901))
    for _ in range(5):
        await asyncio.sleep(0)
    await pl.on_group(recall(U1, 901))
    gate.set()
    await drain(pl)
    cc = lib.by_key("f:" + NAME_C)
    check(cc is None or (lib.get(cc)["n"] == 0 and not lib.get(cc)["people"]), "新见到的那张还在下载时撤回了：下载完不记这次用法", lib.get(cc) if cc else None)

    print("\n[7 多号部署：别的号收到的同号消息不受影响]")
    pl.collect.fetch = fake_fetch
    await pl.on_group(say(U3, "", sticker=NAME_A, mid=950, self_id="88888"))
    n0, p0 = lib.get(a)["n"], lib.people(a)
    await pl.on_group(recall(U3, 950))  # 这个号（99999）收到的撤回：同一个编号，但不是同一条
    check(lib.get(a)["n"] == n0 and lib.people(a) == p0, "99999 号那边撤回了 950：88888 号收到的 950 照样算（范围不一样）", (lib.get(a)["n"], n0))
    await pl.on_group(recall(U3, 950, self_id="88888"))
    check(lib.get(a)["n"] == n0 - 1, "88888 号自己收到撤回：才作废", lib.get(a)["n"])

    print("\n[8 不管的：机器人自己的、没开的群]")
    nn = lib.get(a)["n"]
    pl.config["basic"] = {"groups": [G1]}
    await pl.on_group(say(U1, "", sticker=NAME_A, mid=960, gid=G2))
    await pl.on_group(recall(U1, 960, gid=G2))
    check(lib.get(a)["n"] == nn, "没开的群：既不收也不管撤回")
    await pl.on_group(recall("99999", 961))
    check(lib.get(a)["n"] == nn, "撤回的是机器人自己的话：不管（它发的本来就不记）")

    print("\n[9 存档里只有哈希，没有消息编号原文；每张最多多存 20 个哈希]")
    for i in range(10):
        await pl.on_group(say(U1, f"第{i}句话", mid=1000 + i * 3))
        await pl.on_group(say(U2, "", sticker=NAME_A, mid=1001 + i * 3))
        await pl.on_group(say(U3, f"接第{i}句", mid=1002 + i * 3))
    dump = json.loads("".join(lib.dump_pieces()))
    ss = strings(dump)
    mids = {str(x) for x in list(range(501, 504)) + [601, 602, 701, 801, 802, 803, 804, 901, 950] + list(range(1000, 1030))}
    check(not [s for s in ss if "|g:" in s or "99999" in s or "88888" in s], "存档里没有范围原文（平台:机器人号|g:群号）、没有机器人的号", [s for s in ss if "|g:" in s][:3])
    check(not (mids & set(ss)), "存档里没有消息编号原文（只有哈希）", sorted(mids & set(ss))[:5])
    ea = dump["items"][a]
    hs = [h for cc in ea["ctx"] for h in ([cc.get("m"), cc.get("am")] + list(cc.get("bm") or [])) if h]
    check(len(hs) <= 20 and all(re.fullmatch(r"[0-9a-f]{12}", h) for h in hs), f"这张存了 {len(hs)} 个哈希（≤ 20；只有最近 4 次用法留着「之前 / 之后」的）", len(hs))
    check(not [s for s in ss for u in (U1, U2, U3) if u in s], "存档里也没有 QQ 号（e2e J 的老规矩；群号本来就当键存着，功能要用）")
    n_before = int(ea["n"])
    lib2 = Library()
    lib2.load(json.loads(json.dumps(dump)))
    got = lib2.recall(ea["ctx"][-1]["m"])
    check(got["uses"] == 1 and lib2.get(a)["n"] == n_before - 1, "重启以后（读回存档）撤回照样对得上号", (got, lib2.get(a)["n"], n_before))
    await pl.terminate()


# ═════════════════════════════════════════════════════════════════════════
print("\n[10 lib.recall 的细节]")
lib = Library()
x = lib.create(["f:" + "E" * 32 + ".png"], "image", {"md5": "e" * 32, "dh": ""})
c1 = lib.make_ctx(G1, lib.hid(U1), ["a", "b"], "c", m="m1", bm=["h1", "h2"])
lib.use(x, c1)
lib.use(x, c1)  # 一条消息里同一张发了两遍
check(lib.get(x)["n"] == 2 and lib.people(x) == 1, "一条消息里同一张两遍：2 次、1 个人")
check(lib.recall("m1")["uses"] == 2 and lib.get(x)["n"] == 0 and lib.people(x) == 0, "那条撤回了：两次都作废、人也去掉")
c2 = lib.make_ctx(G1, lib.hid(U2), ["没哈希的老写法"], "")
check("bm" not in c2 and "m" not in c2, "没给哈希（老调用方）：不写这两项（老单测里的用法记录长得跟以前一样）", c2)
check(lib.recall("") == {"uses": 0, "lines": 0, "ids": [], "voided": {}} and lib.recall("没有这个")["ids"] == [], "空的 / 对不上的：什么都不动")
c3 = lib.make_ctx(G2, lib.hid(U3), ["x"], "", m="m3", bm=["h3"])
check(lib.pending.get(G2, (None,))[0] is c3, "（发完表情包在等「之后谁接了什么」）")
lib.recall("m3")
check(G2 not in lib.pending, "等着接话的那张被撤回了：不等了（下一句不算接它）")


with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_plugin(Path(td)))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
