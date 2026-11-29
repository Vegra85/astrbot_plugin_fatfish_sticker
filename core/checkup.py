# -*- coding: utf-8 -*-
"""体检（sticker-10，统一做法三）：「/表情包 体检」、面板 doctor 接口、开机日志用同一份 —— 纯函数，不 import astrbot / fishkit。

modules/doctor_mod 收集「事实」（f，一个 dict）→ run_all(f) → 三.2 的结构：
  {"plugin", "name", "version", "astrbot", "at", "summary": {"error", "warn", "ok", "skip", "tip"}, "items": [...]}
每一项（item）：{"id", "group", "status", "title", "now", "why", "fix", "where", "ref", "scope"}
  status：error 错误（不工作、会漏出不该发的）/ warn 警告（能用，但会多花钱、会重复、会被盖住）/ ok 正常 / skip 查不了（不算问题）
  「提示」：status 记 ok（三.2 只有四种），另带 tip=True、标题写「提示：」（隔离对话、管理员 ID 没有 QQ 号这类）
  scope：global 或 group:群#xxxx（群里发指令只给 global 和本群的：visible）
  ref：plugin:分组.键（本插件配置）或 astrbot:键（AstrBot 自己的设置）；where 由 ref 算出来 ——
    本插件配置写「本插件配置 → 分组 →「中文名」」（中文名照 _conf_schema.json 的 description 一字不差），
    高级项（core/conf.CONF_TIERS 标 advanced 的）再加「（先打开「显示高级项」）」；AstrBot 的写 WebUI 位置 + 键名（ASTR）。
  refs：这一项提到的所有配置项（单测拿去对中文名）。
run_all：一项一项跑（CHECKS），单项抛异常 → skip「这一项查不了：原因」，不影响别的项。
to_chat：最多列 CHAT_MAX 条（错误 → 警告 → 提示），多的写「还有 N 条，去面板看」；不用 emoji；末行「只读，没改任何设置」。
to_log：只把错误、警告写成一条一行，再加一行汇总（开机、热重载、平台加载完各跑一次时用）。
summary_line：「/表情包 统计」第一行加的那句「体检：1 项错误、2 项警告（发 /表情包 体检 看）」。
FAQ（「哪里不对」：症状 → 先看什么 → 改哪项）：面板「哪里不对」页（批次 9）、README「常见问题」（faq_md 生成）用同一份。

事实（f）的键 —— doctor_mod 填；某一样读不出来就给 Err(原因)，用到它的那几项变 skip：
  plugin / name / version / astrbot（AstrBot 的版本号）/ at / booting（开机时平台、模型还没加载：那几项变 skip，加载完再查）
  conf（本插件配置）/ schema（_conf_schema.json）/ profiles [(配置文件名, AstrBot 配置)]
  group  None（不是在群里查）/ {"show": 群#xxxx, "serve_on", "collect_on", "cfg": 这个群生效的 AstrBot 配置, "session": {"ok", "why"}}
  platforms {"qq": [{"connected": True / False / None, "n": 连着几个号}]}；heard（几秒前收到过 QQ 群消息；None = 没收到过）
  caps {"temp_part", "after_message_sent", "on_agent_done", "on_waiting_llm_request", "run_end_reason", "web",
        "qq_sticker": {"sticker", "why"}, "send_wrap": {"ok", "why"}, "stream_wrap": {"ok", "why"}, "api": {名: {"ok", "fail"}}}
  vision {"ok", "id", "how", "chat_model", "missing", "image_ok", "image_models": [模型 ID]}
  spend  {"learn": {"calls", "cap", "fail"}, "learn_manual": {...}, "breaker_until", "breaker_hm", "streak"}
  store  {"library": {...}, "state": {...}}（各有 from / health / readonly / ago（几秒前写过盘）/ error；library 另有 files / files_max）
  tz {"label", "doctor"} / yields [让路表的 id] / family {"seememe", "aiguard"} / counts（lib.counts()）/ pending_max
  turns（core/turnlog 的 summary：在群里 = 本群，不然 = 所有群）
不写真实号码：群只认 doctor_mod 给的「群#xxxx」；模型 ID、配置文件名这些用户自己起的名字里 5 位以上的数字也打掉（scrub）。
"""

import re
import time

from . import turnlog as T
from . import yields as Y
from .conf import ADVANCED, as_list, num, streaming_on, tier_of, truthy

NAME = "鱼力max · 表情包懂你"
CMD = "/表情包 体检"
TRY_CMD = "/表情包 试"
STATUS = ("error", "warn", "ok", "skip")
STATUS_NAME = {"error": "错误", "warn": "警告", "ok": "正常", "skip": "查不了"}
TIP = "提示"
TESTED = ("4.29.4", "4.30.0b2")  # 测过的 AstrBot（4.30.0-beta.2 规整成 4.30.0b2 再比）
NO_DECISION = ((4, 29, 0), (4, 29, 3))  # 这几版没有 context.decision（4.29.4 才加；本插件本来就不用它）
CHAT_MAX = 6  # 群里最多列几条问题
PRIVATE_MAX = 20  # 私聊里（AstrBot 管理员）最多列几条
OK_SHOWN = 3  # 「正常：」后面点几个名字
CACHE_SEC = 60  # 体检结果缓存多久
GAP_SEC = 30  # 同一个群多久只回一次
HEARD_OK = 600  # 这么多秒内收到过 QQ 群消息 = 连着
ADV = "（先打开「显示高级项」）"
PANEL = "面板「体检」页（AstrBot 面板 → 插件 → 鱼力max · 表情包懂你 → 打开页面）"
DENY = "（系统提示）体检只给群主、群管理员和 AstrBot 管理员看。"
TRY_DENY = "（系统提示）「/表情包 试」只给群主、群管理员和 AstrBot 管理员用。"
CHAT_DAILY = 5  # 退到对话模型认图时自动认每天最多几张（跟 modules/learn_mod.CHAT_DAILY 一样；单测对）

G_VER, G_PLAT, G_SW, G_CAP = "版本", "平台", "开关", "能力"
G_MODEL, G_COST, G_STORE, G_TZ = "看图模型", "花费", "存档", "时区"
G_ASTR, G_PEER, G_OWN = "AstrBot 设置", "和别的插件", "本插件"

# AstrBot 自己的设置在 WebUI 哪里（两版菜单一样；键名照两版 core/config/default.py，能搜到）
ASTR = {
    "provider_settings.streaming_response": "AstrBot 配置 → AI → 其他配置 →「流式输出」（provider_settings.streaming_response）",
    "provider_tts_settings.enable": "AstrBot 配置 → AI → 模型 →「语音回复」（provider_tts_settings.enable）",
    "t2i": "AstrBot 配置 → 扩展功能 → 文本转图像 →「文本转图像输出」（t2i）",
    "platform_settings.forward_threshold": "AstrBot 配置 → 平台与消息 → 基本 →「转发消息的字数阈值」（platform_settings.forward_threshold）",
    "platform_settings.unique_session": "AstrBot 配置 → 平台与消息 → 基本 →「隔离对话」（platform_settings.unique_session）",
    "provider_ltm_settings.active_reply.enable": "AstrBot 配置 → 扩展功能 → 群聊上下文感知 →「主动回复」（provider_ltm_settings.active_reply.enable）",
    "admins_id": "AstrBot 配置 → 访问控制 → 管理员 →「管理员 ID」（admins_id）",
    "timezone": "AstrBot 配置 → 系统配置 →「时区」（timezone）",
    "provider_settings.default_image_caption_provider_id": "AstrBot 配置 → AI → 模型 →「图片转述模型」（provider_settings.default_image_caption_provider_id）",
    "provider": "AstrBot 面板 →「模型提供商」→ 那个模型 →「模型能力」",
    "platform": "AstrBot 面板 →「机器人」（消息平台）",
    "session": "AstrBot 面板 →「会话管理」/「自定义规则」",
}


class Err:
    """doctor_mod 收集事实时这一样读不出来：用到它的那几项变 skip（原因写进「现在」）"""

    def __init__(self, why=""):
        self.why = str(why or "读不出")

    def __repr__(self):
        return f"Err({self.why})"


