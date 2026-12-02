# -*- coding: utf-8 -*-
"""体检（sticker-10，统一做法三；v0.3.0 起照十.1 分四级）：「/表情包 体检」、面板 doctor 接口、开机日志用同一份 —— 纯函数，不 import astrbot / fishkit。

modules/doctor_mod 收集「事实」（f，一个 dict）→ run_all(f) → 三.2 的结构：
  {"plugin", "name", "version", "astrbot", "at", "summary": {"error", "warn", "info", "ok", "skip"}, "items": [...],
   "peers": {"known": [认得的同类插件], "installed": [装了的]}}
每一项（item）：{"id", "group", "status", "title", "now", "why", "fix", "where", "ref", "scope"}，error / warn 能对上常见问题的另带
  "faq": {"q": README「常见问题」里那一条的症状（一字不差）, "a": 一两句怎么办}
  status（十.1）：error 要处理（功能不工作、会漏出不该发的）/ warn 建议（能用，但会多花钱、会重复、会被盖住，而且是用户自己改出来的）/
    info 提示（AstrBot 的出厂设置、这一版 AstrBot 缺接口但有退路、没另选看图模型、已经自动让给别的插件了、刚装上库是空的……
    知道一下就行，不亮状态条）/ ok 正常 / skip 查不了（不算问题）。item(..., tip=True) 是老写法，现在直接出 info。
  scope：global 或 group:群#xxxx（群里发指令只给 global 和本群的：visible）
  ref（统一做法十一.1 / 十一.2）：要去改的那一项 —— plugin:分组.键（本插件配置）/ astrbot:键或地方（AstrBot 自己的设置、页面）/
    card:reload（本插件卡片上的按钮）/ panel:（本插件面板）/ peer:<插件目录名>（别的插件的配置）/ outside:一句话（WebUI 外面）。
    where 那句话由 ref 算（where_of → fishkit 1.3.0 的 where_text：9 个插件同一张位置表，两版 WebUI 上真有的叫法、一字不差；
    v0.3.0 起本插件不再自己抄一份 AstrBot 位置表）。体检传这一版 AstrBot 的版本（只写这一版的点法）；README 那张表传 ""（两版都写）。
    面板 doctor 接口出去之前 main 再用 fishkit.check_attach 从 ref 推出「去改」（go：白名单里的项就地改，别的复制直达地址 + 点法）。
  refs：这一项提到的所有地方（单测拿去对中文名）；first：「新手先做」（全新安装最该做的那两条提示：群里的体检多列的提示先挑它）。
run_all：一项一项跑（CHECKS），单项抛异常 → skip「这一项查不了：原因」，不影响别的项；按 要处理 → 建议 → 提示 → 正常 → 查不了 排好，
  error / warn 配上常见问题（faq_for），另带 peers（「同类插件：认得 N 个，现在装了 M 个」）。
一句话状态、「/表情包 统计」第一行、聊天里的体检、开机日志：modules/doctor_mod 交给 fishkit 1.2.0 的 check_headline /
  check_status_line / check_chat / check_log（9 个插件同一套写法），这里不再自己拼；聊天里全局那项和本群那项一字不差时只列一次（dedupe）。
FAQ（症状 → 先看什么 → 改哪项）：README「常见问题」（faq_md 生成）、体检里每一项下面那条常见问题（faq）用同一份。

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
  tz {"label", "doctor", "name"} / yields [同类插件表（core/yields）的 id] / family {"seememe", "aiguard", "alive"} / counts（lib.counts()）
  pending_max / turns（core/turnlog 的 summary：在群里 = 本群，不然 = 所有群）
  holds（v0.3.0，十一.4）：面板「这一阵」现在有几条临时设置（只有个数：群里也看得到，不点别的群）；没有 / 没给 → 不出这一项
  group 里另有 cfg_name：这个群跟的是哪份 AstrBot 配置文件（「这个群会走流式」那一项写出来，免得改错了那份）
不写真实号码：群只认 doctor_mod 给的「群#xxxx」；模型 ID、配置文件名这些用户自己起的名字里 5 位以上的数字也打掉（scrub）。
"""

import re
import time

from . import turnlog as T
from . import yields as Y
from .conf import as_list, num, streaming_on, truthy

NAME = "鱼力max · 表情包懂你"
CMD = "/表情包 体检"
TRY_CMD = "/表情包 试"
STATUS = ("error", "warn", "info", "ok", "skip")  # 跟 fishkit.CHECK_LEVELS 一样（十.1）
STATUS_NAME = {"error": "要处理", "warn": "建议", "info": "提示", "ok": "正常", "skip": "查不了"}
TESTED = ("4.29.4", "4.30.0b2")  # 测过的 AstrBot（4.30.0-beta.2 规整成 4.30.0b2 再比）
NO_DECISION = ((4, 29, 0), (4, 29, 3))  # 这几版没有 context.decision（4.29.4 才加；本插件本来就不用它）
CHAT_MAX = 6  # 群里最多列几条问题（跟 fishkit.CHECK_CHAT_MAX 一样）
PRIVATE_MAX = 20  # 私聊里（AstrBot 管理员）最多列几条
CACHE_SEC = 60  # 体检结果缓存多久
GAP_SEC = 30  # 同一个群多久只回一次
HEARD_OK = 600  # 这么多秒内收到过 QQ 群消息 = 连着
ADV = "（先打开这一组的「显示高级项」）"  # fishkit.plugin_where 给组里的高级项加的那一句（单测对）
DENY = "（系统提示）体检只给群主、群管理员和 AstrBot 管理员看。"
TRY_DENY = "（系统提示）「/表情包 试」只给群主、群管理员和 AstrBot 管理员用。"
CHAT_DAILY = 5  # 退到对话模型认图时自动认每天最多几张（跟 modules/learn_mod.CHAT_DAILY 一样；单测对）
# 跟北京时间一样的时区名：机器上没装 tzdata、认不出时本插件按北京时间算，结果一样 → 只提示一句（照群管说了算的写法）
SAME_AS_BEIJING = ("asia/shanghai", "asia/chongqing", "asia/chungking", "asia/harbin", "prc", "asia/hong_kong", "asia/macau",
                   "asia/taipei", "asia/singapore")

G_VER, G_PLAT, G_SW, G_CAP = "版本", "平台", "开关", "能力"
G_MODEL, G_COST, G_STORE, G_TZ = "看图模型", "花费", "存档", "时区"
G_ASTR, G_PEER, G_OWN = "AstrBot 设置", "和别的插件", "本插件"

# 去哪改（十一.1）：fishkit 1.3.0 的位置表（where_text）。core 不 import fishkit（单测把 core 当顶层包导入），main.py 导入时挂上：
#   CK.WHERE = lambda ref, schema=None, astrbot="": fk.where_text(ref, schema=schema, plugin=…, name=…, astrbot=astrbot)
# 只读 core 的单测（test_docs 生成 README 那张表、test_checkup）自己载 fishkit 再挂上；没挂（不该出现）→ 退回只写名字
WHERE = None
UPGRADE = "astrbot:update"  # 升级 AstrBot：右上角「⋮ 选项」→「更新 AstrBot」
VISION = "plugin:learn.vision_provider_id"
MODALITIES = "astrbot:provider.modalities"  # 模型提供商 → 那一家 → 那个模型 →「模型能力」
STREAM = "astrbot:provider_settings.streaming_response"
DATA_DIR = "data/plugin_data/astrbot_plugin_fatfish_sticker/"
STORE_WHERE = f"数据目录：AstrBot 的 {DATA_DIR}（桌面版在用户目录的 .astrbot/data 里，Docker 在容器里）"
DISK = "outside:数据目录所在的磁盘（空间、权限）"
DATA_REF = f"outside:本插件的数据目录（{DATA_DIR}）"
NAPCAT = "outside:协议端（NapCat 等）那边"
IMPORT_WHERE = ("outside:把表情包管理器的包文件夹（在 data/plugin_data/meme_manager/packs/ 下面）整个复制到 "
                f"{DATA_DIR}import_packs/ 下面")
