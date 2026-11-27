#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「/表情包 禁 / 解禁」（sticker-07）单测：python tests/test_ban.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包；假事件带 raw_message.sender.role，假 bot 回 get_msg / delete_msg）。
人名、群号、QQ 号都是编的（5 位以内）。
- AstrBot 管理员：全局禁，回执还是「#1「摸鱼猫」禁用了」；群主 / 群管理员：只让本群不发，别的群照给
- 普通群友：拒绝，回复里没有「禁用了」；名片写着「群主」、role 是 member 的照样不行（防冒充）；私聊只认 AstrBot 管理员
- 不写编号：回复了机器人那张图 → 先按图（文件名 / md5）、再按 ±60 秒的时间找；没回复 → 本群最近一张；都对不上才要编号
- 默认不撤回；写了「撤回」才调 delete_msg，只撤机器人自己那条
- 日志、动态记录里只有身份标签和「群#xxxx」
"""

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import segs as SG  # noqa: E402
from core.lib import MEDIA, Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2 = "7001", "7002"
U1, U2, U3, U4 = "10001", "20002", "30003", "40004"
BOT = "99999"
NAMES = ("阿木", "小橙", "老王")
K1, K2 = f"napcat:GroupMessage:{G1}", f"napcat:GroupMessage:{G2}"


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stocked(pl, names=("摸鱼猫", "狗头", "摸鱼狗")):
    ids = []
    for i, nm in enumerate(names):
        md5 = "abcdef"[i] * 32  # 编的 md5（全是字母）
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": md5, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
            pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(70 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, "意思" + nm, "上班累的时候"), "model")
        ids.append(e)
    return ids


def plain(chain):
    return " ".join(c.text for c in chain or [] if isinstance(c, stub.Plain))


def ev_of(gid=G1, uid=U2, role=None, admin=False, name="小橙", reply=None, text="/表情包 禁", bot=None, raw_post=True):
    segs = ([{"type": "reply", "data": {"id": str(reply)}}] if reply is not None else []) + [{"type": "text", "data": {"text": text}}]
    ev = stub.QQEvent(gid, uid, text, segs=segs, role=role, admin=admin, name=name, self_id=BOT)
    if not raw_post:
        ev.message_obj.raw_message.pop("post_type", None)  # 别的插件拼的假事件：不是 OneBot 给的
    ev.message_obj.message = []
    ev.bot = bot
    return ev


async def say(pl, ev, on=True, *args):
    fn = pl.cmd_ban if on else pl.cmd_unban
    out = [r async for r in fn(ev, *args)]
    return plain(out[0].chain) if out else ""


def leaks(lines):
    return [t for t in lines if any(x in t for x in (G1, G2, U1, U2, U3, U4) + NAMES)]


def part_lib():
    print("[1 lib：本群不发（off_groups）—— 只挡这一个群]")
    clock = {"t": 1000.0 * 1000}
    lib = Library(min_people=1, clock=lambda: clock["t"])
    ids = []
    for i, nm in enumerate(("摸鱼猫", "狗头")):
        e = lib.create([f"f:{'K' * 19}{i}.png"], "image", {"md5": "ab"[i] * 32})
        lib.use(e, lib.make_ctx(G1, lib.hid("u1"), ["上班好累 想摸鱼"], ""))
        lib.set_file(e, e + ".png")
        lib.set_learned(e, learned(nm, "摸鱼 上班累", "上班好累"), "model")
        ids.append(e)
    a, b = ids
    check(lib.blocked(a, K1) == "" and "off_groups" not in lib.items[a], "没关过：能发；条目上没有 off_groups 这个字段（老存档、老单测不受影响）")
    check(lib.group_ban(a, K1, True, who="群主", where="群#abcd") and lib.is_off(a, K1) and not lib.is_off(a, K2), "群主关了本群：只在这个群关着")
    check(not lib.group_ban(a, K1, True, who="群主"), "再关一次：没变化（返回 False）")
    check("群主" in lib.blocked(a, K1) or "本群" in lib.blocked(a, K1), "blocked：本群说不能发", lib.blocked(a, K1))
    check(lib.blocked(a, K2) == "", "别的群照发", lib.blocked(a, K2))
    got1, _ = lib.candidates(K1, "上班好累 想摸鱼", k=5)
    got2, _ = lib.candidates(K2, "上班好累 想摸鱼", k=5)
    check(a not in got1 and b in got1 and a in got2, "候选：本群不给它，别的群照给", (got1, got2))
    lib.note_sent(a, K1, t=clock["t"] - 30)
    check([x[0] for x in lib.recent_sent(K1, 3)] == [], "「你在这个群最近发过」也不列本群关了的", lib.recent_sent(K1, 3))
    check(lib.log[-2]["kind"] == "gban" and lib.log[-2]["text"] == "#1 在 群#abcd 不发了（群主）", "动态记录：只写「群#xxxx」和身份", lib.log[-2])
    lib2 = Library()
    lib2.load(json.loads(json.dumps(lib.dump(), ensure_ascii=False)))
    check(lib2.is_off(a, K1) and not lib2.is_off(b, K1) and "off_groups" not in lib2.items[b], "存了再读：本群不发还在")
    d = json.loads(json.dumps(lib.dump(), ensure_ascii=False))  # dump 给的是库里的原对象：先抄一份再改坏
    d["items"][b]["off_groups"] = "坏了"
    d["items"][a]["off_groups"] = [K1, 5, "", None]
    lib3 = Library()
    lib3.load(json.loads(json.dumps(d, ensure_ascii=False)))
    check(lib3.items[a]["off_groups"] == [K1] and "off_groups" not in lib3.items[b], "存档被手改坏了：坏的值去掉，不报错", (lib3.items[a].get("off_groups"), lib3.items[b].get("off_groups")))
    check(lib.group_ban(a, K1, False, who="群管理员") and not lib.is_off(a, K1) and "off_groups" not in lib.items[a], "又打开：本群又能发，空了就把字段拿掉")
    check(lib.log[-1]["text"] == "#1 本群又能发了（群管理员）", "没给 where：动态记录写「本群」", lib.log[-1])

    print("\n[2 lib：找本群发过的那张（按图 / 按时间 / 最近一张）]")
    t0 = clock["t"]
    lib.sent = {}
    lib.note_sent(a, K1, t=t0 - 300)
    lib.note_media(K1, t=t0 - 200)
    lib.note_sent(b, K1, t=t0 - 100)
    check(lib.match_image([("b" * 32).upper() + ".png"]) == b, "QQ 的文件名是内容 md5（大写 + 扩展名）：对得上", lib.match_image([("b" * 32).upper() + ".png"]))
    check(lib.match_image(["{" + "a" * 8 + "-" + "a" * 4 + "-" + "a" * 4 + "-" + "a" * 4 + "-" + "a" * 12 + "}.jpg"]) == a, "带花括号、横线的写法也认")
    check(lib.match_image([f"{'K' * 19}1.png"]) == b, "收图时记的凭据（f:文件名）也认")
    check(lib.match_image(["image.jpg", "", "c" * 32]) is None, "对不上：None")
    check(lib.sent_near(K1, t0 - 95) == b and lib.sent_near(K1, t0 - 290) == a, "按时间：前后 60 秒内离得最近的那张")
    check(lib.sent_near(K1, t0 - 200) is None, "模型自己用工具发的那行（MEDIA，正好在那一刻）不算；另外两张差 100 秒，超出 60 秒", lib.sent_near(K1, t0 - 200))
    check(lib.sent_near(K1, t0 - 200, window=150) == b, "一样近：取后发的那张", lib.sent_near(K1, t0 - 200, window=150))
    check(lib.sent_near(K1, t0 - 1000) is None and lib.sent_near(K2, t0 - 95) is None and lib.sent_near(K1, 0) is None, "离得太远 / 别的群 / 没有时间：None")
    check(lib.last_sent_id(K1) == b and lib.last_sent_id(K2) is None, "本群最近一张（跳过 MEDIA 那行）；别的群没发过：None")
    check(lib.last_sent_id(K1, t=t0 + 2 * 86400) is None, "24 小时以前的不算")
    check(MEDIA not in (lib.last_sent_id(K1), lib.sent_near(K1, t0 - 200)), "（从来不会把 MEDIA 当成一张）")

    print("\n[3 segs：回复了哪一条、get_msg 拿回来的那条]")
    segs = [{"type": "reply", "data": {"id": 321}}, {"type": "text", "data": {"text": "/表情包 禁"}}]
    check(SG.reply_id(segs) == "321" and SG.reply_id([{"type": "text", "data": {"text": "x"}}]) == "" and SG.reply_id(None) == "", "reply 段的编号（数字也转成字符串）；没有 → ''")
    check(SG.reply_id(SG.cq_segs("[CQ:reply,id=-45]禁")) == "-45", "CQ 码写法也认（编号可能是负数）")
    info = SG.msg_info({"time": 1234, "sender": {"user_id": 99999}, "message": [{"type": "image", "data": {"file": "A" * 32 + ".png", "url": "http://x"}}]})
    check(info == {"time": 1234, "sender": "99999", "names": ["A" * 32 + ".png"]}, "get_msg 的返回 → 时间、谁发的、图的文件名", info)
    info2 = SG.msg_info({"time": "12.5", "user_id": 10001, "message": "[CQ:image,file=B.png,md5=cd]"})
    check(info2 == {"time": 12, "sender": "10001", "names": ["B.png", "cd"]}, "CQ 码字符串、时间是小数字符串也认", info2)
    check(SG.msg_info("坏了") is None and SG.msg_info({"time": "x"}) == {"time": 0, "sender": "", "names": []}, "坏的：None / 空的")


async def part_cmd(tmp):
    print("\n[4 AstrBot 管理员：全局禁（回执照旧「#1「摸鱼猫」禁用了」）]")
    pl, _m = stub.plugin(Path(tmp) / "c1")
    ids = stocked(pl)
    stub.LOGGER.clear()
    r = await say(pl, ev_of(G1, U1, admin=True, name="阿木"), True, "1")
    e1 = pl.lib.get(ids[0])
    check("#1「摸鱼猫」禁用了" in r and e1["ban"] is True, "回执「#1「摸鱼猫」禁用了」、全局禁", r)
    got1, _ = pl.lib.candidates(K1, "上班好累 想摸鱼", k=5)
    got2, _ = pl.lib.candidates(K2, "上班好累 想摸鱼", k=5)
    check(ids[0] not in got1 and ids[0] not in got2, "所有群都不给它", (got1, got2))
    check(pl.lib.log[-1]["text"] == "#1 禁用（AstrBot 管理员）", "动态记录只写身份", pl.lib.log[-1])
    r = await say(pl, ev_of(G1, U1, admin=True, name="阿木"), False, "1")
    check("#1「摸鱼猫」解禁了" in r and pl.lib.get(ids[0])["ban"] is False, "解禁", r)
    r = await say(pl, ev_of("", U1, admin=True, name="阿木"), True, "3")
    check("#3「摸鱼狗」禁用了" in r and pl.lib.get(ids[2])["ban"] is True, "私聊里的 AstrBot 管理员：一样能全局禁", r)
    await say(pl, ev_of("", U1, admin=True), False, "3")

    print("\n[5 群主 / 群管理员：只让本群不发，别的群照给]")
    r = await say(pl, ev_of(G1, U2, role="owner"), True, "2")
    e2 = pl.lib.get(ids[1])
    check("#2「狗头」本群不再发了" in r and "禁用了" not in r and e2["ban"] is False, "群主：本群不发（不是全局禁用）", r)
    check(pl.lib.is_off(ids[1], K1) and not pl.lib.is_off(ids[1], K2), "只关了这个群")
    got1, _ = pl.lib.candidates(K1, "上班好累 想摸鱼", k=5)
    got2, _ = pl.lib.candidates(K2, "上班好累 想摸鱼", k=5)
    check(ids[1] not in got1 and ids[1] in got2, "候选：本群不给，别的群照给", (got1, got2))
    check(pl.serve.blocked(ids[1], K1) != "" and pl.serve.blocked(ids[1], K2) == "", "放图之前那次查：本群挡、别的群不挡")
    rec = pl.lib.log[-1]["text"]
    check(rec == f"#2 在 {pl.masker.gid(G1)} 不发了（群主）" and not leaks([rec]), "动态记录：群#xxxx + 身份", rec)
    r = await say(pl, ev_of(G1, U3, role="admin", name="老王"), False, "2")
    check("#2「狗头」本群又能发了" in r and not pl.lib.is_off(ids[1], K1), "群管理员：解掉本群的「不发」", r)
    r = await say(pl, ev_of(G1, U3, role="admin"), False, "2")
    check("本群本来就能发" in r, "本来就能发：说一声", r)
    await say(pl, ev_of(G1, U1, admin=True), True, "3")
    r = await say(pl, ev_of(G1, U2, role="owner"), False, "3")
    check("AstrBot 管理员关了它" in r and pl.lib.get(ids[2])["ban"] is True and "禁用了" not in r, "被 AstrBot 管理员全局禁了的：群里解不了（说清楚找谁）", r)
    await say(pl, ev_of(G2, U2, role="owner"), True, "3")
    r = await say(pl, ev_of(G2, U1, admin=True), False, "3")
    check("解禁了" in r and "本群也恢复了" in r and not pl.lib.is_off(ids[2], K2) and pl.lib.get(ids[2])["ban"] is False, "AstrBot 管理员在群里解禁：本群的「不发」也去掉", r)

    print("\n[6 别人：拒绝（不含「禁用了」）；防冒充；私聊只认 AstrBot 管理员]")
    snap = json.dumps(pl.lib.dump(), ensure_ascii=False, sort_keys=True)
    cases = [
        ("普通群友（role = member）", ev_of(G1, U4, role="member", name="小橙")),
        ("名片写着「群主」、role 是 member", ev_of(G1, U4, role="member", name="群主")),
        ("名片写着「管理员」、没带 role", ev_of(G1, U4, name="管理员")),
        ("原始消息不是 OneBot 给的（没有 post_type）、写着 role = owner", ev_of(G1, U4, role="owner", raw_post=False)),
        ("私聊里的 QQ 群主身份（私聊没有群身份）", ev_of("", U4, role="owner")),
    ]
    for why, ev in cases:
        for on in (True, False):
            r = await say(pl, ev, on, "1")
            check(("只有群主、群管理员或 AstrBot 管理员能" in r or "私聊里只有 AstrBot 管理员能" in r) and "禁用了" not in r and "解禁了" not in r,
                  f"{why}：{'禁' if on else '解禁'} → 拒绝", r)
    check(json.dumps(pl.lib.dump(), ensure_ascii=False, sort_keys=True) == snap, "被拒绝的：库一点没变")
    check(not leaks(stub.LOGGER.text().splitlines()), "日志里没有群号、QQ 号、名字（只有身份标签和群#xxxx）", leaks(stub.LOGGER.text().splitlines()))
    lines = [t for _l, t in stub.LOGGER.lines if "禁了 #" in t or "解禁了 #" in t]
    check(lines and all(any(w in t for w in ("AstrBot 管理员", "群主", "群管理员")) for t in lines), "日志写的是身份（群主 / 群管理员 / AstrBot 管理员）", lines[-3:])
    await pl.terminate()


async def part_find(tmp):
    print("\n[7 不写编号：回复的那张（按图 → 按时间）/ 本群最近一张 / 都对不上才要编号]")
    pl, _m = stub.plugin(Path(tmp) / "f1")
    ids = stocked(pl)
    now = time.time()
    pl.lib.note_sent(ids[0], K1, t=now - 300)
    pl.lib.note_sent(ids[1], K1, t=now - 100)
    md5_0 = ("a" * 32).upper() + ".png"
    bot = stub.FakeBot(msgs={
        321: {"time": int(now - 290), "sender": {"user_id": int(BOT)}, "message": [{"type": "image", "data": {"file": md5_0, "sub_type": 1}}]},
        322: {"time": int(now - 95), "sender": {"user_id": int(BOT)}, "message": [{"type": "image", "data": {"file": "ABC.png"}}]},
        323: {"time": int(now - 5000), "sender": {"user_id": int(BOT)}, "message": [{"type": "text", "data": {"text": "随便说的"}}]},
        324: {"time": int(now - 98), "sender": {"user_id": int(U3)}, "message": [{"type": "text", "data": {"text": "群友的话"}}]},
    })
    r = await say(pl, ev_of(G1, U2, role="owner", reply=321, bot=bot), True)
    check(pl.lib.is_off(ids[0], K1) and "#1「摸鱼猫」" in r and "按你回复的那张图找到的" in r, "回复机器人那张图：按图（md5 文件名）找到 #1", r)
    check(bot.called("get_msg") == [{"message_id": 321}] and not bot.called("delete_msg"), "调了一次 get_msg（编号转成数字）；默认不撤回", bot.calls)
    r = await say(pl, ev_of(G1, U2, role="owner", reply=322, bot=bot), True)
    check(pl.lib.is_off(ids[1], K1) and "#2「狗头」" in r and "按你回复的那条的时间找到的" in r, "图对不上：按时间（±60 秒）找到 #2", r)
    for rid, why in ((323, "那条离机器人发图太远（还没有图）"), (324, "回复的是群友的话（不是机器人发的，不按时间猜）")):
        r = await say(pl, ev_of(G1, U2, role="owner", reply=rid, bot=bot), True)
        check("对不上" in r and "写编号" in r, f"{why}：都对不上 → 要你写编号", r)
    check(pl.lib.is_off(ids[0], K1) and not pl.lib.is_off(ids[2], K1), "（都对不上的没禁任何一张）")
    pl.lib.group_ban(ids[0], K1, False)
    pl.lib.group_ban(ids[1], K1, False)
    bad = stub.FakeBot(fail={"get_msg"})
    r = await say(pl, ev_of(G1, U2, role="owner", reply=999, bot=bad), True)
    check(pl.lib.is_off(ids[1], K1) and "没取到你回复的那条" in r and "/表情包 解禁 2" in r, "get_msg 取不到：退回本群最近一张，回执写明、告诉怎么解", r)
    pl.lib.group_ban(ids[1], K1, False)
    ev_c = ev_of(G1, U2, role="owner", reply=999, bot=bad)
    ev_c.message_obj.message = [stub.Reply(id="999", chain=[stub.Image(file=md5_0)], sender_id=int(BOT), time=int(now))]
    r = await say(pl, ev_c, True)
    check(pl.lib.is_off(ids[0], K1) and "按你回复的那张图找到的" in r, "get_msg 取不到、AstrBot 收消息时取过那条（Reply 组件）：照样按图找到", r)
    pl.lib.group_ban(ids[0], K1, False)
    r = await say(pl, ev_of(G1, U2, role="owner"), True)
    check(pl.lib.is_off(ids[1], K1) and "没写编号：按本群最近发的一张" in r, "没回复：本群最近一张（#2）", r)
    r = await say(pl, ev_of(G2, U2, role="owner"), True)
    check("没找到要禁的那张" in r and "写编号" in r, "本群没发过：要你写编号", r)
    r = await say(pl, ev_of(G1, U2, role="owner"), True, "abc")
    check("没有编号 abc 这一张" in r, "编号写错：说没有这一张", r)

    print("\n[8 撤回：默认不撤；写了「撤回」才调 delete_msg，只撤机器人自己那条]")
    pl.lib.group_ban(ids[1], K1, False)
    bot2 = stub.FakeBot(msgs={
        401: {"time": int(now - 95), "sender": {"user_id": int(BOT)}, "message": [{"type": "image", "data": {"file": md5_0}}]},
        402: {"time": int(now - 95), "sender": {"user_id": int(U3)}, "message": [{"type": "image", "data": {"file": md5_0}}]},
    })
    r = await say(pl, ev_of(G1, U2, role="admin", reply=401, bot=bot2), True, "撤回")
    check(bot2.called("delete_msg") == [{"message_id": 401}] and "那条也撤回了" in r and pl.lib.is_off(ids[0], K1), "「/表情包 禁 撤回」+ 回复机器人那张：禁了、撤了那条", (r, bot2.calls))
    r = await say(pl, ev_of(G1, U2, role="admin", reply=401, bot=bot2), True, "2", "撤回")
    check(len(bot2.called("delete_msg")) == 2 and pl.lib.is_off(ids[1], K1) and "#2「狗头」" in r, "「/表情包 禁 2 撤回」：按编号禁，撤的是回复的那条", r)
    n = len(bot2.called("delete_msg"))
    r = await say(pl, ev_of(G1, U2, role="admin", reply=402, bot=bot2), True, "撤回")
    check(len(bot2.called("delete_msg")) == n and "不是机器人发的" in r, "回复的是群友那条：不撤（只撤机器人自己的）", r)
    r = await say(pl, ev_of(G1, U2, role="admin", bot=bot2), True, "撤回")
    check(len(bot2.called("delete_msg")) == n and "回复机器人发的那张图" in r, "没回复就写「撤回」：不撤，告诉怎么撤", r)
    r = await say(pl, ev_of(G1, U2, role="admin", reply=401, bot=bot2), False, "1", "撤回")
    check(len(bot2.called("delete_msg")) == n, "解禁写「撤回」：不撤", r)
    old = stub.FakeBot(msgs={403: {"time": int(now - 600), "sender": {"user_id": int(BOT)}, "message": [{"type": "image", "data": {"file": md5_0}}]}},
                       fail={"delete_msg"})
    r = await say(pl, ev_of(G1, U2, role="admin", reply=403, bot=old), True, "撤回")
    check("超过两分钟" in r and "QQ 不让撤" in r, "QQ 不让撤（发出去超过两分钟）：回执里说一句", r)
    r = await say(pl, ev_of(G1, U4, role="member", reply=401, bot=bot2), True, "撤回")
    check(len(bot2.called("delete_msg")) == n and "只有群主" in r, "普通群友写「撤回」：拒绝，不撤", r)
    check(not leaks([t for _l, t in stub.LOGGER.lines]), "这一段的日志里也没有号码和名字", leaks([t for _l, t in stub.LOGGER.lines]))

    print("\n[9 指令不再挂框架级的 ADMIN（身份在函数里判）]")
    src = (D / "main.py").read_text(encoding="utf-8")
    check("permission_type(filter.PermissionType.ADMIN)" not in src, "main.py 里禁 / 解禁不挂 permission_type(ADMIN)")
    await pl.terminate()


part_lib()
with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(part_cmd(tmp))
    asyncio.run(part_find(tmp))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
