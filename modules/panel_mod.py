# -*- coding: utf-8 -*-
"""面板（WebUI 左侧「扩展功能」→「表情包懂你面板」）和指令的文字

面板接口（register_web_api；main._register_web 只在 find_spec("astrbot.api.web") 找得到时注册）—— 一律回 {status: ok, data}，
出错 {status: error, message: 一句人话}（桥会拆出 data、把 message 抛给页面）：
  GET  state  ?state=ok|pending|wait|weak|ban|reject|track &page=0 → 状态 + 库里的表情包（带缩略图）+ 看图模型（从哪一路选出来的）
       批次 8：alerts（顶部醒目提示：stream / vision / empty）、doctor（体检条）、turns（最近几轮为什么没发，只有群#编号）。
       批次 9（sticker-09 + 统一做法四）多几个参数，都不给 = 跟以前一样：
         q（搜：名字、商城名、图上的字、意思、一般用来；「#12」按编号）、src（group 群里学的 / import 导入的 / take 管理员收的 /
         manual 人改过的 / seememe 看图懂梗认的）、sub（unsure 把握不够 / nofile 原图没存着）、thumbs=0（不要缩略图：页面不在
         「表情包库」那一页时轮询用）、full=1（「显示完整号码」：同一条里多 raw —— 「只在这些群里开」的群、最近几轮的群 / 人；
         open=1 = 刚打开那一下，后端记一行不带号码的日志；不带 open 的 full=1 五分钟内只记一次）；
       多这几样：astrbot（AstrBot 版本，四.7）、name、now、full、q / src / sub、edit（能改哪几项、各最多几个字）、batch_max。
       老字段一个没改名（e2e I 在用）：counts 的 ok / reject / ban / today.sent；list 每张的 id、no、name、people、uses、thumb、
       meaning、src、kind、state、reject、reject_by、sent；peers 的 {name, label, on}。weak 那张的 state_name 按子状态写
       （「认了但把握不够」/「认好了、原图没存着（下次有人发时存回来）」）；state 本身照旧是 weak。
       v0.3.0（十.2）多一样：recent（最近学到的几张，带缩略图：面板「最有用的那一块」），老字段一个没动。
  GET  doctor ?force=1 → 体检（统一做法三.2 的结构，缓存 60 秒；force =「重新检查」；refresh=1 / fresh=1 也认）+ headline（一句话状态）
       + peers（同类插件）+ 最近几轮；v0.3.0 起不再带「哪里不对」那张表（要处理 / 建议的项自己带 faq）
  GET  spend  → 花费（统一做法四.5）：每个用途一行 —— 用哪个模型、今天次数 / 上限、token、估算花费、7 天 / 30 天、失败 / 连续失败先停、
       到上限以后怎样；批次 9 多 cols（表头）和每行的 *_text（页面直接显示的字，数都过 fmt_count）。
       v0.3.0（十.2，面板外壳的「花了多少（细账）」四列表）：brief {calls, cap, money, off}（状态块第二行最后那一项）、每行 use / paused、
       money（填了价格才有：「约 ¥x」）、notes（表下面的小字）；钱一律按 fishkit.money_cny 写成人民币。
  POST action（op 是白名单 OPS，别的一律报错不改）：
       {op: ban / unban / redo, id} 禁用 / 解禁 / 重新认；{op: local, id, on} 只在原群发；{op: approve / decline, id} 待审的能发 / 不收
       {op: edit, id, name? / text? / meaning? / usage?}（批次 9）：改名字、图上的字、意思、一般用来 —— 写进 learned、改过的字段名记进
           learned["manual"]、把握至少 60；重新认、看图懂梗复用时都保留人改的（lib.keep_manual）。判了不收的、正在认的不让改
       {op: clear_manual, id}（批次 9；复查改）：只清掉「人改过」的标记，字先留着、不调模型（要重认另点「重新认」）
       {op: redo, id}：「每天最多认几张」填 0 → 不调模型；原图没存着的：回收站里有（审了不收、TRASH_SEC 内）就挪回来再认，
           导入的先从原包补回原图（补不回来就不动它）
       {op: ban_many, ids, on[, code]} / {op: redo_weak[, ids][, code]}（批次 9）：批量禁用 / 解禁、「把握不够」的批量排进重新认
           （自动认那一路：learn 用途、受每天和每小时的名额约束，一次最多排今天还能认的那么多张）——
           不带 code = 只回「会动哪些、一共几张」+ 60 秒的确认码，带码再调才做；做完动态记录写一条汇总（只写「面板」和做了什么）。
           v0.3.0：预览的回执另带 confirm {code, title, sec, ok}（面板外壳 P.act 认这个：自动问一句、确认了带上 code 再调一次）
       {op: reveal, refs}（统一做法四.4）：fishkit.panel_reveal —— 只认这次运行里 Masker 发出去过的 ref，回 {ids: {ref: 原号}}，不写日志
       {op: packs} / {op: import, pack[, code]} / {op: ban_source, src, on, pack?[, code]}（批次 7：导入、按来源整批禁用 / 解禁）
       单张的操作回这一页的状态 + msg（e2e I：data.msg、data.counts）。
  GET  export ?mode=each|per|group → 导出成表情包管理器（meme_manager）的包（zip 下载）：一张一个分类（默认；per 是它的别名）/ 按意思归类（批次 7）。
       落盘的文件名带时间戳 + 随机后缀（两个人同时导出不撞车），给用户下载的文件名不变；exports/ 里只留最近几份。
  v0.3.0（统一做法十一）多几个 op，回的照旧是这一页的状态 + msg（能撤的另带 undo）：
       {op: set_conf, key, value} / {op: conf_ack, key}：面板就地改本插件配置（main.CONF_PANEL 白名单，fishkit ConfEdit：按 schema 校验、
           save_config，两版都不重载插件；被开着的配置弹窗盖回去时 state.conf_overridden 列出来）；
       {op: hold, kind: nosend | nolearn, scope: * | p | 见过的群的 ref, hours | until: "morning"} / {op: unhold, id}：「这一阵」
           （fishkit Holds，到点自己恢复；「先别学新的」不收私聊）；
       {op: gunban, id, ref}：群主 / 群管理员在群里「/表情包 禁」关掉的「本群不发」，面板上撤掉一个群的（ref 是这一页发出去过的群 ref）。
       state 多 holds（现在临时生效的）、seen（选群下拉：见过的群，只有 ref 和打码的编号、群名）、conf_overridden；
       列表里本群不发的那几张多 off（[{ref, show}]：哪几个群里不发）。
隐私：面板接口默认不回原群号 —— 「只在这些群里开」回个数和「群#xxxx」（fishkit 的 panel_item：ref + show，原号不在 JSON 里），
full=1 才在同一条里加 raw；收 / 发各自的群名单只回个数；collect.skip_users 一个字都不回；动态记录里本来就不写群号和操作者名字（lib）；
改词条的日志、动态记录只写编号和改了哪几项（不写改成了什么）；导出的包过 fishkit 的 scrub_digits（5 位以上的数字打掉）；花费页只有数字。
面板改配置只限 main.CONF_PANEL 那几项（统一做法十一.3，盖过四.6）；别的只写「去哪改」（fishkit 的位置表，host.where）。
"""

import asyncio
import base64
import hashlib
import time
from datetime import timedelta

from astrbot.api import logger

from .. import fishkit as fk
from ..core import checkup as C
from ..core import export as X
from ..core import importer as IM
from ..core import lib as LIB
from ..core import yields as Y
from ..core.confirm import Confirm
from . import learn_mod as LM

TAG = "[表情包懂你]"
SPEND_ROWS = (  # 用途 → (名字, 到上限以后)
    (LM.FEATURE, "认图（自动）",
     "到上限以后：新够格的排着、第二天接着认；收、找、发照常（看图懂梗认过的照常直接用；面板「把握不够的批量重认」也算在这一行）"),
    (LM.FEATURE_MANUAL, "面板上点「重新认」",
     "到上限以后：今天面板上的「重新认」点不了；自动认和收、找、发照常（「每天最多认几张」填 0 时这一路也不调）"),
)
SPEND_COLS = ("用途", "用哪个模型", "今天次数 / 上限", "今天 token（输入 / 命中缓存 / 输出）", "估算花费", "7 天", "30 天", "失败 / 连续失败先停")
RECENT_N = 4  # 面板「最近学到的」最多几张（v0.3.0，十.2「最有用的那一块」；十一：减到 4 张，把握这类数挪进表情包库）