# fishkit.session_allows 给的依据（how）→ 那个关掉的东西在 AstrBot 哪里（4.29.4「自定义规则」/ 4.30「管理会话配置映射」各写各的）
SESSION_REF = {
    "whitelist": "astrbot:platform_settings.id_whitelist", "blacklist": "astrbot:platform_settings.id_blacklist",
    "disabled_plugins": "astrbot:disabled_plugins", "plugin_set": "astrbot:plugin_set",
    "provider_settings.enable": "astrbot:provider_settings.enable", "session_plugin_config": "astrbot:session.plugins",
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
    """5 位以上的数字 →「[号]」（模型 ID、配置文件名、报错里可能带着号码；跟日志里那道过滤的写法一样）"""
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


# ───────── 配置项在哪改（十一.1：一律交给 fishkit 的位置表）─────────
def desc_of(key, schema=None):
    """「serve.streaming」→ _conf_schema.json 里它的 description（中文名）；拿不到 → ''"""
    g, _, k = str(key or "").partition(".")
    try:
        if not k:
            return str((schema or {})[g]["description"])
        return str((schema or {})[g]["items"][k]["description"])
    except Exception:  # noqa: BLE001
        return ""


def where_of(ref, schema=None, astrbot=""):
    """ref → 去哪改那一句：交给 WHERE（fishkit 1.3.0 的 where_text —— plugin:组.键 →「插件卡片上的齿轮 →「学表情包」→「中文名」
    （先打开这一组的「显示高级项」）」，记哪些表情包那一组写「「还要调别的」选「记哪些表情包」」；astrbot:键 →「配置文件 → AI →
    通用设置 → 消息处理 →「流式输出」」这种两版 WebUI 上真有的点法，astrbot 给了版本就只写那一版的）。
    没挂 WHERE（只有不经过 main.py、又没自己挂的单测）→ 退回只写名字"""
    if callable(WHERE):
        try:
            return str(WHERE(ref, schema, astrbot) or "")
        except Exception:  # noqa: BLE001  拼字出错：退回只写名字
            pass
    kind, _, key = str(ref or "").partition(":")
    if kind == "plugin":
        return f"插件卡片上的齿轮 →「{desc_of(key, schema) or key}」"
    if kind == "outside":
        return f"在 WebUI 外面：{key}" if key else "在 WebUI 外面"
    return key


def ver_of(f):
    """事实里的 AstrBot 版本（where 只写这一版的点法）；读不到 → ''（两版都写）"""
    v = (f or {}).get("astrbot")
    return "" if isinstance(v, Err) else str(v or "")


def _schema(f):
    s = (f or {}).get("schema")
    return s if isinstance(s, dict) else None


def W(f, ref):
    """检查函数里用：ref → 这一版 AstrBot 的去哪改（拼进 fix 那种）"""
    return where_of(ref, _schema(f), ver_of(f))


def item(id_, group, status, title, *, now="", why="", fix="", ref="", where=None, scope="global", tip=False, refs=None, f=None,
         short="", first=False, go_ref=""):
    """一项体检结果（三.2）。where 不给 = 按 refs（不给 = [ref]）一个个算出来、用「；」连；ref 不给 = refs 的第一个。
    short：一句话状态里「→」后面那截（不给就取 fix 的第一句，fishkit.check_headline 取）；tip=True 是老写法 = info；
    first：「新手先做」（十一.2：全新安装最该做的 1～2 条提示）；go_ref：面板「去改」要改的另一项（ref 指着的不在白名单时）"""
    if tip:
        status = "info"
    rs = [r for r in (refs if refs is not None else [ref]) if r]
    if where is None:
        where = "；".join(w for w in (W(f, r) for r in rs) if w)
    out = {"id": str(id_), "group": group, "status": status if status in STATUS else "skip", "title": title,
           "now": now, "why": why, "fix": fix, "where": where, "ref": ref or (rs[0] if rs else ""), "scope": scope}
    if short:
        out["short"] = short
    if rs:
        out["refs"] = rs
    if first:
        out["first"] = True
    if go_ref:
        out["go_ref"] = go_ref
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
    # 没测过的版本只提示（十.1：装的是哪版 AstrBot 不是用户配错了；4.30 正式版一出来新装的人都会这样）
    return item("core.version", G_VER, "info", "AstrBot 版本没测过", now=f"插件 v{pv} · AstrBot {clip(v, 24)}{extra}",
                why="测过的是 4.29.4 和 4.30.0b2：别的版本发送、钩子的细节可能不一样（不一样的地方下面「能力」那几项会报出来）",
                fix="遇到问题时换回测过的版本；或者留意下面「能力」那几项", ref=UPGRADE, f=f)


def chk_platform(f):
    if (f or {}).get("booting"):
        return item("core.platform", G_PLAT, "skip", "QQ 平台", now="开机时平台还没加载：加载完会再查一遍", f=f)
    p = need(f, "platforms")
    qq = list(p.get("qq") or [])
    ref = "astrbot:platforms"
    if not qq:
        return item("core.platform", G_PLAT, "error", "没有 QQ（aiocqhttp）平台", now="AstrBot 里没接 QQ",
                    why="这个插件只在 QQ 上收、发表情包（靠 QQ 的表情包标记认图，发成表情包样式也只有 QQ 有）",
                    fix="点「创建机器人」，加一个 OneBot v11（aiocqhttp），再让 NapCat 这类协议端连上来", ref=ref, f=f)
    n = sum(int(x.get("n") or 0) for x in qq if x.get("connected"))
    heard = (f or {}).get("heard")
    if any(x.get("connected") for x in qq):
        return item("core.platform", G_PLAT, "ok", "QQ 平台", now=f"QQ 已连上（{max(1, n)} 个号）", ref=ref, f=f)
    if heard is not None and float(heard) < HEARD_OK:
        return item("core.platform", G_PLAT, "ok", "QQ 平台", now=f"QQ 连着（{ago(heard)}收到过群消息）", ref=ref, f=f)
    if all(x.get("connected") is None for x in qq):
        return item("core.platform", G_PLAT, "skip", "QQ 平台", now="接了 QQ，看不出连没连上（这一版的适配器读不到连接表）", f=f)
    # 要改的在协议端（WebUI 外面）：去哪改写「机器人」那一页（对照着看地址、端口、token），协议端那边写进改法
    return item("core.platform", G_PLAT, "warn", "QQ 还没连上", now="接了 QQ，协议端没连过来",
                why="收不到群消息、发不出去：不收、不发",
                fix="看协议端（NapCat 等）那边的反向 WebSocket 设置：地址、端口、token 要跟这里配的那个机器人对上", ref=ref, f=f)


def chk_enabled(f):
    if _flag(f, "basic.enabled", True):
        return item("core.enabled", G_SW, "ok", "插件的「开启」", now="开着", ref="plugin:basic.enabled", f=f)
    return item("core.enabled", G_SW, "warn", "插件的「开启」关着", now="关着",
                why="不收、不认、不挑图、不发图（回复里万一写着标记，照样去掉）", fix="打开", ref="plugin:basic.enabled", f=f)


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
                    why="这个群不挑图、不发图", fix="把这个群加进名单（名单留空 = 所有群）",
                    refs=["plugin:basic.groups", "plugin:serve.groups"], scope=sc, f=f)
    if not g.get("collect_on"):
        return item("core.groups.here", G_SW, "info", "这个群只发不收", now="不在「只在这些群里收」的名单里：照样发，不记群友发的表情包",
                    why="这个群的用法不进库（别的群学的照样能发）", fix="要它也学：把这个群加进「只在这些群里收」",
                    refs=["plugin:collect.groups"], scope=sc, f=f)
    return item("core.groups.here", G_SW, "ok", "这个群", now="收、发都开着", refs=refs, scope=sc, f=f)