def need(f, key):
    """取一样事实；是 Err / 没给 → 抛 LookupError（run_all 把这一项变成 skip）"""
    v = (f or {}).get(key)
    if isinstance(v, Err):
        raise LookupError(f"{key} 读不出（{v.why}）")
    if v is None:
        raise LookupError(f"{key} 没有")
    return v


_LONG = re.compile(r"\d{5,}")
_WS = re.compile(r"\s+")


def scrub(s):
    """5 位以上的数字 →「[号]」（模型 ID、配置文件名、报错里可能带着号码；跟日志兜底的写法一样）"""
    return _LONG.sub("[号]", str(s if s is not None else ""))


def clip(s, n=40):
    s = _WS.sub(" ", str(s if s is not None else "")).strip()
    return s if len(s) <= n else s[: max(1, n - 1)] + "…"


def _get(cfg, path, default=None):
    cur = cfg
    for p in str(path).split("."):
        try:
            cur = cur.get(p) if callable(getattr(cur, "get", None)) else None
        except Exception:  # noqa: BLE001  配置不是 dict / 读出错：当没有
            cur = None
        if cur is None:
            return default
    return cur


def norm_version(v):
    """「4.30.0-beta.2」→「4.30.0b2」；「v4.29.4」→「4.29.4」"""
    s = str(v or "").strip().lstrip("vV")
    return re.sub(r"[-_.]?beta[-_.]?", "b", re.sub(r"[-_.]?alpha[-_.]?", "a", re.sub(r"[-_.]?rc[-_.]?", "rc", s)))


def version_tuple(v):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else ()


def ago(sec):
    """几秒前 →「刚才 / 3 分钟前 / 2 小时前 / 1 天前」"""
    try:
        s = max(0, int(sec))
    except (TypeError, ValueError):
        return ""
    if s < 60:
        return "刚才"
    if s < 3600:
        return f"{s // 60} 分钟前"
    if s < 86400:
        return f"{s // 3600} 小时前"
    return f"{s // 86400} 天前"


# ───────── 配置项在哪改 ─────────
def desc_of(key, schema=None):
    """「serve.streaming」→ _conf_schema.json 里它的 description（中文名）；拿不到 → ''"""
    g, _, k = str(key or "").partition(".")
    try:
        if not k:
            return str((schema or {})[g]["description"])
        return str((schema or {})[g]["items"][k]["description"])
    except Exception:  # noqa: BLE001
        return ""


def group_name(g, schema=None):
    """分组的名字（description 括号前那段：「给和发（…）」→「给和发」）；拿不到 → 键名"""
    try:
        return str((schema or {})[g]["description"]).split("（", 1)[0].strip() or g
    except Exception:  # noqa: BLE001
        return g


def plugin_where(key, schema=None):
    """本插件配置的一项在哪改：「本插件配置 → 给和发 →「开着流式输出时也发：说完再单独补一张」（先打开「显示高级项」）」"""
    key = str(key or "")
    g, _, k = key.partition(".")
    name = desc_of(key, schema) or key
    head = f"本插件配置 → {group_name(g, schema)} →「{name}」" if k else f"本插件配置 →「{name}」"
    return head + (ADV if tier_of(key) == ADVANCED else "")


def ref_where(ref, schema=None):
    """ref（plugin:键 / astrbot:键）→ 在哪改；认不出 → ''"""
    ref = str(ref or "")
    if ref.startswith("plugin:"):
        return plugin_where(ref[7:], schema)
    if ref.startswith("astrbot:"):
        return ASTR.get(ref[8:], "")
    return ""


def item(id_, group, status, title, *, now="", why="", fix="", ref="", where=None, scope="global", tip=False, refs=None, f=None):
    """一项体检结果（三.2）。where 不给 = 按 ref 算；refs 不给 = [ref]"""
    sch = (f or {}).get("schema") if isinstance((f or {}).get("schema"), dict) else None
    rs = [r for r in (refs if refs is not None else [ref]) if r]
    if where is None:
        where = "；".join(w for w in (ref_where(r, sch) for r in rs) if w)
    out = {"id": str(id_), "group": group, "status": status if status in STATUS else "skip",
           "title": (f"{TIP}：" + title if tip and not str(title).startswith(TIP) else title),
           "now": now, "why": why, "fix": fix, "where": where, "ref": ref or (rs[0] if rs else ""), "scope": scope}
    if tip:
        out["tip"] = True
    if rs:
        out["refs"] = rs
    return out


def _conf(f, key, default=None):
    """本插件配置的一项（分组.键）；读不到 → default"""
    return _get((f or {}).get("conf") or {}, key, default)


def _flag(f, key, default=True):
    return truthy(_conf(f, key), default)


def _caps(f):
    c = (f or {}).get("caps")
    return c if isinstance(c, dict) else {}


def _gscope(f):
    g = (f or {}).get("group")
    return f"group:{g.get('show') or '群#?'}" if isinstance(g, dict) else "global"


_NUM4 = re.compile(r"\d{4,}")


def _profiles(f):
    """[(名字, 配置)]；多份时每一项标「（配置文件「名字」）」。名字是用户起的：4 位以上的数字也打掉（常拿群号起名）"""
    ps = need(f, "profiles")
    out = [(clip(_NUM4.sub("#", str(n or "")), 16) or "默认", c) for n, c in (ps or ())]
    if not out:
        raise LookupError("一份 AstrBot 配置都读不到")
    return out, len(out) > 1


def _pid(base, i, many):
    return f"{base}.{i + 1}" if many else base


def _psuffix(name, many):
    return f"（配置文件「{name}」）" if many else ""


def separate_send(f):
    """有字的那一轮表情包单独发（QQ 表情包样式那一路：serve.qq_sticker 开着、组件建得出来、适配器核对过、有 after_message_sent）"""
    c = _caps(f)
    return (_flag(f, "serve.qq_sticker", True) and bool((c.get("qq_sticker") or {}).get("sticker"))
            and (c.get("send_wrap") or {}).get("ok") is not False and bool(c.get("after_message_sent")))


# ═════════════════════════ 每一项（纯函数：f → item / [item]）═════════════════════════
def chk_version(f):
    v = str((f or {}).get("astrbot") or "")
    pv = str((f or {}).get("version") or "?")
    nv = norm_version(v)
    vt = version_tuple(nv)
    if not vt:
        return item("core.version", G_VER, "skip", "版本", now=f"插件 v{pv} · 读不到 AstrBot 的版本号", f=f)
    if nv in TESTED:
        return item("core.version", G_VER, "ok", "版本", now=f"插件 v{pv} · AstrBot {v}（测过）", f=f)
    extra = ""
    if NO_DECISION[0] <= vt <= NO_DECISION[1]:
        extra = "；这一版没有决策模型（本插件不用它，不影响）"
    return item("core.version", G_VER, "warn", "AstrBot 版本没测过", now=f"插件 v{pv} · AstrBot {clip(v, 24)}{extra}",
                why="测过的是 4.29.4 和 4.30.0b2：别的版本发送、钩子的细节可能不一样（不一样的地方下面「能力」那几项会报出来）",
                fix="换到测过的版本；或者留意下面「能力」那几项", f=f)


