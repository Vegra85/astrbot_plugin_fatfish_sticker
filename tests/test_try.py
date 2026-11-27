#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「/表情包 试 <一句话>」（sticker-10，批次 8：lib.explain + doctor_mod.try_cmd）单测：python tests/test_try.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包）。人名、群号、QQ 号都是编的（5 位以内）。
- 回显会给哪几张（编号、名字、分数），其余各张为什么没给：冷却、限频、范围、本群禁了、待审、没原图、对不上（最多 8 行）
- 会给的那几张跟给候选那一步（lib.candidates）一个字不差；不调模型、不发图、不改库
- 回复打码（只有群#编号，没有号码、名字）；没权限的人被拒（名片写着「群主」的也一样）；读整句 message_str、去掉指令前缀
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import checkup as C  # noqa: E402
from core.lib import EXPLAIN, Library  # noqa: E402
from core.search import wants_sticker  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
fk = stub.load("fishkit")
DOC = stub.load("modules.doctor_mod")
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:700]}"))


G1, G2 = "7001", "7002"
U1, U2, U3, U4 = "10001", "20002", "30003", "40004"
BOT = "99999"
NAMES = ("阿木", "小橙", "老王", "小李")
K1 = f"napcat:GroupMessage:{G1}"


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def add(lib, i, name, meaning, gid=G1, said="上班好累", file_dir=None, learn=True):
    e = lib.create([f"f:{'Q' * 19}{i:02d}.png"], "image", {"md5": "abcdefgh"[i % 8] * 31 + "abcdefghijklmnop"[i], "dh": ""})
    for j in range(3):
        lib.use(e, lib.make_ctx(gid, lib.hid(f"u{i}{j}"), [said], ""))
    if file_dir is not None:
        (Path(file_dir) / f"{e}.png").write_bytes(I.sticker_png(40 + i))
    lib.set_file(e, f"{e}.png")
    if learn:
        lib.set_learned(e, learned(name, meaning, "上班累的时候"), "model")
    return e


def stock(pl):
    d = pl.img_dir
    s = {}
    s["give1"] = add(pl.lib, 0, "摸鱼猫", "上班好累 想摸鱼", file_dir=d)
    s["give2"] = add(pl.lib, 1, "上班狗", "上班好累", file_dir=d)
    s["cool"] = add(pl.lib, 2, "加班熊", "上班好累 加班", file_dir=d)
    s["off"] = add(pl.lib, 3, "哭哭", "上班好累 想哭", file_dir=d)
    s["pending"] = add(pl.lib, 4, "熊猫", "上班好累 熊猫", file_dir=d)
    s["nofile"] = add(pl.lib, 5, "笑死", "上班好累 笑死", file_dir=None)  # 记着文件名、盘上没有：没原图
    s["scope"] = add(pl.lib, 6, "吃瓜", "上班好累 吃瓜", gid=G2, file_dir=d)  # 只在别的群用过（不是通用的）
    s["nomatch"] = add(pl.lib, 7, "晚安", "睡觉 晚安", said="睡了睡了", file_dir=d)
    s["track"] = add(pl.lib, 8, "", "", said="随便发发", learn=False)  # 还没认
    pl.lib.note_sent(s["cool"], K1, t=pl.lib.now() - 300)  # 5 分钟前在本群发过（冷却 30 分钟）
    pl.lib.group_ban(s["off"], K1, True, who="群主", where="群#test")
    pl.lib.set_pending(s["pending"], "全部先审")
    return s


def ev_of(gid=G1, uid=U2, role="owner", admin=False, name="小橙", text="表情包 试 上班好累"):
    ev = stub.QQEvent(gid, uid, text, role=role, admin=admin, name=name, self_id=BOT)
    ev.message_obj.message = []
    return ev


def leaks(s):
    return [x for x in (G1, G2, U1, U2, U3, U4, BOT) + NAMES if x in str(s)] + fk.find_raw_ids(str(s))


async def say(pl, ev, text=""):
    out = [r async for r in pl.cmd_try(ev, text)]
    return " ".join(c.text for c in out[0].chain if isinstance(c, stub.Plain)) if out else ""


