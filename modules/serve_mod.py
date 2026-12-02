# -*- coding: utf-8 -*-
"""给 + 发

- 给（回话请求，排在最后）：按最近几句聊天挑 3～5 张候选（BM25），冷却中的、这个群最近发得太多就不给。
  在这一轮的临时段里列出来（编号、名字、意思、这个群里大家一般什么时候发它）+ 标记怎么写 + 你最近发过几张
  + 你在这个群最近发过哪几张（名字、几点、几分钟前；sticker-C1）。
  只写事实和规矩（E1），发不发模型自己定。为什么排在最后：看图懂梗的防伪造会把别的段落里的「[表情包：」改成「他打的字」
  （它那边已经放过「[表情包:数字]」，排在后面当双保险）。
- 冷却、频率上限、「最近发过几张」都按群记（lib.conv_key）：开了 AstrBot 的「会话隔离」，unified_msg_origin 是「发送者_群号」。
- 模型回完（比表情包管理器早）：严格写法的「[表情包:数字]」（这一轮给过候选时再加近似写法「［表情包：１］」「（表情包：1）」…，
  编号要在候选范围里；sticker-19）→ 占位符（它开了过滤标签也删不掉）；编号不在候选里、第二张起去掉；别的写法一律不碰。
  4.30 每次不带工具调用的回复都来一次：每次先清掉上一次选的，只认最后一次。报错的结果不选，只擦标记。
- 发送前：放图之前紧挨着再查一次冷却和上限（两条回复几乎同时完成时别连发 / 超上限）→ 占位符换成图（Comp.Image），
  图真放进消息链了才记一次发过。不放图、只擦标记的：报错（fishkit.error_reply_reason）、模型这一轮已经用工具发过图、
  这段话 send_message_to_user 已经发过（AstrBot 会跳过这条重复的话 —— 我们一放图它就不跳了，话会重复一遍）。
- 流式输出（sticker-04；QQ 下是「实时分段回复」）：字边生成边发，等不到「模型回完」「发送前」。serve.streaming 开着、
  event.send_streaming 能包：照常给候选，再给这个事件的 send_streaming 包一层（实例级、幂等，能跟表情包管理器的包装串起来）——
  流里的字过 core/stream_filter（标记去掉、记下第一个合法编号），流跑完、还在包装里的时候查一次能不能发、记一次发过，
  再单独补一张图。没给候选的流式轮次也装上过滤（模型照着以前的对话记录写出来的严格写法擦掉）。
  包不上 / 没有 send_streaming / serve.streaming 关着：退回以前的「这一轮不给」（包不上的每个会话每天说一次）。
- 工具（sticker-11）：send_message_to_user 要发的字里的标记去掉；它往当前会话发了图 → 这一轮不放我们的图，频率上限记一笔。
- 对话记录（sticker-C1）：on_agent_done 里把本轮最后一条 assistant 的标记、占位符擦掉（只删不加），别的消息一个字不动。
- 候选段只走这一轮的临时段（fishkit.temp_part = TextPart(...).mark_as_temp()）：拿不到就这一轮不给，
  不往 req.contexts（两版都会写进聊天记录）、req.system_prompt（破坏提示词缓存）里塞（统一做法一.1）。
- 日志里的群写成「群#xxxx」（host.masker），不打群号。
- QQ 上发成表情包样式（sticker-02，批次 5；只在 aiocqhttp、serve.qq_sticker 开着、modules/qqface 能力检测都过了时）：
  ① 整条回复只剩这张图（加 @、引用、空白字）：图留在结果链里（RespondStage 的空链校验认 Image），给这个事件的 event.send
     包一层（qqface.wrap_send），发的时候才换成表情包样式的段；装了 outputpro 而且它开着「图片外显」时不换（它自己发，让路）。
  ② 回复里有字：图不放进链里，记进事件的 AFTER，字照常发；after_message_sent 里再单独补发这一张（走 ① 的包装）。
     补发之前看：这一条被别的插件停掉了（event.is_stopped）、是报错、要让路 → 不补。补发不再查 blocked()：
     放图那一刻（发送前）已经查过、马上记了发过（中间不 await，keep_strengths #4）—— 再查会被自己刚记的那条挡掉。
     补发没发出去只记日志和计数（today.send_fail），不回滚（从轻）。
  ③ 流式那一轮说完补的那张（after_stream）同样走 ① 的包装。
  serve.qq_sticker 关掉 = 跟以前一样（图换在字的位置、同一条里），给协议端显示不了小表情的人留条退路。
- 让路（sticker-C6，批次 5；serve.yield_images 默认「我让」）：放图之前、单独补发之前各看一次 —— 表情包管理器这一轮也要发图
  （事件上它记的键，core/yields.SIGNALS），或者回复里已经有别人放的图 → 我们这张不放、不记发过，today.yielded +1；
  选「都发」= 照放。模型用别的插件的发图工具（core/yields.IMAGE_TOOLS）往当前会话发过图 → 跟 send_message_to_user 发图一样，这一轮不再放。
- 挑图更准（批次 6）：lib.candidates 带上 gid / scope / heat / expand / floor / want / info —— 口语归一（sticker-05）、
  范围（serve.scope，默认「本群用过的 + 通用的」）+ 本群热度 + 新鲜度（sticker-06 / 21）、「对上」的底线（sticker-C3）、
  要图又对不上时按热度挑（sticker-17）。私聊（serve.private，默认开）：只给通用的图，不带任何群聊片段，冷却和限频按人（sticker-16）。
- 别的插件 / 定时任务让模型回话（sticker-C2）：等待调模型那一步（on_waiting）记下这一轮是不是「插件请求」—— 事件上已经有
  provider_request（别的插件 yield 了 request_llm），或者 fishkit.event_origin 不是真人（cron / plugin_wakeup / background_task /
  subagent / proactive…）；回话请求里再用 event_origin 兜一次（4.30 的 run_turn 只经过 admission 里的等待钩子）。插件请求默认
  不给候选（today.plugin_skipped +1）、不换图，严格写法的标记照样擦掉；serve.plugin_turns 打开才给。读不到这些 → 当真人（跟以前一样）。
- 配置里缺 serve.scope / private / plugin_turns（AstrBot 加载时会按 _conf_schema.json 补上默认值，只有单测、不经 AstrBot 的调用
  才会缺）→ 按老版本的做法（MISSING），老单测一个字不变。
- 每一轮为什么没发（批次 8，sticker-10）：self.turns（core/turnlog，只在内存里，每个群最多 20 轮；键 masker.key、显示「群#xxxx」）。
  回话请求那一步开一行（事件上记着 TURN），每个决策点记一步：群没开 / 私聊关着 / 插件请求 / 流式退回 / 拿不到临时段 / 库是空的 /
  不在范围里 / 对不上 / 到上限 / 给了 N 张（按热度兜底的另记）；模型拿到候选以后：选了第 k 张 / 没选 / 选了但被冷却挡住 /
  让路 / 工具已经发过图 / 报错那条不补 / 被别的插件停下 / 补发失败 / 发了。只记原因、编号、名字，不记群友说的话、不记号码。
  记这一笔出任何错都不影响发图（_turn 兜住）。stream_seen：这次运行里给 send_streaming 包没包上过（体检看）。
复查改的几处：
- 流式的包装改在等待调模型那一步装（on_waiting_stream，main 里排在最后的那个等待钩子）：4.30 的回话请求在 runtime 的后台任务里跑，
  发出去那一步（respond/stage.py:297）取 send_streaming 时它还没开始 —— 在回话请求里再包，包装永远不会被调用（标记原样流进群、不补图）。
  过滤的编号范围等第一块字到了再按候选定（StreamFilter.retarget）。回话请求那一步：等待钩子装上了才给候选；没装上的，这一版回话请求跟
  流水线同步跑（4.29.4，没有 context.agent）就现在补装、照给，不然（4.30）不给。不管给不给，流式那一轮都装着过滤（「开着流式输出时也发」
  关着也装：严格写法照样擦）。兜底：流式那一轮跑完了包装却一次都没被调用（stream_unused）→ 之后流式的轮次不给候选、体检报错，日志说一次。
- 插件请求：AstrBot 自带的「主动回复」、只 @ 不说话时的那句也走 request_llm（builtin_request 认出来）—— 按真人算，照常给。
- 有字的那一轮单独补图之前，看活人感有没有刹车 / 叫停这一轮（core/yields.FAMILY_SIGNALS 的 alive_sent_text）：有就不补。
- 对话记录：on_begin 记下这一轮开始时已经有哪几条，on_done 擦本轮新加的每一条 assistant（4.30 一轮可能有好几条）；没记过 → 只擦最后一条。
- 「/表情包 试」在群里：只点本群范围里的（lib.visible_in），别的群专属的只报个数。
"""

import copy
import time

import astrbot.api.message_components as Comp
from astrbot.api import logger

from .. import fishkit as fk
from ..core import marker as M
from ..core import search as S
from ..core import yields as Y
from ..core.angel import release_angel
from ..core.inject import RECENT_MAX, block, cand_line
from ..core.lib import SCOPES, conv_key
from ..core.stream_filter import StreamFilter
from ..core.turnlog import TurnLog
from . import qqface

