#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端（第 3 份）：一轮里的几种特殊情况 —— 真 AstrBot + 假 QQ + 假模型（tests/fakebot.py；假模型会回 tool_calls），默认不开会话隔离。
用法：python tests/e2e_turns.py [插件目录 默认上一层] [--alone] [--keep]（要装了 astrbot 的 Python；测过 4.29.4、4.30.0b2）
另外装三个测试用的小插件：假「翻译」（指令里 yield event.request_llm；4.30 上另有一条指令用 context.agent.run_turn 发起一轮）、
假「表情包管理器」（模型回完那一步在事件上放 found_emotions：它这一轮也要发图）、假「outputpro」（发送前优先级 15：这一条只剩一张图就自己 bot.send、再清空）。
  先认好一张「摸鱼猫」（两个群都有人发过：通用的，哪个群都能给）
  T1 send_message_to_user（sticker-11）：
     a 模型用工具发「先说一句[表情包:1]」→ 群里收到的字没有标记
     b 模型用工具往群里发了一张图 → 这一轮最终回复里写的标记不再配表情包；本群的限频多算一张（「/表情包 试」看得出到上限）
     c 模型用工具发的字跟最终回复一样 → 不会重复发一遍（我们这轮不放图：放了图 AstrBot 就不跳过那条重复的了）
     d 工具循环：调工具的那一条回复里也带着字和标记 → 标记一个字都不漏，最终那条后面不跟图
  T2 别的插件的请求（sticker-C2）：假插件的指令 yield event.request_llm → 请求里没有候选段、回复不带图、模型硬写的标记擦掉
  T3 4.30：context.agent.run_turn 发起的那一轮 → 同样不给候选（4.29.4 没有这个接口：只写一行说明）
  T2b serve.plugin_turns 打开（面板保存 → 热重载）以后，同一条指令才有候选、发图
  T4 4.30 追加输入并进正在跑的那一轮（4.29.4 一轮只来一次 on_llm_response：只写说明）：
     a 模型还在生成时追加 → 4.30 打断、带着两句重新生成：被打断的那次写的标记不算数，没有图
     b 模型说完、钩子还在跑时追加（假插件在模型回完那一步多等 2.5 秒）→ 一轮来两次 on_llm_response：4.30 把第一句也单独发出去，
       图跟着第一句（模型就是在那一句里选的）；前一次选的编号不能被放到最终那条上（最终那条后面不能再跟一张）
  T5 让路（sticker-C6 / 02）：表情包管理器这一轮也要发图 → 我们这张不放、不记发过，日志写「让给表情包管理器」；
     装了 outputpro：只剩表情包的那条照普通图交给它发（不换表情包样式），不会发两遍
  T6 统一做法十一（v0.3.0）：
     a 面板改配置（action op=set_conf「每个群一段时间里最多发几张」2 → 5）：插件没重载（开机那一行没再出现、内存里的「最近几轮」还在）、
       配置文件 data/config/<插件名>_config.json 和 WebUI 读本插件配置的接口（GET /api/v1/plugins/config?plugin_id=…）拿到的都是新值；撤销改回去
     b 「这一阵」：7211 先别发表情包 1 小时（op hold，scope = 见过的群的 ref）→ 这个群不给候选、不发图（回话照常；「最近几轮」记「面板设了先别发」）；
       重载插件（跟配置弹窗点保存一样）以后还在、照样拦；撤销（op unhold）以后又给候选、发图；设 / 撤各记一行打码的日志