PAGE = 40
GROUPS_SHOW = 50  # 「只在这些群里开」最多列几个编号
# 面板「装了 xx」那一排（批次 5 起读 core/yields 的让路表，不再在这里另写一份）：
# 兄弟插件（FAMILY）一直列；让路表里的插件装了才列，表情包管理器（PANEL_ALWAYS）没装也列。state 里的结构还是 {name, label, on}
PEERS = {f["name"]: f["label"] for f in Y.FAMILY}
PEERS.update({e["names"][0]: e["label"] for e in Y.PLUGINS if e["id"] in Y.PANEL_ALWAYS})
STATE_NAME = {  # v0.3.0（十一）：「在跟踪」「等着认」「原图没存着」换成一看就懂的说法（体验调研）
    "ok": "能发",
    "pending": "待审（认好了，点「通过」才发）",
    "weak": "认了但把握不够",
    "wait": "够人数了、排队认",
    "ban": "禁用了（所有群都不发）",
    "reject": "不收",
    "track": "见过、人数还不够",
}
SUB_NAME = {  # 批次 9：weak 的两种（lib.sub_of）
    "unsure": "认了但把握不够",
    "nofile": "原图没了、认不了（下次有人发时存回来）",
}
SRC_NAME = {"group": "群里学的", "import": "导入的", "take": "管理员收的", "manual": "人改过的", "seememe": "看图懂梗认的"}
ITEM_OPS = ("ban", "unban", "redo", "local", "approve", "decline", "edit", "clear_manual", "gunban")  # 对一张的操作（要 id）
BATCH_OPS = ("packs", "import", "ban_source")  # 批量的（不要 id；会改东西的先预览、再带确认码；intake_mod）
BULK_OPS = ("ban_many", "redo_weak")  # 批次 9：选中的几张 / 把握不够的（先预览、再带确认码；这里做）
CTL_OPS = ("set_conf", "conf_ack", "hold", "unhold")  # v0.3.0（统一做法十一）：面板改配置、「这一阵」（不要 id）
OPS = ITEM_OPS + BATCH_OPS + BULK_OPS + CTL_OPS + ("reveal",)  # action 的白名单
# 「这一阵」（十一.4）：只做收紧的。nosend：所有群 / 某个群 / 私聊先别挑图、发图（回话照常）；nolearn：所有群 / 某个群先别记新发的表情包
HOLD_KINDS = {"nosend": "先别发表情包", "nolearn": "先别学新的"}
HOLD_TAIL = {"nosend": "这期间回话照常，只是不挑图、不发图。", "nolearn": "这期间那里新发的表情包先不记（已经认好的照发）。"}
STALE = "页面过期了：刷新一下再选"
BULK_MAX = 200  # 批量一次最多几张
FULL_LOG_SEC = 300  # 「显示完整号码」：不是刚打开的那种 full=1，多久只记一行日志
Q_MAX = 40  # 搜索框最多几个字
EDIT_INFO = {"fields": list(LIB.EDIT_FIELDS), "limits": dict(LIB.EDIT_LIMIT), "names": dict(LIB.FIELD_NAMES), "conf": LIB.MANUAL_CONF}
EXPORT_NAME = "fatfish_sticker_meme_pack"  # 给用户下载的文件名（.zip）；落盘的另带时间戳
EXPORT_ALIAS = {"per": "each"}  # 批次 9：统一做法写的 mode=per（= 一张一个分类）也认
EXPORT_KEEP = 5  # exports/ 里最多留几份
EXPORT_OLD_SEC = 600  # ……超过的只删 10 分钟以前的（刚导出的那份可能还在下载）
_ASTRBOT = {}  # AstrBot 的版本号（读一次就记着）


def truthy(v, default=False):
    """面板传来的开关：1 / true / on / yes / 开 → True；不给 → default"""
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "on", "yes", "开")


def astrbot_version():
    """AstrBot 的版本号（统一做法四.7）：插件跑在 AstrBot 进程里，先读 astrbot.core.config.default.VERSION（两版都有），
    读不到退回 fishkit.astrbot_version()（astrbot.__version__）；都没有 → ''"""
    if "v" not in _ASTRBOT:
        v = ""
        try:
            from astrbot.core.config.default import VERSION as _V

            v = str(_V or "")
        except Exception:  # noqa: BLE001
            v = ""
        if not v:
            try:
                v = str(fk.astrbot_version() or "")
            except Exception:  # noqa: BLE001
                v = ""
        _ASTRBOT["v"] = fk.clip(v, 30)
    return _ASTRBOT["v"]


def _err(msg):
    return {"status": "error", "message": str(msg)}


def _ok(data):
    return {"status": "ok", "data": data}


class PanelMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.codes = Confirm(clock=lambda: self.lib.now())  # 批次 9 的批量操作的确认码（跟库同一个钟：单测换 lib.clock 就能拨时间）
        self._full_t = 0.0  # 上一次记「面板打开了完整号码显示」的时刻

    @staticmethod
    def _read_thumbs(paths):
        """（在线程里跑）缩略图文件 → data URI；读不到的给空"""
        out = []
        for p in paths:
            try:
                out.append("data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode() if p and p.is_file() else "")
            except OSError:
                out.append("")
        return out

    async def snapshot_async(self, state="", page=0, q="", src="", sub="", full=False, thumbs=True):
        """状态 + 这一页的缩略图（读文件放线程；thumbs=False 不读）+ 看图模型（从哪一路选出来的）+ 顶部醒目提示"""
        p = await self.vision_info()
        d = self.snapshot(state, page, q=q, src=src, sub=sub, full=full)
        rows = d["list"]
        if thumbs:
            paths = [self.host.thumb_path(self.lib.get(r["id"])) if r.get("file") else None for r in rows]
            for r, th in zip(rows, await asyncio.to_thread(self._read_thumbs, paths)):
                r["thumb"] = th
        d["thumbs"] = bool(thumbs)
        rec = d.get("recent") or []  # 「最近学到的」几张：一直带缩略图（最多 RECENT_N 张）
        paths = [self.host.thumb_path(self.lib.get(r["id"])) if r.get("file") else None for r in rec]
        for r, th in zip(rec, await asyncio.to_thread(self._read_thumbs, paths)):
            r["thumb"] = th
        d["vision"] = LM.LearnMod.label(p)
        d["vision_how"] = str(p.get("how") or "")
        d["vision_chat"] = bool(p.get("chat_model"))
        try:  # 批次 8：面板顶部三种醒目提示（流式不发图 / 没有看图模型 / 能发的 0 张又没导入过）
            d["alerts"] = self.host.doctor.alerts(p)
        except Exception:  # noqa: BLE001
            d["alerts"] = []
        return d

    def snapshot(self, state="", page=0, q="", src="", sub="", full=False):
        """状态 + 这一页的列表（不带缩略图：缩略图要读文件，snapshot_async 在线程里读）。
        q / src / sub / full（批次 9）不给 = 跟以前一样"""
        now = self.lib.now()
        q = str(q or "")[:Q_MAX]
        src = src if src in LIB.LIST_SRC else ""
        sub = sub if sub in LIB.SUBS else ""
        try:
            page = max(0, int(page))
        except (TypeError, ValueError):
            page = 0
        rows, total = self.lib.listing(state, limit=PAGE, offset=page * PAGE, q=q, src=src, sub=sub)
        for r in rows:
            r["thumb"] = ""
            if r["state"] == "weak" and r.get("sub") in SUB_NAME:
                r["state_name"] = SUB_NAME[r["sub"]]
            else:
                r["state_name"] = STATE_NAME.get(r["state"], r["state"])
            if r.get("off_groups"):  # v0.3.0：哪几个群里不发（群主 / 群管理员在群里禁的）—— 只给 ref 和群#编号，面板能一个个撤
                r["off"] = self.off_view(r["id"], full)
        k, cool, rmax, win = self.host.serve.conf()
        counts = self.lib.counts(now)
        counts["quota_left"] = self.host.learn.left()  # 库里的名额和账本（对话模型那一路更少）取小的；熔断中 = 0
        return {
            "version": self.host.version,
            "astrbot": astrbot_version(),  # 批次 9（四.7）：顶栏显示
            "name": C.NAME,
            "now": int(now),
            "enabled": self.host.on(),
            "groups": self.groups(full),
            "counts": counts,
            "spend_today": self.host.learn.today(),
            "config": {
                "min_people": self.lib.min_people,
                "min_people_mface": self.lib.min_mface,  # 批次 7：0 = 跟 min_people 一样
                "review": self.host.learn.review_mode(),  # 批次 7：off / unsure / all
                "pending_max": LM.PENDING_MAX,
                "collect_groups": len(self.host.conf_list("collect", "groups")),  # 批次 7：收 / 发各自的群名单只回个数
                "serve_groups": len(self.host.conf_list("serve", "groups")),  # （collect.skip_users 连个数都不回）
                "export_warn": X.EACH_WARN,
                "daily": self.lib.daily,
                "cands": k,
                "cooldown_min": cool // 60,
                "rate_max": rmax,
                "rate_window_min": win // 60,
                "use_seememe": self.host.flag("learn", "use_seememe", True),
                "skip_ai": self.host.flag("collect", "skip_ai", True),
                "scope": self.host.serve.scope(),  # 批次 6：表情包在哪些群能发 / 私聊里也发 / 别的插件让模型回话时也给
                "private": self.host.serve.private_on(),
                "plugin_turns": self.host.serve.plugin_turns_on(),
                "rules": {
                    "screenshot": self.host.flag("collect", "rule_screenshot", True),
                    "text": self.host.flag("collect", "rule_text", True),
                    "photo": self.host.flag("collect", "rule_photo", True),
                },
            },
            "peers": self.peers(),
            "yields": self.yields(),
            "list": rows,
            "total": total,
            "page": page,
            "list_state": state if state in STATE_NAME else "",  # v0.3.0：这一页按哪个状态筛的（面板「表情包库」认得出回来的是不是这一页）
            "page_size": PAGE,
            "q": q,
            "src": src,
            "sub": sub,
            "full": bool(full),
            "edit": EDIT_INFO,
            "batch_max": BULK_MAX,
            "log": self.lib.log[-30:][::-1],
            "recent": self.recent(),  # v0.3.0（十.2）：最近学到的几张（面板「最有用的那一块」；缩略图在 snapshot_async 里读）
            "day": self.lib.day_key(now),
            "store": self.host.store_health(),
            "doctor": self._doctor_brief(),  # 批次 8：体检条（最近一次全局体检；没跑过 = None）
            "turns": self._turns(20, full),  # 批次 8：最近几轮为什么没发（只有群#编号；full=1 时多 raw）
            # v0.3.0（统一做法十一）：「这一阵」现在临时生效的、选群下拉（见过的群：ref + 打码的编号、群名）、被配置弹窗盖回去的配置
            "holds": self.host.holds.view(),
            "seen": self.host.seen.view(full=bool(full)),
            "conf_overridden": self.host.confedit().overridden(),
        }

    def off_view(self, eid, full=False):
        """这张在哪几个群里不发（lib.off_list：conv_key「平台:GroupMessage:群号」）→ [{ref, show}]（panel_item：ref 能带回来撤；
        full 时多 raw）；原号不进 JSON"""
        out = []
        m = self.host.masker
        for key in self.lib.off_list(self.lib.get(eid))[:GROUPS_SHOW]:
            gid = str(key).rsplit(":", 1)[-1]
            if not gid:
                continue
            it = m.panel_item("g", gid)
            if full:
                raw = m.reveal(it.get("ref"))
                if raw:
                    it["raw"] = str(raw)
            out.append(it)
        return out

    def recent(self, n=RECENT_N):
        """最近学到的几张（按认好的时间新的在前；判了不收的、只在跟踪的不算）→ [{id, no, name, meaning, usage, state, state_name, src, origin,
        conf, t, file, people, sent, thumb: ""}]（缩略图 snapshot_async 在线程里读）。只有编号、名字、意思，没有号码"""
        rows = []
        for e in self.lib.items.values():
            L = e.get("learned") if isinstance(e.get("learned"), dict) else None
            if not L or e.get("reject"):
                continue
            try:
                t = int(L.get("t") or 0)
            except (TypeError, ValueError):
                t = 0
            rows.append((t, e, L))
        rows.sort(key=lambda x: -x[0])
        out = []
        for t, e, L in rows[: max(0, int(n))]:
            st = self.lib.state_of(e)
            sb = self.lib.sub_of(e)
            out.append({
                "id": e["id"], "no": int(e.get("no") or 0), "name": L.get("name") or e.get("mface") or "",
                "meaning": L.get("meaning") or "", "usage": L.get("usage") or "", "state": st,
                "state_name": SUB_NAME[sb] if st == "weak" and sb in SUB_NAME else STATE_NAME.get(st, st),
                "src": L.get("src") or "", "origin": self.lib.source_of(e), "conf": int(L.get("conf") or 0), "t": t,
                "file": bool(e.get("file")), "people": len(e.get("people") or []), "sent": int(e.get("sent") or 0), "thumb": "",
            })
        return out

    def _doctor_brief(self):
        try:
            return self.host.doctor.brief()
        except Exception:  # noqa: BLE001
            return None

    def _turns(self, n=20, full=False):
        """最近几轮（doctor_mod.turns_view）；full：每行、每个群多 ref 和 raw（原群号 / 私聊那个人的号，Masker 这次运行里见过的才有）"""
        try:
            d = self.host.doctor.turns_view(n, refs=bool(full))
        except Exception:  # noqa: BLE001
            return {"rows": [], "groups": [], "total": 0}
        if full:
            m = self.host.masker
            for r in list(d.get("rows") or []) + list(d.get("groups") or []):
                raw = m.reveal(r.get("ref")) if r.get("ref") else None
                if raw:
                    r["raw"] = str(raw)
        return d

    def peers(self):
        """面板「装了 xx」那一排 → [{name, label, on}]：兄弟插件 + 表情包管理器一直列，让路表里别的插件装了才列"""
        act = set(self.host.yields_now())
        out = [{"name": f["name"], "label": f["label"], "on": self.host.peer(f["name"]) is not None} for f in Y.FAMILY]
        for f in Y.FAMILY_SIGNALS:  # 活人感（它刹车 / 叫停的那一轮不补图）：装了才列
            if self.host.peer(f["name"]) is not None:
                out.append({"name": f["name"], "label": f["label"], "on": True})
        for e in Y.PLUGINS:
            if e["id"] in act or e["id"] in Y.PANEL_ALWAYS:
                out.append({"name": e["names"][0], "label": e["label"], "on": e["id"] in act})
        return out

    def yields(self):
        """装了的那几个让路的插件：我们让了什么、去哪关（给面板 / 以后的体检；没装的不列）"""
        act = set(self.host.yields_now())
        return [{"id": r["id"], "label": r["label"], "what": r["what"], "where": r["where"]}
                for r in Y.rows(act, where=self.host.where) if r["kind"] == "plugin" and r["on"]]

    def groups(self, full=False):
        """「只在这些群里开」→ {"n": 几个群（0 = 所有群）, "items": [{"ref", "show": "群#xxxx"}…]}；不回原群号。
        full（批次 9，「显示完整号码」开着）：每一项多 raw（原群号）"""
        gs = self.host.conf_list("basic", "groups")
        items = [self.host.masker.panel_item("g", g) for g in gs[:GROUPS_SHOW]]
        if full:
            for it in items:
                raw = self.host.masker.reveal(it.get("ref"))
                if raw:
                    it["raw"] = str(raw)
        return {"n": len(gs), "items": items}

    async def vision_info(self):
        """看图模型 {"id", "how", "chat_model", "ok"…}（PICK_TTL 秒内用上一次选的）；出错 → 认不了"""
        try:
            return dict(await self.host.learn.picked_recent())
        except Exception as e:
            return {"id": "", "how": f"选模型出错（{type(e).__name__}）", "chat_model": False, "ok": False}

    async def vision_label(self):
        """「模型 ID（从哪一路选出来的）」；认不了 → ''"""
        return LM.LearnMod.label(await self.vision_info())

    # ───────── 花费页（统一做法四.5：每个用途一行，只有数字、没有原话）─────────
    def prices(self):
        """价格三项（美元 / 百万 token；没命中缓存的输入、命中缓存的输入、输出）：默认都是 0 = 只显示 token"""
        out = {}
        for k in ("price_miss", "price_hit", "price_out"):
            v = self.host.num("learn", k, 0.0, 0.0, 1000.0)
            out[k] = float(v) if v == v else 0.0  # NaN 当 0
        return out

    @staticmethod
    def cost(b, pr):
        """一格（in / hit / out 个 token）按价格折成美元；三项价格都是 0 → None（只显示 token）"""
        if not any(pr.values()):
            return None
        return round((b.get("in", 0) * pr["price_miss"] + b.get("hit", 0) * pr["price_hit"] + b.get("out", 0) * pr["price_out"]) / 1e6, 4)

    def window(self, feature, days, now=None):
        """最近 days 天（含今天，按 AstrBot 的时区分天）这个用途加起来：{calls, fail, in, hit, out, est}"""
        led = self.host.ledger
        start = self.host.clock.now(now).date()
        keys = {(start - timedelta(days=i)).isoformat() for i in range(max(1, int(days)))}
        tot = {"calls": 0, "fail": 0, "in": 0, "hit": 0, "out": 0, "est": 0}
        for k, d in (led.d.get("days") or {}).items():
            if k not in keys or not isinstance(d, dict):
                continue
            b = (d.get("by") or {}).get(feature) or {}
            for f in tot:
                try:
                    tot[f] += int(b.get(f, 0) or 0)
                except (TypeError, ValueError):
                    pass
        return tot

    @staticmethod
    def _usd(c):
        return f"${c:.4f}" if c is not None else "—（没填价格，只显示 token）"

    @staticmethod
    def _span_text(w):
        """7 天 / 30 天那一格：「12 次 · 3.4千 token（· 约 ¥0.09）」（v0.3.0 起钱按 fishkit.money_cny 写成人民币）"""
        s = f"{fk.fmt_count(w.get('calls', 0))} 次 · {fk.fmt_count(w.get('tokens', 0))} token"
        if w.get("cost") is not None:
            s += f" · 约 {fk.money_cny(float(w['cost']))}"
        if w.get("fail"):
            s += f"（没成 {fk.fmt_count(w['fail'])} 次）"
        return s

    async def spend(self):
        """花费页的数据：表头「用途 | 用哪个模型 | 今天 次数 / 上限 | 今天 token | 估算花费 | 7 天 | 30 天 | 失败 / 熔断」，
        每个用途一行「到上限以后：……」；表上面一句「今天额外花了约 $x」（没填价格只说 token）。
        批次 9：cols（表头）+ 每行的 today_text / tokens_text / cost_text / d7_text / d30_text / fail_text（页面直接显示）"""
        L = self.host.learn
        p = await self.vision_info()
        now = self.lib.now()  # 跟库、账本同一个钟
        pr = self.prices()
        until = L.breaker_until()
        model = LM.LearnMod.label(p) or ("没有能看图的模型（" + str(p.get("how") or "认不了") + "）：去选一个（"
                                         + self.host.where("plugin:learn.vision_provider_id") + "）")
        rows, tot = [], {"calls": 0, "in": 0, "hit": 0, "out": 0, "est": 0}
        for feat, name, after in SPEND_ROWS:
            t, w7, w30 = self.window(feat, 1, now), self.window(feat, 7, now), self.window(feat, 30, now)
            cap = L.cap(bool(p.get("chat_model"))) if feat == LM.FEATURE else L.manual_cap(bool(p.get("chat_model")))
            for f in tot:
                tot[f] += t.get(f, 0)
            d7 = {"calls": w7["calls"], "tokens": w7["in"] + w7["hit"] + w7["out"], "fail": w7["fail"], "cost": self.cost(w7, pr)}
            d30 = {"calls": w30["calls"], "tokens": w30["in"] + w30["hit"] + w30["out"], "fail": w30["fail"], "cost": self.cost(w30, pr)}
            brk = {"until": until, "hm": L.hm(until) if until else "", "streak": L.streak} if feat == LM.FEATURE else {}
            if feat == LM.FEATURE:
                bits = [f"今天没成 {fk.fmt_count(t['fail'])} 次（不扣名额）"] if t["fail"] else []
                if L.streak:
                    bits.append(f"连续没成 {L.streak} 次（{LM.BREAK_FAILS} 次就先歇 {LM.BREAK_SEC // 60} 分钟）")
                if until:
                    bits.append(f"连续失败，先停到 {brk['hm']}")
                fail_text = "；".join(bits) or "没有"
            else:
                fail_text = (f"今天没成 {fk.fmt_count(t['fail'])} 次（不扣名额）；" if t["fail"] else "") + "不受「连续失败先停」管（管理员亲手点的）"
            today = dict(t, cap=cap, tokens=t["in"] + t["hit"] + t["out"])
            c_today = self.cost(t, pr)
            # 外壳 1.3.0 在每一路下面画 where（统一做法十一.5）：上限在哪改（自动认那一路没另选看图模型时最多 CHAT_DAILY 张，写明）
            if feat == LM.FEATURE:
                where = ("上限在 " + self.host.where("plugin:learn.daily") + " 改"
                         + (f"（在用对话模型认图：每天最多 {LM.CHAT_DAILY} 张，另选一个看图模型就按这一项算）" if p.get("chat_model") else ""))
            else:
                where = f"每天最多 {LM.MANUAL_DAILY} 次（管理员亲手点的）；「每天最多认几张」填 0 时这一路也不调"
            rows.append(
                {
                    "feature": feat,
                    "use": name,  # 面板外壳（十.2）的「用途」那一格
                    "paused": (brk.get("hm") or "") if brk.get("until") else "",  # 面板外壳：连续失败、停到几点（没停 → ""）
                    "name": name,
                    "model": model,
                    "chat_model": bool(p.get("chat_model")),
                    "today": today,
                    "cost_today": c_today,
                    "d7": d7,
                    "d30": d30,
                    "breaker": brk,
                    "after_cap": after,
                    "token_note": "含按字数估的" if t["est"] else "",
                    "today_text": f"{fk.fmt_count(t['calls'])} / {fk.fmt_count(cap)} 次" + ("（填的 0：不调看图模型）" if not cap else ""),
                    "tokens_text": f"{fk.fmt_count(t['in'])} / {fk.fmt_count(t['hit'])} / {fk.fmt_count(t['out'])}"
                                   + ("（含按字数估的）" if t["est"] else ""),
                    "cost_text": self._usd(c_today),
                    "d7_text": self._span_text(d7),
                    "d30_text": self._span_text(d30),
                    "fail_text": fail_text,
                    "where": where,
                }
            )
        tok = tot["in"] + tot["hit"] + tot["out"]
        c = self.cost(tot, pr)
        if c is not None:
            head = f"今天额外花了约 ${c:.4f}（只算本插件自己调的看图模型，不含正常回话）"
        else:
            head = f"今天额外调看图模型 {tot['calls']} 次、约 {fk.fmt_count(tok)} token（没填价格，只显示 token；不含正常回话）"
        auto = next((r for r in rows if r["feature"] == LM.FEATURE), None) or {}
        cap_auto = int((auto.get("today") or {}).get("cap") or 0)
        money = fk.money_cny(c) if c else ""  # 填了价格、今天花了才写（价格配置是美元，按 fishkit.USD_CNY 折成人民币）
        notes = []
        if c is None:
            notes.append("价格那三项不在配置页显示了（改过的照样生效）：没填就只记次数和 token，不折算成钱。")
        notes.append(f"「今天」按{self.host.clock.label()}（AstrBot「系统设置」里的时区）分天。")
        return {
            "brief": {"calls": int(tot["calls"]), "cap": cap_auto, "money": money, "off": self.lib.daily <= 0},
            "money": f"约 {money}" if money else "",
            "notes": notes,
            "day": self.host.ledger.day(now),
            "tz": self.host.clock.label(),
            "headline": head,
            "prices": pr,
            "priced": c is not None,
            "cols": list(SPEND_COLS),
            "rows": rows,
            "note": "只有认图会额外调模型（一张图调一次看图模型）；挑图、换图、体检都不花钱。数字每天一条汇总、留 30 天，没有原话。",
            "price_where": self.host.where("plugin:learn.price_miss"),  # 价格三项不在配置页显示（这句就写「不在配置页显示」）
            "cap_where": self.host.where("plugin:learn.daily"),
        }

    def _schema(self):
        try:
            return self.host.doctor.load_schema()
        except Exception:  # noqa: BLE001
            return {}

    async def web_spend(self):
        try:
            return {"status": "ok", "data": await self.spend()}
        except Exception as e:
            return {"status": "error", "message": f"读花费出错了（{type(e).__name__}）"}

    async def doctor(self, force=False):
        """面板 doctor 接口的数据（统一做法四.2，缓存 60 秒；force =「重新检查」）：三.2 的结构 +「哪里不对」表 + 最近几轮"""
        return await self.host.doctor.panel_data(force=force)

    async def web_doctor(self):
        try:
            from astrbot.api.web import request

            force = any(truthy(request.query.get(k, "")) for k in ("force", "refresh", "fresh"))
        except Exception:  # noqa: BLE001
            force = False
        try:
            return {"status": "ok", "data": await self.doctor(force)}
        except Exception as e:  # noqa: BLE001
            self.host.warn_once("panel_doctor", f"面板体检出错：{e!r}"[:200], 60)
            return {"status": "error", "message": f"体检出错了（{type(e).__name__}）（看日志：WebUI 左侧「数据与日志」→「日志」）"}

    # ───────── 读状态（轮询）─────────
    @staticmethod
    def _query(request):
        """request.query → 取值的函数（拿不到 / 出错 → 默认值）"""
        qd = getattr(request, "query", None)

        def get(k, d=""):
            try:
                v = qd.get(k, d) if qd is not None else d
            except Exception:  # noqa: BLE001
                v = d
            return d if v is None else v

        return get

    def note_full(self, how, force=False):
        """「显示完整号码」（统一做法四.4）：后端记一行日志 —— 不带号码；force（刚打开那一下）每次都记，别的 FULL_LOG_SEC 秒内只记一次"""
        now = time.time()
        if not force and now - self._full_t < FULL_LOG_SEC:
            return False
        self._full_t = now
        logger.info(f"{TAG} 面板打开了完整号码显示（{how}；页面上 5 分钟后自动关，日志里不记号码）")
        return True

    async def web_state(self):
        from astrbot.api.web import request

        get = self._query(request)
        try:
            st = str(get("state", "") or "")
            page = int(get("page", 0) or 0)
        except Exception:
            st, page = "", 0
        if st not in STATE_NAME:
            st = ""
        full = truthy(get("full"))
        if full:
            self.note_full("面板「显示完整号码」", force=truthy(get("open")))
        return {"status": "ok", "data": await self.snapshot_async(
            st, page, q=str(get("q", "") or ""), src=str(get("src", "") or ""), sub=str(get("sub", "") or ""),
            full=full, thumbs=truthy(get("thumbs"), True))}

    async def web_action(self):
        from astrbot.api.web import request

        body = await request.json({})
        return await self.action(body)

    # ───────── 写操作（统一做法四.6：白名单、参数校验；不可逆 / 批量的先预览 + 确认码；做完记打码的审计）─────────
    async def action(self, body):
        """POST action 的活（web_action 只管从请求里拿 body；单测直接调这个）→ {"status": "ok", "data": 状态 + msg} / {"status": "error", "message"}"""
        body = body if isinstance(body, dict) else {}
        op = str(body.get("op") or "")
        if op not in OPS:
            return _err(f"不认识的操作：{fk.clip(op, 20)}")
        if op == "reveal":
            return self.reveal(body)
        if op in CTL_OPS:
            try:
                return await self._ctl(op, body)
            except Exception as e:  # noqa: BLE001
                self.host.warn_once("panel_" + op, f"面板「{op}」出错：{e!r}"[:200], 60)
                return _err(f"出错了（{type(e).__name__}）（看日志：WebUI 左侧「数据与日志」→「日志」）")
        if op in BATCH_OPS:
            try:
                return await self._batch(op, body)
            except Exception as e:  # noqa: BLE001 —— 读包 / 复制原图出错（盘满、没权限）：回一句人话，原因进日志
                self.host.warn_once("panel_" + op, f"面板「{op}」出错：{e!r}"[:200], 60)
                return _err(f"出错了（{type(e).__name__}）（看日志：WebUI 左侧「数据与日志」→「日志」）")
        if op in BULK_OPS:
            try:
                return await self._bulk(op, body)
            except Exception as e:  # noqa: BLE001
                self.host.warn_once("panel_" + op, f"面板「{op}」出错：{e!r}"[:200], 60)
                return _err(f"出错了（{type(e).__name__}）（看日志：WebUI 左侧「数据与日志」→「日志」）")
        eid = str(body.get("id") or "")
        e = self.lib.get(eid)
        if not e:
            return _err("库里没有这一张（可能被清理了）")
        msg = ""
        if op == "ban":
            self.lib.ban(eid, True, "面板")
            msg = "禁用了：所有群都不发、不给模型看（只想让某个群不发：群主、群管理员在那个群发 /表情包 禁）"
        elif op == "unban":
            self.lib.ban(eid, False, "面板")
            msg = "解禁了：所有群又能发了（群主在哪个群关过的，那个群照旧不发）"
        elif op == "redo":
            msg = await self.redo_op(eid)
        elif op == "local":
            msg = self.local_op(eid, body.get("on"))
        elif op in ("approve", "decline"):
            msg = self.host.learn.review(eid, op == "approve", "面板").replace("（系统提示）", "")
        elif op == "edit":
            ok, msg = self.edit_op(eid, body)
            if not ok:
                return _err(msg)
        elif op == "clear_manual":
            ok, msg = await self.clear_manual_op(eid)
            if not ok:
                return _err(msg)
        elif op == "gunban":
            ok, msg = self.gunban_op(eid, str(body.get("ref") or ""))
            if not ok:
                return _err(msg)
        self.host.save()
        return {"status": "ok", "data": await self._after(body, msg)}

    def gunban_op(self, eid, ref):
        """面板「这个群能发了」：撤掉群主 / 群管理员在那个群「/表情包 禁」的「本群不发」→ (成没成, 回执)。
        ref 只认这一页发出去过的（masker.reveal）；面板按 AstrBot 管理员算，哪个群的都能撤。动态记录只写「面板」和群#编号"""
        m = self.host.masker
        gid = m.reveal(ref) if ref else None
        e = self.lib.get(eid) or {}
        keys = [k for k in self.lib.off_list(e) if gid and str(k).rsplit(":", 1)[-1] == str(gid)]
        if not keys:
            return False, "那个群已经能发了（或者页面过期了：刷新一下）"
        show = m.gid(gid)
        for k in keys:
            self.lib.group_ban(eid, k, False, who="面板", where=show)
        logger.info(f"{TAG} 面板撤了 #{e.get('no') or '-'} 在 {show} 的「本群不发」")
        tail = "（它还被禁用着：所有群都不发，要发先解禁）" if e.get("ban") else ""
        return True, f"#{e.get('no') or '-'} 在 {show} 又能发了{tail}"

    # ───────── 面板改配置、「这一阵」（统一做法十一.3 / 十一.4）─────────
    async def _ctl(self, op, body):
        """set_conf / conf_ack / hold / unhold → 这一页的状态 + msg（能撤的带 undo）/ error"""
        h = self.host
        if op == "set_conf":  # 白名单 main.CONF_PANEL；fishkit ConfEdit：按 schema 校验、save_config（两版都不重载插件）
            r = h.confedit().set(str(body.get("key") or ""), body.get("value"))
            if not r.get("ok"):
                return _err(r.get("msg") or "没改成")
            return _ok(await self._after(body, r.get("msg") or "改好了。", undo=r.get("undo")))
        if op == "conf_ack":
            h.confedit().ack(body.get("key"))
            h.state.mark()
            return _ok(await self._after(body, "好，这一项不再提示。"))
        if op == "unhold":
            hid = str(body.get("id") or "")
            if not hid.startswith(tuple(k + "|" for k in HOLD_KINDS)):
                return _err(STALE)
            r = h.holds.undo(hid)
            return _ok(await self._after(body, r.get("msg") or "撤销了。"))
        kind = str(body.get("kind") or "")
        if kind not in HOLD_KINDS:
            return _err("不认识的操作")
        if not h.on():
            return _err(f"「开启 鱼力max · 表情包懂你」关着：设了也不生效（先打开它：{h.where('plugin:basic.enabled')}）")
        scope = str(body.get("scope") or "*")
        if scope == "*":
            gk, show = "*", "所有群"
        elif scope == "p":
            if kind == "nolearn":
                return _err("私聊本来就不记表情包（只在群里记）：「先别学新的」选所有群或者某一个群")
            gk, show = "p", "私聊"
        else:
            gid = h.seen.from_ref(scope)
            if not gid:
                return _err(STALE)
            gk, show = h.hold_key(gid), h.masker.gid(gid)
        r = h.holds.add(kind, gk, hours=body.get("hours"), until=body.get("until"), show=show)
        if not r.get("ok"):
            return _err(r.get("msg") or "没设上")
        return _ok(await self._after(body, r["msg"] + HOLD_TAIL[kind], undo=r.get("undo")))

    async def _after(self, body, msg, **extra):
        """做完一个操作：这一页的状态（跟页面现在的筛选一样：state / page / q / src / sub / full / thumbs）+ 一句回执（+ 别的，比如导入的数）"""
        try:
            page = int(body.get("page") or 0)
        except (TypeError, ValueError):
            page = 0
        st = str(body.get("state") or "")
        d = await self.snapshot_async(
            st if st in STATE_NAME else "", page, q=str(body.get("q") or ""), src=str(body.get("src") or ""),
            sub=str(body.get("sub") or ""), full=truthy(body.get("full")), thumbs=truthy(body.get("thumbs"), True))
        d["msg"] = msg
        d.update(extra)
        return d

    def reveal(self, body):
        """「显示完整号码」换原号（fishkit.panel_reveal）：只认 Masker 这次运行里发出去过的 ref，一次最多 50 个；日志只记一行、不带号码"""
        got = fk.panel_reveal(self.host.masker, body)
        if not got.get("ok"):
            return _err("refs 要是一串编号（列表）")
        ids = dict(got.get("ids") or {})
        self.note_full("面板换回原号")
        return _ok({"ids": ids, "msg": f"换回了 {len(ids)} 个"})

    def edit_op(self, eid, body):
        """面板「改」（sticker-09）→ (成没成, 一句回执)。只认 EDIT_FIELDS 里的键；判了不收的、正在认的不让改；
        超长的直接说（不偷偷截）；改完名字和意思至少留一个。日志、动态记录只写编号和改了哪几项"""
        e = self.lib.get(eid) or {}
        if self.lib.state_of(e) == "reject":
            return False, "这张判了不收（原图没留）：要用它先点「重新认」，认好了再改"
        if eid in self.host.learn.busy:
            return False, "正在认这一张：认完再改（几秒到几十秒）"
        fields = {}
        for k in LIB.EDIT_FIELDS:
            if k not in body:
                continue
            v = body.get(k)
            if v is None:
                v = ""
            if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                return False, f"「{LIB.FIELD_NAMES[k]}」要是一段字"
            s = LIB.clean_field(v)
            if len(s) > LIB.EDIT_LIMIT[k]:
                return False, f"「{LIB.FIELD_NAMES[k]}」最多 {LIB.EDIT_LIMIT[k]} 个字（现在 {len(s)} 个）"
            fields[k] = s
        if not fields:
            return False, "没写要改什么（名字 / 图上的字 / 意思 / 一般用来）"
        L = e.get("learned") if isinstance(e.get("learned"), dict) else None
        if L is None and isinstance(e.get("prev"), dict) and isinstance(e["prev"].get("learned"), dict):
            L = e["prev"]["learned"]
        L = L or {}
        if not fields.get("name", str(L.get("name") or "")) and not fields.get("meaning", str(L.get("meaning") or "")):
            return False, "名字和意思至少留一个（不然没法拿来发）"
        no = e.get("no") or "-"
        changed = self.lib.edit(eid, fields, "面板")
        if not changed:
            return True, f"#{no} 没有改动"
        names = "、".join(LIB.FIELD_NAMES[k] for k in changed)
        logger.info(f"{TAG} 面板改了 #{no} 的{names}")
        e = self.lib.get(eid) or {}
        st = self.lib.state_of(e)
        sub = self.lib.sub_of(e)
        tail = {"ok": "现在能发", "ban": "还禁着：要发先解禁", "pending": "还在待审：点「通过」才发"}.get(st, "")
        if sub == "nofile":
            tail = "原图没存着：下次有人发这张时存回来就能发"
        return True, (f"#{no} 改好了：{names}（人改过的这几项，重新认、看图懂梗复用时都不会被盖掉；点「清掉人改的」交还给看图模型）"
                      + (f"。{tail}" if tail else ""))

    async def redo_op(self, eid):
        """面板「重新认」→ 回执。「每天最多认几张」填 0：不调看图模型（跟批量重认同一句），也不动它。原图没存着的：
        - 审了不收、原图还在回收站里（TRASH_SEC 内）→ 挪回来再认（编号打错了的「不收」就这样撤回）；
        - 导入的 → 先从原包把原图补回来；补不回来 → 不动它（不调 lib.redo：导入的群里不会有人再发，旧词条清掉就回不来了）；
        - 群里学的 → 照旧排着（lib.redo 把旧词条存进 prev，下次有人发时存图再认；prune 不会把排着的扔掉）"""
        if self.lib.daily <= 0:
            return self.host.learn.manual_off()
        e = self.lib.get(eid) or {}
        if not self.host.has_file(e) and not self.host.untrash(eid) and self.lib.is_imported(e):
            if not await self.host.intake.refill_one(eid):
                return "原图没存着、原包里也找不到了：没法重新认，这张照旧"
        self.lib.redo(eid)
        if self.host.has_file(self.lib.get(eid)):
            return await self.host.learn.learn(eid, admin=True)
        return "图没存着：下次有人在群里发这张时再认"

    async def clear_manual_op(self, eid):
        """面板「清掉人改的」→ (成没成, 回执)：只清掉「人改过」的标记（字先留着，不调模型、什么都不丢）——
        要让看图模型重新认，另点「重新认」（那一步才花钱、才会换掉这些字：统一做法一.3 / 一.4，按钮写的是清，不顺带调模型）"""
        if eid in self.host.learn.busy:
            return False, "正在认这一张：认完再点"
        e = self.lib.get(eid) or {}
        fields = self.lib.manual_fields(self.lib.manual_src(e))
        if not fields:
            return True, "这一张没有人改过的"
        self.lib.clear_manual(eid, "面板")
        logger.info(f"{TAG} 面板清掉了 #{e.get('no') or '-'} 人改的标记")
        names = "、".join(LIB.FIELD_NAMES.get(k, k) for k in fields)
        return True, (f"清掉了人改的标记（{names}）：字先留着，以后重新认、看图懂梗复用时不再护着它们。"
                      "要现在就让看图模型重新认，点「重新认」（会调一次看图模型，这几项会换成它认的）")

    @staticmethod
    def _ids_of(body):
        """批量的 ids → (id 列表 or None（没给）, 错误)"""
        if "ids" not in body or body.get("ids") is None:
            return None, ""
        ids = body.get("ids")
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, list) or not all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in ids):
            return None, "ids 要是一串 id（列表）"
        out = [x for x in dict.fromkeys(str(x).strip() for x in ids) if x]
        if len(out) > BULK_MAX:
            return None, f"一次最多 {BULK_MAX} 张（选了 {len(out)} 张）"
        return out, ""

    @staticmethod
    def _key(ids):
        """确认码绑在「对哪几张」上（只在内存里，不回给页面）"""
        if ids is None:
            return "all"
        return hashlib.sha1("\n".join(sorted(ids)).encode("utf-8")).hexdigest()[:16]

    def _nos(self, ids, n=10):
        nos = [f"#{(self.lib.get(k) or {}).get('no') or '-'}" for k in ids[:n]]
        return "、".join(nos) + ("…" if len(ids) > n else "")

    async def _bulk(self, op, body):
        """批次 9 的两种批量：ban_many（选中的几张禁用 / 解禁）、redo_weak（把握不够的排进重新认）。
        不带 code = 预览：「会动哪些、一共几张」+ 60 秒的确认码（core/confirm：用一次就作废、绑在这几张上）；带码再调才做。
        做完：动态记录写一条汇总（只写「面板」和做了什么）、日志一行（只有个数），回这一页的状态"""
        ids, bad = self._ids_of(body)
        if bad:
            return _err(bad)
        code = str(body.get("code") or "")
        ttl = int(self.codes.ttl)
        if op == "ban_many":
            if not ids:
                return _err("没选中哪几张")
            if "on" not in body:
                return _err("要写 on：true = 禁用、false = 解禁")
            on = truthy(body.get("on"))
            verb = "禁用" if on else "解禁"
            key = f"{int(on)}|{self._key(ids)}"
            change = [k for k in ids if self.lib.get(k) and bool(self.lib.get(k).get("ban")) != on]
            gone = sum(1 for k in ids if not self.lib.get(k))
            if not code:
                if not change:
                    return _err(f"选中的 {len(ids)} 张没有要{verb}的" + (f"（{gone} 张库里已经没了）" if gone else "（本来就是这样）"))
                c = self.codes.issue("ban_many", key)
                same = len(ids) - len(change) - gone
                msg = (f"会把选中的 {len(change)} 张{verb}（{self._nos(change)}）"
                       + (f"；{same} 张本来就是{'禁用' if on else '没禁'}的" if same else "")
                       + (f"；{gone} 张库里已经没了" if gone else "")
                       + f"。确认码 {c}：{ttl} 秒内点「确认」才真改。")
                return _ok({"msg": msg, "batch": {"op": op, "on": on, "n": len(change), "ids": change, "code": c, "ttl": ttl},
                            "confirm": {"code": c, "title": msg, "sec": ttl, "ok": "确认"}})
            ok, why = self.codes.take("ban_many", key, code)
            if not ok:
                return _err(why)
            n = self.lib.ban_many(change, on, who="面板", what="选中的")
            if n:
                self.host.save()
            logger.info(f"{TAG} 面板：选中的 {n} 张整批{verb}")
            return _ok(await self._after(body, f"选中的 {n} 张{verb}了。", batch={"op": op, "on": on, "n": n}))
        # redo_weak：把握不够的（存着原图的）排进重新认 —— 自动认那一路（learn 用途），一次最多排今天还能认的那么多张
        L = self.host.learn
        todo = [k for k in self.lib.weak_ids(ids) if k not in L.busy]
        nofile = len(self.lib.weak_ids(ids, file_only=False)) - len(self.lib.weak_ids(ids))
        if not todo:
            return _err("没有把握不够、又存着原图的" + ("（选中的里面）" if ids is not None else "")
                        + (f"；{nofile} 张原图没存着：下次有人发时再认" if nofile else ""))
        left = int(L.left() or 0)
        if left <= 0:
            if L.breaker_until():
                return _err(f"看图模型连续出错，先歇一会儿（到 {L.hm(L.breaker_until())}）：过了再点")
            where = self.host.where("plugin:learn.daily")
            if self.lib.daily <= 0:
                return _err(f"「每天最多认几张（调看图模型的）」填的 0：不调看图模型认图（要认先调大：{where}；面板最上面「体检明细」里也能直接改）")
            return _err(f"今天认图的名额用完了（每天 {self.lib.daily} 张；嫌少就调大：{where}）：明天再点")
        will = todo[:left]
        key = self._key(ids)
        if not code:
            c = self.codes.issue("redo_weak", key)
            msg = (f"把握不够、存着原图的有 {len(todo)} 张；今天还能认 {left} 张：这次排 {len(will)} 张重新认（{self._nos(will)}）"
                   + (f"，剩下的 {len(todo) - len(will)} 张明天再点" if len(todo) > len(will) else "")
                   + (f"；另有 {nofile} 张原图没存着、这次不排" if nofile else "")
                   + "。走自动认那一路：扣「每天最多认几张」的名额，每小时的上限也照算；旧词条先留着，认成了才换，人改过的那几项不动。"
                   + f"确认码 {c}：{ttl} 秒内点「确认」才排。")
            return _ok({"msg": msg, "batch": {"op": op, "n": len(will), "total": len(todo), "left": left, "nofile": nofile,
                                              "ids": will, "code": c, "ttl": ttl},
                        "confirm": {"code": c, "title": msg, "sec": ttl, "ok": "确认"}})
        ok, why = self.codes.take("redo_weak", key, code)
        if not ok:
            return _err(why)
        n = self.lib.queue_redo(will, who="面板")
        kicked = L.retry() if n else 0
        self.host.save()
        logger.info(f"{TAG} 面板：把握不够的 {n} 张排进重新认（这就认 {kicked} 张，别的后台按名额接着认）")
        msg = f"排好了 {n} 张：这就认 {kicked} 张，别的后台过几分钟接着认（按每天、每小时的名额）。"
        return _ok(await self._after(body, msg, batch={"op": op, "n": n, "kicked": kicked}))

    async def _batch(self, op, body):
        """批量的三个：packs（列包，只读）/ import（导入）/ ban_source（按来源整批禁用 / 解禁）—— 后两个先预览、再带确认码（intake_mod）"""
        it = self.host.intake
        if op == "packs":
            rows = await it.packs()
            msg = f"{IM.IMPORT_DIR}/ 里放了 {len(rows)} 个包" if rows else IM.HOW
            return {"status": "ok", "data": {"msg": msg, "packs": rows}}
        code = str(body.get("code") or "")
        if op == "import":
            got = await it.import_pack(str(body.get("pack") or ""), code, "面板")
            if not got["ok"]:
                return {"status": "error", "message": got["msg"]}
            imp = got.get("import") or {}
            extra = {"import": imp}
            if imp.get("code") and not code:  # 预览：面板外壳 P.act 认 confirm（问一句、确认了带上 code 再调一次）
                extra["confirm"] = {"code": imp["code"], "title": got["msg"], "sec": int(imp.get("ttl") or 60), "ok": "确认导入"}
            return {"status": "ok", "data": await self._after(body, got["msg"], **extra)}
        on = body.get("on")
        on = on is True or str(on).strip().lower() in ("1", "true", "on", "开")
        got = it.ban_source(str(body.get("src") or ""), on, str(body.get("pack") or ""), code, "面板")
        if not got["ok"]:
            return {"status": "error", "message": got["msg"]}
        b = got.get("batch") or {}
        extra = {"batch": b}
        if b.get("code") and not code:
            extra["confirm"] = {"code": b["code"], "title": got["msg"], "sec": int(b.get("ttl") or 60), "ok": "确认"}
        return {"status": "ok", "data": await self._after(body, got["msg"], **extra)}

    def local_op(self, eid, on=None):
        """面板「只在原群发」（sticker-06）：on 是 true / false（不给 = 反过来）→ 回执。只改这一张的 e["local"]，不碰别的；
        开着的这张只在有人发过它的群里给，私聊、别的群都不给（不管 serve.scope 选的是什么）"""
        e = self.lib.get(eid) or {}
        want = (not self.lib.is_local(e)) if on is None else (on is True or str(on).strip().lower() in ("1", "true", "on", "开"))
        changed = self.lib.set_local(eid, want, "面板")
        n = self.lib.group_count(e)
        if want:
            head = "只在原群发" + (f"（{n} 个群有人发过它）" if n else "（还没有群发过它：哪儿都不给）")
        else:
            head = "各群都能发（按「表情包在哪些群能发」那一项）"
        return head if changed else f"本来就是「{head}」"

    async def export_now(self, mode="each"):
        """→ (zip 路径 or None, 一句说明)。mode：each 一张一个分类（默认，跟以前一样；批次 9 起 per 也认）/ group 按意思归类（批次 7，sticker-23）。
        打 zip 放线程：先在事件循环里抄一份要导出的（别在线程里读正在变的库）。落盘的文件名带时间戳 + 随机后缀：两个人同时导出不撞车"""
        mode = EXPORT_ALIAS.get(mode, mode)
        mode = mode if mode in X.MODES else "each"
        entries = [
            {"id": e["id"], "file": e.get("file"), "mface": e.get("mface") or "", "learned": dict(e.get("learned") or {})}
            for e in self.lib.items.values()
            if self.lib.usable(e) and self.host.has_file(e)
        ]
        try:
            stamp = self.host.clock.now().strftime("%Y-%m-%d_%H-%M-%S")
        except Exception:  # noqa: BLE001
            stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        out = self.host.data_dir / "exports" / f"{EXPORT_NAME}-{stamp}-{X.uniq(4)}.zip"
        got = await asyncio.to_thread(
            X.build, entries, self.host.img_dir, out, time.strftime("1.0.%Y%m%d"), fk.scrub_digits, mode
        )  # 导出文件一律打码：分类描述、分类名里 5 位以上的数字打掉
        await asyncio.to_thread(self._prune_exports, out.parent, out)
        if not got["n"]:
            return None, "库里还没有能发的表情包，没什么可导出的"
        if mode == "group":
            return out, f"导出了 {got['n']} 张，按意思归成 {len(got['categories'])} 类"
        warn = f"（超过 {X.EACH_WARN} 张：一张一个分类会撑大表情包管理器每轮的提示，图多时选「按意思归类」）" if got["n"] > X.EACH_WARN else ""
        return out, f"导出了 {got['n']} 张（一张一个分类）{warn}"

    @staticmethod
    def _mtime(p):
        """文件的修改时间；已经没了（另一个导出同时在清 exports/）→ 0。以前先 exists() 再 stat()：两步中间被删掉会抛 FileNotFoundError"""
        try:
            return p.stat().st_mtime
        except OSError:
            return 0

    @staticmethod
    def _prune_exports(d, keep_path=None):
        """（在线程里跑）exports/ 里只留最近 EXPORT_KEEP 份：多的删掉 EXPORT_OLD_SEC 秒以前的（刚导出的那份可能还在下载）；
        以前固定名字的那份、没删掉的临时文件也一样清。两个导出同时清理也不报错（文件被对方先删了就跳过）"""
        try:
            files = [p for p in d.glob(EXPORT_NAME + "*") if p.is_file()]
        except OSError:
            return
        files.sort(key=PanelMod._mtime, reverse=True)
        now = time.time()
        for p in files[EXPORT_KEEP:]:
            try:
                if p != keep_path and now - p.stat().st_mtime > EXPORT_OLD_SEC:
                    p.unlink()
            except OSError:  # 已经被另一个导出删了 / 删不掉：跳过
                pass

    async def web_export(self):
        from astrbot.api.web import error_response, file_response, request

        try:
            mode = str(request.query.get("mode", "") or "")
        except Exception:  # noqa: BLE001
            mode = ""
        path, msg = await self.export_now(mode or "each")
        if path is None:
            return error_response(msg)
        return file_response(path, filename=EXPORT_NAME + ".zip", content_type="application/zip")

    # ───────── 指令的文字（系统口吻）─────────
    def top_sent(self, event=None, n=3):
        """「发得最多」→ [(条目, 次数)]。不给 event（面板、老调用方）/ 私聊里的 AstrBot 管理员：所有群加起来（条目的 sent）；
        群里：只算机器人在这个群发过的（发送记录只留 24 小时：「本群最近发得最多」，统一做法一.2 群里只给本群的）；
        私聊里的别人：只算这个私聊里发过的"""
        if event is not None and (fk.group_id_of(event) or not fk.is_astrbot_admin(event, self.host.context)):
            key = self.host.serve.key(event)
            cnt = {}
            for x in self.lib.sent.get(str(key)) or ():
                try:
                    eid = str(x[1])
                except (TypeError, IndexError):
                    continue
                if eid != LIB.MEDIA and self.lib.get(eid):
                    cnt[eid] = cnt.get(eid, 0) + 1
            rows = sorted(cnt.items(), key=lambda kv: -kv[1])[:n]
            return [(self.lib.get(k), v) for k, v in rows]
        top = sorted((e for e in self.lib.items.values() if int(e.get("sent") or 0) > 0), key=lambda e: -int(e.get("sent") or 0))[:n]
        return [(e, int(e.get("sent") or 0)) for e in top]

    def stats_text(self, doctor="", event=None):
        """「/表情包 统计」的那段字。doctor（批次 8）：体检汇总那一句（「体检：1 项错误（发 /表情包 体检 看）」），加在第一行后面；不给 = 跟以前一样。
        event（复查）：在群里发的 →「发得最多」只算本群最近发过的（top_sent）；不给 = 跟以前一样（所有群加起来）"""
        c = self.lib.counts()
        t = c["today"]
        L = self.host.learn
        top = self.top_sent(event)
        local = event is not None and (fk.group_id_of(event) or not fk.is_astrbot_admin(event, self.host.context))
        top_head = ("本群最近 24 小时发得最多：" if fk.group_id_of(event) else "这个私聊最近 24 小时发得最多：") if local else "发得最多："
        until = L.breaker_until()
        ht = self.host.holds_text(event)  # 十一.6：看状态的指令第一行下面写现在的临时设置（群里只说「所有群」和本群的）
        lines = [
            f"（系统提示）鱼力max · 表情包懂你 v{self.host.version}"
            + ("" if self.host.on() else f"（「开启」关着：不收、不给、不发；打开：{self.host.where('plugin:basic.enabled')}）")
            + (f" · {doctor}" if doctor else ""),
        ] + ([ht] if ht else []) + [
            f"库里能发的 {c['ok']} 张 · 排队认 {c['wait']} · 把握不够 {c['weak']} · 禁用 {c['ban']} · 不收 {c['reject']} · 一共跟踪 {c['total']} 张"
            + (f" · 待审 {c['pending']} 张（/表情包 待审）" if c.get("pending") else ""),
            f"今天：真人发表情包 {t['seen']} 次 · 认了 {t['learned']} 张（今天还能认 {L.left()} 张）· 不收 {t['rejected']} 张 · "
            f"给过候选 {t['offered']} 轮 · 机器人发了 {t['sent']} 张"
            + (f" · 让给别的插件 {t['yielded']} 次" if t.get("yielded") else "")
            + (f" · 别的插件 / 定时任务让模型回话、没给候选 {t['plugin_skipped']} 次" if t.get("plugin_skipped") else ""),
            "看图模型：" + self.host.ledger.summary(now=self.lib.now(), names=LM.NAMES)
            + (f"（连续出错，{L.hm(until)} 之前先不认）" if until else ""),
        ]
        if top:
            lines.append(
                top_head
                + " · ".join(f"#{e.get('no')}「{(e.get('learned') or {}).get('name', '')}」{k} 次" for e, k in top)
            )
        return "\n".join(lines)
