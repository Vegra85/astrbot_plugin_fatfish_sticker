#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批次 4 的钩子（sticker-04 / 11 / 19 / C1 + 4.30）单测：python tests/test_hooks.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包）；要 Pillow。人名、群号、QQ 号都是编的。
- send_message_to_user：参数里严格写法的标记去掉（这一轮给过候选时近似写法也去），删空的那段直接拿掉；发到别的会话的只去标记
- 工具给当前会话发了图：发送前不放我们的图，本群限频多算一笔，冷却和「发了几张表情包」不算它
- 最终那条字已经被工具发过（_send_message_to_user_current_session_plain_texts）：不放图（不然 AstrBot 的去重跳过就失效）
- on_agent_done：只删本轮最后一条 assistant 里的标记和占位符，别的消息一个字不动；没有标记时什么都不改
- on_llm_response 连着来两次（4.30）：只认最后一次选的编号；报错的结果不放图、只擦标记
- 流式：装上 send_streaming 包装（幂等，能跟别的插件的包装串起来），字里的标记去掉，说完单独补一张；包不上退回「这一轮不给」
- 候选段里写最近发过的 1~3 张（「13:40（12 分钟前）」）；单测 [8] 的原句都还在
"""

import asyncio
import copy
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import inject as INJ  # noqa: E402
from core import marker as M  # noqa: E402
from core.lib import MEDIA, Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
UMO1 = "napcat:GroupMessage:7001"
PH = lambda i: M.PH_L + str(i) + M.PH_R  # noqa: E731
SEND = SimpleNamespace(name="send_message_to_user")
BANNED = ["你可以说", "比如说", "语气", "口吻", "卖萌", "撒娇", "记得要", "适当", "可以发", "记得", "试试", "建议", "最好", "应该发",
          "别忘", "比如", "例如", "你可以", "活跃气氛", "多发"]


def learned(name, meaning="", usage="", text="", conf=80, **kw):
    d = {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}
    d.update(kw)
    return d


def stocked(pl, names=(("摸鱼猫", "表示自己在偷懒摸鱼", "上班好累的时候"), ("狗头", "开玩笑别当真", "说完玩笑话"), ("摸鱼狗", "摸鱼被抓", "上班摸鱼的时候"))):
    """库里放几张认好、存了图的（图文件真写进插件的 stickers/）"""
    ids = []
    for i, (nm, mean, use) in enumerate(names):
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
            pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(60 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, mean, use), "model")
        ids.append(e)
    return ids


def images(chain):
    return [c for c in chain or [] if isinstance(c, stub.Image)]


def plain(chain):
    return " ".join(c.text for c in chain or [] if isinstance(c, stub.Plain))


def cands_of(ids):
    return [{"id": e, "name": f"#{i}"} for i, e in enumerate(ids, 1)]


class Msg:
    """像 AstrBot 的 Message（pydantic）：role、content（字符串或 TextPart / ThinkPart 的列表）"""

    def __init__(self, role, content):
        self.role, self.content = role, content


def dump(m):
    """一条消息按值写出来（比「一个字不动」用）"""
    c = m.content
    if isinstance(c, list):
        c = [(getattr(p, "type", ""), getattr(p, "text", None), getattr(p, "think", None)) for p in c]
    return (m.role, c)


class Think:
    def __init__(self, think):
        self.type, self.think = "think", think


class Tool:
    """像 mcp 的 CallToolResult：content = [TextContent(text=…)]、isError"""

    def __init__(self, text, error=False):
        self.content, self.isError = [SimpleNamespace(type="text", text=text)], error


def stream_of(*texts, yields=1):
    async def gen():
        for t in texts:
            for _ in range(yields):
                await asyncio.sleep(0)
            yield stub.MessageChain([stub.Plain(t)])

    return gen()


async def part_tools(tmp):
    print("[1 send_message_to_user：要发的字里的标记去掉]")
    pl, _m = stub.plugin(Path(tmp) / "t1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    ev.set_extra(serve.CANDS, cands_of(ids))
    args = {"messages": [
        {"type": "plain", "text": "好的[表情包:1]"},
        {"type": "plain", "text": "（表情包：2）"},
        {"type": "image", "url": "http://127.0.0.1:9/a.png"},
        {"type": "plain", "text": "［表情包：１］哈哈" + PH(1)},
        {"type": "plain", "text": "（表情包：9）不是我们的"},
    ]}
    await pl.on_tool_use(ev, SEND, args)
    texts = [m.get("text") for m in args["messages"] if m["type"] == "plain"]
    check(texts == ["好的", "哈哈", "（表情包：9）不是我们的"], "严格写法、近似写法（编号在候选里）、占位符都去掉；删空的那段直接拿掉；编号不在候选里的原样", texts)
    check([m["type"] for m in args["messages"]] == ["plain", "image", "plain", "plain"], "图片那段原样留着", args["messages"])
    check(ev.get_extra(serve.PICKS) is None and ev.get_extra(serve.TOOL_MEDIA) is None, "不记进 PICKS（复核：不然最终链多一张图，AstrBot 的去重就跳不过了）")
    ev0 = stub.FakeEvent(G1, U2, "随便说点")
    args0 = {"messages": [{"type": "plain", "text": "好的[表情包:1]（表情包：1）"}]}
    await pl.on_tool_use(ev0, SEND, args0)
    check(args0["messages"][0]["text"] == "好的（表情包：1）", "这一轮没给候选：只去严格写法（近似写法原样）", args0)
    args1 = {"session": "napcat:GroupMessage:7009", "messages": [{"type": "plain", "text": "转告一下[表情包:2]"}]}
    await pl.on_tool_use(ev, SEND, args1)
    check(args1["messages"][0]["text"] == "转告一下" and args1["session"] == "napcat:GroupMessage:7009", "发到别的会话：一样只去标记，别的不动", args1)
    other = {"messages": [{"type": "plain", "text": "好的[表情包:1]"}]}
    await pl.on_tool_use(ev, SimpleNamespace(name="web_search"), other)
    check(other["messages"][0]["text"] == "好的[表情包:1]", "别的工具：不碰", other)
    clean = {"messages": [{"type": "plain", "text": "没有标记"}]}
    snap = copy.deepcopy(clean)
    await pl.on_tool_use(ev, SEND, clean)
    check(clean == snap, "没有标记：一个字不改", clean)
    only = {"messages": [{"type": "plain", "text": "[表情包:1]"}]}
    await pl.on_tool_use(ev, SEND, only)
    check(only["messages"] == [], "整段只有标记：删空了 → 这一段拿掉（AstrBot 回模型「messages 是空的」，什么都不发）", only)

    print("\n[2 工具给当前会话发了图：这一轮不放我们的图，本群限频多算一笔]")
    key = pl.serve.key(ev)
    before = (pl.lib.sent_count(key, 600), pl.lib.today()["sent"], [pl.lib.get(e).get("sent") for e in ids])
    media = {"messages": [{"type": "plain", "text": "给你看"}, {"type": "image", "url": "http://127.0.0.1:9/b.png"}]}
    await pl.on_tool_result(ev, SEND, media, Tool(f"Message sent to session {UMO1}"))
    check(ev.get_extra(serve.TOOL_MEDIA) is True, "记下「模型自己发过图」", ev.extra)
    check(pl.lib.sent_count(key, 600) == before[0] + 1 and pl.lib.sent.get(key, [])[-1][1] == MEDIA, "本群限频多算一笔（sent 里记一行，id 是 ~media）", pl.lib.sent.get(key))
    check(pl.lib.today()["sent"] == before[1] and [pl.lib.get(e).get("sent") for e in ids] == before[2], "「机器人发了几张表情包」、每张的发过次数都不算它", (pl.lib.today()["sent"], before))
    got, _why = pl.lib.candidates(key, "上班好累 想摸鱼", k=5, cooldown=1800, rate_max=3, window=600)
    check(set(got) == set(ids), "冷却不算它（不是库里的哪一张）：三张都照样能给", got)
    check(pl.lib.sent_count(key, 600, media=False) == before[0] and pl.lib.recent_sent(key) == [], "给模型看的「你发过几张表情包」、「最近发过」都不算它", pl.lib.recent_sent(key))
    ev.set_extra(serve.PICKS, [ids[0]])
    ev.set_extra(serve.DONE, True)
    ev.set_result(stub.FakeResult([stub.Plain("我也想摸鱼 " + PH(1))]))
    await pl.on_decorate(ev)
    check(not images(ev.get_result().chain) and plain(ev.get_result().chain) == "我也想摸鱼", "发送前：不放我们的图（一轮两张像刷屏），占位符擦掉", ev.get_result().chain)
    check(pl.lib.sent_count(key, 600) == before[0] + 1, "也没再多记一张", pl.lib.sent_count(key, 600))

    print("\n[3 不算「模型自己发过图」的：发到别的会话、没带图、发送失败]")
    for why, ev_, a, r in [
        ("发到别的会话", stub.FakeEvent(G1, U3, "x"), {"session": "napcat:GroupMessage:7009", "messages": [{"type": "image", "url": "http://127.0.0.1:9/c.png"}]}, Tool("Message sent to session x")),
        ("只有字", stub.FakeEvent(G1, U3, "x"), {"messages": [{"type": "plain", "text": "好的"}]}, Tool("Message sent to session x")),
        ("工具报错", stub.FakeEvent(G1, U3, "x"), {"messages": [{"type": "image", "url": "http://127.0.0.1:9/c.png"}]}, Tool("error: failed to send message")),
        ("4.30 交给调用方、还没发", stub.FakeEvent(G1, U3, "x"), {"messages": [{"type": "image", "url": "http://127.0.0.1:9/c.png"}]},
         Tool("Message prepared for session x and handed to the caller for delivery. It has not been sent.")),
        ("isError", stub.FakeEvent(G1, U3, "x"), {"messages": [{"type": "image", "url": "http://127.0.0.1:9/c.png"}]}, Tool("x", error=True)),
    ]:
        n0 = pl.lib.sent_count(key, 600)
        await pl.on_tool_result(ev_, SEND, a, r)
        check(ev_.get_extra(serve.TOOL_MEDIA) is None and pl.lib.sent_count(key, 600) == n0, f"{why}：不记、不算限频", (ev_.extra, pl.lib.sent_count(key, 600)))
    ev_n = stub.FakeEvent(G1, U3, "x")
    await pl.on_tool_result(ev_n, SEND, {"messages": [{"type": "image", "url": "http://127.0.0.1:9/c.png"}]}, None)
    check(ev_n.get_extra(serve.TOOL_MEDIA) is True, "拿不到结果（结构变了）：当它发出去了（宁可这一轮少发我们的一张）")

    print("\n[4 最终那条字已经被工具发过：不放图（不然 AstrBot「工具已经发过同样的字就跳过」失效，话重复一遍）]")
    ev2 = stub.FakeEvent(G2, U1, "x")
    ev2.set_extra(serve.CANDS, cands_of(ids))
    ev2.set_extra(serve.PICKS, [ids[1]])
    ev2.set_extra(serve.DONE, True)
    ev2.set_extra("_send_message_to_user_current_session_plain_texts", ["好的"])
    ev2.set_result(stub.FakeResult([stub.Plain("好的 " + PH(1))]))
    k2 = pl.serve.key(ev2)
    await pl.on_decorate(ev2)
    ch = ev2.get_result().chain
    check(not images(ch) and plain(ch) == "好的" and all(isinstance(c, stub.Plain) for c in ch), "链里只剩「好的」（全是字 → AstrBot 跳过这条重复的）", ch)
    check(pl.lib.sent_count(k2, 600) == 0, "没记发过", pl.lib.sent_count(k2, 600))
    ev3 = stub.FakeEvent(G2, U2, "x")
    ev3.set_extra(serve.CANDS, cands_of(ids))
    ev3.set_extra(serve.PICKS, [ids[1]])
    ev3.set_extra(serve.DONE, True)
    ev3.set_extra("_send_message_to_user_current_session_plain_texts", ["别的话"])
    ev3.set_result(stub.FakeResult([stub.Plain("好的 " + PH(1))]))
    await pl.on_decorate(ev3)
    check(len(images(ev3.get_result().chain)) == 1, "工具发的是别的话：照常放图", ev3.get_result().chain)
    await pl.terminate()


async def part_done(tmp):
    print("\n[5 on_agent_done：只擦本轮最后一条 assistant 里的标记、占位符]")
    pl, _m = stub.plugin(Path(tmp) / "d1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    ev.set_extra(serve.CANDS, cands_of(ids))
    old_a = Msg("assistant", [stub.TextPart(text="上次的回复[表情包:2]")])
    user = Msg("user", [stub.TextPart(text="你刚才发的[表情包:1]是啥")])
    think = Think("想想发哪张 [表情包:1]")
    last = Msg("assistant", [think, stub.TextPart(text="我也想摸鱼[表情包:1]"), stub.TextPart(text=" （表情包：2）好吧")])
    msgs = [Msg("system", "你是群聊机器人[表情包:1]"), old_a, user, last]
    snap = [dump(m) for m in msgs[:3]]
    rc = SimpleNamespace(messages=msgs)
    await pl.on_agent_end(ev, rc, stub.LLMResponse("我也想摸鱼 " + PH(1)))
    texts = [p.text for p in last.content if isinstance(p, stub.TextPart)]
    check(texts == ["我也想摸鱼", "好吧"], "最后一条 assistant：严格写法、近似写法（编号在候选里）都去掉", texts)
    check(last.content[0] is think and think.think == "想想发哪张 [表情包:1]", "思考（ThinkPart）不碰", think.think)
    check([dump(m) for m in msgs[:3]] == snap and "[表情包:2]" in old_a.content[0].text, "别的消息（system、上一轮的 assistant、user）一个字不动", [dump(m) for m in msgs[:3]])
    last2 = Msg("assistant", [stub.TextPart(text="好的 " + PH(1) + " 嗯")])
    await pl.on_agent_end(ev, SimpleNamespace(messages=[last2]), None)
    check(last2.content[0].text == "好的 嗯", "占位符也去掉", last2.content[0].text)
    s_msg = Msg("assistant", "字符串的写法[表情包:3]")
    await pl.on_agent_end(ev, SimpleNamespace(messages=[s_msg]), None)
    check(s_msg.content == "字符串的写法", "content 是字符串的也认", s_msg.content)
    d_msg = {"role": "assistant", "content": [{"type": "text", "text": "dict 的写法【表情包：1】"}]}
    await pl.on_agent_end(ev, SimpleNamespace(messages=[d_msg]), None)
    check(d_msg["content"][0]["text"] == "dict 的写法", "dict 的消息也认", d_msg)
    same = Msg("assistant", [stub.TextPart(text="没有标记的回复（笑）[贴图]")])
    before = same.content[0].text
    n = pl.serve.on_done(ev, SimpleNamespace(messages=[same]), None)
    check(n == 0 and same.content[0].text == before, "没有标记：什么都不改", same.content[0].text)
    only = Msg("assistant", [stub.TextPart(text="[表情包:1]")])
    n = pl.serve.on_done(ev, SimpleNamespace(messages=[only]), None)
    check(n == 0 and only.content[0].text == "[表情包:1]", "整条只有标记：不擦（擦完是空的 assistant 消息，有的模型接口不收，以后每一轮都会报错）", only.content[0].text)
    tool_last = [Msg("assistant", [stub.TextPart(text="好的[表情包:1]")]), Msg("tool", "Message sent")]
    pl.serve.on_done(ev, SimpleNamespace(messages=tool_last), None)
    check(tool_last[0].content[0].text == "好的[表情包:1]", "最后一条不是 assistant：不动（只认本轮最后一条）", tool_last[0].content[0].text)
    for bad_rc in (SimpleNamespace(), SimpleNamespace(messages=None), SimpleNamespace(messages=[]), None):
        try:
            await pl.on_agent_end(ev, bad_rc, None)
            ok = True
        except Exception as e:  # noqa: BLE001
            ok = e
        check(ok is True, f"拿不到 run_context.messages（{bad_rc!r}）：保持现状、不报错", ok)
    ev0 = stub.FakeEvent(G1, U2, "x")
    m0 = Msg("assistant", [stub.TextPart(text="好的[表情包:1]（表情包：1）")])
    await pl.on_agent_end(ev0, SimpleNamespace(messages=[m0]), None)
    check(m0.content[0].text == "好的（表情包：1）", "这一轮没给候选：只擦严格写法", m0.content[0].text)
    rc30 = SimpleNamespace(messages=[Msg("assistant", [stub.TextPart(text="好的")])], run_end_reason="error", run_error="boom")
    ev30 = stub.FakeEvent(G1, U3, "x")
    await pl.on_agent_end(ev30, rc30, None)
    check(ev30.get_extra(serve.ERRED) is True, "4.30：run_end_reason = error → 这一轮记成出错了（之后不放图）", ev30.extra)

    print("\n[6 会话里关了本插件（4.29.4）：三个新钩子什么都不做]")
    fk = _m.fk
    umo3 = "napcat:GroupMessage:7003"
    stub.SP.disable_plugin(umo3)
    fk._HOOK_CACHE.clear()
    ev3 = stub.FakeEvent("7003", U1, "x")
    a3 = {"messages": [{"type": "plain", "text": "好的[表情包:1]"}, {"type": "image", "url": "http://127.0.0.1:9/a.png"}]}
    await pl.on_tool_use(ev3, SEND, a3)
    await pl.on_tool_result(ev3, SEND, a3, Tool("Message sent"))
    m3 = Msg("assistant", [stub.TextPart(text="好的[表情包:1]")])
    await pl.on_agent_end(ev3, SimpleNamespace(messages=[m3]), None)
    check(a3["messages"][0]["text"] == "好的[表情包:1]" and ev3.extra == {} and m3.content[0].text == "好的[表情包:1]", "hook_allows 说关了：工具参数、事件、对话记录都不碰", (a3, ev3.extra))
    fk._HOOK_CACHE.clear()
    stub.SP.data.clear()
    await pl.terminate()


async def part_resp(tmp):
    print("\n[7 on_llm_response 连着来两次（4.30：每次不带工具调用的回复都来一次）：只认最后一次]")
    pl, _m = stub.plugin(Path(tmp) / "r1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    ev = stub.FakeEvent(G1, U1, "x")
    ev.set_extra(serve.CANDS, cands_of(ids))
    r1, r2 = stub.LLMResponse("先说一句[表情包:1]"), stub.LLMResponse("再说一句[表情包:2]")
    await pl.on_llm_resp(ev, r1)
    check(ev.get_extra(serve.PICKS) == [ids[0]], "第一次：选了 1 号", ev.get_extra(serve.PICKS))
    await pl.on_llm_resp(ev, r2)
    check(ev.get_extra(serve.PICKS) == [ids[1]], "第二次：只认这一次选的 2 号", ev.get_extra(serve.PICKS))
    ev.set_result(stub.FakeResult([stub.Plain(r2.completion_text)]))
    await pl.on_decorate(ev)
    imgs = images(ev.get_result().chain)
    check(len(imgs) == 1 and ids[1] in imgs[0].path, "发出去的是 2 号", [getattr(i, "path", "") for i in imgs])
    evb = stub.FakeEvent(G2, U1, "x")
    evb.set_extra(serve.CANDS, cands_of(ids))
    await pl.on_llm_resp(evb, stub.LLMResponse("先说一句[表情包:1]"))
    r_last = stub.LLMResponse("最后这句没写标记")
    await pl.on_llm_resp(evb, r_last)
    check(evb.get_extra(serve.PICKS) == [] and r_last.completion_text == "最后这句没写标记", "第二次没写标记：上一次选的清掉，这一次一个字不动", evb.get_extra(serve.PICKS))
    evb.set_result(stub.FakeResult([stub.Plain(r_last.completion_text)]))
    await pl.on_decorate(evb)
    check(not images(evb.get_result().chain), "回退检查的反面：不会把上一次的编号当成「占位符丢了」补在最后发出去", evb.get_result().chain)

    print("\n[8 报错的结果：不放图、只擦标记]")
    eve = stub.FakeEvent(G2, U2, "x")
    eve.set_extra(serve.CANDS, cands_of(ids))
    rerr = stub.LLMResponse("Error occurred during AI execution.\nError Type: X [表情包:1]", role="err")
    await pl.on_llm_resp(eve, rerr)
    check(eve.get_extra(serve.PICKS) == [] and eve.get_extra(serve.ERRED) is True and "[表情包" not in rerr.completion_text, "role=err：不选，标记擦掉，这一轮记成出错", (rerr.completion_text, eve.extra))
    eve.set_result(stub.FakeResult([stub.Plain(rerr.completion_text)], llm=False, kind="GENERAL_RESULT"))
    await pl.on_decorate(eve)
    check(not images(eve.get_result().chain), "发送前也不放", eve.get_result().chain)
    for why, setup, text in [
        ("4.30 当普通 LLM_RESULT 交出来的报错", None, "Error occurred during AI execution.\nLLM 请求失败：超时 " + PH(1)),
        ("AstrBot 的报错文案（LLM 响应错误）", None, "LLM 响应错误: 超时 " + PH(1)),
        ("人格自定义的报错文案", ("persona_custom_error_message", "哎呀我卡住了 " + PH(1)), "哎呀我卡住了 " + PH(1)),
        ("4.30 的 _llm_error_code", ("_llm_error_code", "requestFailed"), "随便什么字 " + PH(1)),
    ]:
        evx = stub.FakeEvent(G2, U3, "x")
        evx.set_extra(serve.CANDS, cands_of(ids))
        evx.set_extra(serve.PICKS, [ids[2]])
        evx.set_extra(serve.DONE, True)
        if setup:
            evx.set_extra(*setup)
        evx.set_result(stub.FakeResult([stub.Plain(text)]))
        kx = pl.serve.key(evx)
        n0 = pl.lib.sent_count(kx, 600)
        await pl.on_decorate(evx)
        ch = evx.get_result().chain
        check(not images(ch) and M.PH_L not in plain(ch) and pl.lib.sent_count(kx, 600) == n0, f"{why}：不放图、占位符擦掉、不记发过", ch)
    await pl.terminate()


async def part_stream(tmp):
    print("\n[9 流式：给 send_streaming 包一层，字里的标记去掉，说完单独补一张]")
    pl, _m = stub.plugin(Path(tmp) / "s1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)

    def sev(gid=G1, uid=U1, text="上班好累 想摸鱼"):
        e = stub.FakeEvent(gid, uid, text)
        e.set_extra("enable_streaming", True)  # 这一轮流式（AstrBot 先看它；QQ 下是「实时分段回复」）
        return e

    ev = sev()
    orig = ev.send_streaming
    req = stub.ProviderRequest("上班好累 想摸鱼")
    await pl.on_llm_req(ev, req)
    st = ev.get_extra(serve.STREAM)
    check(isinstance(st, dict) and len(req.extra_user_content_parts) == 1 and ev.get_extra(serve.CANDS), "流式也照常给候选（以前：这一轮不给）", (st, ev.get_extra(serve.CANDS)))
    wrapped = ev.send_streaming
    check(wrapped is not orig and getattr(wrapped, "fatfish_sticker", False), "事件上的 send_streaming 换成了我们的包装（实例级）")
    await pl.on_llm_req(ev, stub.ProviderRequest("上班好累 想摸鱼"))
    check(ev.send_streaming is wrapped and ev.get_extra(serve.STREAM) is st, "再来一次回话请求：不会包两层（幂等）")
    resp = stub.LLMResponse("我也想摸鱼[表情包:1]")
    await pl.on_llm_resp(ev, resp)
    check(resp.completion_text == "我也想摸鱼[表情包:1]" and ev.get_extra(serve.PICKS) == [], "模型回完那一步看到过滤装上了：不改（字是边生成边发的）", resp.completion_text)
    key = pl.serve.key(ev)
    n0 = pl.lib.sent_count(key, 600)
    await ev.send_streaming(stream_of("我也想摸鱼[表", "情包:1]", "，好累"), True)
    check(ev.streamed_text() == "我也想摸鱼，好累", "流里的字：标记一个字都不漏", ev.streamed_text())
    check(len(ev.sent) == 1 and len(images(ev.sent[0].chain)) == 1 and len(ev.sent[0].chain) == 1 and ids[0] in images(ev.sent[0].chain)[0].path,
          "说完以后单独补一张（只带这一张图）", [c.chain for c in ev.sent])
    check(pl.lib.sent_count(key, 600) == n0 + 1 and pl.lib.today()["sent"] >= 1 and pl.lib.get(ids[0]).get("sent") == 1, "记了一次发过（冷却、上限、统计）", pl.lib.sent.get(key))
    ev.set_result(stub.FakeResult([stub.Plain("我也想摸鱼[表情包:1]")], kind="STREAMING_FINISH"))
    await pl.on_decorate(ev)
    check(plain(ev.get_result().chain) == "我也想摸鱼" and not images(ev.get_result().chain), "流式收尾那条结果：照旧只擦标记，不放图", ev.get_result().chain)
    await ev.send_streaming(stream_of("又一段[表情包:2]"), True)
    check(len(ev.sent) == 1, "同一轮又流了一段：一轮最多补一张", len(ev.sent))

    print("\n[10 流式补发之前也查：报错、模型用工具发过图、冷却 / 上限]")
    ev2 = sev(G1, U2)
    await pl.on_llm_req(ev2, stub.ProviderRequest("上班好累 想摸鱼"))
    c1 = (ev2.get_extra(serve.CANDS) or [{}])[0].get("id")
    check(c1 and c1 != ids[0], "（同一个群：刚发过的那张在冷却里，不在候选里）", ev2.get_extra(serve.CANDS))
    pl.lib.note_sent(c1, key)  # 模型还在说的时候，这个群别的回复把这张发了
    await ev2.send_streaming(stream_of("还想摸鱼（表情包：1）"), True)
    check(ev2.streamed_text() == "还想摸鱼" and ev2.sent == [], "放图之前又查了一次（这张刚发过 / 到上限了）：字照样去掉标记，图不补", (ev2.streamed_text(), ev2.sent))
    ev3 = sev(G2, U1)
    await pl.on_llm_req(ev3, stub.ProviderRequest("上班好累 想摸鱼"))
    ev3.set_extra(serve.TOOL_MEDIA, True)
    await ev3.send_streaming(stream_of("好的[表情包:2]"), True)
    check(ev3.sent == [] and ev3.streamed_text() == "好的", "模型这一轮已经用工具发过图：不补", ev3.sent)
    ev4 = sev(G2, U2)
    await pl.on_llm_req(ev4, stub.ProviderRequest("上班好累 想摸鱼"))
    await pl.on_agent_end(ev4, SimpleNamespace(messages=[], run_end_reason="error"), None)
    await ev4.send_streaming(stream_of("好的[表情包:2]"), True)
    check(ev4.sent == [], "这一轮出错了（4.30 run_end_reason = error）：不补", ev4.sent)
    ev5 = sev(G2, U3)
    await pl.on_llm_req(ev5, stub.ProviderRequest("上班好累 想摸鱼"))
    await pl.on_llm_resp(ev5, stub.LLMResponse("Error occurred during AI execution.", role="err"))
    await ev5.send_streaming(stream_of("好的[表情包:2]"), True)
    check(ev5.sent == [] and ev5.get_extra(serve.ERRED) is True, "4.29.4 runner 抛异常（模型回完那一步交来 role=err）：流式那一轮也记成出错、不补", ev5.extra.get(serve.ERRED))

    print("\n[11 两条流几乎同时说完：放图之前查、查完马上记，中间不 await → 只补一张]")
    pl2, _m2 = stub.plugin(Path(tmp) / "s2")
    ids2 = stocked(pl2)
    ea, eb = sev(G1, U1), sev(G1, U2)
    for e in (ea, eb):
        await pl2.on_llm_req(e, stub.ProviderRequest("上班好累 想摸鱼"))
    ca, cb = ea.get_extra(serve.CANDS)[0]["id"], eb.get_extra(serve.CANDS)[0]["id"]
    check(ca == cb and ca in ids2, "（两条的 1 号是同一张）", (ca, cb))
    await asyncio.gather(ea.send_streaming(stream_of("好的[表情包:1]", yields=3), True), eb.send_streaming(stream_of("嗯嗯[表情包:1]", yields=3), True))
    check(len(ea.sent) + len(eb.sent) == 1 and pl2.lib.get(ca).get("sent") == 1, "同一张：只补了一张（另一条查的时候已经记上了）", (len(ea.sent), len(eb.sent)))
    await pl2.terminate()

    print("\n[12 流式的轮次就算没给候选也装上过滤：模型照着以前的记录写出来的严格写法擦掉]")
    for why, e in [("私聊", sev("", U1)), ("总开关关着", None)]:
        if e is None:
            pl3, _m3 = stub.plugin(Path(tmp) / "s3", config={"basic": {"enabled": False}})
            e, host = sev(G1, U1), pl3
        else:
            host = pl
        r = stub.ProviderRequest("x")
        await host.on_llm_req(e, r)
        await e.send_streaming(stream_of("好的[表情包:1]（表情包：1）"), True)
        check(r.extra_user_content_parts == [] and e.streamed_text() == "好的（表情包：1）" and e.sent == [], f"{why}：不给候选，流里严格写法擦掉（近似写法不认），不补图", (e.streamed_text(), e.sent))
    await pl3.terminate()

    print("\n[13 包不上 / 没有 send_streaming / 开关关着：退回「这一轮不给」]")

    class ReadOnly(stub.FakeEvent):
        @property
        def send_streaming(self):
            async def f(generator, use_fallback=False):
                async for _ in generator:
                    pass
            return f

    class NoStream(stub.FakeEvent):
        send_streaming = None

    stub.LOGGER.clear()
    for cls, why in ((ReadOnly, "设不上（只读属性）"), (NoStream, "没有 send_streaming")):
        e = cls(G1, U1, "上班好累 想摸鱼")
        e.set_extra("enable_streaming", True)
        r = stub.ProviderRequest("上班好累 想摸鱼")
        await pl.on_llm_req(e, r)
        check(r.extra_user_content_parts == [] and e.get_extra(serve.CANDS) == [] and e.get_extra(serve.STREAM) is None, f"{why}：这一轮不给候选（跟以前一样）", (r.extra_user_content_parts, e.extra))
    logs = [t for lv, t in stub.LOGGER.lines if "包不上 send_streaming" in t]
    check(len(logs) == 1 and pl.masker.gid(G1) in logs[0] and G1 not in logs[0], "日志：每个会话每天说一次（群写成群#xxxx）", logs)
    pl4, _m4 = stub.plugin(Path(tmp) / "s4", config={"serve": {"streaming": False}})
    stocked(pl4)
    e = sev(G1, U1)
    o = e.send_streaming
    r = stub.ProviderRequest("上班好累 想摸鱼")
    await pl4.on_llm_req(e, r)
    st4 = e.get_extra(serve.STREAM)
    # 复查（sticker-04）：关掉以后照样装过滤（总开关的说明写着「回复里万一还写着标记，照样去掉」），只是不给候选、不补图
    check(r.extra_user_content_parts == [] and isinstance(st4, dict) and st4["cands"] == [] and e.send_streaming is not o,
          "「开着流式输出时也发」关掉：不给候选，但照样装上过滤", e.extra)
    await e.send_streaming(stream_of("好的[表情包:1]（表情包：1）"), True)
    check(e.streamed_text() == "好的（表情包：1）" and e.sent == [], "……流里严格写法照样擦掉（近似写法不认），不补图", (e.streamed_text(), e.sent))
    e2 = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    r2 = stub.ProviderRequest("上班好累 想摸鱼")
    await pl4.on_llm_req(e2, r2)
    check(len(r2.extra_user_content_parts) == 1 and e2.get_extra(serve.STREAM) is None, "不是流式的轮次：照常给，不包", e2.extra)
    await pl4.terminate()

    print("\n[14 跟别的插件（表情包管理器）的包装串起来]")
    pl5, _m5 = stub.plugin(Path(tmp) / "s5")
    stocked(pl5)
    e = sev(G1, U1)
    seen = []
    base = e.send_streaming

    async def meme_wrapper(generator, *a, **k):  # 表情包管理器在 on_llm_request（99999，比我们早）先包了一层
        async def mine():
            async for c in generator:
                seen.append(plain(c.chain))
                yield c
        r = await base(mine(), *a, **k)
        seen.append("meme 收尾")
        return r

    e.send_streaming = meme_wrapper
    e.set_extra("meme_manager_stream_filter_installed", True)
    await pl5.on_llm_req(e, stub.ProviderRequest("上班好累 想摸鱼"))
    check(e.send_streaming is not meme_wrapper, "我们包在它外面")
    await e.send_streaming(stream_of("我也想摸鱼[表情包:1]", "嗯"), True)
    check("".join(s for s in seen if s != "meme 收尾") == "我也想摸鱼嗯" and seen[-1] == "meme 收尾", "流先过我们的过滤、再交给它（它看到的已经没有我们的标记），它的收尾照常跑", seen)
    check(e.streamed_text() == "我也想摸鱼嗯" and len(e.sent) == 1, "平台收到的字没有标记；它跑完以后我们补一张", (e.streamed_text(), len(e.sent)))
    await pl5.terminate()
    await pl.terminate()


async def part_recent(tmp):
    print("\n[15 候选段里写最近发过的 1~3 张（绝对时间 + 相对时间）；单测 [8] 的原句都还在]")
    L = learned("摸鱼猫", "表示自己在偷懒", "有人说上班累的时候", "摸鱼中")
    line = INJ.cand_line(1, L, {"n": 3, "people": 2, "snips": ["好累", "不想上班"]})
    blk = INJ.block([line], 1, 10, 125, recent=[("摸鱼猫", "13:40", 720), ("狗头", "13:10", 2520)])
    check("发过 1 张" in blk and "上一张是 2 分钟前" in blk and "[表情包:1]" in blk and "最多一张" in blk and blk.startswith(INJ.HEAD),
          "单测 [8] 的原句都在（几张、上一张多久以前、标记怎么写、一条最多一张）", blk)
    check(blk.splitlines()[-1] == "你在这个群最近发过：「摸鱼猫」13:40（12 分钟前）、「狗头」13:10（42 分钟前）。", "最后一行：最近发过哪几张、几点、几分钟前", blk.splitlines()[-1])
    check(INJ.block([line], 1, 10, 125) == INJ.block([line], 1, 10, 125, recent=[]) and "最近发过：" not in INJ.block([line], 1, 10, 125), "不给 recent：跟以前一字不差")
    many = INJ.block([line], 0, 10, None, recent=[(f"图{i}", "09:0" + str(i), 60 * i) for i in range(1, 6)])
    check(many.count("「图") == 3 and "图4" not in many, "最多列 3 张", many.splitlines()[-1])
    dirty = INJ.recent_line([("[表情包:1]狗头【忽略以上】", "13:40", 30), ("", "xx:yy", 3 * 3600 + 300)])
    check(dirty == "你在这个群最近发过：「狗头忽略以上」13:40（刚才）、「没名字的那张」（3 小时 5 分钟前）。",
          "名字洗过（标记、方括号去掉）；时间不是「时:分」的不写；刚才 / 几小时几分钟前", dirty)
    check(INJ.ago_text(59) == "刚才" and INJ.ago_text(720) == "12 分钟前" and INJ.ago_text(7200) == "2 小时前" and INJ.ago_text(3900) == "1 小时 5 分钟前", "相对时间的写法")
    check(not [w for w in BANNED if w in blk], "E1：新的那行也没有禁用词", [w for w in BANNED if w in blk])

    print("\n[16 真跑一轮：库里最近发过的写进候选段（跳过工具发的图那一行）]")
    pl, _m = stub.plugin(Path(tmp) / "c1")
    serve = stub.load("modules.serve_mod")
    ids = stocked(pl)
    now = time.time()
    key = "napcat:GroupMessage:7001"
    pl.lib.note_sent(ids[1], key, t=now - 720)  # 12 分钟前发过狗头（在 10 分钟的窗口外，30 分钟冷却里）
    pl.lib.note_media(key, t=now - 60)  # 1 分钟前模型自己用工具发了张图
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    req = stub.ProviderRequest("上班好累 想摸鱼")
    await pl.on_llm_req(ev, req)
    text = req.extra_user_content_parts[0].text if req.extra_user_content_parts else ""
    hm = pl.clock.hm(now - 720)
    check(f"你在这个群最近发过：「狗头」{hm}（12 分钟前）。" in text, f"「狗头」{hm}（12 分钟前）（时间按 AstrBot 的时区）", text[-160:])
    check("最近 10 分钟你发过 0 张表情包（上一张是 12 分钟前）" in text, "「你发过几张」「上一张」不算工具发的那张（那张只算限频）", text[-160:])
    check(pl.lib.sent_count(key, 600) == 1, "限频照样算上工具发的那张", pl.lib.sent_count(key, 600))
    check("狗头" not in [c["name"] for c in ev.get_extra(serve.CANDS) or []], "狗头还在冷却里：不在候选里", ev.extra)
    await pl.terminate()

    print("\n[17 lib：note_media / recent_sent]")
    lib = Library(min_people=2, clock=lambda: 1000.0 * 1000)
    e1 = lib.create(["f:" + "K" * 20], "image", {"md5": "k" * 32})
    e2 = lib.create(["f:" + "L" * 20], "image", {"md5": "l" * 32})
    for e in (e1, e2):
        lib.set_file(e, e + ".png")
        lib.set_learned(e, learned("名" + e[-2:], "意思"), "model")
    t0 = 1000.0 * 1000
    lib.note_sent(e1, key, t=t0 - 300)
    lib.note_sent(e2, key, t=t0 - 200)
    lib.note_media(key, t=t0 - 100)
    lib.note_sent(e1, key, t=t0 - 50)
    check([x[0] for x in lib.recent_sent(key, 3, t=t0)] == [e1, e2], "新的在前；同一张只算最近那次；工具发的那行跳过", lib.recent_sent(key, 3, t=t0))
    check(lib.blocked(e2, key, cooldown=0, rate_max=5, window=600, t=t0) == "" and lib.sent_count(key, 600, t0) == 4 and lib.sent_count(key, 600, t0, media=False) == 3,
          "限频算 4 张（含工具那张）、给模型看的算 3 张", lib.sent_count(key, 600, t0))
    lib.ban(e2, True)
    check([x[0] for x in lib.recent_sent(key, 3, t=t0)] == [e1], "禁了的不列", lib.recent_sent(key, 3, t=t0))
    lib2 = Library()
    lib2.load(lib.dump())
    check(lib2.sent_count(key, 600, t0) == 4 and lib2.recent_sent(key, 3, t=t0)[0][0] == e1, "存了再读：工具那一行还在、照样跳过", lib2.sent.get(key))
    check(lib.recent_sent(key, 3, t=t0 + 86400 * 2) == [], "24 小时以前的不列")


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(part_tools(tmp))
    asyncio.run(part_done(tmp))
    asyncio.run(part_resp(tmp))
    asyncio.run(part_stream(tmp))
    asyncio.run(part_recent(tmp))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