def chk_platform(f):
    if (f or {}).get("booting"):
        return item("core.platform", G_PLAT, "skip", "QQ 平台", now="开机时平台还没加载：加载完会再查一遍", f=f)
    p = need(f, "platforms")
    qq = list(p.get("qq") or [])
    if not qq:
        return item("core.platform", G_PLAT, "error", "没有 QQ（aiocqhttp）平台", now="AstrBot 里没接 QQ",
                    why="这个插件只在 QQ 上收、发表情包（靠 QQ 的表情包标记认图，发成表情包样式也只有 QQ 有）",
                    fix="在 AstrBot 里接上 QQ（NapCat 这类 OneBot v11 协议端）", where=ASTR["platform"], f=f)
    n = sum(int(x.get("n") or 0) for x in qq if x.get("connected"))
    heard = (f or {}).get("heard")
    if any(x.get("connected") for x in qq):
        return item("core.platform", G_PLAT, "ok", "QQ 平台", now=f"QQ 已连上（{max(1, n)} 个号）", f=f)
    if heard is not None and float(heard) < HEARD_OK:
        return item("core.platform", G_PLAT, "ok", "QQ 平台", now=f"QQ 连着（{ago(heard)}收到过群消息）", f=f)
    if all(x.get("connected") is None for x in qq):
        return item("core.platform", G_PLAT, "skip", "QQ 平台", now="接了 QQ，看不出连没连上（这一版的适配器读不到连接表）", f=f)
    return item("core.platform", G_PLAT, "warn", "QQ 还没连上", now="接了 QQ，协议端没连过来",
                why="收不到群消息、发不出去：不收、不发",
                fix="看协议端（NapCat 等）的连接设置：反向 WebSocket 的地址、端口、token", where=ASTR["platform"], f=f)


def chk_enabled(f):
    if _flag(f, "basic.enabled", True):
        return item("core.enabled", G_SW, "ok", "总开关", now="开着", ref="plugin:basic.enabled", f=f)
    return item("core.enabled", G_SW, "warn", "总开关关着", now="关着",
                why="不收、不认、不给模型看候选、不发图（回复里万一写着标记，照样去掉）", fix="打开", ref="plugin:basic.enabled", f=f)


def chk_groups(f):
    basic = as_list(_conf(f, "basic.groups"))
    serve = as_list(_conf(f, "serve.groups"))
    col = as_list(_conf(f, "collect.groups"))
    refs = ["plugin:basic.groups", "plugin:serve.groups", "plugin:collect.groups"]
    g = (f or {}).get("group")
    if not isinstance(g, dict):
        if not (basic or serve or col):
            now = "所有群都开着"
        else:
            now = (f"只在 {len(basic)} 个群里开" if basic else "所有群") + (f"；发：名单里 {len(serve)} 个" if serve else "") \
                + (f"；收：名单里 {len(col)} 个" if col else "")
        return item("core.groups", G_SW, "ok", "群名单", now=now, refs=refs, f=f)
    sc = _gscope(f)
    if not g.get("serve_on"):
        return item("core.groups.here", G_SW, "warn", "这个群不发", now="不在「只在这些群里开」/「只在这些群里发」的名单里",
                    why="这个群不给模型看候选、不发图", fix="把这个群加进名单（名单留空 = 所有群）",
                    refs=["plugin:basic.groups", "plugin:serve.groups"], scope=sc, f=f)
    if not g.get("collect_on"):
        return item("core.groups.here", G_SW, "ok", "这个群只发不收", now="不在「只在这些群里收」的名单里：照样发，不记群友发的表情包",
                    why="这个群的用法不进库（别的群学的照样能发）", fix="要它也学：把这个群加进「只在这些群里收」",
                    refs=["plugin:collect.groups"], scope=sc, tip=True, f=f)
    return item("core.groups.here", G_SW, "ok", "这个群", now="收、发都开着", refs=refs, scope=sc, f=f)


def chk_session(f):
    g = (f or {}).get("group")
    if not isinstance(g, dict):
        return item("core.session", G_SW, "skip", "会话设置", now="在群里发「/表情包 体检」时按本群查（4.30 的会话覆盖、4.29.4 的会话管理）", f=f)
    s = g.get("session")
    if isinstance(s, Err) or not isinstance(s, dict):
        why = s.why if isinstance(s, Err) else "读不到"
        return item("core.session", G_SW, "skip", "这个群的会话设置", now=f"查不了：{why}", scope=_gscope(f), f=f)
    if s.get("ok", True):
        return item("core.session", G_SW, "ok", "这个群的会话设置", now="没关本插件、没关 AI、没停用这个会话", scope=_gscope(f), f=f)
    return item("core.session", G_SW, "ok", "这个群的会话设置关了东西", now=clip(scrub(s.get("why") or "关了"), 40),
                why="会话里关了本插件 / AI / 整个会话时，这个群不给候选、不发图", fix="AstrBot 面板里把这个会话的设置打开",
                where=ASTR["session"], scope=_gscope(f), tip=True, f=f)


# ───────── 能力（统一做法一.5 表里本插件用到的每一行）─────────
def chk_temp_part(f):
    if _caps(f).get("temp_part"):
        return item("cap.temp_part", G_CAP, "ok", "本轮临时段", now="有：候选只给这一轮（不进对话记录、不改系统提示）", f=f)
    return item("cap.temp_part", G_CAP, "error", "拿不到本轮临时段", now="没有（TextPart.mark_as_temp 拿不到）",
                why="候选只放这一轮的临时段，不往对话记录、系统提示里塞：拿不到就一轮都不给候选、不发图",
                fix="换到测过的 AstrBot 版本（4.29.4 / 4.30.0b2）", f=f)


def chk_send_wrap(f):
    c = _caps(f)
    ref = "plugin:serve.qq_sticker"
    if not _flag(f, "serve.qq_sticker", True):
        return item("cap.send_wrap", G_CAP, "ok", "发成表情包样式", now="关着：发普通大图、夹在字里", ref=ref, f=f)
    qq = c.get("qq_sticker") or {}
    if not qq.get("sticker"):
        return item("cap.send_wrap", G_CAP, "warn", "发不成表情包样式", now=f"建不出表情包组件（{clip(qq.get('why') or '不知道为什么', 30)}）：发普通大图",
                    why="QQ 里显示成占半屏的大图，不是群友甩的那种小表情；有字的那一轮图夹在字里",
                    fix="换到测过的 AstrBot 版本；不想看到这一条就把这一项关掉（效果一样）", ref=ref, f=f)
    sw = c.get("send_wrap") or {}
    if sw.get("ok") is False:
        return item("cap.send_wrap", G_CAP, "warn", "发不成表情包样式", now=clip(sw.get("why") or "QQ 适配器不是核对过的那种", 40) + "：发普通大图",
                    why="QQ 里显示成占半屏的大图；有字的那一轮图夹在字里", fix="换到测过的 AstrBot 版本", ref=ref, f=f)
    tail = "" if sw.get("ok") else "（QQ 适配器加载以后才看得出包不包得上）"
    return item("cap.send_wrap", G_CAP, "ok", "发成表情包样式", now="能：发的时候给 event.send 包一层，只剩表情包时换成小表情" + tail, ref=ref, f=f)


def chk_stream_wrap(f):
    s = _caps(f).get("stream_wrap") or {}
    if s.get("ok") is None:
        return item("cap.stream_wrap", G_CAP, "skip", "send_streaming 包装", now="还看不出（QQ 适配器加载以后才看得出）", f=f)
    if s.get("ok"):
        return item("cap.stream_wrap", G_CAP, "ok", "send_streaming 包装", now="包得上：开着流式时字里的标记边发边去掉，说完再单独补一张", f=f)
    return item("cap.stream_wrap", G_CAP, "warn", "send_streaming 包不上", now=clip(scrub(s.get("why") or "包不上"), 40),
                why="开着流式的那一轮不给候选、不发图（AstrBot 的「流式输出」开着时，下面那一项会标红）", fix="换到测过的 AstrBot 版本", f=f)


def chk_after_sent(f):
    if _caps(f).get("after_message_sent"):
        return item("cap.after_sent", G_CAP, "ok", "after_message_sent", now="有：回复里有字的那一轮，字先发、再单独补一张表情包", f=f)
    return item("cap.after_sent", G_CAP, "warn", "没有 after_message_sent", now="没有：有字的那一轮表情包夹在字里发（普通大图）",
                why="QQ 里表情包跟字挤在一条里、显示成大图", fix="换到测过的 AstrBot 版本", f=f)


def chk_agent_done(f):
    if _caps(f).get("on_agent_done"):
        return item("cap.agent_done", G_CAP, "ok", "on_agent_done", now="有：AstrBot 存对话记录之前擦掉标记", f=f)
    return item("cap.agent_done", G_CAP, "warn", "没有 on_agent_done", now="没有：对话记录里会留着「[表情包:编号]」",
                why="模型以后会照着记录里的标记写（发出去前照样会去掉，只是多费 token）", fix="换到测过的 AstrBot 版本", f=f)