def _session_ref(s):
    """会话设置关了东西 → 那个东西在 AstrBot 哪里（fishkit.session_allows 给的依据 how + 原因 why）"""
    how, why = str(s.get("how") or ""), str(s.get("why") or "")
    for k, ref in SESSION_REF.items():
        if k in how.split(","):
            return ref
    if "session_service_config" in how.split(","):
        return "astrbot:session.llm" if "AI" in why else "astrbot:session.enable"
    return "astrbot:session"


def chk_session(f):
    g = (f or {}).get("group")
    if not isinstance(g, dict):
        return item("core.session", G_SW, "skip", "会话设置", now="在群里发「/表情包 体检」时按本群查（4.30 的会话覆盖、4.29.4 的「自定义规则」）", f=f)
    s = g.get("session")
    if isinstance(s, Err) or not isinstance(s, dict):
        why = s.why if isinstance(s, Err) else "读不到"
        return item("core.session", G_SW, "skip", "这个群的会话设置", now=f"查不了：{why}", scope=_gscope(f), f=f)
    if s.get("ok", True):
        return item("core.session", G_SW, "ok", "这个群的会话设置", now="没关本插件、没关 AI、没停用这个会话", scope=_gscope(f), f=f)
    return item("core.session", G_SW, "info", "这个群的会话设置关了东西", now=clip(scrub(s.get("why") or "关了"), 40),
                why="会话里关了本插件 / AI / 整个会话时，这个群不挑图、不发图（是 AstrBot 那边设的）",
                fix="要它在这个群发：把这一项打开（AstrBot 管理员在 WebUI 里改）", ref=_session_ref(s), scope=_gscope(f), f=f)


# ───────── 能力（统一做法一.5 表里本插件用到的每一行）─────────
# 这一版 AstrBot 缺某个钩子 / 接口、但有退路的：提示（十.1：不是用户配错的）；缺了就整个用不了的（本轮临时段）：要处理
def chk_temp_part(f):
    if _caps(f).get("temp_part"):
        return item("cap.temp_part", G_CAP, "ok", "挑的表情包只告诉模型这一轮", now="不进对话记录、不改系统提示", f=f)
    return item("cap.temp_part", G_CAP, "error", "这个 AstrBot 没有「本轮临时段」：一张都不发", now="这一版拿不到 TextPart.mark_as_temp",
                why="挑出来的表情包只写进这一轮（不往对话记录、系统提示里塞）：拿不到就一轮都不挑、不发图",
                fix="升级到测过的 AstrBot 版本（4.29.4 / 4.30.0b2）", ref=UPGRADE, f=f)


def chk_send_wrap(f):
    c = _caps(f)
    ref = "plugin:serve.qq_sticker"
    if not _flag(f, "serve.qq_sticker", True):
        return item("cap.send_wrap", G_CAP, "ok", "发成表情包样式", now="关着：发普通大图、夹在字里", ref=ref, f=f)
    qq = c.get("qq_sticker") or {}
    if not qq.get("sticker"):
        return item("cap.send_wrap", G_CAP, "info", "这个 AstrBot 上发不成表情包样式",
                    now=f"建不出表情包组件（{clip(qq.get('why') or '不知道为什么', 30)}）：发普通大图",
                    why="QQ 里显示成占半屏的大图，不是群友甩的那种小表情；有字的那一轮图夹在字里",
                    fix="换到测过的 AstrBot 版本；不想看到这一条，就关掉「QQ 上发成表情包样式（小图）」（效果一样）",
                    refs=[UPGRADE, ref], f=f)
    sw = c.get("send_wrap") or {}
    if sw.get("ok") is False:
        return item("cap.send_wrap", G_CAP, "info", "这个 AstrBot 上发不成表情包样式",
                    now=clip(sw.get("why") or "QQ 适配器不是核对过的那种", 40) + "：发普通大图",
                    why="QQ 里显示成占半屏的大图；有字的那一轮图夹在字里",
                    fix="换到测过的 AstrBot 版本；不想看到这一条，就关掉「QQ 上发成表情包样式（小图）」（效果一样）",
                    refs=[UPGRADE, ref], f=f)
    tail = "" if sw.get("ok") else "（QQ 适配器加载以后才看得出包不包得上）"
    return item("cap.send_wrap", G_CAP, "ok", "发成表情包样式", now="能：只剩表情包时换成小表情" + tail, ref=ref, f=f)


def chk_stream_wrap(f):
    s = _caps(f).get("stream_wrap") or {}
    if s.get("ok") is None:
        return item("cap.stream_wrap", G_CAP, "skip", "流式输出那一轮也能发", now="还看不出（QQ 适配器加载以后才看得出）", f=f)
    if s.get("ok"):
        return item("cap.stream_wrap", G_CAP, "ok", "流式输出那一轮也能发", now="包得上：开着流式时字里的标记边发边去掉，说完再单独补一张", f=f)
    return item("cap.stream_wrap", G_CAP, "info", "这个 AstrBot 上流式那一轮发不了表情包", now=clip(scrub(s.get("why") or "包不上 send_streaming"), 40),
                why="开着流式的那一轮不挑图、不发图（AstrBot 的「流式输出」开着时，下面那一项会标成要处理）", fix="换到测过的 AstrBot 版本",
                ref=UPGRADE, f=f)


def chk_after_sent(f):
    if _caps(f).get("after_message_sent"):
        return item("cap.after_sent", G_CAP, "ok", "有字的那一轮先发字、再单独补一张", now="有 after_message_sent", f=f)
    return item("cap.after_sent", G_CAP, "info", "这个 AstrBot 上表情包只能夹在字里发", now="没有 after_message_sent：有字的那一轮表情包夹在字里（普通大图）",
                why="QQ 里表情包跟字挤在一条里、显示成大图", fix="换到测过的 AstrBot 版本", ref=UPGRADE, f=f)


def chk_agent_done(f):
    if _caps(f).get("on_agent_done"):
        return item("cap.agent_done", G_CAP, "ok", "存对话记录前擦掉标记", now="有 on_agent_done", f=f)
    return item("cap.agent_done", G_CAP, "info", "这个 AstrBot 上对话记录里会留着标记", now="没有 on_agent_done：对话记录里会留着「[表情包:编号]」",
                why="模型以后会照着记录里的标记写（发出去前照样会去掉，只是多费 token）", fix="换到测过的 AstrBot 版本", ref=UPGRADE, f=f)


def chk_waiting(f):
    if _caps(f).get("on_waiting_llm_request"):
        return item("cap.waiting", G_CAP, "ok", "认得出别的插件让模型回话", now="有：别的插件 / 定时任务让模型回话的那一轮默认不挑图", f=f)
    return item("cap.waiting", G_CAP, "info", "这个 AstrBot 上认不全别的插件让模型回话", now="没有 on_waiting_llm_request：只在回话请求那一步认",
                why="别的插件用 request_llm 发起的回话认不出来，当群友照常挑图（翻译、总结后面可能跟一张图）", fix="换到测过的 AstrBot 版本",
                ref=UPGRADE, f=f)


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
    # 有退路（取不回就用别的那份；撤不了 QQ 本来就常不让撤）：提示。要改的在协议端（WebUI 外面），不指 AstrBot 的「机器人」页
    return item(f"cap.{name}", G_CAP, "info", title + "调不通", now=f"这次运行里调了 {fail} 次都没成", why=bad,
                fix="协议端更新到新版本", ref=NAPCAT, f=f)


def chk_get_msg(f):
    return chk_api(f, "get_msg")


def chk_delete_msg(f):
    return chk_api(f, "delete_msg")


def chk_web(f):
    if _caps(f).get("web"):
        return item("cap.web", G_CAP, "ok", "面板能用", now=W(f, "panel:"), ref="panel:", f=f)
    return item("cap.web", G_CAP, "info", "这个 AstrBot 上面板用不了", now="这一版 AstrBot 没有插件页面的接口",
                why="看不了库、改不了单张、导入不了", fix="看「/表情包 统计」「/表情包 体检」；或者换到测过的版本", ref=UPGRADE, f=f)


