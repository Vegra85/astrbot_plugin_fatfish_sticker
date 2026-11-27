# -*- coding: utf-8 -*-
"""QQ 上发成「表情包样式」（sticker-02）：NapCat 的图片段带 sub_type=1、summary=[动画表情] 时，QQ 里显示成跟群友甩的一样的
小表情，不是占半屏的大图。

为什么要自己做一个组件：
- AstrBot 的 aiocqhttp 适配器把 Image 一律转成只有 file=base64://… 的段，sub_type 带不出去
  （两版 platform/sources/aiocqhttp/aiocqhttp_message_event.py 的 _from_segment_to_dict：Image / Record 那一支）；
  不是 Image / Record / File / Video 的组件走 toDict()（同一个函数的最后一行）。
  所以在适配器转之前，把我们那张 Image 换成一个**不继承 Image** 的组件（STICKER），它的 toDict 直接给出 OneBot 段。
- 为什么不在放进结果链的时候就换：RespondStage 的空链校验按类型精确查（两版 pipeline/respond/stage.py 的
  _component_validators + _is_empty_message_chain 用 type(comp)），自定义组件算「空」，整条会被当成空的跳过。
  所以结果链里放的还是 Image，**发的时候**（给这个事件的 event.send 包的一层里）才换。
  做法参照表情包管理器 5.5 的 _OneBotSticker / _prepare_qq_sticker_chain（只看了代码，没跑它）。
- 只换「整条只剩我们这张图（加 @、引用、空白字）」的：链里还有别的内容（字、别人的图）就原样发普通图。

event.send 的包装（wrap_send）：实例级（只包这一个事件）、幂等（事件上记一笔，第二次不再包）、内部调原来的 send
（原来的可能已经是表情包管理器包过的一层：它在回话请求那一步先包，我们在发送前才包，包在它外面；它只换它自己挑的图，互不干扰）。

能力检测（统一做法一.5）——任何一样不行都原样发普通图（4.29 一样能用）：
- 拿不到 astrbot.api.message_components / BaseMessageComponent，或者组件建不出来、toDict 自测不对 → STICKER 是 None
- 这个事件的类上没有 _parse_onebot_json / _from_segment_to_dict（不是我们核对过的 aiocqhttp 适配器）→ known() 是 False
- 第一次真要换之前，拿这个类自己的 _parse_onebot_json 把组件转一遍（只转不发）：转出来不是我们要的那一段 → 这个类以后都发普通图
- 换的时候任何一步出错（读不到图、包装出错）→ 原样发
依赖 NapCat 认 image 段的 sub_type=1（stealer、表情包管理器也这么发）；显示不了小表情的协议端：配置 serve.qq_sticker 关掉。
给体检（批次 8）：event_class / patchable / send_cap —— 只看已经加载了的 QQ 适配器事件类（sys.modules 里找），不发消息、不 import；
AstrBot 以后改了发送实现（send / send_streaming 设不上、转法变了），体检那几项会报出来。
"""

import asyncio
import base64
import copy
import inspect
import sys
from pathlib import Path

try:  # 两版都有；拿不到 → 不换（发普通图）
    import astrbot.api.message_components as Comp
except Exception:  # noqa: BLE001
    Comp = None
try:
    from astrbot.api.event import MessageChain
except Exception:  # noqa: BLE001
    MessageChain = None

SUB_TYPE = 1  # NapCat：0 = 普通图片，1 = 自定义表情（表情包样式）
SUMMARY = "[动画表情]"  # 会话列表里显示的摘要（跟群友发的表情包一样）
OURS = "fatfish_sticker_qq_imgs"  # 事件上：这一轮我们放的、可以换成表情包样式的图 [(Image 对象, 图的路径)]
WRAPPED = "fatfish_sticker_send_wrapped"  # 事件上：event.send 已经包过了
_PROBE_FILE = "base64://AA=="  # 只拿来试适配器怎么转（不发）
_PROBED = {}  # 事件的类 → 试过的结果（True = 适配器把我们的组件原样转成了要的那一段）


def segment(file):
    """要发出去的那一段（OneBot v11 + NapCat 的表情包样式）"""
    return {"type": "image", "data": {"file": str(file), "sub_type": SUB_TYPE, "summary": SUMMARY}}