def chk_waiting(f):
    if _caps(f).get("on_waiting_llm_request"):
        return item("cap.waiting", G_CAP, "ok", "认插件请求", now="有：认得出别的插件 / 定时任务让模型回话（默认不给候选）", f=f)
    return item("cap.waiting", G_CAP, "warn", "认不全插件请求", now="没有 on_waiting_llm_request：只在回话请求那一步认",
                why="别的插件用 request_llm 发起的回话认不出来，当群友照常给候选（翻译、总结后面可能跟一张图）", fix="换到测过的 AstrBot 版本", f=f)


API_NAMES = {
    "get_msg": ("取回被回复的那条（get_msg）", "回复一张图发「/表情包 禁」「/表情包 收」时才用",
                "回复图发「禁」「收」时取不回那条：退回用 AstrBot 收消息时取过的那份、或者本群最近一张"),
    "delete_msg": ("撤回（delete_msg）", "「/表情包 禁 撤回」时才用", "「/表情包 禁 撤回」撤不了（超过两分钟、机器人不是群管理员时 QQ 也不让撤）"),
}


def chk_api(f, name):
    title, when, bad = API_NAMES[name]
    seen = (_caps(f).get("api") or {}).get(name) or {}
    okn, fail = int(seen.get("ok") or 0), int(seen.get("fail") or 0)
    if not okn and not fail:
        return item(f"cap.{name}", G_CAP, "skip", title, now=f"这次运行里还没用过（{when}）", f=f)
    if okn:
        return item(f"cap.{name}", G_CAP, "ok", title, now=f"这次运行里调通过 {okn} 次" + (f"、没成 {fail} 次" if fail else ""), f=f)
    return item(f"cap.{name}", G_CAP, "warn", title + "调不通", now=f"这次运行里调了 {fail} 次都没成", why=bad,
                fix="协议端（NapCat 等）更新到新版本", where=ASTR["platform"], f=f)


def chk_get_msg(f):
    return chk_api(f, "get_msg")


def chk_delete_msg(f):
    return chk_api(f, "delete_msg")


def chk_web(f):
    if _caps(f).get("web"):
        return item("cap.web", G_CAP, "ok", "面板接口", now="有：AstrBot 面板 → 插件 → 打开页面", f=f)
    return item("cap.web", G_CAP, "warn", "没有面板接口", now="这一版 AstrBot 没有 astrbot.api.web：面板用不了",
                why="看不了库、改不了单张、导入不了", fix="看「/表情包 统计」「/表情包 体检」；或者换到测过的版本", f=f)


def chk_steering(f):
    return item("cap.steering", G_CAP, "skip", "追加输入（运行中并进来的消息）", now="这个插件不拦人：不管追加输入", f=f)


def chk_web_search(f):
    return item("cap.web_search", G_CAP, "skip", "网页搜索", now="不用", f=f)


def chk_decision(f):
    return item("cap.decision", G_CAP, "skip", "决策模型", now="不用（认图用看图模型；挑图、发图都不调模型）", f=f)


def chk_errors(f):
    how = ("4.30：看 on_agent_done 的 run_end_reason" if _caps(f).get("run_end_reason")
           else "4.29.4：认 AstrBot 的报错文案、人格自定义的报错，加上 on_agent_done 带 role=err 的那一路")
    return item("cap.errors", G_CAP, "ok", "报错识别", now=how, why="只用来不在报错的那条后面补图", f=f)


# ───────── 看图模型 ─────────
def chk_vision(f):
    if (f or {}).get("booting"):
        return item("model.vision", G_MODEL, "skip", "看图模型", now="开机时模型还没加载完：平台加载完会再查一遍", f=f)
    v = need(f, "vision")
    ref = "plugin:learn.vision_provider_id"
    models = [clip(scrub(m), 30) for m in (v.get("image_models") or []) if str(m or "").strip()]
    listed = "、".join(models[:5]) + (f" 等 {len(models)} 个" if len(models) > 5 else "")
    if not v.get("ok"):
        return item("model.vision", G_MODEL, "error", "没有能看图的模型",
                    now=clip(scrub(v.get("how") or "认不了"), 40) + "；勾了图像能力的模型：" + (listed or "一个都没有"),
                    why="新见到的表情包认不了（只能用看图懂梗认过的），库长不起来",
                    fix="选一个能看图的便宜模型；列表里没有的话，先在 AstrBot 里给那个模型的「模型能力」勾上图像",
                    refs=[ref, "astrbot:provider"], f=f)
    mid = clip(scrub(v.get("id") or ""), 30)
    how = clip(scrub(v.get("how") or ""), 30)
    notes, status, title = [], "ok", "看图模型"
    if v.get("missing"):
        status, title = "warn", "配置里选的看图模型找不到了"
        notes.append(f"配置里选的「{clip(scrub(v['missing']), 24)}」找不到了（改了名或删了），退到了下一路")
    if v.get("chat_model"):
        status, title = "warn", "在用对话模型认图"
        notes.append(f"在用对话模型认图，每天最多 {CHAT_DAILY} 张，建议选个便宜的")
    if v.get("image_ok") is False:
        status, title = "warn", "看图模型没勾图像能力"
        notes.append(f"「{mid}」的模型能力里没勾图像：要是它看不了图，认出来的就是瞎猜的")
    if status == "ok":
        return item("model.vision", G_MODEL, "ok", "看图模型", now=f"{mid}（{how}）", ref=ref, f=f)
    others = [m for m in models if m != mid]
    now = f"{mid}（对话模型）" if v.get("chat_model") else f"{mid}（{how}）"
    return item("model.vision", G_MODEL, status, title, now=now, why="；".join(notes),
                fix="选一个便宜、能看图的模型" + ("（勾了图像能力的还有：" + "、".join(others[:5]) + "）" if others else ""),
                refs=[ref, "astrbot:provider"] if v.get("image_ok") is False else [ref], f=f)


# ───────── 花费 ─────────
def chk_spend(f):
    s = need(f, "spend")
    a, m = s.get("learn") or {}, s.get("learn_manual") or {}
    now = (f"今天认图 {int(a.get('calls') or 0)} / {int(a.get('cap') or 0)} 次（失败 {int(a.get('fail') or 0)}）· "
           f"面板重新认 {int(m.get('calls') or 0)} / {int(m.get('cap') or 0)} 次")
    if s.get("breaker_until"):
        return item("cost.learn", G_COST, "warn", "认图在熔断", now=now + f"；连续失败 {int(s.get('streak') or 0)} 次，{s.get('breaker_hm') or '过一会儿'} 之前先不认",
                    why="看图模型连着失败：先停 10 分钟，免得一天的名额耗在报错上", fix="看日志里认图没成的原因（模型挂了、欠费、超时）；好了以后自动接着认",
                    ref="plugin:learn.vision_provider_id", f=f)
    daily = num(_conf(f, "learn.daily", 10), 10, 0, 500)
    seememe = bool(((f or {}).get("family") or {}).get("seememe"))
    if daily == 0 and not seememe:
        return item("cost.learn", G_COST, "warn", "每天最多认 0 张", now=now,
                    why="不调看图模型认新图：只能用看图懂梗认过的，没装看图懂梗时库长不起来", fix="调成 5～10", ref="plugin:learn.daily", f=f)
    return item("cost.learn", G_COST, "ok", "今天认图", now=now, ref="plugin:learn.daily", f=f)


# ───────── 存档 ─────────
_STORE = {"library": ("library.json（表情包库）", "store.library"), "state": ("state.json（账本、熔断、下载计数）", "store.state")}