最后：日志里没有本插件的 Traceback；隐私守护。号码都是编的 5 位以内的数，名字是编的。
"""

import asyncio
import json
import re
import sys
import time
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakebot as B  # noqa: E402
import fakeimg as FI  # noqa: E402

W = B.W
AMU, XIAOCHENG, LAOWANG, AZHEN = 10001, 20002, 30003, 40004
GT = {k: 7200 + k for k in range(1, 12)}  # 7201~7211：每个场景一个群（冷却、限频按群算，互不影响）
NAMES = {AMU: "阿木", XIAOCHENG: "小橙", LAOWANG: "老王", AZHEN: "阿珍"}
GROUP_NAMES = {g: n for g, n in zip(GT.values(), ("一号工位", "二号工位", "三号工位", "四号工位", "五号工位", "六号工位", "七号工位", "八号工位", "九号工位", "十号工位", "十一号工位"))}
MOYU_BG, OTHER_BG = (200, 230, 255), (180, 255, 180)

FAKE_TRANSLATOR = '''
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star


class FakeTranslator(Star):
    """测试用：别的插件让模型回话（翻译这类指令里 yield event.request_llm）；4.30 上另有一条用 context.agent.run_turn 发起一轮"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    @filter.command("翻译")
    async def tr(self, event: AstrMessageEvent, text: str = ""):
        yield event.request_llm(prompt="把这句翻译成英文：上班好累 想摸鱼")

    @filter.command("唤醒")
    async def wake(self, event: AstrMessageEvent):
        agent = getattr(self.context, "agent", None)
        if agent is None or not callable(getattr(agent, "run_turn", None)):
            yield event.plain_result("这一版没有 run_turn")
            return
        from astrbot.core.agent.input import PlainInput

        await agent.run_turn(umo=event.unified_msg_origin, input_message=[PlainInput(text="上班好累 想摸鱼 唤醒一下")])
        event.stop_event()
'''

FAKE_MEME_MANAGER = '''
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse
from astrbot.api.star import Context, Star


class FakeMemeManager(Star):
    """测试用：学表情包管理器 —— 模型回完那一步（优先级 99999）选好了它自己的表情，记在事件的 found_emotions 上（只在说了「管理器」的那一轮）"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    @filter.on_llm_response(priority=99999)
    async def pick(self, event: AstrMessageEvent, resp: LLMResponse):
        if "管理器" in (event.message_str or ""):
            event.set_extra("found_emotions", ["开心"])
'''

FAKE_OUTPUTPRO = '''
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
import astrbot.api.message_components as Comp
from astrbot.api.star import Context, Star


class FakeOutputPro(Star):
    """测试用：学 outputpro 的「图片外显」—— 发送前（优先级 15）这一条只剩一张图，就自己发出去、再把这一条清空"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)
        self.sent = 0

    @filter.on_decorating_result(priority=15)
    async def summary(self, event: AstrMessageEvent):
        res = event.get_result()
        chain = list(getattr(res, "chain", None) or [])
        imgs = [c for c in chain if isinstance(c, Comp.Image)]
        rest = [c for c in chain if not isinstance(c, (Comp.Image, Comp.At, Comp.Reply))
                and not (isinstance(c, Comp.Plain) and not (c.text or "").strip())]
        if len(imgs) == 1 and not rest:
            await event.send(MessageChain(chain=[imgs[0]]))
            self.sent += 1
            res.chain.clear()
'''


FAKE_HOLD = '''
import asyncio
from pathlib import Path

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse
from astrbot.api.star import Context, Star


class FakeHold(Star):
    \"\"\"测试用：说了「追加」的那一轮，模型回完那一步（排在表情包懂你后面）多等 2.5 秒（只等一次）—— 这期间同一个会话又来一条，
    4.30 先把模型这一条记进上下文、再带着追加的接着生成（一轮来两次 on_llm_response）\"\"\"

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    @filter.on_llm_response(priority=0)
    async def hold(self, event: AstrMessageEvent, resp: LLMResponse):
        if "追加" in (event.message_str or "") and not event.get_extra("e2e_held"):
            event.set_extra("e2e_held", True)
            Path(__FLAG__).write_text("holding", encoding="utf-8")  # 告诉测试：模型说完了、钩子正在跑（这时候追加）
            await asyncio.sleep(2.5)