def _build():
    """建表情包组件的类 → (类 or None, 建不出来的原因)。不继承 Image；toDict / to_dict 直接给 segment()"""
    if Comp is None:
        return None, "拿不到 AstrBot 的消息组件（astrbot.api.message_components）"
    base = getattr(Comp, "BaseMessageComponent", None)
    img = getattr(Comp, "Image", None)
    if base is None or img is None:
        return None, "拿不到 BaseMessageComponent / Image"
    ct = getattr(Comp, "ComponentType", None)
    t_img = getattr(ct, "Image", "Image") if ct is not None else "Image"
    t_cls = type(t_img)
    try:

        class QQSticker(base):  # noqa: D401  pydantic 的 BaseModel（AstrBot 的组件都是）：字段写成带默认值的注解
            type: t_cls = t_img
            file: str = ""
            sub_type: int = SUB_TYPE
            summary: str = SUMMARY

            def toDict(self):  # noqa: N802  AstrBot 的名字
                return segment(self.file)

            async def to_dict(self):
                return self.toDict()

        probe = QQSticker(file=_PROBE_FILE)
        if isinstance(probe, img):
            return None, "组件被当成了 Image（适配器会把 sub_type 丢掉）"
        if probe.toDict() != segment(_PROBE_FILE):
            return None, "组件转出来的段不对"
    except Exception as e:  # noqa: BLE001
        return None, f"建不出表情包组件（{type(e).__name__}）"
    return QQSticker, ""


STICKER, WHY = _build()


def known(event):
    """这个事件的适配器是不是我们核对过的那种（aiocqhttp：有 _parse_onebot_json / _from_segment_to_dict），而且没试出过毛病"""
    if STICKER is None:
        return False
    cls = type(event)
    if _PROBED.get(cls) is False:
        return False
    return callable(getattr(cls, "_parse_onebot_json", None)) or callable(getattr(cls, "_from_segment_to_dict", None))


async def adapter_ok(event):
    """拿这个事件的类自己的转法把组件转一遍（只转不发，每个类试一次）：转出来正好是 segment() → True"""
    cls = type(event)
    if cls in _PROBED:
        return _PROBED[cls]
    ok = False
    if STICKER is not None:
        try:
            st = STICKER(file=_PROBE_FILE)
            want = segment(_PROBE_FILE)
            fn = getattr(cls, "_parse_onebot_json", None)
            if callable(fn) and MessageChain is not None:
                out = await fn(MessageChain(chain=[st]))
                ok = isinstance(out, list) and len(out) == 1 and out[0] == want
            else:
                fn = getattr(cls, "_from_segment_to_dict", None)
                if callable(fn):
                    ok = (await fn(st)) == want
        except Exception:  # noqa: BLE001
            ok = False
    _PROBED[cls] = ok
    return ok


def _is(c, name):
    k = getattr(Comp, name, None) if Comp is not None else None
    return isinstance(c, k) if isinstance(k, type) else type(c).__name__ == name


def extra_only(comps):
    """这些组件是不是只有 @、引用、空白字（「整条只剩表情包」时允许跟着的）"""
    for c in comps or ():
        if _is(c, "At") or _is(c, "Reply"):
            continue
        if _is(c, "Plain") and not str(getattr(c, "text", "") or "").strip():
            continue
        return False
    return True


def mark(event, img, path):
    """记下这一轮我们放的这张图（发的时候认得出是我们的：按对象认，事件上存着引用，id 不会被回收再用）"""
    rows = event.get_extra(OURS)
    rows = list(rows) if isinstance(rows, (list, tuple)) else []
    rows.append((img, str(path)))
    event.set_extra(OURS, rows)


def _b64(path):
    data = Path(path).read_bytes()
    return base64.b64encode(data).decode("ascii") if data else ""


def _derive(message, comps):
    fn = getattr(message, "derive", None)
    if callable(fn):
        return fn(comps)
    new = copy.copy(message)
    new.chain = comps
    return new


