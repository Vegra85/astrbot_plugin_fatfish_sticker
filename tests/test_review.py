#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""先审后发（sticker-C5 + sticker-14 的 need_review，批次 7）的单测：python tests/test_review.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；看图模型是假的；要 Pillow。时间用假钟。
- learn.review = off（默认）：认好就能发（跟以前一样），不会出现待审
- unsure：把握低于 70、「跟你」不为空、看图模型写了真人 / 人物的进待审；没问题的直接能发
- all：全部进待审；待审的不进索引、state_of 返回 pending；通过以后能发
- 待审满 50 张就先不认新的（不调模型）；面板上点「重新认」、「/表情包 收」的不受影响
- 导入的和「收」的不审；看图懂梗复用的词条也走审核
- 「/表情包 待审 / 通过 / 不收」只给 AstrBot 管理员；面板 op approve / decline
号码只用编的 5 位以内的数，名字用编的。
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.lib import Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
LM = stub.load("modules.learn_mod")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0
G1 = "7001"
UMO1 = "napcat:GroupMessage:7001"
SEEMEME = "astrbot_plugin_fatfish_seememe"


def reply(name="摸鱼猫", conf=85, you="无", scene="一只猫趴在桌上", meaning="表示自己在偷懒"):
    return f"名字：{name}\n画面：{scene}\n意思：{meaning}\n一般用来：上班累的时候\n跟你：{you}\n收不收：收\n把握：{conf}"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def learned(name, meaning="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": "", "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def make(tmp, review=None, daily=10, ctx=None, schema=False):
    learn = {"daily": daily, "vision_provider_id": "vis"}
    if review is not None:
        learn["review"] = review
    conf = stub.schema_config({"learn": learn}) if schema else {"learn": learn}
    pl, _m = stub.plugin(tmp, config=conf, context=ctx if ctx is not None else stub.FakeContext(reply=reply()))
    pl._closed = True
    clock = Clock()
    pl.lib.clock = clock
    pl.learn.last_umo = UMO1
    return pl, clock


def due_one(pl, i, people=2):
    """一张够格了（people 个人发过）、存了原图、等着认的"""
    e = pl.lib.create([f"f:{'R' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
    for j in range(people):
        pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}-{j}"), ["今天好累"], ""))
    (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
    pl.lib.set_file(e, f"{e}.png")
    return e


# ═════════════════════════════════════════════════════════════════════════
print("[1 lib：待审 = 认好了但不能发、不进索引；通过 / 不收；重新认时带着待审]")
lib = Library(min_people=2, clock=Clock())
a = lib.create(["f:" + "A" * 32 + ".png"], "image", {"md5": "a" * 32, "dh": ""})
lib.set_file(a, a + ".png")
lib.set_learned(a, learned("摸鱼猫", "偷懒"), "model")
check(lib.usable(lib.get(a)) and lib.state_of(lib.get(a)) == "ok" and lib.counts()["pending"] == 0, "没设待审：照旧能发（review 关着时不会有 pending）")
check(lib.set_pending(a, "全部先审") and not lib.usable(lib.get(a)) and lib.state_of(lib.get(a)) == "pending", "设成待审：不能发、state_of = pending")
check(lib.candidates(UMO1, "想摸鱼偷懒", t=T0) == ([], "empty") and a not in lib.index().tf, "待审的不进打分索引（不给模型看）")
check(lib.counts()["pending"] == 1 and lib.pending_ids() == [a] and lib.pending_count() == 1, "counts / pending_ids 里有它")
rows, _n = lib.listing("pending")
check([r["id"] for r in rows] == [a] and rows[0]["review_why"] == "全部先审" and rows[0]["state"] == "pending", "面板「待审」那一页：列出来、带着为什么先审", rows)
lib.redo(a)
check(lib.get(a)["prev"].get("review") == "pending" and "review" not in lib.get(a), "待审的点「重新认」：待审的标记跟旧词条一起存进 prev")
lib.restore(a)
check(lib.state_of(lib.get(a)) == "pending" and not lib.usable(lib.get(a)), "重新认没成、放回去：照旧待审（不会因为点了一下就变成能发）")
d = json.loads(json.dumps(lib.dump(), ensure_ascii=False))
lib2 = Library(min_people=2, clock=Clock())
lib2.load(d)
check(lib2.state_of(lib2.get(a)) == "pending" and not lib2.dirty, "存了再读：照旧待审（不算「脏了」）")
d["items"][a]["review"] = "随便写的"
lib3 = Library(min_people=2, clock=Clock())
lib3.load(d)
check("review" not in lib3.get(a) and lib3.usable(lib3.get(a)), "存档里写坏了的 review（不是 pending）：读的时候当没有")
check(lib.approve(a, "面板") and lib.usable(lib.get(a)) and a in lib.candidates(UMO1, "想摸鱼偷懒", t=T0)[0], "通过：能发了、又进索引")
check("审过了，能发了（面板）" in lib.log[-1]["text"] and not lib.approve(a), "动态记录写一句（只写身份）；不在待审里的再点通过：什么都不做", lib.log[-1])
lib.set_pending(a, "x")
check(lib.decline(a, "AstrBot 管理员") and lib.state_of(lib.get(a)) == "reject" and lib.get(a)["reject"] == "审核没通过", "不收：判不收（审核没通过）")
check(not lib.set_pending("没有这张") and not lib.decline(a), "没有的 / 不是待审的：设不上、不收不了")


# ═════════════════════════════════════════════════════════════════════════
async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


async def part_off(tmp):
    print("\n[2 review = off（默认）：认好就能发（跟现在一样）]")
    pl, _c = make(tmp / "a", schema=True)
    check(pl.learn.review_mode() == "off" and pl.config["learn"]["review"] == "off", "新装 / 升级（AstrBot 按 schema 补默认值）：不审")
    e = due_one(pl, 1)
    pl.context.reply = reply(conf=55, you="画的是机器人")  # 「拿不准」的样子：关着也不审
    msg = await pl.learn.learn(e)
    check(msg == "认好了" and pl.lib.usable(pl.lib.get(e)) and pl.lib.counts()["pending"] == 0, "认好了、直接能发（把握 55、跟你不为空也一样）", msg)
    pl2, _c = make(tmp / "b")
    check(pl2.learn.review_mode() == "off", "配置里没有这一项（单测 / 不经 AstrBot）：不审")
    for v in ("不审", "OFF", "乱写"):
        pl2.config["learn"]["review"] = v
        check(pl2.learn.review_mode() == "off", f"「{v}」：不审（中文标签、大小写都认；认不出的按不审）")
    pl2.config["learn"]["review"] = "拿不准的先审"
    check(pl2.learn.review_mode() == "unsure", "中文标签「拿不准的先审」也认")
    await pl.terminate()
    await pl2.terminate()


async def part_unsure(tmp):
    print("\n[3 unsure：把握低于 70 /「跟你」不为空 / 写了真人、人物 → 待审；没问题的直接能发]")
    pl, clock = make(tmp, review="unsure")
    cases = [
        (reply(conf=60), "把握 60"),
        (reply(conf=90, you="画的是机器人本人"), "机器人"),
        (reply(conf=90, scene="一个人物在跳舞"), "人物"),
        (reply(conf=90, meaning="网红的经典表情"), "网红"),
    ]
    for i, (rep, word) in enumerate(cases, 10):
        e = due_one(pl, i)
        pl.context.reply = rep
        clock.t += 800  # 每小时最多认 5 张（滑动窗口）：拉开一点
        msg = await pl.learn.learn(e)
        it = pl.lib.get(e)
        check(pl.lib.state_of(it) == "pending" and not pl.lib.usable(it) and word in it.get("review_why", "") and "待审" in msg,
              f"拿不准（{word}）：先进待审", (msg, it.get("review_why")))
    e = due_one(pl, 20)
    pl.context.reply = reply(conf=85)
    clock.t += 800
    msg = await pl.learn.learn(e)
    check(msg == "认好了" and pl.lib.usable(pl.lib.get(e)), "把握 85、跟你是空的、没写人物：直接能发", msg)
    e = due_one(pl, 21)
    pl.context.reply = reply(conf=40)
    clock.t += 800
    await pl.learn.learn(e)
    check(pl.lib.state_of(pl.lib.get(e)) == "weak", "把握 40（不够发）：照旧是「把握不够」，不进待审")
    await pl.terminate()


async def part_all(tmp):
    print("\n[4 all：全部进待审；通过以后能发]")
    pl, _c = make(tmp, review="all")
    e = due_one(pl, 30)
    msg = await pl.learn.learn(e)
    check(pl.lib.state_of(pl.lib.get(e)) == "pending" and "全部先审" in msg, "把握 85 的也进待审", msg)
    got, _w = pl.lib.candidates(UMO1, "想偷懒摸鱼", t=T0)
    check(e not in got, "待审的不给模型看")
    r = pl.learn.review(e, True, "面板")
    check("能发了" in r and pl.lib.usable(pl.lib.get(e)) and e in pl.lib.candidates(UMO1, "想偷懒摸鱼", t=T0)[0], "通过以后：能发、给模型看", r)

    print("\n[5 待审满 50 张就先不认新的（省钱）]")
    for i in range(LM.PENDING_MAX):
        x = pl.lib.create([f"f:{'P' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
        pl.lib.set_learned(x, learned(f"待审{i}", "开心"), "model")
        pl.lib.set_pending(x, "全部先审")
    check(pl.lib.pending_count() == LM.PENDING_MAX == 50, "攒了 50 张待审")
    e = due_one(pl, 31)
    n0 = len(pl.context.llm_calls)
    msg = await pl.learn.learn(e)
    check("待审的满了" in msg and len(pl.context.llm_calls) == n0 and pl.lib.get(e)["want"] and pl.lib.due(e), "第 51 张：不调模型、排着（等审掉一些再认）", msg)
    check(pl.lib.quota_left() == 9, "也不扣名额（只调过第 1 张那一次）", pl.lib.quota_left())
    pl.lib.redo(e)
    msg = await pl.learn.learn(e, admin=True)
    check(len(pl.context.llm_calls) == n0 + 1 and "待审" in msg, "面板上点「重新认」（管理员亲手点的）：照认（认完照样进待审）", msg)
    t = due_one(pl, 32, people=0)
    pl.lib.get(t)["taken"] = {"t": int(T0), "by": "AstrBot 管理员", "admin": True}
    pl.lib.get(t)["force"] = True
    msg = await pl.learn.learn(t)
    check(len(pl.context.llm_calls) == n0 + 2 and pl.lib.usable(pl.lib.get(t)), "AstrBot 管理员「/表情包 收」的：不受待审上限限制，认完也不进待审（亲手挑的）", msg)
    # 复查（统一做法一.8）：审核是 AstrBot 管理员设的全局闸门 —— 群管理员收的照档位走（待审满了照样先不认）
    tg = due_one(pl, 34, people=0)
    pl.lib.get(tg)["taken"] = {"t": int(T0), "by": "群管理员"}
    pl.lib.get(tg)["force"] = True
    msg = await pl.learn.learn(tg)
    check(len(pl.context.llm_calls) == n0 + 2 and "待审的满了" in msg and pl.lib.get(tg)["want"], "群管理员「/表情包 收」的：待审满了照样先不认（不跳过这道闸）", msg)
    pl.config["learn"]["review"] = "off"
    e2 = due_one(pl, 33)
    msg = await pl.learn.learn(e2)
    check(msg == "认好了" and pl.lib.usable(pl.lib.get(e2)), "改回「不审」：不管待审积了多少，照常认、直接能发", msg)
    check(pl.lib.pending_count() == 51 and pl.lib.state_of(pl.lib.get(e)) == "pending", "已经在待审里的照旧等审（改回不审不会自动放行）")
    await pl.terminate()


async def part_skip(tmp):
    print("\n[6 导入的不审；看图懂梗复用的词条也走审核]")
    pl, _c = make(tmp, review="all")
    eid = pl.lib.new_id(["m:" + "c" * 32])
    (pl.img_dir / f"{eid}.png").write_bytes(I.sticker_png(3))
    pl.lib.add_import(eid, ["m:" + "c" * 32], {"md5": "c" * 32, "dh": ""}, learned("开心", "开心的时候", 60), f"{eid}.png", {"pack": "p1", "rel": "memes/开心/0.png"})
    check(pl.lib.usable(pl.lib.get(eid)) and pl.learn.review_why(pl.lib.get(eid), pl.lib.get(eid)["learned"]) == "", "导入的：不进待审、直接能发")

    class SeeMeme:  # 假的看图懂梗：v0.3.0 起只认它的公开方法 sticker_entry（统一做法十.7）
        def sticker_entry(self, key):
            keys = [key] if isinstance(key, str) else list(key)
            return {"name": "狗头", "meaning": "开玩笑别当真", "scene": "一只狗", "conf": 90} if any(k.startswith("f:") for k in keys) else None

    pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=True, star_cls=SeeMeme())
    e = due_one(pl, 40)
    n0 = len(pl.context.llm_calls)
    msg = await pl.learn.learn(e)
    it = pl.lib.get(e)
    check(it["learned"]["src"] == "seememe" and pl.lib.state_of(it) == "pending" and len(pl.context.llm_calls) == n0,
          "看图懂梗词典里认过的：不调模型、直接用它的词条，照样进待审", (msg, it["learned"].get("src")))
    await pl.terminate()


async def part_cmd(tmp):
    print("\n[7 指令：待审 / 通过 / 不收 只给 AstrBot 管理员]")
    pl, _c = make(tmp, review="all", daily=20)
    ids = []
    for i in range(12):  # 认图那一步上面测过了：这里直接摆 12 张待审的（每小时最多认 5 张，一张张认太慢）
        e = due_one(pl, 50 + i)
        pl.lib.set_learned(e, learned(f"猫猫{i}", "表示自己在偷懒", 85), "model")
        pl.lib.set_pending(e, pl.learn.review_why(pl.lib.get(e), pl.lib.get(e)["learned"]))
        ids.append(e)
    check(pl.lib.pending_count() == 12, "12 张都在待审里")
    owner = stub.QQEvent(G1, "10001", "/表情包 待审", role="owner", name="阿木")
    r = await pl.learn.pending_cmd(owner)
    check("只给 AstrBot 管理员" in r and "#" not in r, "群主也不行（先只给 AstrBot 管理员）", r)
    adm = stub.FakeEvent(G1, "20002", "/表情包 待审", admin=True)
    r = await pl.learn.pending_cmd(adm)
    # 复查（统一做法一.2）：待审的是拿不准、可能涉及真人的图，各群的都有 —— 群里只回几张，明细私聊里看
    check("待审的有 12 张" in r and "#" not in r and "猫猫" not in r and "私聊" in r, "AstrBot 管理员在群里发：只回几张、不列明细（去私聊 / 面板看）", r)
    adm_pv = stub.FakeEvent("", "20002", "/表情包 待审", admin=True)
    r = await pl.learn.pending_cmd(adm_pv)
    lines = [x for x in r.split("\n") if x.startswith("#")]
    check("待审的 12 张" in r and len(lines) == LM.PENDING_SHOW == 10 and lines[0].startswith("#1「猫猫0」") and "表示自己在偷懒" in lines[0],
          "AstrBot 管理员私聊：列最多 10 张（#编号「名字」意思）", r)
    check(not fk.find_raw_ids(r) and "阿木" not in r, "回执里没有号码、名字", r)
    no1, no2 = pl.lib.get(ids[0])["no"], pl.lib.get(ids[1])["no"]
    r = await pl.learn.review_cmd(owner, str(no1), True)
    check("只给 AstrBot 管理员" in r and pl.lib.state_of(pl.lib.get(ids[0])) == "pending", "群主发「通过」：没权限、照旧待审", r)
    r = await pl.learn.review_cmd(adm, str(no1), True)
    check("审过了：能发了" in r and pl.lib.usable(pl.lib.get(ids[0])), "/表情包 通过 1：能发了", r)
    r = await pl.learn.review_cmd(adm, f"#{no2}", False)
    check("不收了" in r and pl.lib.state_of(pl.lib.get(ids[1])) == "reject" and not pl.has_file(pl.lib.get(ids[1])), "/表情包 不收 #2：判不收、原图删了", r)
    r = await pl.learn.review_cmd(adm, str(no1), True)
    check("不在待审里" in r, "已经审过的再点：说不在待审里", r)
    r = await pl.learn.review_cmd(adm, "999", True)
    check("没有编号 999" in r, "没有这个编号：说用法", r)
    r = await pl.learn.review_cmd(adm, "7" * 9, True)  # 拼出来的长数字（源码里不写 6 位以上的数字）
    check("没有编号" in r and not fk.find_raw_ids(r), "乱写一长串数字：回执里不原样带出来", r)

    print("\n[8 面板：待审那一页、通过 / 不收按钮]")
    snap = pl.panel.snapshot("pending")
    check(snap["counts"]["pending"] == 10 and len(snap["list"]) == 10 and all(r["state"] == "pending" for r in snap["list"])
          and snap["list"][0]["state_name"].startswith("待审"), "state=pending：只列待审的（10 张）", snap["counts"])
    check(snap["config"]["review"] == "all" and snap["config"]["pending_max"] == 50, "config 里看得到这一档和上限", snap["config"])
    got = await pl.panel.action({"op": "approve", "id": ids[2], "state": "pending"})
    check(got["status"] == "ok" and pl.lib.usable(pl.lib.get(ids[2])) and "能发了" in got["data"]["msg"] and "（系统提示）" not in got["data"]["msg"],
          "面板「通过」：能发了", got.get("data", {}).get("msg"))
    got = await pl.panel.action({"op": "decline", "id": ids[3], "state": "pending"})
    check(got["status"] == "ok" and pl.lib.state_of(pl.lib.get(ids[3])) == "reject", "面板「不收」：判不收")
    check(pl.lib.log[-1]["kind"] == "reject" and "审核没通过" in pl.lib.log[-1]["text"] and "面板" in pl.lib.log[-1]["text"], "动态记录只写身份（面板）", pl.lib.log[-1])
    st = pl.panel.stats_text()
    check("待审 8 张" in st, "/表情包 统计：有待审的时候写几张", st)
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    asyncio.run(part_off(td / "off"))
    asyncio.run(part_unsure(td / "unsure"))
    asyncio.run(part_all(td / "all"))
    asyncio.run(part_skip(td / "skip"))
    asyncio.run(part_cmd(td / "cmd"))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