def _store_one(f, which):
    s = (need(f, "store") or {}).get(which)
    name, iid = _STORE[which]
    if not isinstance(s, dict):
        return item(iid, G_STORE, "skip", name, now="读不到", f=f)
    lf = str(s.get("from") or "")
    bits = []
    if s.get("ago") is not None:
        bits.append(f"最近一次写盘 {ago(s['ago'])}")
    else:
        bits.append("这次运行里还没写过盘")
    if which == "library" and s.get("files_max"):
        bits.append(f"原图 {int(s.get('files') or 0)} / {int(s['files_max'])} 张")
    tail = " · ".join(bits)
    health = clip(scrub(s.get("health") or ""), 60)
    if s.get("readonly") or lf == "unreadable":
        return item(iid, G_STORE, "error", name + "读不了", now="只读：这次运行不写盘",
                    why=health or "多半被杀毒 / 同步盘 / 备份软件占着：这次运行里的变化（新认的、计数）重启就没了",
                    fix="解除占用以后重启插件", f=f)
    if s.get("error"):
        return item(iid, G_STORE, "error", name + "写不进去", now=clip(scrub(s["error"]), 60),
                    why="新认的、发过的记录写不到盘上，重启会丢", fix="看看数据目录的磁盘空间、权限", f=f)
    if lf == "broken":
        return item(iid, G_STORE, "warn", name + "坏过", now=health or "坏了、备份也读不了：从空的开始",
                    why="以前的记录没了（坏的那份改名成 .broken 留着）", fix="不用管；想找回就看看 .broken 那份", f=f)
    if lf.startswith("backup:"):
        return item(iid, G_STORE, "warn", name + "用了备份", now=health or "坏了，用了备份", why="最近几个小时的变化可能没了",
                    fix="不用管；坏的那份改名成 .broken 留着", f=f)
    return item(iid, G_STORE, "ok", name, now="正常 · " + tail, f=f)


def chk_store_library(f):
    return _store_one(f, "library")


def chk_store_state(f):
    return _store_one(f, "state")


def chk_tz(f):
    t = need(f, "tz")
    if t.get("doctor"):
        return item("core.tz", G_TZ, "warn", "时区", now=clip(scrub(t["doctor"]), 80), why="每天的名额、「今天」的统计按这个钟分天",
                    fix="填 IANA 时区名（比如 Asia/Shanghai）；Windows 上要装 tzdata", ref="astrbot:timezone", f=f)
    return item("core.tz", G_TZ, "ok", "时区", now=f"按{t.get('label') or '北京时间'}分天", f=f)


# ───────── AstrBot 自带设置里会打架的（三.5；有几份配置文件就每份都查）─────────
def _stream_item(f, iid, on, title_on, *, title_ok="流式输出", group=G_ASTR, scope="global", suffix=""):
    """流式那一项（全局按每份配置文件、群里按这个群生效的配置）：开着 + 包得上 → 正常（说完再补一张）；
    开着 +「开着流式输出时也发」关着 / 包不上 → 错误（这一轮不发图）"""
    ref = ["astrbot:provider_settings.streaming_response", "plugin:serve.streaming"]
    if not on:
        return item(iid, group, "ok", title_ok + suffix, now="关着", ref=ref[0], scope=scope, f=f)
    wrap = (_caps(f).get("stream_wrap") or {}).get("ok")
    if not _flag(f, "serve.streaming", True):
        return item(iid, group, "error", title_on + suffix, now="开着流式、「开着流式输出时也发」关着：这一轮不发图",
                    why="QQ 上流式是边生成边发：流式的那一轮不给候选、不发图", fix="打开「开着流式输出时也发」（说完再单独补一张），或者关掉流式",
                    refs=ref, scope=scope, f=f)
    if wrap is False:
        return item(iid, group, "error", title_on + suffix, now="开着流式、包不上 send_streaming：这一轮不发图",
                    why="字边生成边发出去，来不及把标记换成图：流式的那一轮不给候选", fix="关掉流式；或者换到测过的 AstrBot 版本",
                    refs=ref, scope=scope, f=f)
    tail = "" if wrap else "（包不包得上，QQ 适配器加载以后才看得出）"
    return item(iid, group, "ok", title_ok + suffix, now="开着流式：说完再单独补一张" + tail, refs=ref, scope=scope, f=f)


def chk_streaming(f):
    ps, many = _profiles(f)
    return [_stream_item(f, _pid("astr.streaming", i, many), streaming_on(_get(cfg, "provider_settings", {}) or {}),
                         "「流式输出」开着", suffix=_psuffix(n, many)) for i, (n, cfg) in enumerate(ps)]


def chk_stream_here(f):
    """这个群会不会走流式（按这个群生效的配置：4.30 带会话覆盖）"""
    g = (f or {}).get("group")
    if not isinstance(g, dict):
        return []
    cfg = g.get("cfg")
    if isinstance(cfg, Err) or cfg is None:
        return item("own.stream_here", G_OWN, "skip", "这个群会不会走流式", now="读不到这个群生效的配置", scope=_gscope(f), f=f)
    on = streaming_on(_get(cfg, "provider_settings", {}) or {})
    return _stream_item(f, "own.stream_here", on, "这个群会走流式", title_ok="这个群会不会走流式", group=G_OWN, scope=_gscope(f))


def _conv(f, iid, key, on, label, warn_now, ok_now):
    """TTS / 文转图 / 合并转发：表情包单独发（QQ 表情包样式那一路）→ 不受影响；不然 → 警告"""
    if not on:
        return item(iid, G_ASTR, "ok", label, now="关着", ref=f"astrbot:{key}", f=f)
    if separate_send(f):
        return item(iid, G_ASTR, "ok", label, now=ok_now + "：表情包单独发，不受影响", ref=f"astrbot:{key}", f=f)
    return item(iid, G_ASTR, "warn", label + "开着", now=warn_now, why="发出去的不是原样的一条：表情包跟着被换掉 / 打包",
                fix="打开「QQ 上发成表情包样式」（有字的那一轮表情包单独发）；或者关掉这一项",
                refs=[f"astrbot:{key}", "plugin:serve.qq_sticker"], f=f)


def chk_tts(f):
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        on = truthy(_get(cfg, "provider_tts_settings.enable"), False)
        out.append(_conv(f, _pid("astr.tts", i, many), "provider_tts_settings.enable", on, "语音回复（TTS）" + _psuffix(n, many),
                         "开着：字变成语音发，夹在字里的表情包跟语音挤在一条里（QQ 上语音常要单独发）", "开着"))
    return out


def chk_t2i(f):
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        on = truthy(_get(cfg, "t2i"), False)
        out.append(_conv(f, _pid("astr.t2i", i, many), "t2i", on, "文本转图像" + _psuffix(n, many),
                         "开着：长回复整条换成一张图，夹在字里的表情包跟着没了", "开着"))
    return out


def chk_forward(f):
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        th = num(_get(cfg, "platform_settings.forward_threshold"), 0, 0)
        out.append(_conv(f, _pid("astr.forward", i, many), "platform_settings.forward_threshold", th > 0, "长回复转合并转发" + _psuffix(n, many),
                         f"超过 {th} 字的回复转合并转发：夹在字里的表情包会被打包进转发消息", f"超过 {th} 字的回复转合并转发"))
    return out


def chk_unique(f):
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        iid = _pid("astr.unique_session", i, many)
        if truthy(_get(cfg, "platform_settings.unique_session"), False):
            out.append(item(iid, G_ASTR, "ok", "「隔离对话」开着" + _psuffix(n, many), now="开着：群里每个人一个会话",
                            why="冷却、每个群最多发几张照样按群算（不会变成每人各算）；模型这一轮只看得到跟这个人的对话",
                            fix="不用改；想让群里共用一份对话记录就关掉", ref="astrbot:platform_settings.unique_session", tip=True, f=f))
        else:
            out.append(item(iid, G_ASTR, "ok", "隔离对话" + _psuffix(n, many), now="关着", ref="astrbot:platform_settings.unique_session", f=f))
    return out