def chk_errors(f):
    how = ("4.30：看 on_agent_done 的 run_end_reason" if _caps(f).get("run_end_reason")
           else "4.29.4：认 AstrBot 的报错文案、人格自定义的报错，加上 on_agent_done 带 role=err 的那一路")
    return item("cap.errors", G_CAP, "ok", "认得出模型报错", now=how, why="只用来不在报错的那条后面补图", f=f)


# ───────── 看图模型 ─────────
def chk_vision(f):
    if (f or {}).get("booting"):
        return item("model.vision", G_MODEL, "skip", "看图模型", now="开机时模型还没加载完：平台加载完会再查一遍", f=f)
    v = need(f, "vision")
    ref = VISION
    models = [clip(scrub(m), 30) for m in (v.get("image_models") or []) if str(m or "").strip()]
    listed = "、".join(models[:5]) + (f" 等 {len(models)} 个" if len(models) > 5 else "")
    if not v.get("ok"):
        return item("model.vision", G_MODEL, "error", "没有能看图的模型",
                    now=clip(scrub(v.get("how") or "认不了"), 40) + "；勾了图像能力的模型：" + (listed or "一个都没有"),
                    why="新见到的表情包认不了（只能用看图懂梗认过的），库长不起来",
                    fix="选一个能看图的便宜模型；一个能看图的都没有：先去「模型提供商」加一个，或者给真能看图的那个勾上「模型能力」里的图像"
                        "（只能看字的模型别勾，勾了认出来也是瞎猜）",
                    refs=[ref, MODALITIES], f=f)
    mid = clip(scrub(v.get("id") or ""), 30)
    how = clip(scrub(v.get("how") or ""), 30)
    notes, status, title = [], "ok", "看图模型"
    # 十.1：选了的模型找不到了、选了个没勾图像能力的 = 用户改出来的 → 建议；只是没另选、退到了对话模型 → 提示（新手先做）
    if v.get("chat_model"):
        status, title = "info", "认图在用对话模型（没另选看图模型）"
        notes.append(f"在用对话模型认图，每天最多 {CHAT_DAILY} 张；想认得多又省钱就另选一个便宜的看图模型")
    if v.get("image_ok") is False:
        status, title = "warn", "看图模型没勾图像能力"
        notes.append(f"「{mid}」的模型能力里没勾图像：要是它看不了图，认出来的就是瞎猜的")
    if v.get("missing"):
        status, title = "warn", "配置里选的看图模型找不到了"
        notes.insert(0, f"配置里选的「{clip(scrub(v['missing']), 24)}」找不到了（改了名或删了），退到了下一路")
    if status == "ok":
        return item("model.vision", G_MODEL, "ok", "看图模型", now=f"{mid}（{how}）", ref=ref, f=f)
    others = [m for m in models if m != mid]
    now = f"{mid}（对话模型）" if v.get("chat_model") else f"{mid}（{how}）"
    fix = "选一个便宜、能看图的模型" + ("（勾了图像能力的还有：" + "、".join(others[:5]) + "）" if others else "")
    if status == "info" and not others:  # 全新安装只有一个对话模型：下拉里没第二个可选（C10）
        fix += "；只有这一个模型的话，先去「模型提供商」加一个便宜的看图模型（配置里选模型的下拉最下面也能「创建提供商」）"
    return item("model.vision", G_MODEL, status, title, now=now, why="；".join(notes), fix=fix,
                refs=[ref, MODALITIES] if v.get("image_ok") is False else [ref], first=status == "info", f=f)


# ───────── 花费 ─────────
def chk_spend(f):
    s = need(f, "spend")
    a, m = s.get("learn") or {}, s.get("learn_manual") or {}
    now = (f"今天认图 {int(a.get('calls') or 0)} / {int(a.get('cap') or 0)} 次（失败 {int(a.get('fail') or 0)}）· "
           f"面板重新认 {int(m.get('calls') or 0)} / {int(m.get('cap') or 0)} 次")
    if s.get("breaker_until"):
        return item("cost.learn", G_COST, "warn", "认图连续失败，先停一会儿",
                    now=now + f"；连续失败 {int(s.get('streak') or 0)} 次，{s.get('breaker_hm') or '过一会儿'} 之前先不认",
                    why="看图模型连着失败：先停 10 分钟，免得一天的名额耗在报错上", short="看日志里认图为什么没成",
                    fix=f"看日志（{W(f, 'astrbot:logs')}，搜 [表情包懂你]）里认图没成的原因（模型挂了、欠费、超时）；"
                        "好了以后自动接着认，老是不成就换一个看图模型",
                    ref=VISION, f=f)
    daily = num(_conf(f, "learn.daily", 10), 10, 0, 500)
    seememe = bool(((f or {}).get("family") or {}).get("seememe"))
    if daily == 0 and not seememe:
        return item("cost.learn", G_COST, "warn", "每天最多认 0 张", now=now,
                    why="不调看图模型认新图：只能用看图懂梗认过的，没装看图懂梗时库长不起来", fix="调成 5～10", ref="plugin:learn.daily", f=f)
    return item("cost.learn", G_COST, "ok", "今天认图", now=now, ref="plugin:learn.daily", f=f)


# ───────── 存档 ─────────
_STORE = {"library": ("library.json（表情包库）", "store.library"), "state": ("state.json（认图的账、连续失败先停、下载计数）", "store.state")}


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
    file_ = name.split("（", 1)[0]
    if s.get("readonly") or lf == "unreadable":
        return item(iid, G_STORE, "error", name + "读不了", now="只读：这次运行不写盘",
                    why=health or "多半被杀毒 / 同步盘 / 备份软件占着：这次运行里的变化（新认的、计数）重启就没了",
                    fix=f"让杀毒 / 同步盘 / 备份软件放开数据目录里的 {file_}，再重载插件（{W(f, 'card:reload')}）",
                    where=STORE_WHERE, ref="card:reload", f=f)
    if s.get("error"):
        return item(iid, G_STORE, "error", name + "写不进去", now=clip(scrub(s["error"]), 60),
                    why="新认的、发过的记录写不到盘上，重启会丢", fix="看看数据目录所在磁盘的空间、这个目录能不能写",
                    where=STORE_WHERE, ref=DISK, f=f)
    if lf == "broken":
        return item(iid, G_STORE, "warn", name + "坏过", now=health or "坏了、备份也读不了：从空的开始",
                    why="以前的记录没了（坏的那份改名成 .broken 留着）", fix=f"不用管；想找回就看看数据目录里 {file_} 旁边改名成 .broken 的那份",
                    where=STORE_WHERE, ref=DATA_REF, f=f)
    if lf.startswith("backup:"):
        return item(iid, G_STORE, "warn", name + "用了备份", now=health or "坏了，用了备份", why="最近几个小时的变化可能没了",
                    fix=f"不用管；坏的那份在数据目录里 {file_} 旁边，改名成 .broken 留着", where=STORE_WHERE, ref=DATA_REF, f=f)
    return item(iid, G_STORE, "ok", name, now="正常 · " + tail, f=f)


def chk_store_library(f):
    return _store_one(f, "library")


def chk_store_state(f):
    return _store_one(f, "state")