async def main(tmp):
    print("[1 「/表情包 试 上班好累」：会给哪几张（编号、名字、分数），别的为什么没给]")
    ctx = stub.FakeContext(providers={"vis": stub.FakeProvider("vis")})
    pl, _m = stub.plugin(Path(tmp) / "a", config=stub.schema_config({"learn": {"vision_provider_id": "vis"}}), context=ctx)
    s = stock(pl)
    snap = json.dumps(pl.lib.dump(), ensure_ascii=False, sort_keys=True)
    log0 = len(pl.lib.log)
    ev = ev_of()
    out = await say(pl, ev, "上班好累")
    lines = out.split("\n")
    print("      " + out.replace("\n", "\n      "))
    no = {k: pl.lib.get(v)["no"] for k, v in s.items()}
    check(lines[0].startswith("（系统提示）试「上班好累」") and pl.masker.gid(G1) in lines[0] and "不调模型、不发图" in lines[0], "第一行：试的哪句、在哪个群（群#编号）、只读", lines[0])
    check(lines[1].startswith("会给 2 张") and f"#{no['give1']}「摸鱼猫」" in lines[1] and f"#{no['give2']}「上班狗」" in lines[1] and lines[1].count(" 分") == 2,
          "会给哪几张：编号、名字、分数", lines[1])
    for code, k in (("cool", "cool"), ("off", "off"), ("pending", "pending"), ("nofile", "nofile")):
        hit = [ln for ln in lines if ln.startswith(EXPLAIN[code] + "：")]
        check(hit and f"#{no[k]}「" in hit[0], f"{EXPLAIN[code]}：#{no[k]}（{k}）", hit or lines)
    # 复查（统一做法一.2：群里只给本群的）：只在别的群用过的那张不点名，只报个数（AstrBot 管理员私聊里看得到）
    check("吃瓜" not in out and f"#{no['scope']}「" not in out and any("另有 1 张只在别的群用过" in ln for ln in lines),
          f"{EXPLAIN['scope']}（只在别的群用过的 #{no['scope']}）：群里不点名，只说「另有 1 张只在别的群用过」", lines)
    check(any("发过）" in ln for ln in lines if ln.startswith("冷却中")), "冷却中的写几分钟前发过", [ln for ln in lines if ln.startswith("冷却中")])
    check(any("对不上" in ln for ln in lines) and any("还没认 1 张" in ln for ln in lines), "对不上的、还没认的也说了（多了就合成「还有：…」一行）", lines[-2:])
    check(len(lines) <= DOC.TRY_LINES == 8, "最多 8 行", len(lines))
    check(not ctx.llm_calls and not ev.sent and not ev.onebot, "不调模型、不发图", (ctx.llm_calls, ev.sent))
    check(json.dumps(pl.lib.dump(), ensure_ascii=False, sort_keys=True) == snap and len(pl.lib.log) == log0 and not pl.lib.today()["offered"],
          "不改库：发送记录、统计、动态记录一个字没动")
    check(not leaks(out), "回复打码：没有群号、号码、名字（只有群#编号）", leaks(out))

    print("\n[2 会给的那几张跟给候选那一步一个字不差（lib.explain vs lib.candidates）]")
    serve = pl.serve
    k, cool, rmax, win = serve.conf()
    for said in ("上班好累", "想摸鱼", "睡了睡了", "今天的晚饭吃什么", "来张表情包", "好累 加班"):
        args = dict(k=k, cooldown=cool, rate_max=rmax, window=win, drop=(), exists=pl.has_file, gid=G1, scope=serve.scope(),
                    private=False, heat=True, expand=True, floor=True)
        want = wants_sticker(said)
        ids, why = pl.lib.candidates(K1, said, (), want=want, info={}, **args)
        res = pl.lib.explain(K1, said, (), want=want, **args)
        check(res["ids"] == ids and res["why"] == why, f"「{said}」：explain 给的 = candidates 给的（{len(ids)} 张，{why or 'ok'}）", (res["ids"], ids, why))
    res = pl.lib.explain(K1, "上班好累", (), k=k, cooldown=cool, rate_max=rmax, window=win, exists=pl.has_file, gid=G1, scope=serve.scope(),
                         heat=True, expand=True, floor=True)
    codes = {r["id"]: r["code"] for r in res["rows"]}
    check(codes[s["give1"]] == "give" and codes[s["cool"]] == "cool" and codes[s["off"]] == "off" and codes[s["pending"]] == "pending"
          and codes[s["nofile"]] == "nofile" and codes[s["scope"]] == "scope" and codes[s["nomatch"]] == "nomatch" and codes[s["track"]] == "unlearned",
          "每一张的去向：会给 / 冷却 / 本群禁了 / 待审 / 没原图 / 范围 / 对不上 / 还没认", codes)
    check(res["rows"][0]["code"] == "give" and res["rows"][0]["score"] >= res["rows"][1]["score"], "会给的排在最前、按分排", res["rows"][:2])
    check(set(EXPLAIN) >= set(codes.values()), "（code 都在 EXPLAIN 表里）")

    print("\n[3 到上限：「不给：……（到上限，限频）」，写出不算上限会给哪几张]")
    pl.lib.note_media(K1)
    pl.lib.note_media(K1)
    out = await say(pl, ev_of(), "上班好累")
    lines = out.split("\n")
    check(lines[1].startswith("不给：最近 10 分钟已经发了") and "限频" in lines[1] and "不算上限会给" in lines[1] and f"#{no['give1']}「摸鱼猫」" in lines[1],
          "到上限：说「限频」、不算上限会给哪几张", lines[1])
    check(not any(ln.startswith("到上限") for ln in lines[2:]), "（会给的那几张不再在下面重复列一遍）", lines)
    pl.lib.sent[K1] = [x for x in pl.lib.sent.get(K1, []) if x[1] != "~media"]

    print("\n[4 读整句 message_str、去掉指令前缀；空的给用法]")
    check(DOC.said_of("表情包 试 上班 好累") == "上班 好累" and DOC.said_of("/表情包 试 上班好累") == "上班好累" and DOC.said_of("  表情包  试   x  ") == "x",
          "「/表情包 试 上班 好累」→「上班 好累」（AstrBot 只把第一个词交给参数）")
    out = await say(pl, ev_of(text="表情包 试 上班 好累"), "上班")
    check("试「上班 好累」" in out.split("\n")[0], "整句都拿来试（不是只用第一个词）", out.split("\n")[0])
    out = await say(pl, ev_of(text="表情包 试"), "")
    check(out == DOC.USAGE, "没写话：回用法", out)

    print("\n[5 权限：群主、群管理员本群能用；普通群友、名片写着「群主」的、私聊里的普通人被拒；私聊的 AstrBot 管理员能用]")
    check((await say(pl, ev_of(role="admin", uid=U3, name="老王"), "上班好累")).startswith("（系统提示）试「"), "群管理员：能用")
    for what, e in (("普通群友", ev_of(role="member", uid=U4, name="小李")), ("名片写着「群主」、role 是 member", ev_of(role="member", uid=U4, name="群主")),
                    ("私聊里的普通人", ev_of(gid="", role=None, uid=U4, name="小李"))):
        pl.doctor.gate.clear()
        got = await say(pl, e, "上班好累")
        check(got == C.TRY_DENY, f"{what}：被拒（固定的一句）", got)
    pl.doctor.gate.clear()
    out = await say(pl, ev_of(gid="", role=None, uid=U1, admin=True, name="阿木"), "上班好累")
    check(out.startswith("（系统提示）试「上班好累」（私聊（人#") and "不给：私聊只发通用的图" in out and not leaks(out),
          "私聊里的 AstrBot 管理员：按私聊算（只给通用的图）", out)
    stub.LOGGER.clear()
    pl.doctor.gate.clear()
    await say(pl, ev_of(role="member", uid=U4, name="小李"), "上班好累")
    check(any("没权限" in t for _l, t in stub.LOGGER.lines) and not leaks(stub.LOGGER.text()), "拒绝时日志只写身份和群#编号", stub.LOGGER.text())

    print("\n[6 群没开、总开关关着：照样算，第一行下面说「这一轮根本不给」]")
    await pl.terminate()
    pl2, _m2 = stub.plugin(Path(tmp) / "b", config=stub.schema_config({"basic": {"groups": [G2]}}), context=ctx)
    stock(pl2)
    out = await say(pl2, ev_of(), "上班好累")
    check(out.split("\n")[1].startswith("这一轮根本不给：这个群不在") and len(out.split("\n")) <= 8, "这个群不在名单里：说清楚这一轮根本不给", out)
    await pl2.terminate()

    print("\n[7 core：空库 / 对不上 / 要图按热度兜底]")
    lib = Library(min_people=1, clock=lambda: 1000.0 * 1000)
    r = lib.explain(K1, "上班好累", gid=G1, scope="group_plus_common", floor=True)
    check(r["ids"] == [] and r["why"] == "empty" and r["rows"] == [], "空库：why = empty，没有一张")
    e = lib.create(["f:" + "Z" * 20], "image", {"md5": "z" * 32})
    lib.use(e, lib.make_ctx(G1, lib.hid("u1"), ["上班好累"], ""))
    lib.set_file(e, e + ".png")
    lib.set_learned(e, learned("摸鱼猫", "上班好累", "上班累"), "model")
    r = lib.explain(K1, "今天晚饭吃什么", gid=G1, scope="group_plus_common", floor=True)
    check(r["ids"] == [] and r["rows"][0]["code"] == "nomatch", "对不上：那张的去向是「对不上」", r["rows"])
    r = lib.explain(K1, "来张表情包", gid=G1, scope="group_plus_common", floor=True, want=True)
    check(r["ids"] == [e] and r["how"] == "hot" and r["rows"][0]["code"] == "give", "要图、对不上：按热度兜底（how = hot）", r)


with tempfile.TemporaryDirectory() as td:
    asyncio.run(main(td))

ok_n = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok_n} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