def chk_active_reply(f):
    """AstrBot 的「主动回复」（它插话时也走 request_llm）：按群友发起的算、照常给候选（serve_mod.builtin_request）——
    跟「别的插件让模型回话时也给候选」关着不冲突；写一条提示，免得以为插话的那几轮被当成插件请求"""
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        iid = _pid("astr.active_reply", i, many)
        if not truthy(_get(cfg, "provider_ltm_settings.active_reply.enable"), False):
            out.append(item(iid, G_ASTR, "ok", "主动回复" + _psuffix(n, many), now="关着", ref="astrbot:provider_ltm_settings.active_reply.enable", f=f))
            continue
        turns = _flag(f, "serve.plugin_turns", False)
        out.append(item(iid, G_ASTR, "ok", "「主动回复」开着" + _psuffix(n, many),
                        now="开着：AstrBot 自己插话的那几轮按群友发起的算，照常给候选"
                        + ("" if turns else "（「别的插件让模型回话时也给候选」关着只管别的插件）"),
                        why="冷却、每个群最多发几张照样管着；插话本来就比 @ 它的多，嫌表情包多就调小「每个群一段时间里最多发几张」",
                        refs=["astrbot:provider_ltm_settings.active_reply.enable", "plugin:serve.rate_max"], tip=True, f=f))
    return out


def chk_admins(f):
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        iid = _pid("astr.admins", i, many)
        ids = [str(x).strip() for x in (_get(cfg, "admins_id") or []) if str(x).strip()]
        qq = [x for x in ids if x.isdigit()]
        if qq:
            out.append(item(iid, G_ASTR, "ok", "AstrBot 管理员" + _psuffix(n, many), now=f"「管理员 ID」里有 {len(qq)} 个 QQ 号", ref="astrbot:admins_id", f=f))
        else:
            out.append(item(iid, G_ASTR, "ok", "「管理员 ID」里没有 QQ 号" + _psuffix(n, many), now="只有「astrbot」这类不是 QQ 号的",
                            why="/表情包 禁（全局）、待审、通过、不收，和私聊里的体检认不出 AstrBot 管理员（群主、群管理员在本群照样能用）",
                            fix="把你的 QQ 号加进去（给机器人发 /sid 看）", ref="astrbot:admins_id", tip=True, f=f))
    return out


# ───────── 让路（core/yields 的表）、兄弟插件 ─────────
def chk_yields(f):
    ids = list(need(f, "yields") or [])
    out = []
    for pid in ids:
        e = Y.by_id(pid)
        if not e:
            continue
        if Y.SERVE in (e.get("modules") or ()):
            out.append(item(f"peer.{pid}", G_PEER, "warn", f"装了{e['label']}", now=clip(e.get("what") or "", 80), why=e.get("why") or "",
                            fix="两边都想发图时一条回复会跟两张：嫌多就关一边", where=e.get("where") or "", f=f))
        else:
            out.append(item(f"peer.{pid}", G_PEER, "ok", f"装了{e['label']}", now=clip(e.get("what") or "", 80), why=e.get("why") or "",
                            where=e.get("where") or "", tip=True, f=f))
    if not out:
        out.append(item("peer.none", G_PEER, "ok", "同类插件", now="没装会抢着发图的同类插件", f=f))
    return out


def chk_family(f):
    fam = (f or {}).get("family") or {}
    out = []
    if fam.get("seememe"):
        if _flag(f, "learn.use_seememe", True):
            out.append(item("peer.seememe", G_PEER, "ok", "看图懂梗", now="装了：它词典里认过的直接用（不花钱、不扣名额）", ref="plugin:learn.use_seememe", f=f))
        else:
            out.append(item("peer.seememe", G_PEER, "ok", "装了看图懂梗、没用它的词典", now="「装了「看图懂梗」时，先用它词典里认过的」关着",
                            why="它认过的图我们还要再花钱认一遍", fix="打开", ref="plugin:learn.use_seememe", tip=True, f=f))
    else:
        out.append(item("peer.seememe", G_PEER, "ok", "没装看图懂梗", now="每张新图都要调看图模型认（花钱、扣每天的名额）",
                        fix="装「鱼力max · 看图懂梗」：它认过的直接用", tip=True, f=f))
    if fam.get("aiguard"):
        if _flag(f, "collect.skip_ai", True):
            out.append(item("peer.aiguard", G_PEER, "ok", "认 AI", now="装了：别人家的 AI 发的表情包、接的话不算", ref="plugin:collect.skip_ai", f=f))
        else:
            out.append(item("peer.aiguard", G_PEER, "ok", "装了认 AI、没用它", now="「别人家的 AI 发的不算」关着",
                            why="别人家的 AI 发的表情包也当成真人用法记", fix="打开", ref="plugin:collect.skip_ai", tip=True, f=f))
    else:
        out.append(item("peer.aiguard", G_PEER, "ok", "没装认 AI", now="别人家的 AI 发的表情包也当成真人用法记（两个机器人可能互相学）",
                        fix="装「鱼力max · 认 AI」", ref="plugin:collect.skip_ai", tip=True, f=f))
    if fam.get("alive"):  # core/yields.FAMILY_SIGNALS：它刹车 / 叫停的那一轮我们不单独补图
        e = next((x for x in Y.FAMILY_SIGNALS if x["id"] == "alive"), {})
        out.append(item("peer.alive", G_PEER, "ok", "活人感", now="装了：它刹车 / 叫停的那一轮（群友撤回、说「算了 / 别说了」）不单独补表情包",
                        where=e.get("where") or "", f=f))
    return out


# ───────── 本插件自己的 ─────────
def chk_library(f):
    c = need(f, "counts")
    ok_n, wait, total = int(c.get("ok") or 0), int(c.get("wait") or 0), int(c.get("total") or 0)
    imported = int((c.get("src") or {}).get("import") or 0)
    people = num(_conf(f, "collect.min_people", 2), 2, 1, 50)
    if ok_n == 0 and not imported:
        return item("own.library", G_OWN, "warn", "库里能发的 0 张", now=f"能发 0 张 · 等着认 {wait} 张 · 一共跟踪 {total} 张；没导入过",
                    why=f"没有能发的就一张都不给模型看。群里要有 {people} 个不同的人发过同一张才会认",
                    fix="装了表情包管理器的话：把它的包文件夹复制到本插件数据目录的 import_packs/ 下，面板「导入」一键导（不用等）；或者把这一项调成 1",
                    ref="plugin:collect.min_people", f=f)
    if ok_n == 0:
        return item("own.library", G_OWN, "warn", "库里能发的 0 张", now=f"能发 0 张（导入过 {imported} 张，都不能发）· 一共跟踪 {total} 张",
                    why="导入的那几张都禁了 / 在待审 / 原图没了", fix="面板里看看那几张的状态", f=f)
    return item("own.library", G_OWN, "ok", "库", now=f"能发 {ok_n} 张 · 等着认 {wait} 张 · 把握不够 {int(c.get('weak') or 0)} 张 · "
                f"禁用 {int(c.get('ban') or 0)} 张 · 一共跟踪 {total} 张", f=f)


def chk_pending(f):
    c = need(f, "counts")
    n = int(c.get("pending") or 0)
    mx = int((f or {}).get("pending_max") or 50)
    if n >= mx:
        return item("own.pending", G_OWN, "warn", f"待审满 {mx} 张", now=f"待审 {n} 张", why="自动认先不认新的（省钱），审掉一些再接着认",
                    fix="面板「待审」里点通过 / 不收，或者 AstrBot 管理员发 /表情包 待审", ref="plugin:learn.review", f=f)
    return item("own.pending", G_OWN, "ok", "待审", now=(f"{n} 张等着审" if n else "没有"), ref="plugin:learn.review", f=f)


def chk_turns(f):
    s = (f or {}).get("turns") or {}
    sc = _gscope(f)
    head = "最近几轮为什么没发" + ("（本群）" if sc != "global" else "（所有群）")
    if not s.get("turns"):
        return item("own.turns", G_OWN, "ok", head, now="还没有记录（只记在内存里，重启清空）", scope=sc, f=f)
    return item("own.turns", G_OWN, "ok", head, now=T.brief(s, 5), scope=sc,
                fix="一轮一轮的明细在面板；想知道一句话会给哪几张，发「/表情包 试 <一句话>」", f=f)