def chk_tz(f):
    t = need(f, "tz")
    doc, name = str(t.get("doctor") or ""), str(t.get("name") or "").strip()
    if doc and name.lower() in SAME_AS_BEIJING:  # 认不出也是按北京时间算：结果一样（多半是机器上没装 tzdata）→ 提示
        return item("core.tz", G_TZ, "info", f"时区「{clip(name, 30)}」按北京时间算", now=clip(scrub(doc), 80),
                    why="按北京时间算跟这个时区一样，每天的名额、「今天」的统计不会错；只是换别的时区之前得先装上时区数据",
                    fix=f"不用改；要换时区就先给 AstrBot 装上 tzdata（{W(f, 'astrbot:pip')}）", ref="astrbot:timezone", f=f)
    if doc:
        return item("core.tz", G_TZ, "warn", "时区没生效", now=clip(scrub(doc), 80), why="每天的名额、「今天」的统计按这个钟分天",
                    fix=f"填 IANA 时区名（比如 Asia/Shanghai）；Windows 上还要装 tzdata（{W(f, 'astrbot:pip')}）",
                    ref="astrbot:timezone", f=f)
    return item("core.tz", G_TZ, "ok", "时区", now=f"按{t.get('label') or '北京时间'}分天", ref="astrbot:timezone", f=f)


# ───────── AstrBot 自带设置里会打架的（三.5；有几份配置文件就每份都查）─────────
def _stream_item(f, iid, on, title_on, *, title_ok="流式输出", group=G_ASTR, scope="global", suffix="", note=""):
    """流式那一项（全局按每份配置文件、群里按这个群生效的配置）：开着 + 包得上 → 正常（说完再补一张）；
    开着 +「开着流式输出时也发」关着 / 包不上 → 要处理（这一轮不发图）。
    ref 指要改的那一项：「开着流式输出时也发」关着 → 它（面板里就地打开）；包不上 → AstrBot 的「流式输出」（关掉）。
    note：「改：」后面再补的一句（群里那项写这个群跟的是哪份配置文件）"""
    ours = "plugin:serve.streaming"
    if not on:
        return item(iid, group, "ok", title_ok + suffix, now="关着", ref=STREAM, scope=scope, f=f)
    wrap = (_caps(f).get("stream_wrap") or {}).get("ok")
    if not _flag(f, "serve.streaming", True):
        return item(iid, group, "error", title_on + suffix, now="开着流式、「开着流式输出时也发」关着：这一轮不发图",
                    why="QQ 上流式是边生成边发：流式的那一轮不挑图、不发图",
                    fix="打开「开着流式输出时也发」（说完再单独补一张），或者关掉 AstrBot 的「流式输出」" + note,
                    refs=[ours, STREAM], scope=scope, f=f)
    if wrap is False:
        return item(iid, group, "error", title_on + suffix, now="开着流式、这一版 AstrBot 包不上 send_streaming：这一轮不发图",
                    why="字边生成边发出去，来不及把标记换成图：流式的那一轮不挑图",
                    fix=f"关掉；或者换到测过的 AstrBot 版本（{W(f, UPGRADE)}）" + note, ref=STREAM, scope=scope, f=f)
    tail = "" if wrap else "（包不包得上，QQ 适配器加载以后才看得出）"
    return item(iid, group, "ok", title_ok + suffix, now="开着流式：说完再单独补一张" + tail, refs=[STREAM, ours], scope=scope, f=f)


def chk_streaming(f):
    ps, many = _profiles(f)
    return [_stream_item(f, _pid("astr.streaming", i, many), streaming_on(_get(cfg, "provider_settings", {}) or {}),
                         "「流式输出」开着", suffix=_psuffix(n, many)) for i, (n, cfg) in enumerate(ps)]


def chk_stream_here(f):
    """这个群会不会走流式（按这个群生效的配置：4.30 带会话覆盖）。写出这个群跟的是哪份配置文件 —— 照着改默认那份可能白改（排查表 15）"""
    g = (f or {}).get("group")
    if not isinstance(g, dict):
        return []
    cfg = g.get("cfg")
    if isinstance(cfg, Err) or cfg is None:
        return item("own.stream_here", G_OWN, "skip", "这个群会不会走流式", now="读不到这个群生效的配置", scope=_gscope(f), f=f)
    on = streaming_on(_get(cfg, "provider_settings", {}) or {})
    cname = clip(_NUM4.sub("#", str(g.get("cfg_name") or "")), 16)
    suffix = f"（配置文件「{cname}」）" if cname else ""
    note = (f"（这个群跟的是配置文件「{cname}」：改那一份；4.30 在「配置文件」顶上的「管理会话配置映射」里看哪个群跟哪份）"
            if cname else "（改这个群跟的那份配置文件；4.30 在「配置文件」顶上的「管理会话配置映射」里看哪个群跟哪份）")
    return _stream_item(f, "own.stream_here", on, "这个群会走流式", title_ok="这个群会不会走流式", group=G_OWN, scope=_gscope(f),
                        suffix=suffix, note=note)


def _conv(f, iid, key, on, label, warn_now, ok_now):
    """TTS / 文转图 / 合并转发：表情包单独发（QQ 表情包样式那一路）→ 不受影响；不然 → 建议（是用户开的）。
    「QQ 上发成表情包样式」关着 → ref 指它（面板里就地打开就行）；开着、只是这一版 AstrBot 发不成 → ref 指 AstrBot 那一项（关掉它）"""
    ref, ours = f"astrbot:{key}", "plugin:serve.qq_sticker"
    if not on:
        return item(iid, G_ASTR, "ok", label, now="关着", ref=ref, f=f)
    if separate_send(f):
        return item(iid, G_ASTR, "ok", label, now=ok_now + "：表情包单独发，不受影响", ref=ref, f=f)
    if not _flag(f, "serve.qq_sticker", True):
        return item(iid, G_ASTR, "warn", label + "开着", now=warn_now, why="发出去的不是原样的一条：表情包跟着被换掉 / 打包",
                    fix="打开「QQ 上发成表情包样式（小图）」（有字的那一轮表情包单独发）；或者关掉 AstrBot 的这一项",
                    refs=[ours, ref], f=f)
    return item(iid, G_ASTR, "warn", label + "开着", now=warn_now + "（这一版 AstrBot 上表情包没法单独发）",
                why="发出去的不是原样的一条：表情包跟着被换掉 / 打包", fix="关掉这一项；或者换到测过的 AstrBot 版本（表情包能单独发）",
                refs=[ref, UPGRADE], f=f)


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
            out.append(item(iid, G_ASTR, "info", "「隔离对话」开着" + _psuffix(n, many), now="开着：群里每个人一个会话",
                            why="冷却、每个群最多发几张照样按群算（不会变成每人各算）；模型这一轮只看得到跟这个人的对话",
                            fix="不用改；想让群里共用一份对话记录就关掉", ref="astrbot:platform_settings.unique_session", f=f))
        else:
            out.append(item(iid, G_ASTR, "ok", "隔离对话" + _psuffix(n, many), now="关着", ref="astrbot:platform_settings.unique_session", f=f))
    return out


def chk_active_reply(f):
    """AstrBot 的「主动回复」（它插话时也走 request_llm）：按群友发起的算、照常挑图（serve_mod.builtin_request）——
    跟「别的插件让模型回话时也挑图」关着不冲突；写一条提示，免得以为插话的那几轮被当成插件请求"""
    ps, many = _profiles(f)
    out = []
    for i, (n, cfg) in enumerate(ps):
        iid = _pid("astr.active_reply", i, many)
        if not truthy(_get(cfg, "provider_ltm_settings.active_reply.enable"), False):
            out.append(item(iid, G_ASTR, "ok", "主动回复" + _psuffix(n, many), now="关着", ref="astrbot:provider_ltm_settings.active_reply.enable", f=f))
            continue
        turns = _flag(f, "serve.plugin_turns", False)
        out.append(item(iid, G_ASTR, "info", "「主动回复」开着" + _psuffix(n, many),
                        now="开着：AstrBot 自己插话的那几轮按群友发起的算，照常挑图"
                        + ("" if turns else "（「别的插件让模型回话时也挑图」关着只管别的插件）"),
                        why="冷却、每个群最多发几张照样管着；插话本来就比 @ 它的多",
                        fix="不用改；嫌表情包多就调小「每个群一段时间里最多发几张」",
                        refs=["plugin:serve.rate_max", "astrbot:provider_ltm_settings.active_reply.enable"], f=f))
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
            out.append(item(iid, G_ASTR, "info", "「管理员 ID」里没有 QQ 号" + _psuffix(n, many), now="只有「astrbot」这类不是 QQ 号的（AstrBot 的出厂设置）",
                            why="/表情包 禁（全局）、待审、通过、不收，和私聊里的体检认不出 AstrBot 管理员（群主、群管理员在本群照样能用）",
                            fix="把你的 QQ 号加进去（给机器人发 /sid 看）", ref="astrbot:admins_id", f=f))
    return out