try:  # 两版 astrbot.api.event 都有；拿不到（单测底座以外的老版本）→ 流式那一轮补不了图（照样擦标记）
    from astrbot.api.event import MessageChain
except Exception:  # noqa: BLE001
    MessageChain = None

TAG = "[表情包懂你]"
CANDS = "fatfish_sticker_cands"  # 这一轮给模型看的候选 [{id, name}]（按编号排）
PICKS = "fatfish_sticker_picks"  # 模型选中、能发的那张 [id]
DONE = "fatfish_sticker_resp"  # 模型回完那一步处理过了
STREAM = "fatfish_sticker_stream"  # 这一轮给 send_streaming 装过的过滤（装过 = 一个 dict：候选、选中的编号、补发过没有）
TOOL_MEDIA = "fatfish_sticker_tool_media"  # 模型这一轮自己用 send_message_to_user（或别的插件的发图工具）往当前会话发过图
ERRED = "fatfish_sticker_erred"  # 这一轮出错了（role=err / 4.30 的 run_end_reason=error / 报错文案）
AFTER = "fatfish_sticker_after"  # 回复里有字：先发字，after_message_sent 里单独补的那张 {id, path, key, done}
YIELD_MODES = ("yield", "both")  # serve.yield_images：我让 / 都发（也认中文旧写法）
OUTPUTPRO = "astrbot_plugin_outputpro"
ORIGIN = "fatfish_sticker_origin"  # 等待调模型那一步记下的 {"plugin": 是不是插件请求, "why": 为什么}（sticker-C2）
TURN = "fatfish_sticker_turn"  # 这一轮在 turnlog 里的那一行（批次 8，sticker-10）
BEGIN = "fatfish_sticker_begin"  # on_agent_begin 时 run_context.messages 里已经有的那几条（id 的集合，按 id(run_context) 记）：本轮新加的才擦
BEGIN_KEEP = 4  # 同一个事件最多记几个 run_context 的（子代理之类）
# 批次 6 的三个键，配置里缺这一项时用的值（AstrBot 会补上 schema 的默认值；缺 = 单测 / 不经 AstrBot）：跟老版本一样
MISSING = {"scope": "all", "private": False, "plugin_turns": True}
SCOPE_ALIAS = {"本群用过的 + 通用的": "group_plus_common", "所有群共用": "all", "只发本群用过的": "group_only"}
ORIGIN_NAMES = {  # fishkit.event_origin → 日志里怎么说
    "cron": "定时任务",
    "background_task": "后台任务做完唤醒",
    "subagent": "子代理交回结果",
    "plugin_wakeup": "别的插件唤醒（run_turn）",
    "proactive": "别的插件主动发起",
    "ours": "鱼力max 自家插件发起",
    "notice": "QQ 通知",
    "request": "加好友 / 加群请求",
    "self": "机器人自己发的",
}


def _get(o, k, default=None):
    if isinstance(o, dict):
        return o.get(k, default)
    return getattr(o, k, default)


def _set(o, k, v):
    if isinstance(o, dict):
        o[k] = v
    else:
        setattr(o, k, v)


def scrub_message(msg, fn):
    """一条 assistant 消息里的字过 fn（只删不加）→ 改了几处。content 是字符串，或者 TextPart / {"type": "text"} 的列表；
    思考（ThinkPart）、图、工具调用不碰。删空的那一段整段拿掉（不留空的文本块）。
    改完整条一个字都不剩（整条只有标记）→ 一处都不改：空的 assistant 消息有的模型接口不收（空文本块），
    那样这个会话以后每一轮都会报错 —— 宁可留着标记"""
    content = _get(msg, "content")
    if isinstance(content, str):
        new = fn(content)
        if new == content or not new.strip():
            return 0
        _set(msg, "content", new)
        return 1
    if not isinstance(content, list):
        return 0
    texts, plan = [], []
    for part in content:
        if str(_get(part, "type", "") or "") != "text":
            continue
        old = _get(part, "text")
        if not isinstance(old, str):
            continue
        new = fn(old)
        texts.append(new)
        if new != old:
            plan.append((part, new))
    if not plan or not "".join(texts).strip():
        return 0
    drop = []
    for part, new in plan:
        if new.strip():
            _set(part, "text", new)
        else:
            drop.append(part)
    if drop:
        content[:] = [p for p in content if not any(p is d for d in drop)]
    return len(plan)


def tool_sent(result):
    """send_message_to_user 的结果是不是「发出去了」：明确报错 / 没发（4.30 交给调用方、还没发的）→ False；
    认不出（没结果、结构变了）→ True（宁可这一轮少发我们的一张）。结果是 mcp 的 CallToolResult：content 里的 TextContent.text
    （成功 = 「Message sent to session …」：两版 message_tools.py 的 call 末尾）"""
    if result is None:
        return True
    if _get(result, "isError", False) is True:
        return False
    texts = [t for t in (_get(c, "text") for c in (_get(result, "content", None) or [])) if isinstance(t, str)]
    s = " ".join(texts).strip().lower()
    return not (s.startswith("error") or "has not been sent" in s)


def image_tool_sent(result):
    """别的插件的发图工具（core/yields.IMAGE_TOOLS）的结果是不是「发出去了」：明确报错（isError、error 开头、"ok": false、失败）→ False；
    认不出（字符串、结构变了）→ True（宁可这一轮少发我们的一张）"""
    if result is None:
        return True
    if _get(result, "isError", False) is True:
        return False
    if isinstance(result, str):
        texts = [result]
    else:
        texts = [t for t in (_get(c, "text") for c in (_get(result, "content", None) or [])) if isinstance(t, str)]
    s = " ".join(texts).strip().lower().replace(" ", "")
    return not (s.startswith("error") or '"ok":false' in s or "失败" in s or "failed" in s)


def _cfg_get(cfg, path, default=None):
    cur = cfg
    for p in str(path).split("."):
        try:
            cur = cur.get(p) if hasattr(cur, "get") else None
        except Exception:  # noqa: BLE001
            return default
        if cur is None:
            return default
    return cur