'''


def vision(call):
    if B.near(call["bg"], MOYU_BG):
        return ("名字：摸鱼猫\n字：「摸鱼中」\n画面：一只圆脸猫趴着发呆\n梗：上班摸鱼\n意思：表示自己在偷懒摸鱼\n"
                "一般用来：有人说上班好累、不想干活的时候\n跟你：无\n坑：无\n收不收：收\n把握：85")
    return "名字：某张图\n画面：看不清\n意思：不确定\n收不收：收\n把握：60"


def num(prompt, name="摸鱼猫"):
    m = re.search(r"(\d+)\. 「" + re.escape(name) + "」", prompt)
    return m.group(1) if m else None


def HEAD_NOT_IN(calls):
    """这一轮给对话模型的请求里没有我们的候选段（B.HEAD 是候选段的开头那句）"""
    return all(B.HEAD not in (c.get("text") or "") for c in calls)


def first_user(call):
    """这一轮最先那条用户消息（工具调用以后的第二次请求里，最后一条是工具结果）"""
    msgs = call["msgs"]
    users = [B.text_of(m) for m in msgs if m.get("role") == "user"]
    return users[-1] if users else ""


class Chat:
    def __init__(self, llm):
        self.llm = llm

    def __call__(self, call):
        prompt, user = call["text"], call["user"]
        tool_round = call.get("last_role") == "tool"
        head = first_user(call) if tool_round else user
        n = num(first_user(call) if tool_round else prompt) or "1"
        if "工具发字" in head:  # T1a
            if not tool_round:
                return B.Reply(tools=[("send_message_to_user", {"messages": [{"type": "plain", "text": f"先说一句[表情包:{n}]"}]})])
            return "好的"
        if "工具发图" in head:  # T1b
            if not tool_round:
                return B.Reply(tools=[("send_message_to_user", {"messages": [{"type": "image", "url": self.llm.url("other.png")}]})])
            return f"我也想摸鱼[表情包:{n}]"
        if "工具带字" in head:  # T1d：调工具的那一条回复里也带着字（还写了标记）—— 工具循环里的中间那句
            if not tool_round:
                return B.Reply(text=f"我先看看[表情包:{n}]", tools=[("send_message_to_user", {"messages": [{"type": "plain", "text": "好的我发一下"}]})])
            return "发完了"
        if "工具同一句" in head:  # T1c
            if not tool_round:
                return B.Reply(tools=[("send_message_to_user", {"messages": [{"type": "plain", "text": "我也想摸鱼"}]})])
            return f"我也想摸鱼[表情包:{n}]"
        if "翻译" in prompt:  # T2
            return f"Tired of work[表情包:{num(prompt) or 1}]"
        if "唤醒一下" in prompt:  # T3
            return f"醒了[表情包:{num(prompt) or 1}]"
        if "慢慢回" in user:  # T4a：慢慢回（还在生成时同一个会话又来一条 → 4.30 打断、带着两句重新生成）
            return B.Reply(text=f"我也想摸鱼[表情包:{n}]", delay=3.0)
        if "追加" in user:  # T4b：马上回（模型回完那一步假插件多等 2.5 秒，这期间又来一条 → 先记进上下文、再接着生成）
            return f"我也想摸鱼[表情包:{n}]"
        if "算了不说这个了" in user:
            return "好的"
        if "只发图" in user:  # T5 outputpro
            return f"[表情包:{n}]"
        if "摸鱼" in user:
            return f"我也想摸鱼[表情包:{n}]" if num(prompt) else "我也想摸鱼"
        return "收到"


async def flow(run):
    llm = B.FakeLLM(run.img, vision=vision)
    llm.chat = Chat(llm)
    await llm.start()
    (run.img / "moyu.png").write_bytes(FI.sticker_png(21, bg=MOYU_BG))
    (run.img / "other.png").write_bytes(FI.sticker_png(33, bg=OTHER_BG))
    run.setup(llm.port, plugins={"astrbot_plugin_e2e_translator": FAKE_TRANSLATOR, "astrbot_plugin_meme_manager": FAKE_MEME_MANAGER,
                                 "astrbot_plugin_outputpro": FAKE_OUTPUTPRO, "astrbot_plugin_e2e_hold": FAKE_HOLD.replace("__FLAG__", repr(str(run.root / "hold.flag")))},
              plugin_conf={"learn": {"vision_provider_id": "fakevision"}}, admins=(AZHEN,), chat_modal=("text", "tool_use"))
    run.test_nums = (B.SELF, AMU, XIAOCHENG, LAOWANG, AZHEN) + tuple(GT.values())
    run.test_names = tuple(NAMES.values()) + (B.BOT_NAME,) + tuple(GROUP_NAMES.values())
    run.start()
    qq = B.FakeQQ(run.ws_port, NAMES, group_names=GROUP_NAMES, llm=llm)
    check = run.check
    V, C = llm.vision_calls, llm.chat_calls
    moyu_md5 = B.md5((run.img / "moyu.png").read_bytes())
    try:
        await qq.connect()
        await asyncio.sleep(W(4))
        check(f"{B.TAG} v" in run.log_text() and "已启用" in run.log_text(), "AstrBot 起来了、插件加载了", run.log_text()[-800:])

        async def turn(gid, uid, text, timeout=10.0, settle=1.5):
            n, t0 = len(C), time.time()
            await qq.say(gid, uid, text, at_bot=True)
            rows = await qq.wait_reply(t0, gid=gid, timeout=timeout, settle=settle)
            await asyncio.sleep(W(0.5))
            rows = qq.rows(t0, gid=gid)
            calls = [c for c in C[n:] if text[:6] in first_user(c) or text[:6] in c["user"]]
            return rows, calls

        print("\n[先认好一张摸鱼猫（7201 两个人、7202 一个人发过：通用的）]")
        await qq.say(GT[1], AMU, "今天好累啊")
        await asyncio.sleep(0.3)
        await qq.say(GT[1], AMU, sticker="moyu.png", q="a1")
        await asyncio.sleep(0.6)
        await qq.say(GT[1], XIAOCHENG, sticker="moyu.png", q="a2")
        await asyncio.sleep(W(0.6))
        await qq.say(GT[2], LAOWANG, sticker="moyu.png", q="a3")
        end = time.time() + W(20)
        m = None
        while time.time() < end:
            m = await run.find("摸鱼猫", "ok")
            if m and m.get("common"):
                break
            await asyncio.sleep(0.5)
        check(m and m.get("common") and len(V) == 1, "摸鱼猫认好了、是通用的（两个群都有人发过）", m)

        # ═════════ T1 send_message_to_user ═════════
        print("\n[T1 模型用 send_message_to_user 发话（sticker-11）]")
        rows, calls = await turn(GT[3], AMU, "上班好累 想摸鱼 工具发字")
        tooled = [c for c in calls if "send_message_to_user" in c.get("tools", [])]
        check(calls and B.HEAD in calls[0]["text"] and tooled, "这一轮给了候选，请求里有 send_message_to_user 这个工具", [c.get("tools") for c in calls])
        txt = B.sent_text(rows)
        check("先说一句" in txt and "[表情包" not in txt and "表情包:" not in txt and B.PH_L not in txt, "a 模型用工具发「先说一句[表情包:1]」：群里收到的字里没有标记", [r["segs"] for r in rows])

        sent0 = ((await run.state()).get("counts") or {}).get("today", {}).get("sent", 0)
        rows, calls = await turn(GT[4], AMU, "上班好累 想摸鱼 工具发图")
        imgs = B.img_segs(rows)
        mine = [b for b in B.sent_images(rows) if B.md5(b) == moyu_md5]
        check(len(imgs) == 1 and not mine and "我也想摸鱼" in B.sent_text(rows) and "[表情包" not in B.sent_text(rows),
              "b 模型用工具往群里发了一张图：最终回复里写的标记不再配表情包（一轮只有工具发的那一张）", [r["segs"] for r in rows])
        sent1 = ((await run.state()).get("counts") or {}).get("today", {}).get("sent", 0)
        check(sent1 == sent0, "我们这张没发：「今天发了几张」不变", (sent0, sent1))
        rows2, _c = await turn(GT[4], XIAOCHENG, "上班好累 想摸鱼 再来")
        check(len(B.sent_images(rows2)) == 1 and B.md5(B.sent_images(rows2)[0]) == moyu_md5, "同一个群下一轮照常发了摸鱼猫", [r["segs"] for r in rows2])
        rows3, txt3 = await run.command(qq, GT[4], AZHEN, "/表情包 试 上班好累 想摸鱼")
        check("到上限" in txt3 and "发了 2 张" in txt3, "本群限频把工具发的那张也算上了：「/表情包 试」写着最近 10 分钟已经发了 2 张（到上限）", txt3)

        rows, calls = await turn(GT[5], AMU, "上班好累 想摸鱼 工具同一句")
        txt = B.sent_text(rows)
        check(txt.count("我也想摸鱼") == 1 and not B.img_segs(rows), "c 工具发的字跟最终回复一样：只发了一遍，这一轮也不放图（放了图 AstrBot 就不跳过那条重复的了）",
              [r["segs"] for r in rows])

        rows, calls = await turn(GT[10], AMU, "上班好累 想摸鱼 工具带字", settle=2.5)
        txt = B.sent_text(rows)
        order = ["图" if B.img_segs([r]) else B.sent_text([r]) for r in rows]
        fin = max((i for i, k in enumerate(order) if "发完了" in k), default=-1)
        imgs = [i for i, k in enumerate(order) if k == "图"]
        check(fin >= 0 and "[表情包" not in txt and "表情包:" not in txt and B.PH_L not in txt and len(imgs) <= 1 and all(i < fin for i in imgs),
              "d 工具循环里调工具的那条回复也带着字和标记（「我先看看[表情包:1]」）：标记 / 占位符一个都没漏，最终那条「发完了」后面不跟图",
              order)

        # ═════════ T2 别的插件的请求 ═════════
        print("\n[T2 别的插件让模型回话（sticker-C2）：默认不给候选、不配图]")
        n, t0 = len(C), time.time()
        await qq.say(GT[6], AMU, "/翻译 上班好累想摸鱼")
        rows = await qq.wait_reply(t0, gid=GT[6], timeout=10)
        calls = [c for c in C[n:] if "翻译" in c["text"]]
        txt = B.sent_text(rows)
        check(calls and B.HEAD not in calls[0]["text"], "假插件的指令 yield event.request_llm：请求里没有候选段", [c["text"][-200:] for c in calls])
        check(rows and "Tired of work" in txt and "[表情包" not in txt and not B.img_segs(rows), "回复不带图，模型硬写的标记擦掉了", [r["segs"] for r in rows])

        # ═════════ T3 4.30 的 run_turn ═════════
        print("\n[T3 4.30：context.agent.run_turn 发起的那一轮（别的插件唤醒）]")
        if B.IS430:
            n, t0 = len(C), time.time()
            await qq.say(GT[7], AMU, "/唤醒")
            rows = await qq.wait_reply(t0, gid=GT[7], timeout=15, settle=2.0)
            calls = [c for c in C[n:] if "唤醒一下" in c["text"]]
            txt = B.sent_text(rows)
            check(calls and B.HEAD not in calls[0]["text"], "run_turn 发起的那一轮：请求里没有候选段", [c["text"][-200:] for c in calls] or B.sent_text(rows))
            check(rows and "醒了" in txt and "[表情包" not in txt and not B.img_segs(rows), "回复不带图、标记擦掉了", [r["segs"] for r in rows])
        else:
            run.note("4.29.4 没有 context.agent.run_turn：这一条只在 4.30 上测")

        # ═════════ T2b 打开 plugin_turns ═════════
        print("\n[T2b 打开「别的插件让模型回话时也给候选」（面板保存 → 热重载）]")
        check(await run.set_config({"serve": {"plugin_turns": True}}), "保存了，插件热重载完了")
        n, t0 = len(C), time.time()
        await qq.say(GT[6], AMU, "/翻译 上班好累想摸鱼")
        rows = await qq.wait_reply(t0, gid=GT[6], timeout=10)
        calls = [c for c in C[n:] if "翻译" in c["text"]]
        check(calls and B.HEAD in calls[0]["text"] and "「摸鱼猫」" in calls[0]["text"], "打开以后：同一条指令的请求里有候选了", [c["text"][-300:] for c in calls])
        imgs = B.sent_images(rows)
        check(len(imgs) == 1 and B.md5(imgs[0]) == moyu_md5, "回复配了摸鱼猫", [r["segs"] for r in rows])

        # ═════════ T4 4.30 追加输入 ═════════
        print("\n[T4 4.30：追加输入并进正在跑的那一轮（打断重新生成 / 一轮来两次 on_llm_response）→ 前一次选的不放到最终那条上]")
        if B.IS430:

            def roles(c):
                return [(m.get("role"), B.text_of(m)[:24]) for m in c["msgs"][-4:]]

            # a 模型还在生成时追加：4.30 打断这一次、带着两句重新生成（agent/runners/tool_loop_agent_runner.py 的 follow_up）
            n, t0 = len(C), time.time()
            await qq.say(GT[8], AMU, "上班好累 想摸鱼 慢慢回", at_bot=True)
            await asyncio.sleep(1.0)
            await qq.say(GT[8], AMU, "算了不说这个了", at_bot=True)
            await asyncio.sleep(W(9))
            rows = qq.rows(t0, gid=GT[8])
            both = [c for c in C[n:] if "算了不说这个了" in c["user"]
                    and any(m.get("role") == "user" and "慢慢回" in B.text_of(m) for m in c["msgs"])]
            check(both, "a 模型还在生成时追加了一句：并进了正在跑的那一轮（重新生成的请求里两句都在）", [roles(c) for c in C[n:]])
            txt = B.sent_text(rows)
            check(both and not B.img_segs(rows) and "[表情包" not in txt and B.PH_L not in txt,
                  "a 最终那条没写标记：没有图、没有标记 / 占位符漏出去（被打断的那次写的标记不算数）", [r["segs"] for r in rows])
            # b 模型说完、钩子还在跑时追加（假插件在模型回完那一步多等 2.5 秒）：4.30 先把这一条记进上下文、再带着追加的接着生成 ——
            #   一轮来两次 on_llm_response，第一次选了摸鱼猫、第二次没写标记
            n, t0 = len(C), time.time()
            flag = run.root / "hold.flag"
            await qq.say(GT[9], AMU, "上班好累 想摸鱼 追加", at_bot=True)
            end = time.time() + W(10)
            while time.time() < end and not flag.exists():  # 等假插件说「模型说完了、钩子正在跑」
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.3)
            await qq.say(GT[9], AMU, "算了不说这个了", at_bot=True)
            await asyncio.sleep(W(9))
            rows = qq.rows(t0, gid=GT[9])
            merged = [c for c in C[n:] if "算了不说这个了" in c["user"]
                      and any(m.get("role") == "assistant" and "[表情包:" in B.text_of(m) for m in c["msgs"])]
            check(merged, "b 模型说完以后追加：并进了正在跑的那一轮（第二次请求里带着第一次的回复，这一轮来了两次 on_llm_response）",
                  [roles(c) for c in C[n:]])
            txt = B.sent_text(rows)

            def kind(r):
                return "图" if B.img_segs([r]) else B.sent_text([r])

            order = [kind(r) for r in rows]
            fin = max((i for i, k in enumerate(order) if k == "好的"), default=-1)
            first = next((i for i, k in enumerate(order) if "我也想摸鱼" in k), -1)
            imgs = [i for i, k in enumerate(order) if k == "图"]
            # 4.30 把第一条（模型说完的那句）也单独发出去：图跟着它（模型就是在那一句里选的），最终那条「好的」后面不能再跟一张
            check(merged and fin >= 0 and len(imgs) <= 1 and all(first < i < fin for i in imgs) and "[表情包" not in txt and B.PH_L not in txt,
                  "b 第一次选的那张没被放到最终那条上：最终那条「好的」没有图、后面也没跟一张（4.30 把第一句也发出去了，图跟着第一句）；没有标记 / 占位符漏出去",
                  order)
        else:
            run.note("4.29.4 一轮只来一次 on_llm_response（在 on_agent_done 里顺带发）、追加输入只并同一个人的：这一条只在 4.30 上测")

        # ═════════ T5 让路 ═════════
        print("\n[T5 让路（sticker-C6 / 02）：表情包管理器这一轮也要发图 → 我们不放；装了 outputpro → 只剩表情包的那条交给它发]")
        before = (await run.find("摸鱼猫", "ok")) or {}
        rows, calls = await turn(GT[1], LAOWANG, "上班好累 想摸鱼 管理器")
        txt = B.sent_text(rows)
        check(calls and "「摸鱼猫」" in calls[0]["text"], "那一轮照常给了候选", [c["text"][-200:] for c in calls])
        check("我也想摸鱼" in txt and not B.img_segs(rows) and "[表情包" not in txt and B.PH_L not in txt,
              "表情包管理器在事件上放了 found_emotions（它这一轮也要发图）：我们这张不放，字照发、标记擦掉", [r["segs"] for r in rows])
        after = (await run.find("摸鱼猫", "ok")) or {}
        check(after.get("sent") == before.get("sent"), "让路的那张不记发过（这张发过几次不变）", (before.get("sent"), after.get("sent")))
        check("让给表情包管理器" in run.log_text(), "日志写了「让给表情包管理器」", [ln for ln in run.log_text().splitlines() if B.TAG in ln][-3:])
        rows, calls = await turn(GT[2], XIAOCHENG, "上班好累 想摸鱼 只发图")
        imgs = B.img_segs(rows)
        datas = B.sent_images(rows)
        check(len(rows) == 1 and len(imgs) == 1 and datas and B.md5(datas[0]) == moyu_md5,
              "装了 outputpro、回复只剩一张表情包：只发了一遍（它自己发、清空了那一条，AstrBot 不再发）", [r["segs"] for r in rows])
        check(imgs and not B.qq_face(imgs[0]), "交给它发的那张是普通图（我们不抢先换成表情包样式）", imgs)
        check("交给 outputpro" in run.log_text(), "日志写了「交给 outputpro 的图片外显发」", [ln for ln in run.log_text().splitlines() if B.TAG in ln][-3:])

        # ═════════ T6 统一做法十一：面板改配置不重载、「这一阵」先别发表情包 ═════════
        print("\n[T6 统一做法十一：面板改配置（set_conf：save_config，不重载插件）、「这一阵」先别发表情包（真生效、重载插件以后还在、撤销以后恢复）]")
        cfg_file = run.cdir / f"{B.PNAME}_config.json"

        async def webui_config():
            """WebUI 读本插件配置的接口（配置弹窗打开时读的就是它）→ (HTTP 状态, config)"""
            async with aiohttp.ClientSession() as s_:
                async with s_.get(f"http://127.0.0.1:{run.dash_port}/api/v1/plugins/config", headers=run.hdr, params={"plugin_id": B.PNAME}) as r_:
                    wd, wcode = await r_.json(content_type=None), r_.status
            return wcode, ((wd or {}).get("data") or {}).get("config") or {}

        n_boot = run.boots()
        tot0 = ((await run.state()).get("turns") or {}).get("total") or 0
        d = await run.action({"op": "set_conf", "key": "serve.rate_max", "value": 5})
        dd = d.get("data") or {}
        check(d.get("status") == "ok" and str(dd.get("msg", "")).startswith("改好了：「每个群一段时间里最多发几张」2 → 5，马上生效（不用重载插件）。")
              and dd.get("undo") == {"op": "set_conf", "key": "serve.rate_max", "value": 2},
              "a POST action op=set_conf：改好了（回执写原来是多少、不用重载、带撤销）", str(d)[:300])
        await asyncio.sleep(W(1.5))
        try:
            on_disk = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
        except Exception as e:  # noqa: BLE001
            on_disk = {"err": repr(e)}
        check((on_disk.get("serve") or {}).get("rate_max") == 5, "a 配置文件 data/config/<插件名>_config.json 里是新值（AstrBot 自己的 save_config 写的）",
              {k: on_disk.get(k) for k in ("serve", "err")})
        wcode, wcfg = await webui_config()
        check(wcode == 200 and (wcfg.get("serve") or {}).get("rate_max") == 5, "a WebUI 读本插件配置的接口拿到的也是新值（再打开配置弹窗看到的就是它）",
              (wcode, str(wcfg)[:200]))
        st1 = await run.state()
        check(run.boots() == n_boot and tot0 > 0 and ((st1.get("turns") or {}).get("total") or 0) >= tot0,
              "a 插件没重载：开机那一行没再出现，内存里的「最近几轮」还在（重载 / 重启就清空了）", (run.boots(), n_boot, tot0, (st1.get("turns") or {}).get("total")))
        check("面板里改了配置「每个群一段时间里最多发几张」：2 → 5" in run.log_text(), "a 审计：日志里记了改了哪一项、原来是多少")
        d = await run.action(dd.get("undo") or {})
        await asyncio.sleep(W(1.5))
        on_disk = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
        check(d.get("status") == "ok" and (on_disk.get("serve") or {}).get("rate_max") == 2, "a 撤销：改回 2", (on_disk.get("serve") or {}).get("rate_max"))

        g = GT[11]
        await qq.say(g, AMU, "大家下午好")  # 让插件见过这个群（「这一阵」的选群下拉：见过的群）
        await asyncio.sleep(W(0.8))
        seen = (await run.state(full=1)).get("seen") or []  # 带 full=1 才有 raw_id（这一次不进隐私守护）
        ref = next((x.get("ref") for x in seen if str(x.get("raw_id")) == str(g)), None)
        plain = (await run.state()).get("seen") or []
        check(ref and any(x.get("ref") == ref and "raw_id" not in x for x in plain), "b 见过的群里有 7211（默认只给 ref、群#编号、打码的群名）", plain[:3])
        d = await run.action({"op": "hold", "kind": "nosend", "scope": ref, "hours": 1})
        dd = d.get("data") or {}
        rows_h = (dd.get("holds") or {}).get("rows") or []
        check(d.get("status") == "ok" and str(dd.get("msg", "")).startswith("好了：群#") and "先别发表情包，到" in str(dd.get("msg"))
              and len(rows_h) == 1 and rows_h[0].get("what") == "先别发表情包" and dd.get("undo") == {"op": "unhold", "id": f"nosend|{ref}"},
              "b POST action op=hold（7211 先别发表情包 1 小时）：设上了，「现在临时生效的」列出来，带撤销", str(dd.get("msg"))[:200])
        rows, calls = await turn(g, AMU, "上班好累 想摸鱼 这一阵先别发")
        trows = ((await run.state()).get("turns") or {}).get("rows") or []
        check(calls and HEAD_NOT_IN(calls) and not B.img_segs(rows) and "[表情包" not in B.sent_text(rows) and "我也想摸鱼" in B.sent_text(rows)
              and any(r.get("code") == "paused" for r in trows[:3]),
              "b 先别发表情包：这个群不给候选、不发图（回话照常）；「最近几轮」记「面板设了先别发表情包」", ([r.get("code") for r in trows[:3]], [r["segs"] for r in rows]))
        n_boot = run.boots()
        async with aiohttp.ClientSession() as s_:
            async with s_.post(f"http://127.0.0.1:{run.dash_port}/api/v1/plugins/{B.PNAME}/reload", headers=run.hdr) as r_:
                await r_.text()
        reloaded = await run.wait_boot(n_boot)
        st2 = await run.state()
        check(reloaded and ((st2.get("holds") or {}).get("n") or 0) == 1 and ((st2.get("turns") or {}).get("total") or 0) < tot0,
              "b 重载插件（跟配置弹窗点保存一样：新的实例读存档）以后：「这一阵」那条还在（「最近几轮」清空了：真的重载过）", (reloaded, st2.get("holds")))
        rows, calls = await turn(g, AMU, "上班好累 想摸鱼 重载以后")
        check(calls and HEAD_NOT_IN(calls) and not B.img_segs(rows), "b 重载以后照样拦（存的是绝对时间）", [r["segs"] for r in rows])
        d = await run.action({"op": "unhold", "id": f"nosend|{ref}"})
        check(d.get("status") == "ok" and str((d.get("data") or {}).get("msg", "")).startswith("撤销了：群#"), "b POST action op=unhold：撤销了", str(d)[:200])
        rows, calls = await turn(g, AMU, "上班好累 想摸鱼 撤销以后")
        imgs = B.sent_images(rows)
        check(calls and "「摸鱼猫」" in calls[0]["text"] and len(imgs) == 1 and B.md5(imgs[0]) == moyu_md5,
              "b 撤销以后：又给候选、发了图", [r["segs"] for r in rows])
        logs = [ln for ln in run.log_text().splitlines() if B.TAG in ln and ("面板设了「" in ln or "面板撤销了「" in ln)]
        check(len(logs) >= 2 and not run.leaks("\n".join(logs)), "b 设、撤各记一行日志（只有群#编号，没有群号）", logs[-2:])
    finally:
        run.stop()
        await qq.close()
        await llm.stop()


if __name__ == "__main__":
    B.run_main(flow, "e2e_turns")