# ───────── 同类插件（core/yields 的表）、兄弟插件：只列检测到装了的（十.1）─────────
def chk_yields(f):
    """装了的同类插件一个一条：我们能自动让开的 → 提示；让不开的（看不到它这一轮发不发 / 它接管了回话、要另开一项）、
    或者「别的插件这一条也发图时」选了「两张都发」→ 建议（一条回复可能跟两张 / 一张都不发）。
    ref：提示、让不开的 → peer:<它的目录名>（「去改」复制直达地址直接弹出它的配置）；要改我们这边的 → plugin:那一项（面板就地改）"""
    ids = list(need(f, "yields") or [])
    both = str(_conf(f, "serve.yield_images", "yield") or "yield") == "both"
    wf = (lambda ref: W(f, ref))
    out = []
    for pid in ids:
        e = Y.by_id(pid)
        if not e:
            continue
        theirs = str(e.get("where") or "")
        peer = "peer:" + Y.peer_dir(e)
        common = dict(now=clip(e.get("what") or "", 80), why=e.get("why") or "", f=f)
        if Y.SERVE not in (e.get("modules") or ()):
            out.append(item(f"peer.{pid}", G_PEER, "info", f"装了{e['label']}", where=Y.where_of(e, wf), ref=peer, **common))
            continue
        need_flag = e.get("needs")
        if need_flag and not _flag(f, need_flag, False):
            out.append(item(f"peer.{pid}", G_PEER, "warn", f"装了{e['label']}", fix=e.get("fix") or "",
                            ref="plugin:" + need_flag, **common))
        elif e.get("manual"):
            out.append(item(f"peer.{pid}", G_PEER, "warn", f"装了{e['label']}", where=theirs, ref=peer,
                            fix="它自己补发的那张我们看不到、让不开：嫌一条跟两张就关掉它的自动发图，或者关掉本插件", **common))
        elif both and not need_flag:
            out.append(item(f"peer.{pid}", G_PEER, "warn", f"装了{e['label']}", ref="plugin:serve.yield_images",
                            fix="选「只发别的插件那张」（默认），一条回复只跟一张" + (f"；或者在它那边关：{theirs}" if theirs else ""),
                            **common))
        else:
            out.append(item(f"peer.{pid}", G_PEER, "info", f"装了{e['label']}", where=Y.where_of(e, wf), ref=peer, **common))
    return out


def peers_of(f):
    """面板体检明细最后那行「同类插件：认得 N 个，现在装了 M 个」→ {"known": [名字], "installed": [名字]}；读不到 → None"""
    ids = (f or {}).get("yields")
    if isinstance(ids, Err) or not isinstance(ids, (list, tuple)):
        return None
    got = {str(x) for x in ids}
    return {"known": [e["label"] for e in Y.PLUGINS], "installed": [e["label"] for e in Y.PLUGINS if e["id"] in got]}


def chk_family(f):
    """兄弟插件（自家，联动不是让路）：只列装了的"""
    fam = (f or {}).get("family") or {}
    out = []
    if fam.get("seememe"):
        if _flag(f, "learn.use_seememe", True):
            out.append(item("peer.seememe", G_PEER, "ok", "看图懂梗：认过的表情包两边共用",
                            now="装了：它认过的直接用（不花钱、不扣名额）；它认表情包之前也先问我们认过没有", ref="plugin:learn.use_seememe", f=f))
        else:  # 用户自己关的、会多花钱 → 建议（十.1）
            out.append(item("peer.seememe", G_PEER, "warn", "装了看图懂梗、没用它认过的", now="「装了「看图懂梗」时，先用它词典里认过的」关着",
                            why="它认过的图我们还要再花钱认一遍", fix="打开", ref="plugin:learn.use_seememe", f=f))
    if fam.get("aiguard"):
        if _flag(f, "collect.skip_ai", True):
            out.append(item("peer.aiguard", G_PEER, "ok", "认 AI", now="装了：别人家的 AI 发的表情包、接的话不算", ref="plugin:collect.skip_ai", f=f))
        else:
            out.append(item("peer.aiguard", G_PEER, "info", "装了认 AI、没用它", now="「别人家的 AI 发的不算」关着",
                            why="别人家的 AI 发的表情包也当成真人用法记", fix="打开", ref="plugin:collect.skip_ai", f=f))
    if fam.get("alive"):  # core/yields.FAMILY_SIGNALS：它刹车 / 叫停的那一轮我们不单独补图
        e = next((x for x in Y.FAMILY_SIGNALS if x["id"] == "alive"), {})
        out.append(item("peer.alive", G_PEER, "ok", "活人感", now="装了：它刹车 / 叫停的那一轮（群友撤回、说「算了 / 别说了」）不单独补表情包",
                        ref=e.get("ref") or "", f=f))
    return out


# ───────── 本插件自己的 ─────────
def chk_library(f):
    c = need(f, "counts")
    ok_n, wait, total = int(c.get("ok") or 0), int(c.get("wait") or 0), int(c.get("total") or 0)
    imported = int((c.get("src") or {}).get("import") or 0)
    people = num(_conf(f, "collect.min_people", 2), 2, 1, 50)
    if ok_n == 0 and not imported:  # 刚装上库是空的（十.1：全新安装不亮状态条；十一.2：新手先做）
        # 去哪改拆开写（排查表 9、10）：导入要先在 WebUI 外面把包文件夹复制过去（ref），再去面板一键导；另两条路各写各的
        return item("own.library", G_OWN, "info", "库里还没有能发的表情包", now=f"能发 0 张 · 排队认 {wait} 张 · 一共跟踪 {total} 张；没导入过",
                    why=f"刚装上库是空的：群里要有 {people} 个不同的人发过同一张才会认，没有能发的就一张都不发",
                    fix="复制好以后，在面板「表情包库」页签最下面「导入」一键导（不调模型、不花钱）；"
                        "或者群主 / 群管理员回复一张图发「/表情包 收」；群小、表情包少就把「"
                        + (desc_of("collect.min_people", _schema(f)) or "几个不同的真人用过才认") + f"」调成 1（{W(f, 'plugin:collect.min_people')}）",
                    where=W(f, IMPORT_WHERE), refs=[IMPORT_WHERE, "plugin:collect.min_people"], first=True, f=f)
    if ok_n == 0:
        return item("own.library", G_OWN, "warn", "库里能发的 0 张", now=f"能发 0 张（导入过 {imported} 张，都不能发）· 一共跟踪 {total} 张",
                    why="导入的那几张都禁了 / 在待审 / 原图没了",
                    fix="「表情包库」页签来源选「导入的」看那几张：禁用了的点「导入的整批解禁」，待审的点「通过（能发）」，原图没了的点「重新认」",
                    ref="panel:", f=f)
    return item("own.library", G_OWN, "ok", "库", now=f"能发 {ok_n} 张 · 排队认 {wait} 张 · 把握不够 {int(c.get('weak') or 0)} 张 · "
                f"禁用 {int(c.get('ban') or 0)} 张 · 一共跟踪 {total} 张", f=f)