async def prepare(event, message):
    """要发的这一条 → 换好的那一条（只剩我们的图 + @ / 引用 / 空白字时，我们的图换成 STICKER）；不该换 / 换不了 → 原样那一条"""
    rows = event.get_extra(OURS)
    if not rows or STICKER is None:
        return message
    chain = getattr(message, "chain", None)
    if not isinstance(chain, list) or not chain:
        return message
    mine = {id(img): p for img, p in rows}
    if not any(id(c) in mine for c in chain):
        return message
    if not extra_only([c for c in chain if id(c) not in mine]):
        return message  # 还有字 / 别人的图：原样发普通图
    if not await adapter_ok(event):
        return message
    comps = []
    for c in chain:
        if id(c) in mine:
            data = await asyncio.to_thread(_b64, mine[id(c)])
            if not data:
                return message
            c = STICKER(file="base64://" + data)
        comps.append(c)
    return _derive(message, comps)


def wrap_send(event, on_error=None):
    """给这个事件的 send 包一层（实例级、幂等）→ 包上了没有（包过了也算 True）。
    包装里：prepare 换好再交给原来的 send；prepare 出任何错 → 原样交给原来的 send（on_error(异常) 记日志）"""
    if event.get_extra(WRAPPED):
        return True
    orig = getattr(event, "send", None)
    if not callable(orig):
        return False

    async def send(message, *args, **kwargs):
        out = message
        try:
            out = await prepare(event, message)
        except Exception as e:  # noqa: BLE001
            out = message
            if on_error is not None:
                try:
                    on_error(e)
                except Exception:  # noqa: BLE001
                    pass
        return await orig(out, *args, **kwargs)

    send.fatfish_sticker = True  # 排查时认得出是我们包的
    try:
        event.send = send
    except Exception:  # noqa: BLE001  设不上（只读属性之类）
        return False
    if getattr(event, "send", None) is not send:
        return False
    event.set_extra(WRAPPED, True)
    return True


def caps():
    """给体检：{"sticker": 组件建得出来没有, "why": 建不出来的原因}"""
    return {"sticker": STICKER is not None, "why": WHY}


# ───────── 给体检（批次 8，sticker-10）：不发消息、不 import，只看已经加载了的 QQ 适配器的事件类 ─────────
AIOCQHTTP_EVENT_MOD = "astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event"  # 两版都在这（AiocqhttpMessageEvent）


def event_class():
    """QQ 适配器的事件类：已经加载了才拿（只在 sys.modules 里找，不 import —— 体检不连带加载别的东西）；没有 → None"""
    m = sys.modules.get(AIOCQHTTP_EVENT_MOD)
    cls = getattr(m, "AiocqhttpMessageEvent", None) if m is not None else None
    return cls if isinstance(cls, type) else None


def patchable(cls, attr):
    """这个类的实例上能不能把 attr 换成我们包的那一层（event.send / send_streaming 都是实例级猴补丁）→ (能不能, 不能的原因)。
    要：有这个方法、不是只读的描述符（property 这种设不上）、实例带 __dict__（__slots__ 的设不上）"""
    if not isinstance(cls, type):
        return None, "拿不到事件的类"
    if not callable(getattr(cls, attr, None)):
        return False, f"事件上没有 {attr}"
    try:
        raw = inspect.getattr_static(cls, attr)
    except AttributeError:
        raw = None
    if raw is not None and hasattr(type(raw), "__set__"):
        return False, f"事件上的 {attr} 是只读的，设不上"
    if getattr(cls, "__dictoffset__", 1) == 0:
        return False, "事件对象不带 __dict__，设不上"
    return True, ""


def send_cap():
    """给体检：QQ 适配器的事件类是不是核对过的那种、event.send 能不能包 → {"ok": True / False / None（适配器还没加载）, "why"}"""
    cls = event_class()
    if cls is None:
        return {"ok": None, "why": "QQ 适配器还没加载"}
    if _PROBED.get(cls) is False:
        return {"ok": False, "why": "拿 QQ 适配器自己的转法试过，转出来的不是表情包样式的那一段"}
    if not (callable(getattr(cls, "_parse_onebot_json", None)) or callable(getattr(cls, "_from_segment_to_dict", None))):
        return {"ok": False, "why": "QQ 适配器不是核对过的那种（没有 _parse_onebot_json）"}
    ok, why = patchable(cls, "send")
    return {"ok": ok, "why": why}