CHECKS = (
    chk_version, chk_platform, chk_enabled, chk_groups, chk_session,
    chk_temp_part, chk_send_wrap, chk_stream_wrap, chk_after_sent, chk_agent_done, chk_waiting, chk_get_msg, chk_delete_msg,
    chk_web, chk_errors, chk_steering, chk_web_search, chk_decision,
    chk_vision, chk_spend, chk_store_library, chk_store_state, chk_tz,
    chk_streaming, chk_tts, chk_t2i, chk_forward, chk_unique, chk_active_reply, chk_admins,
    chk_yields, chk_family,
    chk_stream_here, chk_library, chk_pending, chk_turns,
)
GROUP_OF = {  # 单项出错变 skip 时写进哪一组
    "chk_version": G_VER, "chk_platform": G_PLAT, "chk_enabled": G_SW, "chk_groups": G_SW, "chk_session": G_SW,
    "chk_vision": G_MODEL, "chk_spend": G_COST, "chk_store_library": G_STORE, "chk_store_state": G_STORE, "chk_tz": G_TZ,
    "chk_streaming": G_ASTR, "chk_tts": G_ASTR, "chk_t2i": G_ASTR, "chk_forward": G_ASTR, "chk_unique": G_ASTR, "chk_admins": G_ASTR,
    "chk_active_reply": G_ASTR,
    "chk_yields": G_PEER, "chk_family": G_PEER,
}


def _why(e):
    s = str(e) if isinstance(e, LookupError) else f"{type(e).__name__}"
    return clip(scrub(s.strip("'\"")), 60) or type(e).__name__


def run_all(f, checks=None):
    """一项一项跑 → 三.2 的结构。单项抛异常 → skip「这一项查不了：原因」，不影响别的项"""
    f = f if isinstance(f, dict) else {}
    items = []
    for fn in checks if checks is not None else CHECKS:
        name = getattr(fn, "__name__", "chk")
        try:
            got = fn(f)
        except Exception as e:  # noqa: BLE001
            got = item("x." + name[4:] if name.startswith("chk_") else name, GROUP_OF.get(name, G_CAP if "cap" in name else G_OWN),
                       "skip", "这一项查不了", now=f"这一项查不了：{_why(e)}", f=f)
        for x in got if isinstance(got, list) else [got]:
            if isinstance(x, dict):
                items.append(x)
    return {"plugin": f.get("plugin") or "astrbot_plugin_fatfish_sticker", "name": f.get("name") or NAME,
            "version": "v" + str(f.get("version") or "?").lstrip("v"), "astrbot": str(f.get("astrbot") or ""),
            "at": int(f.get("at") or time.time()), "summary": counts(items), "items": items}


def visible(items, scope="global"):
    """群里发指令：只给全局的和本群的（scope = "group:群#xxxx"）；scope=None → 全部"""
    if scope is None:
        return list(items or [])
    return [x for x in items or [] if x.get("scope", "global") in ("global", scope)]


def counts(items):
    c = {k: 0 for k in STATUS}
    c["tip"] = 0
    for x in items or []:
        st = x.get("status")
        c[st if st in c else "skip"] += 1
        if x.get("tip"):
            c["tip"] += 1
    return c


def _rank(x):
    st = x.get("status")
    if st == "error":
        return 0
    if st == "warn":
        return 1
    return 2 if x.get("tip") else 3


def problems(items):
    """要列出来的：错误 → 警告 → 提示（同级按原来的顺序）"""
    rows = [x for x in items or [] if x.get("status") in ("error", "warn") or x.get("tip")]
    return sorted(rows, key=_rank)


def _tag(x):
    if x.get("status") in ("error", "warn"):
        return STATUS_NAME[x["status"]]
    return TIP


def fix_text(x):
    """「改：」那一句：在哪改 → 怎么改；指了好几处的写成「怎么改（在哪：…；…）」"""
    where, fix = str(x.get("where") or ""), str(x.get("fix") or "")
    if where and fix:
        return f"{fix}（在哪：{where}）" if "；" in where else f"{where} → {fix}"
    return where or fix


def _sig(x):
    return (x.get("status"), x.get("now"), x.get("why"), x.get("fix"))


def head_counts(c):
    """「1 项错误、2 项警告、9 项正常（含 3 项提示）、2 项查不了」"""
    parts = []
    for k in ("error", "warn", "ok", "skip"):
        if c.get(k):
            parts.append(f"{c[k]} 项{STATUS_NAME[k]}" + (f"（含 {c['tip']} 项提示）" if k == "ok" and c.get("tip") else ""))
    return "、".join(parts) or "没查出东西"


def shown_title(x):
    """聊天里的标题：提示那几项前面已经有【提示】，标题里的「提示：」不再重复"""
    t = str(x.get("title") or "")
    return t[len(TIP) + 1:] if x.get("tip") and t.startswith(TIP + "：") else t


def to_chat(rep, items=None, *, max_items=CHAT_MAX, panel=True, private=False):
    """群里 / 私聊回的那段字（三.3）：最多列 max_items 条（错误在前），多的写「还有 N 条，去面板看」；不用 emoji；
    末行「只读，没改任何设置。」（有面板再接一句去哪看全部明细）。现在、影响、改法一字不差的两条（全局那项和本群那项）只列一次"""
    items = list(rep.get("items") or []) if items is None else list(items)
    c = counts(items)
    lines = [f"{rep.get('name') or NAME} {rep.get('version') or ''} 体检（AstrBot {rep.get('astrbot') or '?'}）：{head_counts(c)}"]
    probs, pos = [], {}
    for x in problems(items):
        s = _sig(x)
        if s in pos:
            if x.get("scope", "global") != "global":  # 本群那项比全局那项更贴切：列它
                probs[pos[s]] = x
            continue
        pos[s] = len(probs)
        probs.append(x)
    for i, x in enumerate(probs[:max_items], 1):
        lines.append(f"【{_tag(x)}】{i}. {shown_title(x)}")
        if x.get("now"):
            lines.append(f"  现在：{x['now']}")
        if x.get("why"):
            lines.append(f"  影响：{x['why']}")
        fx = fix_text(x)
        if fx:
            lines.append(f"  改：{fx}")
    if len(probs) > max_items:
        more = "去面板看" if panel else ("没列出来（面板用不了）" if private else f"AstrBot 管理员私聊发「{CMD}」能多看几条")
        lines.append(f"还有 {len(probs) - max_items} 条，{more}")
    oks = [x for x in items if x.get("status") == "ok" and not x.get("tip")]
    if oks:
        lines.append("正常：" + "、".join(str(x.get("title")) for x in oks[:OK_SHOWN]) + ("……" if len(oks) > OK_SHOWN else "")
                     + f"（共 {len(oks)} 项）")
    if not probs:
        lines.append("没发现问题。")
    lines.append("只读，没改任何设置。" + ("全部明细：" + PANEL + "。" if panel else ""))
    return scrub("\n".join(lines))


def summary_line(items):
    """「/表情包 统计」第一行加的那句：「体检：1 项错误、2 项警告（发 /表情包 体检 看）」"""
    c = counts(items)
    parts = [x for x in ((f"{c['error']} 项错误" if c["error"] else ""), (f"{c['warn']} 项警告" if c["warn"] else "")) if x]
    if parts:
        s = "、".join(parts) + (f"、{c['tip']} 项提示" if c["tip"] else "")
    elif c["tip"]:
        s = f"没有错误和警告，{c['tip']} 项提示"
    else:
        s = "没发现问题"
    return f"体检：{s}（发 {CMD} 看）"


def log_line(x):
    s = f"体检【{STATUS_NAME.get(x.get('status'), '?')}】{x.get('title')}"
    if x.get("now"):
        s += f"（现在：{x['now']}）"
    if x.get("why"):
        s += f"：{x['why']}"
    fx = fix_text(x)
    if fx:
        s += f" 改：{fx}"
    return scrub(_WS.sub(" ", s))


