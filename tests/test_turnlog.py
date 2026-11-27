#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每一轮为什么没发（sticker-10，批次 8：core/turnlog + serve_mod 的每个决策点）单测：python tests/test_turnlog.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包）。人名、群号、QQ 号都是编的（5 位以内）。
- 环形记录：每个群最多 20 轮、只在内存里；键用 masker.key（没有号码），显示用「群#编号」；名字里的长数字打掉
- serve_mod 在各个决策点都记下了对的原因：群没开、私聊关着、总开关关着、插件请求、流式退回（关着 / 包不上）、库是空的、对不上、
  对得上但在冷却、到上限、按热度兜底、给了 N 张；模型拿到候选以后：选了第 k 张 → 发了、没选、选了但被冷却挡住、让路、
  工具已经发过图、报错那条不补、被别的插件停下、补发失败
- 记这一笔不改原来的行为（候选、发图照旧）；面板 / 体检拿到的 JSON 里没有号码、名字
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

from core import turnlog as T  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
fk = stub.load("fishkit")
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
BOT = "99999"
NAMES = ("阿木", "小橙", "老王")
P, Img = stub.Plain, stub.Image

# ═════════════════════════════════════════════════════════════════════════
print("[1 TurnLog：每个群最多 20 轮、新的在前；一轮一行、最后一步就是结果]")
clock = {"t": 1000.0}
tl = T.TurnLog(clock=lambda: clock["t"])
for i in range(25):
    clock["t"] += 1
    tl.note("g:aaaaaaaaaaaa", "群#ab2c", "nomatch" if i % 2 else "rate", f"第 {i} 轮")
rows = tl.rows("g:aaaaaaaaaaaa")
check(len(rows) == T.PER == 20 and rows[0]["text"] == "第 24 轮" and rows[-1]["text"] == "第 5 轮", "每个群最多 20 轮（最早的 5 轮丢了）、新的在前", [r["text"] for r in rows[:3]])
check(all(r["where"] == "群#ab2c" and r["key"] == "g:aaaaaaaaaaaa" for r in rows), "每一行带着显示用的「群#编号」")
row = tl.begin("g:bbbbbbbbbbbb", "群#cd3e")
tl.step(row, "offered", "给了 3 张", n=3)
tl.step(row, "picked", "选了第 2 张", no=7, name="摸鱼猫")
tl.step(row, "sent", "发了 #7「摸鱼猫」", no=7, name="摸鱼猫")
check(row["code"] == "sent" and row["kind"] == "sent" and row["n"] == 3 and row["no"] == 7 and [s["code"] for s in row["steps"]] == ["offered", "picked", "sent"],
      "一轮一行：每一步都留着，最后一步就是结果", row)
for i in range(12):
    tl.step(row, "none")
check(len(row["steps"]) == T.STEPS and row["code"] == "none", f"一轮最多记 {T.STEPS} 步（结果照样更新）")
check(tl.rows("g:aaaaaaaaaaaa")[0]["code"] != "sent" and tl.rows("g:bbbbbbbbbbbb")[0]["code"] == "none", "各群分开记")
all_rows = tl.rows(None, 5)
check(len(all_rows) == 5 and all_rows[0]["key"] == "g:bbbbbbbbbbbb", "不给群 = 所有群混在一起按时间排")
r2 = tl.note("g:cccccccccccc", "群#ef4g", "sent", f"发了「图{U1}{U2}」", name=f"摸鱼{U3}猫")
check(not fk.find_raw_ids(json.dumps(r2, ensure_ascii=False)) and "#" in r2["text"], "进记录的字：5 位以上的数字打掉（名字、说明里万一带着号码）", r2)
s = tl.summary("g:aaaaaaaaaaaa")
check(s["turns"] == 20 and s["by"] == {"nomatch": 10, "rate": 10} and s["sent"] == 0 and s["skip"] == 20, "汇总：几轮、各个原因几轮", s)
check(T.brief(s).startswith("最近 20 轮：") and "对不上 10 轮" in T.brief(s) and "到上限 10 轮" in T.brief(s), "一句话：「最近 20 轮：对不上 10 轮 · 到上限 10 轮」", T.brief(s))
check(T.brief(tl.summary("g:nothing")) == "", "没有记录：''")
small = T.TurnLog(max_groups=3)
for k in ("g:a", "g:b", "g:c", "g:d"):
    small.note(k, "群#" + k[-1], "nomatch")
check([g["key"] for g in small.groups()] == ["g:d", "g:c", "g:b"], "群太多：最久没动静的那个群整个丢掉", small.groups())
check(set(T.CODES) >= {"group_off", "private_off", "plugin", "stream_off", "stream_nowrap", "empty", "nomatch", "rate", "hot", "offered",
                       "picked", "sent", "none", "blocked", "yielded", "tool_media", "error", "send_fail"} and set(T.SHORT) == set(T.CODES),
      "代码表齐全（每个都有短写法）")