def chk_pending(f):
    c = need(f, "counts")
    n = int(c.get("pending") or 0)
    mx = int((f or {}).get("pending_max") or 50)
    if n >= mx:
        # 改的是面板里的按钮（ref = 面板）；不想审了才去配置（refs 第二个）—— 以前 where 指配置、fix 指面板，拼起来是两处（排查表 12）
        return item("own.pending", G_OWN, "warn", f"待审满 {mx} 张", now=f"待审 {n} 张", why="自动认先不认新的（省钱），审掉一些再接着认",
                    fix="「表情包库」页签点「待审」，每张点「通过（能发）」或「不收」（AstrBot 管理员也能发 /表情包 待审）；"
                        "不想审了就把「认好的图先审再发」选成「不审」",
                    refs=["panel:", "plugin:learn.review"], f=f)
    return item("own.pending", G_OWN, "ok", "待审", now=(f"{n} 张等着审" if n else "没有"), ref="plugin:learn.review", f=f)


def chk_holds(f):
    """面板「这一阵」有临时设置（十一.4）：提示一条（到点自己恢复）；没有就不出这一项（全新安装的体检不变）。
    只写个数：群里发「/表情包 体检」也会看到，不点别的群"""
    h = (f or {}).get("holds")
    try:
        n = int((h or {}).get("n") or 0) if isinstance(h, dict) else 0
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return []
    return item("own.holds", G_OWN, "info", "这一阵有临时设置（到点自己恢复）",
                now=f"临时 {n} 条" + (f"：{clip(h.get('what'), 40)}" if h.get("what") else ""),
                why="到点以前，设了的那几个群（或者所有群）先别发 / 先别学新的表情包",
                fix="不用管，到点自己恢复；要提前恢复就在面板「这一阵」里点「撤销」", ref="panel:", f=f)


def chk_turns(f):
    s = (f or {}).get("turns") or {}
    sc = _gscope(f)
    head = "最近几轮为什么没发" + ("（本群）" if sc != "global" else "（所有群）")
    if not s.get("turns"):
        return item("own.turns", G_OWN, "ok", head, now="还没有记录（只记在内存里，重启清空）", scope=sc, f=f)
    return item("own.turns", G_OWN, "ok", head, now=T.brief(s, 5), scope=sc,
                fix="一轮一轮的明细在面板「最近几轮」；想知道一句话会给哪几张，发「/表情包 试 <一句话>」", f=f)


# v0.3.0：去掉了「追加输入」「网页搜索」「决策模型」三行（本插件根本不用，只写着「不用」占行；体验调研的对照表）
CHECKS = (
    chk_version, chk_platform, chk_enabled, chk_groups, chk_session,
    chk_temp_part, chk_send_wrap, chk_stream_wrap, chk_after_sent, chk_agent_done, chk_waiting, chk_get_msg, chk_delete_msg,
    chk_web, chk_errors,
    chk_vision, chk_spend, chk_store_library, chk_store_state, chk_tz,
    chk_streaming, chk_tts, chk_t2i, chk_forward, chk_unique, chk_active_reply, chk_admins,
    chk_yields, chk_family,
    chk_stream_here, chk_library, chk_pending, chk_holds, chk_turns,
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


def level(x):
    """一项的级别（跟 fishkit.check_level 一样：老写法 ok + tip 当 info；认不出 → skip）"""
    s = str((x or {}).get("status") or "")
    if s == "ok" and (x or {}).get("tip"):
        return "info"
    return s if s in STATUS else "skip"


def _rank(x):
    """要处理 → 建议 → 提示 → 正常 → 查不了（跟 fishkit.check_sort 一样）"""
    return STATUS.index(level(x))


def run_all(f, checks=None):
    """一项一项跑 → 三.2 的结构（加十.1 的 info、faq、peers）。单项抛异常 → skip「这一项查不了：原因」，不影响别的项"""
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
    items.sort(key=_rank)
    for x in items:
        q = faq_for(x)
        if q:
            x["faq"] = q
    rep = {"plugin": f.get("plugin") or "astrbot_plugin_fatfish_sticker", "name": f.get("name") or NAME,
           "version": "v" + str(f.get("version") or "?").lstrip("v"), "astrbot": str(f.get("astrbot") or ""),
           "at": int(f.get("at") or time.time()), "summary": counts(items), "items": items}
    try:
        pe = peers_of(f)
    except Exception:  # noqa: BLE001  同类插件表读不出：不写这一行
        pe = None
    if pe is not None:
        rep["peers"] = pe
    return rep


def visible(items, scope="global"):
    """群里发指令：只给全局的和本群的（scope = "group:群#xxxx"）；scope=None → 全部"""
    if scope is None:
        return list(items or [])
    return [x for x in items or [] if x.get("scope", "global") in ("global", scope)]


def counts(items):
    """{"error", "warn", "info", "ok", "skip"} 各几项（跟 fishkit.check_counts 一样）"""
    c = {k: 0 for k in STATUS}
    for x in items or []:
        if isinstance(x, dict):
            c[level(x)] += 1
    return c


def problems(items):
    """要处理 → 建议（聊天、状态条只列这两级；同级按原来的顺序）"""
    return sorted([x for x in items or [] if level(x) in ("error", "warn")], key=_rank)


def fix_text(x):
    """「改：」那一句：在哪改 → 怎么改（跟 fishkit.check_fix_text 一样）"""
    where, fix = str(x.get("where") or "").strip(), str(x.get("fix") or "").strip()
    if where and fix:
        return where + ("→ " if where.endswith(("」", "）")) else " → ") + fix
    return where or fix


def _sig(x):
    """一样不一样：状态、现在、影响都一样就是同一件事（本群那项的「改：」多一句这个群跟的是哪份配置文件，不算不一样）"""
    return (x.get("status"), x.get("now"), x.get("why"))


def dedupe(items):
    """聊天里用：状态、现在、影响一字不差的两条（全局那项和本群那项）只留一条 —— 本群那项比全局那项更贴切，留它"""
    out, pos = [], {}
    for x in items or []:
        s = _sig(x)
        if s in pos and level(x) in ("error", "warn"):
            if x.get("scope", "global") != "global":
                out[pos[s]] = x
            continue
        if level(x) in ("error", "warn"):
            pos[s] = len(out)
        out.append(x)
    return out


def public(rep, items=None, **extra):
    """给面板 / 指令的那份（拷一份，items 可以先按 scope 过滤；extra 加字段，比如 headline）"""
    items = list(rep.get("items") or []) if items is None else list(items)
    out = {k: v for k, v in (rep or {}).items() if k != "items"}
    out["items"] = [dict(x) for x in items]
    out["summary"] = counts(items)
    out.update(extra)
    return out


# ═════════════════════════ 常见问题：症状 → 先看什么 → 改哪项 ═════════════════════════
# fix 里每一项：(ref, 怎么改)。ref：plugin:分组.键 / astrbot:键。where 由 ref 算（where_of → fishkit 的位置表；README 两版都写）。
# a：体检里那条常见问题后面跟的一两句怎么办。README「常见问题」（faq_md 生成，tests/test_docs.py 对）、体检里每一项下面那条（faq）用这一份。
# README 模板（统一做法六.1）：4～8 行，第一行「装了没反应」，最后一行指向体检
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
        "a": "没有能看图的模型、库是空的、这个群没开、开着流式输出时「开着流式输出时也发」关着、待审积满了，都会一张不发：照这一条上面写的改。",
    },
    {
        "id": "mismatch",
        "symptom": "发的图跟话对不上",
        "look": "发「/表情包 试 <那句话>」：看会给哪几张、各几分、别的为什么没给；面板「表情包库」里那张认的「意思」对不对（不对就点「改」「重新认」或者「禁用」）",
        "fix": (
            ("plugin:serve.cands", "调小（比如 3）：模型挑花眼的少一点"),
            ("plugin:learn.send_usage", "确认开着：认图时带上群友原话，意思认得准一些"),
            ("plugin:collect.min_people", "调大：只收大家都在用的"),
            ("plugin:serve.scope", "别的群的梗跑到这个群：选「本群用过的 + 通用的」或者「只发本群用过的」"),
        ),
        "a": "发「/表情包 试 <那句话>」看会给哪几张；那张的意思认错了就在面板里改、重新认或者禁用。",
    },
    {
        "id": "spam",
        "symptom": "发得太多、刷屏，或者一条回复跟着两张图",
        "look": "「/表情包 统计」：今天机器人发了几张；面板「最近几轮」。一条跟两张的：发「/表情包 体检」看有没有「装了……」那几条（会抢着发图的插件）",
        "fix": (
            ("plugin:serve.rate_max", "调小（比如 1）"),
            ("plugin:serve.rate_window_min", "调大（比如 30）"),
            ("plugin:serve.cooldown_min", "调大：同一张隔更久才再发"),
            ("plugin:serve.yield_images", "选「只发别的插件那张」（默认）：别的插件这一条也发图时我们这张不发，一条回复只跟一张"),
        ),
        "a": "调小「每个群一段时间里最多发几张」；装了别的表情包插件的，「别的插件这一条也发图时」选「只发别的插件那张」，或者关掉它的自动发图。",
    },
    {
        "id": "leak",
        "symptom": "「[表情包:1]」这种标记原样发出来了，或者发出来是大图、不是表情包样式",
        "look": "发「/表情包 体检」：「流式输出」「能力」「发成表情包样式」那几项；日志里的 [表情包懂你]",
        "fix": (
            ("plugin:serve.streaming", "开着流式输出时确认这一项开着：标记边发边去掉"),
            ("astrbot:provider_settings.streaming_response", "还漏就关掉流式输出"),
            ("plugin:serve.qq_sticker", "发出来是大图：确认这一项开着；QQ 里显示不出小表情才关"),
        ),
        "a": "确认「QQ 上发成表情包样式（小图）」开着（有字时表情包单独发，语音、文转图、合并转发都不会带走它）；开着流式输出时确认「开着流式输出时也发」开着。",
    },
    {
        "id": "private",
        "symptom": "私聊里不发",
        "look": "面板「最近几轮」：私聊那几轮是不是「私聊关着」「不在范围里」。私聊只发好几个群都在用的图，只在一个群的机器人多半没有："
                f"把表情包管理器的包文件夹复制到 {DATA_DIR}import_packs/ 下、面板「表情包库」页签最下面「导入」（导入的算通用的），"
                "或者 AstrBot 管理员私聊把图跟「/表情包 收」一起发（私聊收的算通用的）",
        "fix": (
            ("plugin:serve.private", "确认开着（只发通用的图：至少 2 个群用过的、导入的、AstrBot 管理员私聊收的）"),
        ),
        "a": "私聊只发好几个群都在用的图：导入一个包，或者 AstrBot 管理员私聊「/表情包 收」，再确认「私聊里也发」开着。",
    },
    {
        "id": "junk",
        "symptom": "收了截图、照片、聊天记录，或者有群友不想被记",
        "look": "面板「表情包库」里那张点「禁用」，日志里看「不收」的原因。不想被记的群友自己发「/表情包 别记我」就行（只管他自己）",
        "fix": (
            ("plugin:collect.rule_screenshot", "确认开着"),
            ("plugin:collect.rule_text", "确认开着"),
            ("plugin:collect.rule_photo", "确认开着"),
            ("plugin:learn.extra_rules", "写上「另外还不收什么」"),
            ("plugin:collect.skip_users", "不想被记的：把他的 QQ 号填进来"),
            ("plugin:learn.send_usage", "在意隐私的话关掉：认图时不带群友原话"),
        ),
        "a": "面板里那张点「禁用」；确认三条「不收」开着；不想被记的群友自己发「/表情包 别记我」。",
    },
    {
        "id": "cost",
        "symptom": "认图花钱太快",
        "look": "面板「花了多少（细账）」：今天认了几张、每张多少 token；发「/表情包 体检」：看图模型是不是退到了对话模型",
        "fix": (
            ("plugin:learn.daily", "调小"),
            ("plugin:learn.vision_provider_id", "选一个便宜的看图模型（留空时可能退到对话模型）"),
            ("plugin:learn.use_seememe", "装了看图懂梗的话确认开着：它认过的直接用、不花钱"),
        ),
        "a": "选一个便宜的看图模型、调小「每天最多认几张」；装了看图懂梗的，确认「装了「看图懂梗」时，先用它词典里认过的」开着。",
    },
    {
        "id": "other",
        "symptom": "上面都不是 / 不知道哪里不对",
        "look": "发「/表情包 体检」（只读，不改设置），按它说的改；面板最上面点开「体检明细」看全部。还不行就把体检结果（已经打码）贴到「反馈」",
        "fix": (),
        "a": "发「/表情包 体检」，按它说的改；还不行就把体检结果（已经打码）贴到「反馈」。",
    },
)
FAQ_NO_FIX = "按体检说的改"  # 「改哪项」那一格没写具体项时
# 体检哪一项（id 或 id 前缀）对上哪条常见问题：只给 error / warn 配（十.1）；按顺序第一个对上的算
FAQ_OF = (
    ("core.platform", "never"), ("core.enabled", "never"), ("core.groups.here", "never"), ("cap.temp_part", "never"),
    ("model.vision", "never"), ("cost.learn", "never"), ("own.library", "never"), ("own.pending", "never"),
    ("astr.streaming", "never"), ("own.stream_here", "never"),
    ("astr.tts", "leak"), ("astr.t2i", "leak"), ("astr.forward", "leak"),
    ("peer.group_chat_plus", "never"), ("peer.seememe", "cost"), ("peer.", "spam"),
    ("store.", "other"), ("core.tz", "other"),
)