def _on(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on", "开")


def builtin_request(event, req, context=None):
    """等待调模型那一步事件上的 provider_request，是不是 AstrBot 自带的功能发起的（按真人算，照常给候选）→
    "active_reply"（群聊上下文感知的「主动回复」：内置星把这条群消息原样当 prompt、带上当前对话 —— 两版
    builtin_stars/astrbot/main.py：4.29.4 :248-262 | 4.30 :267-281；只在 provider_ltm_settings.active_reply.enable 开着时）/
    "empty_mention"（只 @ 机器人不说话、或者只有唤醒词：内置星让模型问一句想聊什么 —— 4.29.4 :41-97 | 4.30 :42-116；
    platform_settings.empty_mention_waiting 和 empty_mention_waiting_need_reply 默认都开）/ ''（别的插件发起的）。
    认法只看事实：开关开着 + 请求的样子跟内置星的一样（带着对话、prompt 就是这条消息 / 这条消息只有一个 @）。读不到就当不是"""
    try:
        conv = getattr(req, "conversation", None)
        if conv is None:
            return ""
        try:
            cfg = context.get_config(umo=fk.umo_of(event)) if context is not None else {}
        except Exception:  # noqa: BLE001
            cfg = {}
        prompt = str(getattr(req, "prompt", "") or "").strip()
        said = str(getattr(event, "message_str", "") or "").strip()
        if fk.group_id_of(event) and prompt and prompt == said and _on(_cfg_get(cfg, "provider_ltm_settings.active_reply.enable"), False):
            return "active_reply"
        ps = _cfg_get(cfg, "platform_settings", {}) or {}
        if not (_on(_cfg_get(ps, "empty_mention_waiting"), True) and _on(_cfg_get(ps, "empty_mention_waiting_need_reply"), True)):
            return ""
        try:
            msgs = list(event.get_messages() or [])
        except Exception:  # noqa: BLE001
            msgs = []
        if len(msgs) != 1:
            return ""
        m = msgs[0]
        if type(m).__name__ == "At" and str(getattr(m, "qq", "") or "") == fk.self_id_of(event):
            return "empty_mention"
        wake = [str(x).strip() for x in (_cfg_get(cfg, "wake_prefix", []) or []) if str(x).strip()]
        if type(m).__name__ == "Plain" and str(getattr(m, "text", "") or "").strip() in wake:
            return "empty_mention"
    except Exception:  # noqa: BLE001
        return ""
    return ""


async def _aclose(gen):
    fn = getattr(gen, "aclose", None)
    if fn is not None:
        try:
            await fn()
        except Exception:  # noqa: BLE001
            pass


class ServeMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.turns = TurnLog(clock=lambda: self.lib.now())  # 每一轮为什么没发（只在内存里；跟库用同一个钟）
        self.stream_seen = {"ok": 0, "fail": 0, "why": "", "called": 0}  # 这次运行里给 send_streaming 包上过几次、没包上几次、包装真被调过几次（体检看）
        self.stream_broken = ""  # 包上了、流式那一轮 AstrBot 却没调我们的包装（原因）：之后流式的轮次先不给候选，体检报错；包装又被调用了就清掉

    # ───────── 每一轮为什么没发（批次 8，sticker-10）─────────
    def _tkey(self, event):
        """turnlog 的键（masker.key：12 个字母，没有号码）和显示（「群#xxxx」/「私聊（人#xxxx）」）"""
        m = self.host.masker
        gid = self._gid(event)
        if gid:
            return m.key("g", gid), m.gid(gid)
        uid = fk.sender_id_of(event)
        return m.key("u", uid), m.where(group_id=None, user_id=uid)

    def turn(self, event, code, text="", **kw):
        """记一步（这一轮还没开过行就先开一行）→ 那一行；出任何错 → None（不影响发图）"""
        try:
            row = event.get_extra(TURN)
            if not isinstance(row, dict):
                key, where = self._tkey(event)
                row = self.turns.begin(key, where)
                event.set_extra(TURN, row)
            return self.turns.step(row, code, text, **kw)
        except Exception:  # noqa: BLE001
            return None

    def turn_more(self, event, code, text="", **kw):
        """后面那几步：这一轮在回话请求那一步开过行才记（指令回复、别的插件发的话不记）"""
        try:
            row = event.get_extra(TURN)
            if isinstance(row, dict):
                return self.turns.step(row, code, text, **kw)
        except Exception:  # noqa: BLE001
            pass
        return None

    def _named(self, eid):
        """一张 → (库里的编号, 名字)"""
        e = self.lib.get(eid) or {}
        return int(e.get("no") or 0), str((e.get("learned") or {}).get("name") or e.get("mface") or "")

    @staticmethod
    def _hold_code(hold):
        """「这一轮不放我们的图」的原因（_hold 的那几句 / 工具发过这段话）→ turnlog 的代码"""
        if "已经用工具发过图" in hold:
            return "tool_media"
        if "用工具发过了" in hold:
            return "said_by_tool"
        return "error"  # 这一轮出错了 / 这一条是报错

    # ───────── 流式那一轮的包装什么时候装（sticker-04 复查：4.30 的回话请求在后台跑）─────────
    def early_wrap_ok(self):
        """等待调模型的钩子在不在（两版都在流水线里、早于发出去那一步：4.29.4 internal.py:226 | 4.30 agent_input.py:431）——
        包装在那里装，AstrBot 取 event.send_streaming 的时候已经是我们的"""
        return bool(getattr(self.host, "has_waiting", True))

    def late_wrap_ok(self):
        """回话请求那一步再装来不来得及：4.29.4 的 on_llm_request 在流水线里同步跑、早于 set_result（internal.py:307 → :398），来得及；
        4.30 的在 runtime 的后台任务里跑（session.run_turn 只是 create_task：agent/runtime.py:445；钩子在 main_agent/builder.py:237），
        发出去那一步（respond/stage.py:297）取 send_streaming 的时候后台任务还没开始 —— 来不及。认法：有 context.agent（4.30 的 AgentService）"""
        return getattr(self.host.context, "agent", None) is None

    def stream_cap(self):
        """给体检：send_streaming 能不能包 → {"ok": True / False / None（还看不出）, "why"}。
        包上了 AstrBot 却没调用（stream_broken）→ False；这一版来不及包（4.30 又没有等待钩子）→ False；
        这次运行里真包过 → 按最近那次；没包过 → 看 QQ 适配器的事件类（已经加载了才看，不 import）：有 send_streaming、设得上"""
        if self.stream_broken:
            return {"ok": False, "why": self.stream_broken}
        if not self.early_wrap_ok() and not self.late_wrap_ok():
            return {"ok": False, "why": "这一版 AstrBot 的回话请求在后台跑、又没有等待调模型的钩子：来不及包"}
        s = self.stream_seen
        if s.get("ok") or s.get("fail"):
            if s.get("last") is False:
                return {"ok": False, "why": s.get("why") or "这次运行里没包上"}
            return {"ok": True, "why": ""}
        cls = qqface.event_class()
        if cls is None:
            return {"ok": None, "why": "QQ 适配器还没加载"}
        ok, why = qqface.patchable(cls, "send_streaming")
        return {"ok": ok, "why": why}

    def conf(self):
        """→ (候选几张, 冷却秒, 每个群最多发几张, 统计窗口秒)"""
        h = self.host
        return (
            h.num("serve", "cands", 4, 1, 8),
            h.num("serve", "cooldown_min", 30, 0, 1440) * 60,
            h.num("serve", "rate_max", 2, 0, 50),
            h.num("serve", "rate_window_min", 10, 1, 1440) * 60,
        )

    # ───────── 批次 6 的三个配置（缺这一项 = MISSING：跟老版本一样）─────────
    def scope(self):
        """serve.scope → SCOPES 之一（也认中文标签）；写了认不出的 → 默认的「本群用过的 + 通用的」（从轻）"""
        sub = self.host.sub("serve")
        if "scope" not in sub:
            return MISSING["scope"]
        v = str(sub.get("scope") or "").strip()
        v = SCOPE_ALIAS.get(v, v.lower())
        return v if v in SCOPES else SCOPES[0]

    def private_on(self):
        """serve.private：私聊里也给候选（只给通用的图）"""
        return self.host.flag("serve", "private", MISSING["private"])

    def plugin_turns_on(self):
        """serve.plugin_turns：别的插件 / 定时任务让模型回话时也给候选"""
        return self.host.flag("serve", "plugin_turns", MISSING["plugin_turns"])

    # ───────── 这一轮是谁发起的（sticker-C2）─────────
    @staticmethod
    def plugin_reason(event, waiting=False, context=None):
        """这一轮是不是「插件请求」→ 原因 / ''（真人）。waiting = 在等待调模型那一步（那时事件上已经有 provider_request 的，
        是插件 yield 了 request_llm：两版 pipeline/process_stage/stage.py 在跑模型之前 set_extra）。
        AstrBot 自带的两个功能也走 request_llm（builtin_request 认：主动回复、只 @ 不说话时的回复）—— 那是机器人自己接群友的话，按真人算。
        别的：fishkit.event_origin 不在 PERSON_ORIGINS 里（定时任务、run_turn 唤醒、后台任务、子代理、别的插件伪造的消息…）。
        读不到（get_extra 抛错、结构变了）→ 当真人（跟以前一样给）"""
        if waiting:
            try:
                req = event.get_extra("provider_request")
            except Exception:  # noqa: BLE001
                return ""
            if req is not None and not builtin_request(event, req, context):
                return "是别的插件让模型回话（request_llm）"
        try:
            o = str(fk.event_origin(event) or "")
        except Exception:  # noqa: BLE001
            return ""
        if o and o not in fk.PERSON_ORIGINS:
            return f"不是群友发起的（{ORIGIN_NAMES.get(o, o)}）"
        return ""

    def on_waiting(self, event):
        """等待调模型（on_waiting_llm_request，排在最前面）：只记下这一轮是谁发起的，不拦 → 记下的 dict"""
        why = self.plugin_reason(event, waiting=True, context=self.host.context)
        mark = {"plugin": bool(why), "why": why}
        fk.set_extra(event, ORIGIN, mark)
        return mark

    def on_waiting_stream(self, event):
        """等待调模型（第二个钩子，排在表情包管理器 99999 后面）：这一轮会走流式 → 现在就给 send_streaming 包一层（early）。
        4.30 的回话请求在后台跑，到那一步再包就晚了：发出去那一步早就把原来的 send_streaming 取走了（sticker-04 复查）。
        排得晚 = 包在别的插件（表情包管理器在它自己的等待钩子里包）外面：流先过我们的过滤，标记在它「过滤所有标签」之前就换掉。
        候选要等回话请求那一步才定，包装里的过滤等第一块字到了再按候选定编号范围 → 这一轮的状态 dict / None（不是流式 / 包不上）"""
        if not self.streaming(event):
            return None
        return self.wrap_stream(event, early=True)

    def plugin_turn(self, event):
        """回话请求那一步：这一轮是不是插件请求 → 原因 / ''。先看等待那一步记的，再用 event_origin 兜一次
        （4.30 的 run_turn 只经过 admission 里的等待钩子；4.29.4 的定时任务两步都不经过、本来就不给）"""
        mark = fk.get_extra(event, ORIGIN, None)
        if isinstance(mark, dict) and mark.get("plugin"):
            return str(mark.get("why") or "是别的插件让模型回话")
        return self.plugin_reason(event, waiting=False)

    @staticmethod
    def _gid(event):
        try:
            return str(event.get_group_id() or "")
        except Exception:
            return ""

    def key(self, event):
        """冷却、频率按群记（会话隔离时 unified_msg_origin 是「发送者_群号」）；私聊按人"""
        try:
            plat = str(event.get_platform_id() or "")
        except Exception:
            plat = ""
        return conv_key(str(event.unified_msg_origin), self._gid(event), plat)

    def _where(self, event):
        """日志里的「群#xxxx」/「私聊（人#xxxx）」"""
        try:
            return self.host.masker.where(self.key(event))
        except Exception:
            return "?"

    def streaming(self, event):
        """这一轮 AstrBot 会不会流式输出（fishkit.turn_streaming：这一轮的 enable_streaming → 会话配置 →
        平台不支持流式又选了「关掉」就不算）"""
        return fk.turn_streaming(self.host.context, event)

    @staticmethod
    def _lz(cands):
        """近似写法认不认（给过候选才认；编号范围 = 候选几张）→ marker 的 loose / n"""
        n = len(cands or [])
        return {"loose": n > 0, "n": n}

    # ───────── QQ 表情包样式 / 让路（sticker-02 / C6）─────────
    def qq_ready(self, event):
        """这一轮能不能发成 QQ 表情包样式：serve.qq_sticker 开着、平台是 aiocqhttp、组件建得出来、适配器是核对过的那种"""
        if not self.host.flag("serve", "qq_sticker", True):
            return False
        if fk.platform_name(event) != "aiocqhttp":
            return False
        return qqface.known(event)

    def yield_mode(self):
        """serve.yield_images → yield（我让，默认）/ both（都发）；中文「都发」也认，认不出当「我让」"""
        v = str(self.host.sub("serve").get("yield_images", "yield") or "").strip().lower()
        return "both" if v in ("both", "都发") else "yield"

    def _t2i_on(self, event):
        """这一条会不会被 AstrBot 文转图（整条换成一张渲染出来的图）：结果上的 use_t2i_ → 会话配置的 t2i；读不到当会"""
        try:
            v = getattr(event.get_result(), "use_t2i_", None)
        except Exception:  # noqa: BLE001
            v = None
        if v is not None:
            return bool(v)
        try:
            cfg = self.host.context.get_config(umo=fk.umo_of(event))
        except Exception:  # noqa: BLE001
            return True
        return bool((cfg or {}).get("t2i")) if hasattr(cfg, "get") else True

    def yield_reason(self, event, chain=None, at_send=False):
        """这一轮该不该让路（我们这张不放）→ 原因 / ''。「都发」→ 一律 ''。
        - 让路表里的插件在事件上记了「这一轮也要发图」（core/yields.SIGNALS，duck typing；读不到 = 它不发）
        - 回复里已经有别人放的图（不算我们自己标过的那张）。单独补发那一步看的是已经发出去的那条：AstrBot 文转图开着时
          那张多半是字转出来的，不看"""
        if self.yield_mode() == "both":
            return ""
        pid, _k = Y.signal_hit(lambda k: event.get_extra(k))
        if pid:
            if pid == "meme_manager":
                return "让给表情包管理器（它这一轮也要发图）"
            return f"让给{(Y.by_id(pid) or {}).get('label', pid)}（它这一轮也要发图）"
        if chain and not (at_send and self._t2i_on(event)):
            ours = {id(img) for img, _p in (event.get_extra(qqface.OURS) or ())}
            if any(isinstance(c, Comp.Image) and id(c) not in ours for c in chain):
                return "让给表情包管理器 / 别的插件（回复里已经有一张图）"
        return ""

    def _yielded(self, event, why, name=""):
        logger.info(f"{TAG} {self._where(event)} 这一轮不放表情包" + (f"「{name}」" if name else "") + f"：{why}")
        self.lib.today()["yielded"] += 1
        self.host.save()
        self.turn_more(event, "yielded", (f"「{name}」" if name else "") + why)

    def outputpro_takes(self):
        """装了 outputpro、而且它开着「图片外显」（只有一张图的那条它自己发、再清空）→ True（只剩表情包的那一轮我们不换样式）。
        它的配置读得到、启用的步骤里没有 summary → False（它不碰，照常换）；读不到 → 当它开着（让路）"""
        if "outputpro" not in self.host.yields_now():
            return False
        try:
            md = self.host.context.get_registered_star(OUTPUTPRO)
            steps = ((getattr(md, "config", None) or {}).get("pipeline") or {}).get("steps")
        except Exception:  # noqa: BLE001
            steps = None
        if isinstance(steps, list) and not any(str(s).strip().lower().startswith("summary") for s in steps):
            return False
        return True

    def _wrap_err(self, e):
        self.host.warn_once("qq_send", f"换成表情包样式出错（这一张照普通图发）：{e!r}"[:200], 300)

    def _qq_place(self, event, chain, img, path, pick, key):
        """图已经放进 chain 了（老样子）→ (这一条最后发什么, 日志里加的一句)。
        不是 QQ / 关了 / 能力检测没过：原样（图在字的位置）；只剩这张图：留在链里，发的时候换样式；有字：图拿出来，after_message_sent 补"""
        if not self.qq_ready(event):
            return chain, ""
        others = [c for c in chain if c is not img]
        if qqface.extra_only(others):
            if self.outputpro_takes():
                return chain, "（只剩表情包：交给 outputpro 的图片外显发，不换样式）"
            qqface.mark(event, img, path)
            return chain, ("（表情包样式）" if qqface.wrap_send(event, self._wrap_err) else "")
        if not getattr(self.host, "after_sent_ok", False):
            return chain, ""  # 这一版 AstrBot 没有 after_message_sent：老样子（图在字里）
        event.set_extra(AFTER, {"id": pick, "path": str(path), "key": key, "done": False})
        return others, "（先发字，再单独补一张）"

    async def send_image(self, event, path):
        """单独发一张（补发、流式说完补的那张）：能发成表情包样式就标上、装好 send 的包装，再 event.send → 发出去了没有。
        发不出去：记日志和 today.send_fail，不回滚发过的记录（从轻）"""
        if MessageChain is None:
            self.host.warn_once("no_chain", "这一版 AstrBot 拿不到 MessageChain：单独补发的那张发不了", 86400)
            self.turn_more(event, "send_fail", "这一版 AstrBot 拿不到 MessageChain：补发不了")
            return False
        img = self._image(path)
        if self.qq_ready(event):
            qqface.mark(event, img, path)
            qqface.wrap_send(event, self._wrap_err)
        try:
            await event.send(MessageChain(chain=[img]))
            return True
        except Exception as e:  # noqa: BLE001
            self.lib.today()["send_fail"] += 1
            self.host.save()
            self.host.warn_once("resend", f"单独补发表情包没发出去（算发过了，不重发）：{e!r}"[:200], 300)
            self.turn_more(event, "send_fail", f"补发没发出去（{type(e).__name__}；算发过了，不重发）")
            return False

    async def after_sent(self, event):
        """after_message_sent：有字的那一轮（on_deco 记进 AFTER 的）单独补发那一张 → 发了没有。一轮只补一次。
        不补：这一条被别的插件停掉了、是报错 / 这一轮出错了 / 模型用工具发过图、要让路。不再查 blocked()（见文件头）"""
        job = event.get_extra(AFTER)
        if not isinstance(job, dict) or job.get("done"):
            return False
        job["done"] = True
        e = self.lib.get(job.get("id")) or {}
        name = (e.get("learned") or {}).get("name", "")
        try:
            stopped = bool(event.is_stopped())
        except Exception:  # noqa: BLE001
            stopped = False
        if stopped:
            logger.info(f"{TAG} 这一条被别的插件停下了：表情包「{name}」不补发")
            self.turn_more(event, "stopped", f"「{name}」不补发：这一条被别的插件停下了")
            return False
        braked = Y.family_braked(lambda k: fk.get_extra(event, k, None))
        if braked:  # 活人感刹车 / 叫停了这一轮（群友撤回、说「算了 / 别说了」）：字被它拦下了，不再单独甩一张（发过的记录不回滚，从轻）
            logger.info(f"{TAG} {self._where(event)} 表情包「{name}」不补发：{braked}")
            self.turn_more(event, "braked", f"「{name}」不补发：{braked}")
            return False
        hold = self._hold(event)
        if hold:
            logger.info(f"{TAG} 表情包「{name}」不补发：{hold}")
            self.turn_more(event, self._hold_code(hold), f"「{name}」不补发：{hold}")
            return False
        try:
            res = event.get_result()
        except Exception:  # noqa: BLE001
            res = None
        why = self.yield_reason(event, getattr(res, "chain", None), at_send=True)
        if why:
            self._yielded(event, why, name)
            return False
        return await self.send_image(event, job.get("path"))

    # ───────── 给 ─────────
    def on_req(self, event, req):
        """回话请求：给候选。流式的那一轮（sticker-04）：send_streaming 的包装一般在等待调模型那一步就装好了（early）；
        没装上（等待钩子没来 / 被挡在前面 / 4.30 run_turn 唤醒）→ 这里补装，过滤照样擦严格写法 —— 但只有这一版的回话请求
        跟流水线同步跑（4.29.4：late_wrap_ok）才来得及，不然（4.30）不给候选（记「流式包不上」）。
        「开着流式输出时也发」关着、包装没被调用过（stream_broken）：照样装过滤（只擦严格写法、不补图），不给候选"""
        event.set_extra(CANDS, [])
        st = None
        if self.streaming(event):
            st = event.get_extra(STREAM)
            early = isinstance(st, dict) and bool(st.get("early"))
            if not isinstance(st, dict):
                st = self.wrap_stream(event)  # 现在补装（只擦标记的退路；4.29.4 上照样能补图）
            if not self.host.flag("serve", "streaming", True):
                logger.debug(f"{TAG} {self._where(event)} 这一轮是流式输出、「开着流式输出时也发」关着：不给候选（严格写法照样擦掉）")
                self.turn(event, "stream_off", "这一轮是流式输出，「开着流式输出时也发」关着：不给候选")
                return
            why = ""
            if st is None:
                why = "这一版 AstrBot 的事件上包不上 send_streaming"
            elif not early and not self.late_wrap_ok():
                why = "等待调模型那一步没装上 send_streaming 的包装（这一版 AstrBot 的回话请求在后台跑，到这一步再装来不及）"
            elif self.stream_broken:
                why = self.stream_broken
            if why:
                w = self._where(event)
                self.host.warn_once(f"nowrap|{w}", f"{w} 这一轮是流式输出，{why}：先不给表情包候选（每个会话每天说一次）", 86400)
                self.turn(event, "stream_nowrap", f"这一轮是流式输出，{why}：不给候选")
                return
        cands = self._offer(event, req)
        if st is not None:
            st["cands"] = list(cands)  # 跟事件上的 CANDS 一致（同一个事件又来一次回话请求、这次没给：流里就只认严格写法、不补图）

    def _offer(self, event, req):
        """挑候选、加进这一轮的临时段 → 这一轮的候选（没给 = []）。
        群里：群在名单里才给（批次 7：host.serve_on —— basic.groups 是外边界，serve.groups 空 = 跟它一样，两边都填取交集）；
        私聊：serve.private 开着才给（只给通用的图、不带任何群聊片段，冷却和限频按人 —— conv_key）。
        插件请求（plugin_turn）：serve.plugin_turns 关着就不给（today.plugin_skipped +1，一轮只算一次）"""
        if not self.host.on():
            self.turn(event, "off")
            return []
        gid = self._gid(event)
        private = not gid
        if private:
            if not self.private_on():
                self.turn(event, "private_off")
                return []
        elif not self.host.serve_on(gid):
            self.turn(event, "group_off")
            return []
        hold = self.paused(event)  # 面板「这一阵」：先别发表情包（只停挑图、发图；回话照常，模型硬写的标记照样擦）
        if hold:
            logger.debug(f"{TAG} {self._where(event)} {hold}：这一轮不给候选")
            self.turn(event, "paused", f"{hold}：这一轮不给候选")
            return []
        parts = getattr(req, "extra_user_content_parts", None)
        if not isinstance(parts, list):
            self.turn(event, "no_temp", "这一轮的请求里没有放临时段的地方（extra_user_content_parts）：不给候选")
            return []
        turn = self.plugin_turn(event)
        if turn and not self.plugin_turns_on():
            if fk.once(event, "fatfish_sticker_plugin_skip"):
                self.lib.today()["plugin_skipped"] += 1
                self.host.save()
                logger.debug(f"{TAG} {self._where(event)} 这一轮{turn}：不给表情包候选（「别的插件让模型回话时也给」关着）")
            self.turn(event, "plugin", f"这一轮{turn}：不给候选（「别的插件让模型回话时也给候选」关着）")
            return []
        key, now = self.key(event), time.time()
        k, cool, rmax, win = self.conf()
        said = str(getattr(event, "message_str", "") or "")
        scope = self.scope()
        info = {}
        recent = () if private else self.host.collect.recent(gid, now)  # 私聊：只看他这句（不拿任何群里的聊天当查询词）
        drop = self.host.collect.bot_names()
        ids, why = self.lib.candidates(
            key,
            said,
            recent,
            k=k,
            cooldown=cool,
            rate_max=rmax,
            window=win,
            drop=drop,
            exists=self.host.has_file,
            t=now,
            gid=gid,
            scope=scope,
            private=private,
            heat=True,
            expand=True,
            floor=True,
            want=S.wants_sticker(said),
            info=info,
        )
        if not ids:
            if why == "rate":
                logger.debug(f"{TAG} {self._where(event)} 最近 {win // 60} 分钟已经发了 {rmax} 张：这一轮不给候选")
                self.turn(event, "rate", f"最近 {win // 60} 分钟已经发了 {rmax} 张：这一轮不给候选")
            elif why == "empty":
                self.turn(event, "empty", "库里还没有能发的（认好了、存着原图、没禁的）")
            elif why == "scope":
                self.turn(event, "scope", "私聊里只给通用的图，库里没有" if private else "能发的都只在别的群用过（「表情包在哪些群能发」）")
            else:
                if info.get("dropped"):
                    logger.debug(f"{TAG} {self._where(event)} 对上的 {info['dropped']} 张都没过「对上」的底线：这一轮不给候选")
                self._turn_nomatch(event, key, said, recent, drop, cool, now, gid, scope, private, info)
            return []
        rows, cands, kinds = [], [], set()
        hits = info.get("hits") or {}
        for i, eid in enumerate(ids, 1):
            L = (self.lib.get(eid) or {}).get("learned") or {}
            loc = {} if private else self.lib.local(eid, gid)  # 私聊：不带任何群里的聊天片段
            rows.append(cand_line(i, L, loc, where=self.lib.where_info(eid, gid, scope, private), hit=hits.get(eid)))
            cands.append({"id": eid, "name": L.get("name") or ""})
            kinds.add(self.lib.kind_of(eid))  # 第一行照实写这一轮的候选都是什么图（群里真人发过的 / 导入的 / 管理员收的）
        text = block(
            rows,
            self.lib.sent_count(key, win, now, media=False),
            win // 60,
            self.lib.last_sent(key, now, media=False),
            recent=self.recent(key, now),
            how=info.get("how"),
            where="private" if private else None,
            kinds=kinds,
        )
        part = fk.temp_part(text)
        if part is None:  # 拿不到本轮临时段：这一轮不给（不退回去改 contexts / system_prompt）
            self.host.warn_once("temp_part", "这一版 AstrBot 拿不到「只给这一轮」的临时段（TextPart）：先不给表情包候选", 86400)
            self.turn(event, "no_temp", "这一版 AstrBot 拿不到本轮临时段（TextPart）：不给候选")
            return []
        parts.append(part)
        event.set_extra(CANDS, cands)
        self.lib.today(now)["offered"] += 1
        self.host.save()
        how = str(info.get("how") or "match")
        names = "、".join(f"#{self._named(c['id'])[0] or '-'}「{c['name']}」" for c in cands)
        if how in ("hot", "hot_all"):
            self.turn(event, "hot", f"要图、跟聊天对不上：按{'这个群' if how == 'hot' else '大家'}发得多的给了 {len(cands)} 张：{names}", n=len(cands))
        else:
            self.turn(event, "offered", f"给了 {len(cands)} 张：{names}", n=len(cands))
        return cands

    def _turn_nomatch(self, event, key, said, recent, drop, cool, now, gid, scope, private, info):
        """对不上的那一轮记清楚：对得上的其实有、只是被挡掉了（冷却 / 本群禁了 / 范围 / 没原图）→ held；都没过门槛 / 一个都没对上 → nomatch"""
        try:
            hb = self.lib.held_back(key, said, recent, cooldown=cool, drop=drop, exists=self.host.has_file, t=now,
                                    gid=gid, scope=scope, private=private, expand=True, floor=True)
        except Exception:  # noqa: BLE001
            hb = {}
        names = (("cool", "在冷却中"), ("off", "本群禁了"), ("scope", "不在这个群的范围里"), ("nofile", "原图没了"))
        bits = [f"{hb[k]} 张{say}" for k, say in names if hb.get(k)]
        if bits:
            self.turn(event, "held", "对得上的被挡掉了：" + "、".join(bits))
        elif info.get("dropped"):
            self.turn(event, "nomatch", f"对上的 {info['dropped']} 张都没过「对上」的门槛")
        else:
            self.turn(event, "nomatch", "这几句话跟库里能给的一张都对不上")

    def explain(self, event, said):
        """「/表情包 试 <一句话>」（批次 8，sticker-10）：按这个群现在的冷却、限频、范围、最近的聊天，用跟 _offer 一样的参数跑
        lib.explain —— 不调模型、不发图、不记账、不改库 → explain 的结果 + {"where", "private", "gate"（这一轮根本不会给的原因）,
        "k", "cooldown_min", "window_min", "recent_n"（拿了最近几句聊天）}"""
        gid = self._gid(event)
        private = not gid
        key, now = self.key(event), time.time()
        k, cool, rmax, win = self.conf()
        gate = ""
        if not self.host.on():
            gate = f"「开启 鱼力max · 表情包懂你」关着：哪儿都不给候选（打开：{self.host.where('plugin:basic.enabled')}）"
        elif private and not self.private_on():
            gate = "「私聊里也发」关着：私聊不给候选"
        elif not private and not self.host.serve_on(gid):
            gate = "这个群不在「只在这些群里开 / 发」的名单里：不给候选"
        elif self.paused(event):
            gate = self.paused(event) + "：不给候选（面板「这一阵」里能撤销）"
        elif not self.host.flag("serve", "streaming", True) and self._streams(event):
            # 这个群会走流式、「开着流式输出时也发」又关着：真聊天时一张都不给（以前「试」不看这一关，回「会给 N 张」；排查表 38）
            gate = "这里会走流式输出、「开着流式输出时也发」关着：不给候选"
        recent = () if private else self.host.collect.recent(gid, now)
        scope = self.scope()
        res = self.lib.explain(key, said, recent, k=k, cooldown=cool, rate_max=rmax, window=win, drop=self.host.collect.bot_names(),
                               exists=self.host.has_file, t=now, gid=gid, scope=scope, private=private,
                               heat=True, expand=True, floor=True, want=S.wants_sticker(said))
        hidden = 0
        if not private:  # 群里：只点本群范围里的（统一做法一.2：跨群的明细只在私聊回给 AstrBot 管理员）；别的群专属的只报个数
            keep, counts = [], {}
            for r in res.get("rows") or []:
                if r.get("code") in ("give", "rate") or self.lib.visible_in(r.get("id"), gid, key, scope):
                    keep.append(r)
                    counts[r["code"]] = counts.get(r["code"], 0) + 1
                else:
                    hidden += 1
            res["rows"], res["counts"] = keep, counts
        res.update(where=self._where(event), private=private, gate=gate, k=k, cooldown_min=cool // 60, window_min=win // 60,
                   recent_n=len(recent), hidden=hidden)
        return res

    def recent(self, key, now=None):
        """这个群最近发过的 1~3 张 → [(名字, 「时:分」（AstrBot 的时区）, 几秒前)]（给候选段写事实；sticker-C1）"""
        now = time.time() if now is None else float(now)
        out = []
        for eid, ts in self.lib.recent_sent(key, RECENT_MAX, now):
            name = ((self.lib.get(eid) or {}).get("learned") or {}).get("name") or ""
            try:
                hm = self.host.clock.hm(ts)
            except Exception:
                hm = ""
            out.append((name, hm, now - ts))
        return out

    def blocked(self, eid, key, event=None):
        """这张现在能不能发到这个群：不能 → 原因。给了 event 再看面板「这一阵」有没有「先别发表情包」（模型回完到放图之间刚设的也拦）"""
        _k, cool, rmax, win = self.conf()
        why = self.paused(event) if event is not None else ""
        why = why or self.lib.blocked(eid, key, cool, rmax, win)
        if not why and not self.host.has_file(self.lib.get(eid)):
            why = "图没了"
        return why

    def _streams(self, event):
        """「/表情包 试」用：这里会不会走流式（读不出 → 当不会：跟以前一样）"""
        try:
            return bool(self.streaming(event))
        except Exception:  # noqa: BLE001
            return False

    def paused(self, event):
        """面板「这一阵」设了「先别发表情包」（这个群 / 所有群；私聊 = 私聊那一条）→ 原因（「面板设了先别发表情包（到 16:00）」）/ ''"""
        try:
            return self.host.hold_why("nosend", self._gid(event))
        except Exception:  # noqa: BLE001  读不出：当没有
            return ""

    def _pick(self, event, idx, cands):
        c = cands[idx - 1] if 0 < idx <= len(cands) else None
        if not c:
            return None
        why = self.blocked(c["id"], self.key(event), event)
        no, name = self._named(c["id"])
        if why:
            logger.info(f"{TAG} 模型选了「{c.get('name')}」，没发：{why}")
            self.turn_more(event, "blocked", f"选了第 {idx} 张 #{no or '-'}「{name}」，没发：{why}", no=no, name=name)
            return None
        self.turn_more(event, "picked", f"选了第 {idx} 张 #{no or '-'}「{name}」", no=no, name=name)
        return c["id"]

    def _hold(self, event):
        """这一轮不放我们的图的原因（'' = 能放）"""
        if event.get_extra(ERRED):
            return "这一轮出错了"
        if event.get_extra(TOOL_MEDIA):
            return "模型这一轮已经用工具发过图了"
        if fk.error_reply_reason(event):
            return "这一条是报错"
        return ""

    @staticmethod
    def _resp_error(event, resp, text):
        """模型回完那一步交来的是报错（role=err、AstrBot 的报错文案、人格自定义的报错）"""
        return str(getattr(resp, "role", "") or "") == "err" or bool(fk.error_reply_reason(event, text))

    @staticmethod
    def _image(path):
        """放进消息链的那张图：普通 Image（表情包样式是发的时候在 event.send 的包装里换的，见 modules/qqface）"""
        return Comp.Image.fromFileSystem(str(path))

    # ───────── 模型回完：标记 → 占位符 ─────────
    def on_resp(self, event, resp):
        event.set_extra(PICKS, [])  # 4.30 一轮可能来好几次：只认最后一次
        event.set_extra(DONE, False)
        text = getattr(resp, "completion_text", "") or ""
        err = self._resp_error(event, resp, text)
        if err:
            event.set_extra(ERRED, True)  # 流式那一轮也记：流跑完以后不补图
        st = event.get_extra(STREAM)
        if isinstance(st, dict) and (st.get("streams") or self.streaming(event)):
            return  # 流式：字边生成边发，过滤装在 send_streaming 上，这里改了也来不及（等待钩子装了、最后没走流式的：照常认）
        cands = event.get_extra(CANDS) or []
        lz = self._lz(cands)
        if not text or not M.has_marker(text, **lz):
            if cands:  # 给了候选（没给的那一轮，原因回话请求那一步记过了）
                self.turn_more(event, "error" if err else "none", "这一条是报错：不补图" if err else "模型没写表情包标记")
            return  # 没有我们的标记：一个字都不动
        if err:  # 报错：不选、不发图，只擦标记
            resp.completion_text = M.strip_all(text, **lz)
            event.set_extra(DONE, True)
            if cands:
                self.turn_more(event, "error", "这一条是报错：标记擦掉、不补图")
            return
        new, picks = M.resolve(text, len(cands), limit=1, loose=lz["loose"])
        if cands and not picks:
            self.turn_more(event, "none", "模型写的编号不在这一轮的候选里：去掉了")
        got = [x for x in (self._pick(event, p, cands) for p in picks) if x]
        if picks and not got:
            new = M.strip_all(new, **lz)
        event.set_extra(PICKS, got)
        event.set_extra(DONE, True)
        resp.completion_text = new
        if not new.strip():
            # 整条只有发不了的标记：这一轮什么都不发（先替天使之心把这一轮记成结束）
            release_angel(self.host.context, event, "回复里只有发不了的表情包标记")
            self.lib.today()["dropped"] += 1

    # ───────── 发送前：占位符 → 图 ─────────
    def on_deco(self, event):
        res = event.get_result()
        if res is None or not res.chain:
            return
        kind = str(getattr(getattr(res, "result_content_type", None), "name", "") or "")
        if kind == "STREAMING_FINISH":
            self.stream_unused(event)  # 兜底：包装装了、AstrBot 这一轮却没调它
        picks = list(event.get_extra(PICKS) or [])
        cands = event.get_extra(CANDS) or []
        lz = self._lz(cands)
        plains = [c for c in res.chain if isinstance(c, Comp.Plain)]
        if not picks and not any(M.has_marker(c.text, **lz) for c in plains):
            return
        if kind.startswith("STREAMING"):
            # 流式输出：字早就边生成边发出去了，这条结果不会再发 —— 不放图、不记发过（只把标记 / 占位符擦掉；图在 send_streaming 的包装里补）
            for c in plains:
                c.text = M.strip_all(c.text, **lz)
            return
        llm = bool(getattr(res, "is_llm_result", lambda: False)())
        if not llm and not picks:
            return  # 指令回复、别的插件发的话：不动
        hold = self._hold(event)
        pick = None if hold else (picks[0] if picks else None)
        if not event.get_extra(DONE):
            # 兜底：模型回完那一步没处理到（别的插件直接换了结果这种）→ 在这里认
            for c in plains:
                t2, p2 = M.resolve(c.text, len(cands), limit=0 if (pick or hold) else 1, loose=lz["loose"])
                if p2:
                    pick = self._pick(event, p2[0], cands)
                    if not pick:
                        t2 = M.strip_all(t2, **lz)
                c.text = t2
        if pick and not hold and self._said_by_tool(event, res.chain, lz):
            hold = "这段话模型已经用工具发过了（AstrBot 会跳过这条重复的；放了图它就不跳了）"
        if hold and (pick or picks):
            logger.info(f"{TAG} 这一轮不放表情包：{hold}")
            self.turn_more(event, self._hold_code(hold), f"这一轮不放表情包：{hold}")
            pick = None
        if pick:
            y = self.yield_reason(event, res.chain)  # sticker-C6：别的插件这一条也发图 → 我们这张不放、不记发过
            if y:
                self._yielded(event, y, ((self.lib.get(pick) or {}).get("learned") or {}).get("name", ""))
                pick = None
        key = self.key(event)
        path = None
        if pick:
            why = self.blocked(pick, key, event)  # 放图之前紧挨着再查一次（模型回完到现在，同一个群可能已经发了一张 / 面板刚设了先别发）
            if why:
                logger.info(f"{TAG} 放图之前又查了一次，这张不发了：{why}")
                no, name = self._named(pick)
                self.turn_more(event, "blocked", f"#{no or '-'}「{name}」放图之前又查了一次，没发：{why}", no=no, name=name)
            else:
                path = self.host.file_path(self.lib.get(pick))
        chain, img = [], None
        for comp in res.chain:
            if not isinstance(comp, Comp.Plain) or not M.has_marker(comp.text, **lz):
                chain.append(comp)
                continue
            for part in M.split(comp.text if path is not None else M.strip_all(comp.text, **lz)):
                if isinstance(part, int):
                    if path is not None and img is None:
                        img = self._image(path)
                        chain.append(img)
                else:
                    part = M.strip_all(part, **lz)
                    if part:
                        chain.append(Comp.Plain(part))
        if path is not None and img is None and llm:
            img = self._image(path)  # 占位符被别的插件弄丢了：图放在最后
            chain.append(img)
        how = ""
        if img is not None:
            chain, how = self._qq_place(event, chain, img, path, pick, key)  # QQ 表情包样式：只剩图 → 发的时候换；有字 → 先发字再补
        res.chain = chain
        if img is not None:
            # 图真放进消息链（或者记好了马上单独补发）才记（冷却、上限、统计）；跟上面那次查之间没有 await，不会被别的回复插进来
            where = self.host.masker.where(key)  # 「群#xxxx」：动态记录、日志里都不写群号
            self.lib.note_sent(pick, key, where=where)
            e = self.lib.get(pick) or {}
            logger.info(f"{TAG} 发表情包 #{e.get('no') or '-'}「{(e.get('learned') or {}).get('name', '')}」→ {where}{how}")
            self.host.save()
            no, name = self._named(pick)
            self.turn_more(event, "sent", f"发了 #{no or '-'}「{name}」{how}", no=no, name=name)
        if not chain:
            release_angel(self.host.context, event, "回复里只有发不了的表情包标记")

    @staticmethod
    def _said_by_tool(event, chain, lz):
        """这条（擦掉标记以后）的字，send_message_to_user 这一轮已经往当前会话发过了（AstrBot 记在
        _send_message_to_user_current_session_plain_texts：两版 respond/stage.py:213-235 全是字的时候就跳过这条）"""
        sent = [s.strip() for s in fk.tool_sent_texts(event)]
        if not sent:
            return False
        texts = []
        for c in chain:
            if isinstance(c, Comp.Plain):
                t = M.strip_all(c.text, **lz) if M.has_marker(c.text, **lz) else c.text
                if t:
                    texts.append(t)
        s = " ".join(texts).strip()
        return bool(s) and s in sent

    # ───────── 流式：给 send_streaming 包一层（sticker-04）─────────
    def wrap_stream(self, event, early=False):
        """给这个事件的 send_streaming 包一层 → 这一轮的状态 dict / None（包不上：没有 send_streaming、设不上）。
        实例级、幂等：事件上记一笔 STREAM，第二次直接用那一笔，不会包两层。early = 在等待调模型那一步装的（两版都来得及，见 on_waiting_stream）；
        表情包管理器在它的等待钩子（99999）先包，我们排得更晚，包在它外面：流先过我们的过滤、再交给它 / 平台。
        过滤的编号范围等第一块字到了再按 st["cands"] 定（StreamFilter.retarget）：4.30 的候选要等后台的回话请求才填，模型出第一个字之前一定填好了。
        原来的 send_streaming 跑完（平台把字都发了）、还在包装里的时候补发那一张：AstrBot 流式那一支发完就 return，
        不会再来 after_message_sent（两版 pipeline/respond/stage.py:241-309，对比 4.29.4 :406 | 4.30 :408）"""
        st = event.get_extra(STREAM)
        if isinstance(st, dict):
            return st
        orig = getattr(event, "send_streaming", None)
        if not callable(orig):
            self._stream_seen(False, "事件上没有 send_streaming")
            return None
        st = {"cands": [], "picks": [], "removed": 0, "streams": 0, "sent": False, "early": bool(early)}
        serve = self

        async def send_streaming(generator, *args, **kwargs):
            st["streams"] += 1
            serve._stream_called()
            sf = StreamFilter(n=len(st["cands"]))
            gen = serve.filter_stream(generator, sf, prime=lambda: sf.retarget(len(st["cands"])))
            try:
                r = await orig(gen, *args, **kwargs)
            finally:
                await _aclose(gen)
                serve._merge(st, sf)
            await serve.after_stream(event, st)
            return r

        send_streaming.fatfish_sticker = True  # 排查时认得出是我们包的
        try:
            event.send_streaming = send_streaming
        except Exception as e:  # noqa: BLE001  设不上（只读属性之类）：这一轮退回「不给」
            self._stream_seen(False, f"send_streaming 设不上（{type(e).__name__}）")
            return None
        if getattr(event, "send_streaming", None) is not send_streaming:
            self._stream_seen(False, "send_streaming 设了没生效")
            return None
        event.set_extra(STREAM, st)
        self._stream_seen(True)
        return st

    def _stream_seen(self, ok, why=""):
        """这次运行里给 send_streaming 包上 / 没包上（体检「send_streaming 包装」那一项按最近这次报）"""
        s = self.stream_seen
        s["ok" if ok else "fail"] = int(s.get("ok" if ok else "fail") or 0) + 1
        s["last"] = bool(ok)
        if not ok:
            s["why"] = why

    def _stream_called(self):
        """包装真被 AstrBot 调用了：记一次；以前判过「包上了却没调用」的，这就算好了（之后流式的轮次照常给候选）"""
        s = self.stream_seen
        s["called"] = int(s.get("called") or 0) + 1
        if self.stream_broken:
            self.stream_broken = ""
            logger.info(f"{TAG} 流式那一轮的 send_streaming 包装又被调用了：之后流式的轮次照常给表情包候选")

    def stream_unused(self, event):
        """兜底（sticker-04 复查）：流式那一轮跑完了（STREAMING_FINISH 那次发送前 / on_agent_done），我们装了包装、AstrBot 却一次都没调它
        —— 发出去那一步拿的是别的 send_streaming（这一版取得比我们装得早、别的插件在后面又换了）：标记会原样流进群、也补不了图。
        记下来（stream_broken：之后流式的轮次不给候选、体检报错），日志说一次 → 判了没有"""
        st = event.get_extra(STREAM)
        if not isinstance(st, dict) or st.get("streams") or st.get("checked"):
            return False
        if fk.result_kind(event) not in ("streaming", "stream_finish"):
            return False
        st["checked"] = True
        why = "包上了 send_streaming，可流式那一轮 AstrBot 没调用这个包装"
        self._stream_seen(False, why)
        self.stream_broken = why
        self.host.warn_once("stream_unused", f"{self._where(event)} {why}：字里的标记来不及擦、也补不了图 —— 之后流式的轮次先不给候选"
                                             f"（发「/表情包 体检」看；关掉 AstrBot 的「流式输出」最稳：{self.host.where('astrbot:provider_settings.streaming_response')}）",
                            86400)
        if st.get("cands"):
            self.turn_more(event, "stream_nowrap", f"{why}：这一轮的标记可能原样发出去了")
        return True

    @staticmethod
    def _merge(st, sf):
        for i in sf.picks:
            if not st["picks"]:
                st["picks"].append(i)
        st["removed"] += sf.removed

    @staticmethod
    def _text_kind(chunk):
        """这一块是不是字（type 是空的 / text，chain 是列表）；分段信号 break、思考 reasoning、工具状态这些不是"""
        return getattr(chunk, "type", None) in (None, "", "text") and isinstance(getattr(chunk, "chain", None), list)

    @staticmethod
    def _text_chunk(base, text):
        """扣着的字放出去时用的一块：照着流里上一块字的样子（类型、t2i 这些设置）"""
        if base is not None:
            c = copy.copy(base)
            c.chain = [Comp.Plain(text)]
            return c
        if MessageChain is not None:
            return MessageChain(chain=[Comp.Plain(text)])
        return None

    @staticmethod
    def _filter_text(chunk, sf):
        """一块字 → 过滤后的那一块；字全扣着 → None（这一块先不发）。一个字都没改 → 原样那一块"""
        new, changed, plain = [], False, False
        for comp in chunk.chain:
            if isinstance(comp, Comp.Plain):
                plain = True
                old = getattr(comp, "text", "") or ""
                s = sf.feed(old)
                if s != old:
                    changed = True
                if s:
                    if s == old:
                        new.append(comp)
                    else:
                        c = copy.copy(comp)
                        c.text = s
                        new.append(c)
            else:  # 图、@ 这些：标记不会跨过它，先把扣着的字放出去
                tail = sf.flush()
                if tail:
                    new.append(Comp.Plain(tail))
                    changed = True
                new.append(comp)
        if not changed:
            return chunk
        if not new:
            return None if plain else chunk
        out = copy.copy(chunk)
        out.chain = new
        return out

    async def filter_stream(self, source, sf, prime=None):
        """流里每一块：只过 Plain 的字（StreamFilter），别的组件原样放行；不是字的块（分段信号 / 思考 / 工具状态…）放行之前
        先把扣着的字放出去（顺序不乱）；流结束 flush。这里出了任何错：扣着的字放出去，这一块和后面的原样放行，不挡流。
        prime（可选）：第一块字到了、过滤之前调一次（按这一轮的候选定编号范围：4.30 的候选这时才填好）"""
        last, broken = None, False
        try:
            async for chunk in source:
                if broken:
                    yield chunk
                    continue
                if not self._text_kind(chunk):
                    tail = sf.flush()
                    if tail:
                        c = self._text_chunk(last, tail)
                        if c is not None:
                            yield c
                    yield chunk
                    continue
                if prime is not None:
                    try:
                        prime()
                    except Exception:  # noqa: BLE001
                        pass
                    prime = None
                try:
                    out = self._filter_text(chunk, sf)
                except Exception as e:  # noqa: BLE001
                    broken = True
                    self.host.warn_once("stream_filter", f"流式过滤出错（这一轮后面的字原样发）：{e!r}"[:200], 600)
                    held, sf.buf = sf.buf, ""
                    if held:
                        c = self._text_chunk(last or chunk, held)
                        if c is not None:
                            yield c
                    yield chunk
                    continue
                last = chunk
                if out is not None:
                    yield out
            if not broken:
                tail = sf.flush()
                if tail:
                    c = self._text_chunk(last, tail)
                    if c is not None:
                        yield c
        finally:
            await _aclose(source)

    async def after_stream(self, event, st):
        """流跑完了（平台已经把字发完）：模型选了能发的那张 → 单独补一张图（一轮最多一张）。
        先查这一轮能不能放（报错、模型已经用工具发过图）→ 放图之前紧挨着再查冷却和上限 → 马上记发过（查和记之间不 await，
        keep_strengths #4）→ 最后才 event.send。平台发不出去也算发过：宁可少发，别同一张连发"""
        try:
            if st.get("sent"):
                return False
            if not st.get("picks"):
                if st.get("cands") and not st.get("noted"):  # 给了候选、模型没写标记（流式那一轮「模型回完」那一步不记）
                    st["noted"] = True
                    h = self._hold(event)
                    self.turn_more(event, self._hold_code(h) if h else "none", f"不补：{h}" if h else "模型没写表情包标记（流式）")
                return False
            st["sent"] = True
            cands = st.get("cands") or []
            i = st["picks"][0]
            c = cands[i - 1] if 0 < i <= len(cands) else None
            if not c:
                return False
            no, name = self._named(c["id"])
            hold = self._hold(event)
            if hold:
                logger.info(f"{TAG} 模型选了「{c.get('name')}」，没发：{hold}")
                self.turn_more(event, self._hold_code(hold), f"选了第 {i} 张 #{no or '-'}「{name}」，不补：{hold}", no=no, name=name)
                return False
            y = self.yield_reason(event, None, at_send=True)  # sticker-C6：表情包管理器这一轮也要发图 → 让
            if y:
                self._yielded(event, y, c.get("name") or "")
                return False
            key = self.key(event)
            why = self.blocked(c["id"], key, event)
            path = None if why else self.host.file_path(self.lib.get(c["id"]))
            if path is None or MessageChain is None:
                logger.info(f"{TAG} 模型选了「{c.get('name')}」，没发：{why or '图没了'}")
                self.turn_more(event, "blocked", f"选了第 {i} 张 #{no or '-'}「{name}」，没发：{why or '图没了'}", no=no, name=name)
                return False
            where = self.host.masker.where(key)
            self.lib.note_sent(c["id"], key, where=where)
            e = self.lib.get(c["id"]) or {}
            logger.info(f"{TAG} 发表情包 #{e.get('no') or '-'}「{(e.get('learned') or {}).get('name', '')}」→ {where}（流式：说完单独补一张）")
            self.host.save()
            self.turn_more(event, "sent", f"发了 #{no or '-'}「{name}」（流式：说完单独补一张）", no=no, name=name)
            return await self.send_image(event, path)  # 能发成表情包样式就走 qqface 的包装（批次 5）
        except Exception as e:  # noqa: BLE001
            self.host.warn_once("stream_send", f"流式那一轮补发表情包出错（这一张不发了）：{e!r}"[:200], 300)
            return False

    # ───────── 工具（sticker-11）─────────
    def on_tool(self, event, tool, tool_args):
        """模型要调 send_message_to_user：要发的字里的标记、占位符去掉（严格写法；这一轮给过候选再加近似写法），
        删空的那段整段拿掉（fishkit.edit_send_tool_texts；钩子拿到的 dict 就是随后执行用的那一个）。发到别的会话的也去。
        不记进 PICKS（复核：最终链里多一张图，AstrBot「工具已经发过同样的字就跳过」就失效了，同一段话会再发一遍）→ 改了几段"""
        if fk.tool_name(tool) != fk.SEND_TOOL:
            return 0
        lz = self._lz(event.get_extra(CANDS) or [])
        n = fk.edit_send_tool_texts(tool_args, lambda s: M.strip_all(s, **lz))
        if n:
            logger.info(f"{TAG} 模型用工具发的话里带了表情包标记：去掉了（{n} 段）")
        return n

    def on_tool_done(self, event, tool, tool_args, tool_result):
        """send_message_to_user 带了图（图 / 语音 / 视频 / 文件）、发到当前会话、没报错 → 这一轮记「模型自己发过图」：
        发送前、流式补发都不再放我们的图（一轮两张像刷屏）；这个群的频率上限当场记一笔（lib.note_media：
        不算冷却、不进「机器人发了几张表情包」；模型用工具发完、最后不再回字时发送前那一步不来，所以在这里记）。
        别的插件的发图工具（core/yields.IMAGE_TOOLS：表情包管理器 / 小偷的 send_meme、收藏库的 send_sticker…）也一样（sticker-C6），
        serve.yield_images 选「都发」时不管它们"""
        name = fk.tool_name(tool)
        if name in Y.IMAGE_TOOLS:
            if self.yield_mode() == "both" or not image_tool_sent(tool_result):
                return False
            event.set_extra(TOOL_MEDIA, True)
            key = self.key(event)
            self.lib.note_media(key)
            self.host.save()
            logger.info(f"{TAG} 模型用别的插件的工具（{name[:40]}）往 {self.host.masker.where(key)} 发了图：这一轮不再配表情包（频率上限记一笔）")
            self.turn_more(event, "tool_media", f"模型用别的插件的工具（{name[:40]}）发了图：这一轮不再配表情包")
            return True
        if name != fk.SEND_TOOL or not fk.send_tool_has_media(tool_args):
            return False
        if fk.send_tool_target(event, tool_args) != fk.umo_of(event):
            return False
        if not tool_sent(tool_result):
            return False
        event.set_extra(TOOL_MEDIA, True)
        key = self.key(event)
        self.lib.note_media(key)
        self.host.save()
        logger.info(f"{TAG} 模型自己用工具往 {self.host.masker.where(key)} 发了图：这一轮不再配表情包（频率上限记一笔）")
        self.turn_more(event, "tool_media", "模型自己用 send_message_to_user 发了图：这一轮不再配表情包")
        return True

    # ───────── 对话记录（sticker-C1）─────────
    def on_begin(self, event, run_context):
        """on_agent_begin：记下这一轮开始时 run_context.messages 里已经有哪几条（对象的 id）。on_done 只擦这之后新加的 assistant ——
        4.30 一轮里可能有好几条 assistant（模型说完一句正好有追加输入：tool_loop_agent_runner.py:193-230 先 append 这一条，
        再把追加的并进来接着跑），前一条也会存进历史。按 id(run_context) 记（同一个事件里还有子代理的那一轮也分得开）→ 记了几条"""
        msgs = getattr(run_context, "messages", None)
        if not isinstance(msgs, list):
            return 0
        rec = fk.get_extra(event, BEGIN, None)
        rec = dict(rec) if isinstance(rec, dict) else {}
        rec[id(run_context)] = {id(m) for m in msgs}
        while len(rec) > BEGIN_KEEP:
            rec.pop(next(iter(rec)))
        fk.set_extra(event, BEGIN, rec)
        return len(msgs)

    def _round_msgs(self, event, run_context, msgs):
        """这一轮新加的 assistant（从后往前，碰到开始时就有的那条为止）；没记过开始的样子（on_agent_begin 没来）→ 只看最后一条（老做法）"""
        rec = fk.get_extra(event, BEGIN, None)
        seen = rec.get(id(run_context)) if isinstance(rec, dict) else None
        if not isinstance(seen, set):
            last = msgs[-1]
            return [last] if str(_get(last, "role", "") or "") == "assistant" else []
        out = []
        for m in reversed(msgs):
            if id(m) in seen:
                break
            if str(_get(m, "role", "") or "") == "assistant":
                out.append(m)
        return out

    def on_done(self, event, run_context, resp):
        """AstrBot 存这一轮之前：本轮新加的 assistant 消息里的标记、占位符擦掉（只删不加），别的消息一个字不动
        （表情包管理器也在这一步改它自己的工具记录）。4.29.4：先 append 这条 assistant、再调钩子、最后存
        （agent/runners/tool_loop_agent_runner.py:183-207 → internal.py 的 _save_to_history）；4.30：钩子前后 context_observer
        记下改动（astr_agent_runtime/hooks.py、pipeline/context_utils.py）。「本轮新加的」按 on_begin 记下的开始时的样子算（4.30 一轮
        可能有好几条 assistant）；没记过 → 只看最后一条。拿不到 run_context.messages → 不动。
        顺带：4.30 出错（run_end_reason = error）记一笔，这一轮不放图；流式那一轮的包装没被调用过 → 记下来（stream_unused）→ 改了几处"""
        try:
            if fk.agent_outcome(run_context, resp, event).get("reason") == "error":
                event.set_extra(ERRED, True)
                if event.get_extra(CANDS):
                    self.turn_more(event, "error", "这一轮模型报错了：不补图")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.stream_unused(event)
        except Exception:  # noqa: BLE001
            pass
        msgs = getattr(run_context, "messages", None)
        if not isinstance(msgs, list) or not msgs:
            return 0
        lz = self._lz(event.get_extra(CANDS) or [])
        return sum(scrub_message(m, lambda t: M.strip_all(t, **lz)) for m in self._round_msgs(event, run_context, msgs))