# ═════════════════════════════════════════════════════════════════════════
def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stocked(pl, names=("摸鱼猫", "狗头", "摸鱼狗"), gid=G1):
    ids = []
    for i, nm in enumerate(names):
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": "abcdef"[i] * 32, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
            pl.lib.use(e, pl.lib.make_ctx(gid, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(60 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, "上班好累 摸鱼 " + nm, "上班累的时候"), "model")
        ids.append(e)
    return ids


def code(ev):
    row = ev.get_extra(SERVE.TURN)
    return row.get("code") if isinstance(row, dict) else None


def text(ev):
    row = ev.get_extra(SERVE.TURN)
    return row.get("text", "") if isinstance(row, dict) else ""


def leaks(s):
    return [x for x in (G1, G2, U1, U2, U3, BOT) + NAMES if x in str(s)] + fk.find_raw_ids(str(s))


def strings(obj):
    """JSON 里所有的字符串（时间戳这种数字不算号码）"""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


SERVE = stub.load("modules.serve_mod")


async def offer(pl, said="上班好累 想摸鱼", gid=G1, uid=U1, cls=None):
    ev = (cls or stub.FakeEvent)(gid, uid, said)
    req = stub.ProviderRequest(said)
    await pl.on_llm_req(ev, req)
    return ev, req


async def reply(pl, ev, text, role="assistant"):
    resp = stub.LLMResponse(text, role=role)
    await pl.on_llm_resp(ev, resp)
    ev.set_result(stub.FakeResult([P(resp.completion_text)]))
    await pl.on_decorate(ev)
    return ev


async def plugin_part(tmp):
    print("\n[2 serve_mod 给候选那一步：群没开 / 私聊关着 / 总开关关着 / 插件请求 / 库是空的]")
    pl, _m = stub.plugin(Path(tmp) / "a", config=stub.schema_config({"basic": {"groups": [G2]}}))
    stocked(pl)
    ev, _r = await offer(pl)
    check(code(ev) == "group_off", "群不在「只在这些群里开」里：记「群没开」", ev.extra.get(SERVE.TURN))
    row = ev.get_extra(SERVE.TURN)
    check(row["key"] == pl.masker.key("g", G1) and row["where"] == pl.masker.gid(G1) and not re.search(r"\d{4,}", row["key"]),
          "键用 masker.key（12 个字母，没有号码），显示用「群#编号」", (row["key"], row["where"]))
    check([r["code"] for r in pl.serve.turns.rows(pl.masker.key("g", G1))] == ["group_off"], "环形记录里查得到这一轮")
    await pl.terminate()

    pl, _m = stub.plugin(Path(tmp) / "b", config=stub.schema_config({"serve": {"private": False}}))
    stocked(pl)
    ev, _r = await offer(pl, gid="")
    check(code(ev) == "private_off" and ev.get_extra(SERVE.TURN)["where"].startswith("私聊（人#"), "私聊、「私聊里也发」关着：记「私聊关着」，显示「私聊（人#编号）」", ev.extra.get(SERVE.TURN))
    await pl.terminate()

    pl, _m = stub.plugin(Path(tmp) / "c", config=stub.schema_config({"basic": {"enabled": False}}))
    stocked(pl)
    ev, _r = await offer(pl)
    check(code(ev) == "off", "总开关关着：记「总开关关着」")
    await pl.terminate()

    pl, _m = stub.plugin(Path(tmp) / "d", config=stub.schema_config())
    ev, _r = await offer(pl)
    check(code(ev) == "empty", "库里还没有能发的：记「库是空的」", text(ev))
    ids = stocked(pl)
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    ev.set_extra("provider_request", object())  # 别的插件 yield 了 request_llm
    await pl.on_waiting(ev)
    req = stub.ProviderRequest("上班好累 想摸鱼")
    await pl.on_llm_req(ev, req)
    check(code(ev) == "plugin" and "request_llm" in text(ev) and not req.extra_user_content_parts, "别的插件让模型回话（插件请求）：不给候选，记下原因", text(ev))

    print("\n[3 对不上 / 对得上但在冷却 / 到上限 / 按热度兜底 / 给了 N 张]")
    ev, req = await offer(pl, "今天的晚饭吃什么呢")
    check(code(ev) == "nomatch" and not req.extra_user_content_parts, "跟聊天对不上：记「对不上」", text(ev))
    ev, req = await offer(pl, "上班好累 想摸鱼")
    row = ev.get_extra(SERVE.TURN)
    check(code(ev) == "offered" and row["n"] == len(ev.get_extra(SERVE.CANDS)) >= 2 and "给了" in row["text"] and "「摸鱼猫」" in row["text"],
          "给了 N 张：记几张、哪几张（编号、名字）", row)
    key = pl.serve.key(ev)
    for e in ids:
        pl.lib.note_sent(e, "napcat:GroupMessage:7999", t=pl.lib.now())  # 别的群发的不算
    pl.lib.sent[key] = [[int(pl.lib.now()) - 5000, ids[0]], [int(pl.lib.now()) - 5000, ids[1]], [int(pl.lib.now()) - 5000, ids[2]]]
    ev, req = await offer(pl, "上班好累 想摸鱼")
    check(code(ev) == "offered", "（一个多小时以前发的：过了冷却，照给）", text(ev))
    pl.lib.sent[key] = [[int(pl.lib.now()) - 1700, e] for e in ids]
    ev, req = await offer(pl, "上班好累 想摸鱼")
    check(code(ev) == "held" and "冷却" in text(ev) and not req.extra_user_content_parts, "对得上的都在冷却：记「对得上但被挡」，写冷却几张", text(ev))
    pl.lib.sent[key] = [[int(pl.lib.now()) - 100, "~media"], [int(pl.lib.now()) - 50, "~media"]]
    ev, req = await offer(pl, "上班好累 想摸鱼")
    check(code(ev) == "rate" and "已经发了 2 张" in text(ev), "这个群最近发得太多：记「到上限」", text(ev))
    pl.lib.sent[key] = []
    ev, req = await offer(pl, "来张表情包")
    check(code(ev) == "hot" and "按" in text(ev) and req.extra_user_content_parts, "要图、跟聊天对不上：记「按热度兜底给了 N 张」", text(ev))

    print("\n[4 模型拿到候选以后：选了第 k 张 → 发了 / 没选 / 选了但被冷却挡住 / 报错那条不补]")
    ev, req = await offer(pl, "上班好累 想摸鱼")
    await reply(pl, ev, "我也想摸鱼 [表情包:1]")
    steps = [s["code"] for s in ev.get_extra(SERVE.TURN)["steps"]]
    check(steps == ["offered", "picked", "sent"] and code(ev) == "sent" and any(isinstance(c, Img) for c in ev.get_result().chain),
          "选了第 1 张 → 发了（每一步都记着；图照旧放进去）", steps)
    check("选了第 1 张" in ev.get_extra(SERVE.TURN)["steps"][1]["text"] and ev.get_extra(SERVE.TURN)["no"] > 0, "「选了第 k 张 #编号「名字」」", ev.get_extra(SERVE.TURN)["steps"][1])
    pl.lib.sent[key] = []
    ev, req = await offer(pl, "上班好累 想摸鱼")
    await reply(pl, ev, "确实，上班好累")
    check(code(ev) == "none" and "没写" in text(ev), "给了候选、模型没写标记：记「没选」", text(ev))
    ev, req = await offer(pl, "上班好累 想摸鱼")
    first = ev.get_extra(SERVE.CANDS)[0]["id"]
    pl.lib.note_sent(first, key)  # 模型回完之前，这个群刚发了这一张（另一条回复）
    await reply(pl, ev, "[表情包:1]")
    check(code(ev) == "blocked" and "刚发过" in text(ev) and not any(isinstance(c, Img) for c in (ev.get_result().chain or [])),
          "选了但被冷却挡住：记「选了被挡」、写原因", text(ev))
    pl.lib.sent[key] = []
    ev, req = await offer(pl, "上班好累 想摸鱼")
    await reply(pl, ev, "[表情包:1] 出错了", role="err")
    check(code(ev) == "error", "这一条是报错（role=err）：记「报错那条不补」", text(ev))
    ev, req = await offer(pl, "上班好累 想摸鱼")
    await reply(pl, ev, "好 [表情包:9]")
    check(code(ev) == "none" and "不在这一轮的候选里" in text(ev), "写的编号不在候选里：记「没选」（写明编号不对）", text(ev))

    print("\n[5 让路 / 工具已经发过图]")
    ev, req = await offer(pl, "上班好累 想摸鱼")
    ev.set_extra("found_emotions", ["开心"])  # 表情包管理器这一轮也要发图
    await reply(pl, ev, "我也想摸鱼 [表情包:1]")
    check(code(ev) == "yielded" and "表情包管理器" in text(ev), "表情包管理器这一轮也要发图：记「让路」", text(ev))
    ev, req = await offer(pl, "上班好累 想摸鱼")
    await pl.on_tool_result(ev, type("T", (), {"name": "send_message_to_user"})(), {"messages": [{"type": "image", "path": "/x.png"}]}, None)
    check(code(ev) == "tool_media", "模型自己用工具发了图：记「工具已经发过图」", text(ev))
    await reply(pl, ev, "[表情包:1]")
    check(code(ev) == "tool_media" and not any(isinstance(c, Img) for c in (ev.get_result().chain or [])), "后面模型又写了标记：照样不放，结果还是「工具已经发过图」", text(ev))
    await pl.terminate()

    print("\n[6 流式退回：「开着流式输出时也发」关着 / 包不上 send_streaming]")
    ctx = stub.FakeContext(config={"provider_settings": {"streaming_response": True}})
    pl, _m = stub.plugin(Path(tmp) / "e", config=stub.schema_config({"serve": {"streaming": False}}), context=ctx)
    stocked(pl)
    ev, req = await offer(pl)
    check(code(ev) == "stream_off" and not req.extra_user_content_parts, "流式、「开着流式输出时也发」关着：记「流式不给」", text(ev))
    await pl.terminate()
    pl, _m = stub.plugin(Path(tmp) / "f", config=stub.schema_config(), context=ctx)
    stocked(pl)
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    ev.send_streaming = None
    await pl.on_llm_req(ev, stub.ProviderRequest("上班好累 想摸鱼"))
    check(code(ev) == "stream_nowrap" and pl.serve.stream_seen["fail"] == 1, "流式、包不上 send_streaming：记「流式包不上」（体检那一项也看得到）", (text(ev), pl.serve.stream_seen))
    ev, req = await offer(pl)
    check(code(ev) == "offered" and pl.serve.stream_seen["ok"] == 1 and pl.serve.stream_cap()["ok"] is True, "包得上：照常给候选（体检按最近这次报包得上）")
    await ev.send_streaming(_agen([stub.MessageChain([P("我也想摸鱼")])]))
    check(code(ev) == "none" and "流式" in text(ev), "流式那一轮模型没写标记：说完记「没选」", text(ev))
    ev, req = await offer(pl)
    await ev.send_streaming(_agen([stub.MessageChain([P("我也想摸鱼 [表情包:1]")])]))
    check(code(ev) == "sent" and "流式" in text(ev) and ev.sent, "流式那一轮选了：说完补一张，记「发了（流式）」", text(ev))
    await pl.terminate()

    print("\n[7 先发字、再单独补的那张：被别的插件停下 / 补发失败]")

    class BadSend(stub.QQEvent):
        async def send(self, chain):
            raise RuntimeError("发不出去")

    pl, _m = stub.plugin(Path(tmp) / "g", config=stub.schema_config())
    stocked(pl)
    ev, req = await offer(pl, cls=stub.QQEvent)
    await reply(pl, ev, "我也想摸鱼 [表情包:1]")
    check(code(ev) == "sent" and "先发字" in text(ev) and ev.get_extra(SERVE.AFTER), "有字的那一轮：放图那一刻记「发了（先发字，再单独补一张）」", text(ev))
    ev.stop_event()
    await pl.on_sent(ev)
    check(code(ev) == "stopped", "这一条被别的插件停下了：记「被停下」（不补）", text(ev))
    pl.lib.sent = {}
    ev, req = await offer(pl, cls=BadSend)
    await reply(pl, ev, "我也想摸鱼 [表情包:1]")
    await pl.on_sent(ev)
    check(code(ev) == "send_fail" and pl.lib.today()["send_fail"] == 1, "补发没发出去：记「补发失败」", text(ev))

    print("\n[8 面板 / 体检拿到的：只有群#编号，没有号码、名字；记这一笔出错不影响发图]")
    view = pl.doctor.turns_view()
    blob = "\n".join(strings(view))
    check(view["rows"] and all("key" not in r for r in view["rows"]) and not leaks(blob),
          "最近几轮（面板那一栏）：没有号码、名字，也不带存档键", leaks(blob))
    check(view["groups"] and view["groups"][0]["where"] == pl.masker.gid(G1) and view["groups"][0]["brief"].startswith("最近"), "每个群一句汇总", view["groups"])
    orig = pl.serve.turns.step

    def boom(*a, **k):
        raise RuntimeError("记不下")

    pl.serve.turns.step = boom
    pl.lib.sent = {}
    ev, req = await offer(pl)
    check(req.extra_user_content_parts and ev.get_extra(SERVE.CANDS), "turnlog 出错：候选照给（_turn 兜住）")
    pl.serve.turns.step = orig
    for _ in range(25):
        pl.lib.sent = {}
        await offer(pl, "今天的晚饭吃什么呢")
    check(len(pl.serve.turns.rows(pl.masker.key("g", G1), 100)) == 20, "插件里也是每个群最多 20 轮")
    await pl.terminate()


async def _agen(chunks):
    for c in chunks:
        yield c


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(td))

ok_n = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok_n} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