def to_log(rep, items=None, why="", skip_ids=()):
    """开机 / 热重载 / 平台加载完：只把错误、警告写成一条一行，再加一行汇总 → [行]（最后一行是汇总）。
    skip_ids：上一次已经写过的（同一个 id + 状态）不再写"""
    items = list(rep.get("items") or []) if items is None else list(items)
    out = []
    for x in sorted([x for x in items if x.get("status") in ("error", "warn")], key=_rank):
        if (x.get("id"), x.get("status")) in set(skip_ids or ()):
            continue
        out.append(log_line(x))
    c = counts(items)
    out.append(scrub(f"体检{f'（{why}）' if why else ''}：{head_counts(c)}；发 {CMD} 看明细（只读，没改任何设置）"))
    return out


def public(rep, items=None):
    """给面板 / 指令的那份（拷一份，items 可以先按 scope 过滤）"""
    items = list(rep.get("items") or []) if items is None else list(items)
    out = {k: v for k, v in (rep or {}).items() if k != "items"}
    out["items"] = [dict(x) for x in items]
    out["summary"] = counts(items)
    return out


# ═════════════════════════ 哪里不对：症状 → 先看什么 → 改哪项 ═════════════════════════
# fix 里每一项：(ref, 怎么改)。ref：plugin:分组.键 / astrbot:键（ASTR 里的）。where 由 ref 算（高级项带「先打开「显示高级项」」）
# 面板「哪里不对」、README「常见问题」（faq_md 生成，tests/test_docs.py 对）用这一份。README 模板（统一做法六.1）：4～8 行，
# 第一行「装了没反应」，最后一行指向体检 —— 文档阶段把「一条两张」并进「发得太多」、「大图」并进「标记漏出来」、「不想被记」并进「收了不该收的」
FAQ = (
    {
        "id": "never",
        "symptom": "装了没反应（好几天一张都不发）",
        "look": "发「/表情包 体检」；面板「最近几轮」：每一轮为什么没发（库是空的 / 对不上 / 到上限 / 流式 / 群没开…）；「/表情包 统计」：库里能发几张",
        "fix": (
            ("plugin:learn.vision_provider_id", "选一个能看图的便宜模型（没有看图模型就认不了新图）"),
            ("plugin:collect.min_people", "群小、表情包少：调成 1，一个人发过就认"),
            ("plugin:basic.groups", "填了群号的话，确认这个群在里面"),
            ("plugin:serve.streaming", "开着流式输出的话，确认这一项开着"),
            ("astrbot:provider_settings.streaming_response", "或者关掉流式输出"),
        ),
    },
    {
        "id": "mismatch",
        "symptom": "发的图跟话对不上",
        "look": "发「/表情包 试 <那句话>」：看会给哪几张、各几分、别的为什么没给；面板里那张认的「意思」对不对（不对就点「重新认」或者「禁用」）",
        "fix": (
            ("plugin:serve.cands", "调小（比如 3）：模型挑花眼的少一点"),
            ("plugin:learn.send_usage", "确认开着：认图时带上群友原话，意思认得准一些"),
            ("plugin:collect.min_people", "调大：只收大家都在用的"),
            ("plugin:serve.scope", "别的群的梗跑到这个群：选「本群用过的 + 通用的」或者「只发本群用过的」"),
        ),
    },
    {
        "id": "spam",
        "symptom": "发得太多、刷屏，或者一条回复跟着两张图",
        "look": "「/表情包 统计」：今天机器人发了几张；面板「最近几轮」。一条跟两张的：发「/表情包 体检」看「和别的插件」那几项（装了哪些会抢着发图的插件）",
        "fix": (
            ("plugin:serve.rate_max", "调小（比如 1）"),
            ("plugin:serve.rate_window_min", "调大（比如 30）"),
            ("plugin:serve.cooldown_min", "调大：同一张隔更久才再发"),
            ("plugin:serve.yield_images", "选「我让」（默认）：别的插件这一条也发图时我们这张不发，一条回复只跟一张"),
        ),
    },
    {
        "id": "leak",
        "symptom": "「[表情包:1]」这种标记原样发出来了，或者发出来是大图、不是表情包样式",
        "look": "发「/表情包 体检」：「流式输出」「能力」「发成表情包样式」那几项；日志里的 [表情包懂你]",
        "fix": (
            ("plugin:serve.streaming", "开着流式输出时确认这一项开着：标记边发边去掉"),
            ("astrbot:provider_settings.streaming_response", "还漏就关掉流式输出"),
            ("plugin:serve.qq_sticker", "发出来是大图：确认这一项开着；协议端显示不了小表情才关"),
        ),
    },
    {
        "id": "private",
        "symptom": "私聊里不发",
        "look": "面板「最近几轮」：私聊那几轮是不是「私聊关着」「不在范围里」。私聊只发通用的图，只在一个群的机器人多半没有："
                "把表情包管理器的包复制到本插件数据目录的 import_packs/ 下、面板「导入」（导入的算通用的），或者 AstrBot 管理员私聊把图跟「/表情包 收」一起发（私聊收的算通用的）",
        "fix": (
            ("plugin:serve.private", "确认开着（只发通用的图：至少 2 个群用过的、导入的、AstrBot 管理员私聊收的）"),
        ),
    },
    {
        "id": "junk",
        "symptom": "收了截图、照片、聊天记录，或者有群友不想被记",
        "look": "面板里那张点「禁用」，日志里看「不收」的原因。不想被记的群友自己发「/表情包 别记我」就行（只管他自己）",
        "fix": (
            ("plugin:collect.rule_screenshot", "确认开着"),
            ("plugin:collect.rule_text", "确认开着"),
            ("plugin:collect.rule_photo", "确认开着"),
            ("plugin:learn.extra_rules", "写上「另外还不收什么」"),
            ("plugin:collect.skip_users", "不想被记的：把他的 QQ 号填进来"),
            ("plugin:learn.send_usage", "在意隐私的话关掉：认图时不带群友原话"),
        ),
    },
    {
        "id": "cost",
        "symptom": "认图花钱太快",
        "look": "面板「花费」：今天认了几张、每张多少 token；发「/表情包 体检」：看图模型是不是退到了对话模型",
        "fix": (
            ("plugin:learn.daily", "调小"),
            ("plugin:learn.vision_provider_id", "选一个便宜的看图模型（留空时可能退到对话模型）"),
            ("plugin:learn.use_seememe", "装了看图懂梗的话确认开着：它认过的直接用、不花钱"),
        ),
    },
    {
        "id": "other",
        "symptom": "上面都不是 / 不知道哪里不对",
        "look": "发「/表情包 体检」（只读，不改设置），按它说的改；面板「体检」页看全部明细。还不行就把体检结果（已经打码）贴到「反馈」",
        "fix": (),
    },
)
FAQ_NO_FIX = "按体检说的改"  # 「改哪项」那一格没写具体项时（面板 renderFaq 也写这句）


def faq_refs():
    """表里提到的所有配置项（单测拿去对）"""
    return [r for e in FAQ for r, _how in e["fix"]]


def faq_rows(schema=None):
    """给面板 / README：[{id, symptom, look, fix: [{ref, name, where, how}]}]"""
    out = []
    for e in FAQ:
        fx = []
        for ref, how in e["fix"]:
            if ref.startswith("plugin:"):
                name = desc_of(ref[7:], schema) or ref[7:]
            else:
                w = ASTR.get(ref[8:], "")
                m = re.search(r"「([^」]+)」", w)
                name = m.group(1) if m else ref
            fx.append({"ref": ref, "name": name, "where": ref_where(ref, schema), "how": how})
        out.append({"id": e["id"], "symptom": e["symptom"], "look": e["look"], "fix": fx})
    return out


def faq_md(schema=None):
    """README「常见问题」那张表（Markdown）：跟面板「哪里不对」（renderFaq：每项「在哪 → 怎么改」）同一份数据，
    「在哪」跟体检一样由 ref 算（ref_where）。改了 FAQ 或者配置的中文名，就重新生成 README 里这张表（tests/test_docs.py 会对）"""
    lines = ["| 症状 | 先看什么 | 改哪项 |", "|---|---|---|"]
    for e in faq_rows(schema):
        fx = "；".join((f"{x['where']} → " if x["where"] else "") + x["how"] for x in e["fix"]) or FAQ_NO_FIX
        lines.append(f"| {e['symptom']} | {e['look']} | {fx} |")
    return "\n".join(lines)
