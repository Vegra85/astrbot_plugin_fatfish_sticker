#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批次 6（sticker-C2）：别的插件 / 定时任务让模型回话时默认不给表情包候选。python tests/test_origin.py [插件目录 默认上一层]
不用装 AstrBot（走 tests/astrbot_stub.py 的假包）；要 Pillow。人名、群号、QQ 号都是编的。配置按 _conf_schema.json 的默认值拼（跟 AstrBot 一样）。
- 等待调模型那一步（on_waiting_llm_request）事件上已经有 provider_request（别的插件 yield 了 request_llm）：这一轮没有候选，
  模型硬写的严格标记照样擦掉、不换图，today.plugin_skipped +1（一轮只算一次）；serve.plugin_turns 打开后照给
- fishkit.event_origin 是 cron / plugin_wakeup / background_task / subagent / proactive / ours：不给（等待那一步没来也在回话请求里兜住）；
  person、replay（掉线补回重放的真人消息）照给；读不到 extra → 按真人处理
- 等待钩子开头也问 hook_allows；流式的插件请求照样装过滤（标记擦掉）、不补图；活人感那种改 is_at_or_wake_command 的照常算真人
"""

import asyncio
import inspect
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


G1, G3 = "7001", "7003"
U1, U2 = "10001", "20002"
SAY = "上班好累 想摸鱼"


def learned(name, meaning="", usage="", text="", conf=80, **kw):
    d = {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}
    d.update(kw)
    return d


def stocked(pl):
    ids = []
    for i, (nm, mean, use) in enumerate((("摸鱼猫", "表示自己在偷懒摸鱼", "上班好累的时候"), ("摸鱼狗", "摸鱼被抓", "上班摸鱼的时候"))):
        e = pl.lib.create([f"f:{'O' * 19}{i}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班")):
            pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(80 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, mean, use), "model")
        ids.append(e)
    return ids


class CronMessageEvent(stub.FakeEvent):
    """像 4.29.4 的 CronMessageEvent（定时任务 / 后台任务回来唤醒：平台名 cron，extras 带 cron_job / background_task_result）"""

    def get_platform_name(self):
        return "cron"


class Flaky(stub.FakeEvent):
    """读 provider_request、我们记的那一笔时抛错（结构变了 / 别的插件把事件换了）"""

    def __init__(self, *a, bad=(), **kw):
        super().__init__(*a, **kw)
        self.bad = set(bad)

    def get_extra(self, key, default=None):
        if key in self.bad:
            raise RuntimeError("extra 读不了")
        return super().get_extra(key, default)


def wake(source, source_id="", **extra):
    """像 4.30 的 AgentWakeupEvent（event_kind = agent_wakeup；source = cron / background_task / plugin）"""
    ev = stub.FakeEvent(G1, U1, SAY)
    ev.event_kind, ev.source, ev.source_id = "agent_wakeup", source, source_id
    for k, v in extra.items():
        ev.set_extra(k, v)
    return ev


def texts(chain):
    return " ".join(c.text for c in chain or [] if isinstance(c, stub.Plain))


def images(chain):
    return [c for c in chain or [] if isinstance(c, stub.Image)]


def stream_of(*parts):
    async def gen():
        for t in parts:
            await asyncio.sleep(0)
            yield stub.MessageChain([stub.Plain(t)])

    return gen()


async def main(tmp):
    pl, mainmod = stub.plugin(Path(tmp) / "o1", config=stub.schema_config())
    serve = stub.load("modules.serve_mod")
    fk = mainmod.fk
    ids = stocked(pl)

    print("[1 等待调模型时事件上已经有 provider_request（别的插件 yield 了 request_llm）：这一轮不给候选]")
    ev = stub.FakeEvent(G1, U1, SAY)
    ev.set_extra("provider_request", stub.ProviderRequest("把这句翻译成英文：" + SAY))
    await pl.on_waiting(ev)
    mark = ev.get_extra(serve.ORIGIN)
    check(isinstance(mark, dict) and mark.get("plugin") is True and "request_llm" in mark.get("why", ""), "等待钩子只记一笔「插件请求」（不拦、不改别的）", mark)
    check(not ev.is_stopped() and ev.get_extra(serve.CANDS) is None, "没拦这一轮，也没动候选")
    req = stub.ProviderRequest("把这句翻译成英文")
    await pl.on_llm_req(ev, req)
    check(req.extra_user_content_parts == [] and ev.get_extra(serve.CANDS) == [], "回话请求：不给候选（临时段里什么都没加）", req.extra_user_content_parts)
    check(pl.lib.today()["plugin_skipped"] == 1, "今天的计数：plugin_skipped +1", pl.lib.today())
    await pl.on_llm_req(ev, stub.ProviderRequest("再来一次"))
    check(pl.lib.today()["plugin_skipped"] == 1, "同一个事件又来一次回话请求（4.30）：只算一次")
    resp = stub.LLMResponse("Translated: I am tired[表情包:1]")
    await pl.on_llm_resp(ev, resp)
    check(resp.completion_text == "Translated: I am tired" and ev.get_extra(serve.PICKS) == [], "模型照着以前的记录硬写了严格写法的标记：擦掉、不选", resp.completion_text)
    ev.set_result(stub.FakeResult([stub.Plain("Translated: I am tired[表情包:2]")]))
    await pl.on_decorate(ev)
    ch = ev.get_result().chain
    check(not images(ch) and texts(ch) == "Translated: I am tired", "发送前：不换图，标记擦掉", ch)
    check(pl.lib.today()["sent"] == 0 and not pl.lib.sent, "没记发过（不占这个群的名额）")
    st = pl.panel.stats_text()
    check("没给候选 1 次" in st, "/表情包 统计 里看得到「别的插件 / 定时任务让模型回话、没给候选 1 次」", st)

    print("\n[2 群友正常聊天：等待钩子记成「不是插件请求」，照给]")
    ev2 = stub.FakeEvent(G1, U2, SAY)
    await pl.on_waiting(ev2)
    req2 = stub.ProviderRequest(SAY)
    await pl.on_llm_req(ev2, req2)
    check(ev2.get_extra(serve.ORIGIN) == {"plugin": False, "why": ""} and len(req2.extra_user_content_parts) == 1 and ev2.get_extra(serve.CANDS),
          "没有 provider_request、是真人：照给", ev2.extra.get(serve.ORIGIN))
    ev2b = stub.FakeEvent(G1, U2, SAY)
    ev2b.is_at_or_wake_command = True  # 活人感：把普通聊天改成「要回」，走的还是正常聊天
    await pl.on_waiting(ev2b)
    req2b = stub.ProviderRequest(SAY)
    await pl.on_llm_req(ev2b, req2b)
    check(len(req2b.extra_user_content_parts) == 1, "活人感那种（改 is_at_or_wake_command 走正常聊天）：照常算真人")
    ev2c = stub.FakeEvent(G1, U2, SAY)
    req2c = stub.ProviderRequest(SAY)
    await pl.on_llm_req(ev2c, req2c)
    check(len(req2c.extra_user_content_parts) == 1, "等待钩子没来（这一版没有 / 被别的插件拦在前面）：回话请求里照常给")

    print("\n[3 fishkit.event_origin：cron / plugin_wakeup / background_task / subagent / proactive / ours 不给；person、replay 照给]")
    cases = []
    c1 = CronMessageEvent(G1, U1, SAY)
    c1.set_extra("cron_job", {"name": "早报"})
    cases.append(("4.29.4 的定时任务", c1, "cron", False))
    c2 = CronMessageEvent(G1, U1, SAY)
    c2.set_extra("background_task_result", {"ok": True})
    cases.append(("4.29.4 的后台任务回来唤醒", c2, "background_task", False))
    cases.append(("4.30 的定时任务唤醒", wake("cron"), "cron", False))
    cases.append(("4.30 的后台任务唤醒", wake("background_task"), "background_task", False))
    cases.append(("4.30 别的插件 run_turn", wake("plugin", agent_metadata={"other": {"x": 1}}), "plugin_wakeup", False))
    cases.append(("4.30 子代理交回结果", wake("plugin", "subagent", _subagent_wakeup=True), "subagent", False))
    p1 = stub.FakeEvent(G1, U1, SAY)
    p1.set_extra("is_proactive", True)
    cases.append(("别的插件伪造的「主动发言」", p1, "proactive", False))
    o1 = stub.FakeEvent(G1, U1, SAY)
    fk.mark_ours(o1, "astrbot_plugin_fatfish_alive", "test")
    cases.append(("鱼力max 自家插件造的事件", o1, "ours", False))
    cases.append(("群友发的", stub.FakeEvent(G1, U1, SAY), "person", True))
    r1 = stub.FakeEvent(G1, U1, SAY)
    r1.set_extra("fatfish_catchup", {"t": 1})
    cases.append(("掉线补回重放的真人消息", r1, "replay", True))
    n0 = pl.lib.today()["plugin_skipped"]
    skipped = 0
    for why, e, origin, given in cases:
        got_origin = fk.event_origin(e)
        r = stub.ProviderRequest(SAY)
        await pl.on_llm_req(e, r)  # 不经过等待钩子：回话请求里用 event_origin 兜一次
        ok = got_origin == origin and (len(r.extra_user_content_parts) == 1) == given and (bool(e.get_extra(serve.CANDS)) == given)
        skipped += 0 if given else 1
        check(ok, f"{why}（{origin}）：" + ("照给" if given else "不给") + "（等待钩子没来，回话请求里兜住）", (got_origin, r.extra_user_content_parts, e.get_extra(serve.CANDS)))
    check(pl.lib.today()["plugin_skipped"] == n0 + skipped, f"不给的那 {skipped} 轮都记进 plugin_skipped", pl.lib.today())
    e = wake("plugin")
    await pl.on_waiting(e)
    check(e.get_extra(serve.ORIGIN).get("plugin") is True and "run_turn" in e.get_extra(serve.ORIGIN).get("why", ""), "等待钩子里也认（4.30 的 run_turn 只经过 admission 里的等待钩子）", e.get_extra(serve.ORIGIN))

    print("\n[4 读不到这些 extra：当真人（跟以前一样给）]")
    fe = Flaky(G1, U1, SAY, bad=("provider_request", serve.ORIGIN))
    await pl.on_waiting(fe)
    r = stub.ProviderRequest(SAY)
    await pl.on_llm_req(fe, r)
    check(len(r.extra_user_content_parts) == 1, "读 provider_request、我们记的那一笔都抛错：当成群友，照给", r.extra_user_content_parts)
    check(serve.ServeMod.plugin_reason(Flaky(G1, U1, SAY, bad=("provider_request",)), waiting=True) == "", "plugin_reason：读不了 → ''（真人）")

    print("\n[5 等待钩子开头也问 hook_allows（4.29.4 在会话管理里关了本插件，钩子照样来）]")
    umo3 = f"napcat:GroupMessage:{G3}"
    stub.SP.disable_plugin(umo3)
    fk._HOOK_CACHE.clear()
    e3 = stub.FakeEvent(G3, U1, SAY)
    e3.set_extra("provider_request", stub.ProviderRequest("x"))
    await pl.on_waiting(e3)
    check(e3.get_extra(serve.ORIGIN) is None, "这个会话关了本插件：等待钩子什么都不记", e3.extra)
    fk._HOOK_CACHE.clear()

    print("\n[6 流式的插件请求：照样装过滤（严格写法擦掉），不给候选、不补图]")
    es = stub.FakeEvent(G1, U1, SAY)
    es.set_extra("enable_streaming", True)
    es.set_extra("provider_request", stub.ProviderRequest("总结一下群聊"))
    await pl.on_waiting(es)
    rs = stub.ProviderRequest("总结一下群聊")
    await pl.on_llm_req(es, rs)
    check(isinstance(es.get_extra(serve.STREAM), dict) and rs.extra_user_content_parts == [] and es.get_extra(serve.CANDS) == [], "装上了流式过滤，没给候选", es.extra.get(serve.STREAM))
    await es.send_streaming(stream_of("今天群里在聊上班[表", "情包:1]，大家都很累"), True)
    check(es.streamed_text() == "今天群里在聊上班，大家都很累" and es.sent == [], "流里的标记擦掉、不补图", (es.streamed_text(), es.sent))

    print("\n[7 serve.plugin_turns 打开：插件请求照给]")
    pl2, _m2 = stub.plugin(Path(tmp) / "o2", config=stub.schema_config({"serve": {"plugin_turns": True}}))
    stocked(pl2)
    ev7 = stub.FakeEvent(G1, U1, SAY)
    ev7.set_extra("provider_request", stub.ProviderRequest("x"))
    await pl2.on_waiting(ev7)
    r7 = stub.ProviderRequest("x")
    await pl2.on_llm_req(ev7, r7)
    check(len(r7.extra_user_content_parts) == 1 and ev7.get_extra(serve.CANDS) and pl2.lib.today()["plugin_skipped"] == 0, "打开以后：跟群友聊天一样给（不记 plugin_skipped）")
    ec = wake("cron")
    r8 = stub.ProviderRequest("x")
    await pl2.on_llm_req(ec, r8)
    check(len(r8.extra_user_content_parts) == 1, "定时任务唤醒的也照给")
    check(pl2.panel.snapshot()["config"]["plugin_turns"] is True and pl.panel.snapshot()["config"]["plugin_turns"] is False, "面板 config 里看得到这一项")
    await pl2.terminate()

    print("\n[8 让路表：装了群聊增强（它的普通回复也走 request_llm）→ 面板写明默认不给、去哪打开]")
    Y = stub.load("core.yields")
    gcp = Y.by_id("group_chat_plus") or {}
    check("request_llm" in gcp.get("what", "") and gcp.get("ours") == "serve.plugin_turns" and gcp.get("needs") == "serve.plugin_turns"
          and gcp.get("modules") == (Y.SERVE,),
          "让路表里有它：我们哪一块受影响、为什么、去哪打开（ours：本插件那一项，那句话由 fishkit 的位置表拼）", gcp)
    name = "astrbot_plugin_group_chat_plus"
    pl3, _m3 = stub.plugin(Path(tmp) / "o3", config=stub.schema_config(), context=stub.FakeContext(stars={name: stub.star(name)}))
    pl3.refresh_yields(log=False)
    rows = pl3.panel.yields()
    check("group_chat_plus" in pl3.yields_now() and any(r["id"] == "group_chat_plus" and "别的插件让模型回话时也挑图" in r["where"] for r in rows),
          "装了并启用：面板「让了什么、去哪关」那一栏列出它", rows)
    await pl3.terminate()

    print("\n[9 钩子挂上了：排在最前面、能力检测、体检能看到]")
    check(mainmod.HAS_WAITING is True and mainmod.WAIT_PRIORITY > mainmod.LISTEN_PRIORITY - 100 and mainmod.WAIT_PRIORITY > mainmod.RESP_PRIORITY,
          "等待调模型的钩子：两版都有（能力检测拿到了），优先级排在前面", (mainmod.HAS_WAITING, mainmod.WAIT_PRIORITY))
    src = inspect.getsource(mainmod.FatfishSticker.on_waiting)
    check("hook_allows" in src.split("self.serve.on_waiting")[0], "on_waiting 开头先问 hook_allows", src[:200])
    await pl.initialize()
    check(pl.caps.get("on_waiting_llm_request") is True, "开机探的能力（self.caps，给体检）里有这一项", pl.caps)
    check(ids and all(pl.lib.get(x) for x in ids), "（库里那两张还在）")
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(main(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