def faq_for(x):
    """这一项（error / warn）下面跟的那条常见问题 → {"q": 症状（README 里一字不差）, "a": 一两句怎么办}；没有 → None"""
    if level(x) not in ("error", "warn"):
        return None
    iid = str((x or {}).get("id") or "")
    for pre, fid in FAQ_OF:
        if iid == pre or (pre.endswith(".") and iid.startswith(pre)) or iid.startswith(pre + "."):
            e = next((e for e in FAQ if e["id"] == fid), None)
            if e:
                return {"q": e["symptom"], "a": e["a"]}
    e = next((e for e in FAQ if e["id"] == "other"), None)  # 对不上的：指向「上面都不是」那一条
    return {"q": e["symptom"], "a": e["a"]} if e else None


def faq_refs():
    """表里提到的所有配置项（单测拿去对）"""
    return [r for e in FAQ for r, _how in e["fix"]]


def faq_rows(schema=None, astrbot=""):
    """[{id, symptom, look, a, fix: [{ref, name, where, how}]}]。where 照体检一样由 ref 算（where_of：README 不知道用户是哪版
    AstrBot，astrbot 默认 ""，两版不一样的地方两版都写）；name = 那一项的中文名（本插件的照 schema，AstrBot 的取那句话最后的「」）"""
    out = []
    for e in FAQ:
        fx = []
        for ref, how in e["fix"]:
            where = where_of(ref, schema, astrbot)
            if ref.startswith("plugin:"):
                name = desc_of(ref[7:], schema) or ref[7:]
            else:
                m = re.findall(r"「([^」]+)」", where)
                name = m[-1] if m else ref
            fx.append({"ref": ref, "name": name, "where": where, "how": how})
        out.append({"id": e["id"], "symptom": e["symptom"], "look": e["look"], "a": e["a"], "fix": fx})
    return out


def faq_md(schema=None):
    """README「常见问题」那张表（Markdown）：跟体检里的常见问题同一份数据，「在哪」跟体检一样由 ref 算（where_of，两版都写）。
    改了 FAQ 或者配置的中文名，就重新生成 README 里这张表（tests/test_docs.py 会对）"""
    lines = ["| 症状 | 先看什么 | 改哪项 |", "|---|---|---|"]
    for e in faq_rows(schema):
        fx = "；".join((f"{x['where']}" + ("→ " if x["where"].endswith(("」", "）")) else " → ") if x["where"] else "") + x["how"]
                      for x in e["fix"]) or FAQ_NO_FIX
        lines.append(f"| {e['symptom']} | {e['look']} | {fx} |")
    return "\n".join(lines)
