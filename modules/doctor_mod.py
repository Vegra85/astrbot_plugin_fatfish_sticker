# -*- coding: utf-8 -*-
"""体检（sticker-10，批次 8）：「/表情包 体检」「/表情包 试 <一句话>」、开机 / 热重载 / 平台加载完各跑一次、面板 doctor 接口的数据。

这里只收集「事实」（AstrBot 这一层），规则、常见问题表都在 core/checkup（纯函数）：fishkit.host_caps（开机探的，在 host.caps）、
fishkit.session_allows（在群里查时按本群）、fishkit.Clock.doctor、账本（learn.today）、两个存档的 health、让路表（host.yields_now）、
库的计数、turnlog（serve.turns）。AstrBot 有几份配置文件就每份都查（astrbot_config_mgr.confs，跟活人感 selfcheck.check_all 一样）。
只读：不调模型、不连外网、不改设置（看图模型那一项只是按 fishkit.pick_provider 的顺序选一下：learn.picked_recent，PICK_TTL 秒内用上一次的）。

谁能看（统一做法三.1；身份只认 QQ 给的群身份和 AstrBot 管理员，名片、昵称不算）：
- AstrBot 管理员哪里都能用（私聊里看全局的）；群主、群管理员只在本群能用，只看全局项和本群的项（checkup.visible）；
- 别人回 checkup.DENY。同一个群 GAP_SEC 秒内只回一次（拒绝和结果分开算：一个人刷拒绝不会把管理员那次也挡了）；结果缓存 CACHE_SEC 秒。
「/表情包 试 <一句话>」：权限同体检。读 message_str、去掉指令前缀；按当前群的冷却、限频、范围和最近的聊天跑 lib.explain
（serve.explain：跟给候选那一步同一套参数），回显会给哪几张（编号、名字、分数）和别的为什么没给，最多 TRY_LINES 行，打码。
不调模型、不发图、不记账、不改库。
v0.3.0（十.1）：一句话状态、「/表情包 统计」第一行、聊天里的体检、开机日志都交给 fishkit 1.2.0 的 check_headline /
check_status_line / check_chat / check_log（9 个插件同一套写法）：聊天里只列要处理、建议，提示和正常只数个数。
开机日志：只把要处理、建议一条一行 + 一行汇总（提示不写成警告；同一个 id + 状态这次运行里写过就不再写）。AstrBot 开机时插件比模型、平台先加载：
平台一个都没加载、插件又刚起来（BOOT_GRACE 秒内）= 开机中，平台和看图模型两项先 skip；on_platform_loaded 以后 BOOT_DELAY 秒再查一遍
（等协议端连上；几个平台接连加载只查一次）。
面板：doctor 接口的数据（public + headline（一句话状态）+ peers（同类插件）+ 最近几轮；要处理 / 建议的项带 faq；
v0.3.0（十一.2）每一项再带「去改」go：fishkit.check_attach 从 ref 推，白名单里的项面板就地改、别的给直达地址 + 点法）、
state 里的醒目提示（alerts，老字段留着）和体检汇总（brief）。
「/表情包 体检」（十一.2）：要处理、建议照列，再加最要紧的 2 条提示（「新手先做」在前），最后一行写面板在哪；私聊里被拒时说一句
怎么成为 AstrBot 管理员（出厂的「管理员 ID」里没有 QQ 号）。
"""

import asyncio
import importlib.util
import json
import re
import time
from pathlib import Path

from astrbot.api import logger

from .. import fishkit as fk
from ..core import checkup as C
from ..core import lib as LIB
from ..core import turnlog as T
from ..core.conf import streaming_on
from . import learn_mod as LM
from . import qqface

TAG = "[表情包懂你]"
PLUGIN_NAME = "astrbot_plugin_fatfish_sticker"
SEEMEME = "astrbot_plugin_fatfish_seememe"
AIGUARD = "astrbot_plugin_fatfish_aiguard"
ALIVE = "astrbot_plugin_fatfish_alive"
TRY_LINES = 8  # 「/表情包 试」最多回几行
TRY_NAMES = 4  # 每一类最多点几张的名字
NAME_SHOW = 8  # 名字最多几个字
BOOT_GRACE = 120.0  # 插件起来这么多秒内、平台一个都没加载 = AstrBot 开机中
BOOT_DELAY = 20.0  # on_platform_loaded 以后多久再查一遍（等协议端连上）
CACHE_KEEP = 200  # 按群缓存的体检结果最多留几个群
BOOT_TIMEOUT = 15.0  # 开机那次体检最多等多久（别拖住 AstrBot 加载插件）
ALERT_SEC = 3600  # 面板醒目提示里「最近哪个群流式那一轮没给候选」看多久以内的
FILES_MAX = 1000  # 原图最多存几张（跟 main.MAX_FILES 一样；main 会把真的值放在 host.max_files）
_TRY_HEAD = re.compile(r"^[^\w一-鿿]*表情包\s*试(?:\s+|$)")
_REF = re.compile(r"[gu]:[a-z]{12}")  # masker.key / 面板 ref 的样子（turnlog 的键）
USAGE = "（系统提示）用法：/表情包 试 <一句话>（只读：不调模型、不发图；看这句话会给哪几张、别的为什么没给）"


def said_of(message_str, fallback=""):
    """「/表情包 试 上班 好累」→「上班 好累」（AstrBot 只把第一个词交给参数：整句从 message_str 里取，去掉指令前缀）"""
    s = re.sub(r"\s+", " ", str(message_str or "")).strip()
    m = _TRY_HEAD.match(s)
    if m:
        return s[m.end():].strip()
    return str(fallback or "").strip()


class DoctorMod:
    def __init__(self, host):
        self.host = host
        self.cache = {}  # 范围（"" = 全局 / 群的 masker.key）→ (时刻, 报告)
        self.gate = {}  # (范围, "doctor" / "deny") → 上一次回的时刻
        self.logged = set()  # 这次运行里日志写过的 (id, status)
        self.last = None  # 最近一次的全局报告（面板体检条、「/表情包 统计」用）
        self._schema = None
        self._later_task = None

    # ───────── 小工具 ─────────
    def load_schema(self):
        """_conf_schema.json（中文名、哪些是高级项）；读不了 → {}（体检照跑，配置项写键名）"""
        if self._schema is None:
            try:
                p = Path(__file__).resolve().parent.parent / "_conf_schema.json"
                self._schema = json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:  # noqa: BLE001
                self._schema = {}
        return self._schema if isinstance(self._schema, dict) else {}

    def who(self, event):
        """→ (能不能, 身份键, 身份名)。群里：AstrBot 管理员、群主、群管理员；私聊：只认 AstrBot 管理员"""
        gid = fk.group_id_of(event)
        allow = ("astrbot", "owner", "admin") if gid else ("astrbot",)
        ok, role, label, _rank = fk.authority(event, self.host.context, allow=allow)
        return ok, role, label

    def _scope_of(self, event):
        """(缓存 / 限频用的键, checkup 的 scope)：群里 = 群的 masker.key、「group:群#xxxx」；私聊 = 人的 masker.key、global"""
        m = self.host.masker
        gid = fk.group_id_of(event) if event is not None else ""
        if gid:
            return m.key("g", gid), f"group:{m.gid(gid)}"
        uid = fk.sender_id_of(event) if event is not None else ""
        return (m.key("u", uid) if uid else ""), "global"

    def _gated(self, key, kind, now=None):
        """同一个群 GAP_SEC 秒内只回一次 → True = 这次不回"""
        now = time.time() if now is None else float(now)
        k = (str(key or ""), kind)
        last = self.gate.get(k)
        if last is not None and now - last < C.GAP_SEC:
            return True
        self.gate[k] = now
        if len(self.gate) > 2000:
            for old in sorted(self.gate, key=self.gate.get)[:1000]:
                self.gate.pop(old, None)
        return False

    # ───────── 收集事实 ─────────
    def _platforms(self):
        """{"qq": [{"connected", "n"}], "n": 加载了几个平台}；拿不到平台列表 → Err"""
        pm = getattr(self.host.context, "platform_manager", None)
        insts = getattr(pm, "platform_insts", None)
        if insts is None:
            return C.Err("拿不到平台列表")
        qq = []
        for p in list(insts):
            try:
                if str(p.meta().name or "") != "aiocqhttp":
                    continue
            except Exception:  # noqa: BLE001
                continue
            try:
                fn = getattr(p, "get_client", None)
                bot = fn() if callable(fn) else getattr(p, "bot", None)
            except Exception:  # noqa: BLE001
                bot = None
            if hasattr(getattr(bot, "_wsr_api_clients", None), "keys"):
                ids = fk.connected_self_ids(bot)
                qq.append({"connected": bool(ids), "n": len(ids)})
            else:
                qq.append({"connected": None, "n": 0})
        return {"qq": qq, "n": len(insts)}

    def profiles(self):
        """AstrBot 的每一份配置文件 → [(名字, 配置)]（默认那份在前；名字是用户起的，checkup 里再打码）；拿不到就只看默认配置"""
        ctx = self.host.context
        out = []
        try:
            acm = getattr(ctx, "astrbot_config_mgr", None)
            confs = dict(getattr(acm, "confs", None) or {})
            names = {}
            try:
                for info in acm.get_conf_list():
                    names[str(info.get("id"))] = str(info.get("name") or "")
            except Exception:  # noqa: BLE001  拿不到名字：按顺序叫「配置 N」（不写配置的 id）
                pass
            for cid, conf in sorted(confs.items(), key=lambda kv: kv[0] != "default"):
                out.append(("默认" if cid == "default" else (names.get(cid) or f"配置 {len(out) + 1}"), conf))
        except Exception:  # noqa: BLE001
            out = []
        if not out:
            try:
                out = [("默认", ctx.get_config())]
            except Exception:  # noqa: BLE001
                return C.Err("读不到 AstrBot 的配置")
        return out

    def caps(self):
        """能力（统一做法一.5 表里本插件用到的每一行）：开机探的 host.caps + 现在才看得出的那几样"""
        h = self.host
        c = dict(getattr(h, "caps", None) or {})
        if "temp_part" not in c:
            c["temp_part"] = fk.temp_part("x") is not None
        c["after_message_sent"] = bool(getattr(h, "after_sent_ok", False))
        c["on_agent_done"] = bool(getattr(h, "has_agent_done", True))
        c.setdefault("on_waiting_llm_request", False)
        c.setdefault("run_end_reason", False)
        c["qq_sticker"] = qqface.caps()
        c["send_wrap"] = qqface.send_cap()
        c["stream_wrap"] = h.serve.stream_cap()
        c["api"] = {k: dict(v) for k, v in (getattr(h, "api_seen", None) or {}).items()}
        try:
            c["web"] = importlib.util.find_spec("astrbot.api.web") is not None
        except Exception:  # noqa: BLE001
            c["web"] = False
        return c

    async def vision(self, umo=None):
        """看图模型：走的是哪一路、ID 在不在、模型能力里有没有图像（空列表 = 全支持），再列出所有勾了图像能力的模型"""
        h = self.host
        p = dict(await h.learn.picked_recent(umo or None))
        out = {"ok": bool(p.get("ok")), "id": str(p.get("id") or ""), "how": str(p.get("how") or ""),
               "chat_model": bool(p.get("chat_model")), "missing": str(p.get("missing") or ""), "image_ok": None}
        ctx = h.context
        if out["ok"] and not out["chat_model"]:  # 对话模型那一路 pick_provider 已经查过能不能看图
            try:
                prov = ctx.get_provider_by_id(out["id"])
                out["image_ok"] = fk.supports_modality(prov, "image") if prov is not None else None
            except Exception:  # noqa: BLE001
                out["image_ok"] = None
        models = []
        try:
            for prov in list(ctx.get_all_providers() or []):
                pc = getattr(prov, "provider_config", None)
                pid = str(pc.get("id") or "") if hasattr(pc, "get") else ""
                if pid and fk.supports_modality(prov, "image") and pid not in models:
                    models.append(pid)
        except Exception:  # noqa: BLE001
            pass
        out["image_models"] = models
        return out

    def spend(self):
        L = self.host.learn
        t = L.today()
        until = float(t.get("breaker_until") or 0)
        return {"learn": t.get(LM.FEATURE) or {}, "learn_manual": t.get(LM.FEATURE_MANUAL) or {}, "breaker_until": until,
                "breaker_hm": L.hm(until) if until else "", "streak": int(t.get("streak") or 0)}

    def store(self):
        h = self.host
        now = time.time()
        w = h._writer
        st = h.state
        last_lib = float(getattr(w, "last_ok", 0) or 0)
        last_st = float(getattr(st, "_last", 0) or 0)
        return {
            "library": {"from": str(h.lib_from or ""), "health": str(h.lib_health or ""), "readonly": bool(getattr(w, "readonly", False)),
                        "ago": (now - last_lib) if last_lib else None, "error": str(getattr(h, "save_error", "") or ""),
                        "files": h.lib.file_count(), "files_max": int(getattr(h, "max_files", FILES_MAX) or FILES_MAX)},
            "state": {"from": str(getattr(st, "loaded_from", "") or ""), "health": str(st.health() or ""), "readonly": bool(getattr(st, "readonly", False)),
                      "ago": (now - last_st) if last_st else None, "error": ""},
        }

    @staticmethod
    def _cfg_name(cfg, profiles):
        """这个群生效的那份 AstrBot 配置 → 它的名字（profiles 里同一个对象的那份）；只有一份 / 认不出 → ''"""
        if isinstance(cfg, C.Err) or cfg is None or not isinstance(profiles, list) or len(profiles) < 2:
            return ""
        for name, conf in profiles:
            if conf is cfg:
                return str(name or "")
        return ""

    @staticmethod
    def _try(fn, why):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            return C.Err(f"{why}（{type(e).__name__}）")

    async def facts(self, event=None):
        """checkup.run_all 要的事实（键见 core/checkup 的文件头）；哪一样读不出来就是 Err，用到它的那几项变 skip"""
        h = self.host
        now = time.time()
        f = {"plugin": PLUGIN_NAME, "name": C.NAME, "version": h.version, "at": int(now)}
        f["astrbot"] = self._try(fk.astrbot_version, "读不到版本") or ""
        if isinstance(f["astrbot"], C.Err):
            f["astrbot"] = ""
        f["conf"] = h.config
        f["schema"] = self.load_schema()
        plats = self._try(self._platforms, "读平台出错")
        f["platforms"] = plats
        f["booting"] = isinstance(plats, dict) and not plats.get("n") and now - float(getattr(h, "t0", 0) or 0) < BOOT_GRACE
        heard = float(getattr(h, "heard_t", 0) or 0)
        f["heard"] = (now - heard) if heard else None
        f["profiles"] = self._try(self.profiles, "读配置出错")
        f["caps"] = self._try(self.caps, "读能力出错")
        umo = fk.umo_of(event) if event is not None else ""
        if f["booting"]:
            f["vision"] = C.Err("开机中")
        else:
            try:
                f["vision"] = await self.vision(umo)
            except Exception as e:  # noqa: BLE001
                f["vision"] = C.Err(f"选模型出错（{type(e).__name__}）")
        f["spend"] = self._try(self.spend, "读账本出错")
        f["store"] = self._try(self.store, "读存档状态出错")
        f["tz"] = self._try(lambda: {"label": h.clock.label(), "doctor": h.clock.doctor(), "name": h.clock.name()}, "读时区出错")
        f["yields"] = self._try(lambda: list(h.yields_now()), "读同类插件表出错")
        f["family"] = {"seememe": h.peer(SEEMEME) is not None, "aiguard": h.peer(AIGUARD) is not None,
                       "alive": h.peer(ALIVE) is not None}
        f["counts"] = self._try(h.lib.counts, "读库出错")
        f["pending_max"] = LM.PENDING_MAX
        f["holds"] = self._try(lambda: {"n": len(h.holds.rows())}, "读「这一阵」出错")  # 只给个数（群里也看得到，不点别的群）
        gid = fk.group_id_of(event) if event is not None else ""
        if gid:
            m = h.masker
            g = {"show": m.gid(gid), "key": m.key("g", gid), "serve_on": h.serve_on(gid), "collect_on": h.collect_on(gid)}
            g["cfg"] = self._try(lambda: h.context.get_config(umo=umo), "读这个群的配置出错")
            g["cfg_name"] = self._cfg_name(g["cfg"], f.get("profiles"))  # 这个群跟的是哪份配置文件（「这个群会走流式」那一项写出来）
            try:
                ok, why, how = await fk.session_allows(h.context, umo, PLUGIN_NAME, group_id=gid, need_llm=True)
                g["session"] = {"ok": bool(ok), "why": str(why or ""), "how": str(how or "")}
            except Exception as e:  # noqa: BLE001
                g["session"] = C.Err(type(e).__name__)
            f["group"] = g
            f["turns"] = h.serve.turns.summary(g["key"])
        else:
            f["group"] = None
            f["turns"] = h.serve.turns.summary(None)
        return f

    # ───────── 跑 ─────────
    async def report(self, event=None, force=False):
        """体检报告（三.2）：群里 = 全局项 + 本群的项；不给 event = 全局。CACHE_SEC 秒内用上一次的"""
        gid = fk.group_id_of(event) if event is not None else ""
        key = self.host.masker.key("g", gid) if gid else ""  # 私聊里查的也是全局的那份
        now = time.time()
        hit = self.cache.get(key)
        if hit and not force and now - hit[0] < C.CACHE_SEC:
            return hit[1]
        rep = C.run_all(await self.facts(event if key else None))
        self.cache[key] = (now, rep)
        if len(self.cache) > CACHE_KEEP:
            for old in sorted(self.cache, key=lambda k: self.cache[k][0])[: len(self.cache) - CACHE_KEEP]:
                self.cache.pop(old, None)
        if not key:
            self.last = rep
        return rep

    async def cmd(self, event):
        """「/表情包 体检」→ 回执；这次不回（30 秒内回过）→ ''"""
        ok, _role, label = self.who(event)
        gkey, scope = self._scope_of(event)
        if not ok:
            if self._gated(gkey, "deny"):
                return ""
            logger.info(f"{TAG} {self.host.serve._where(event)} 有人想看体检（{label}）：没权限")
            return C.DENY if fk.group_id_of(event) else self.deny_private()
        if self._gated(gkey, "doctor"):
            return ""
        rep = await self.report(event)
        private = not fk.group_id_of(event)
        # 十.1 的聊天格式（fishkit.check_chat）：要处理 / 建议照列（群里最多 6 条），十一.2 再加最要紧的 2 条提示（「新手先做」在前），
        # 最后一行写面板在哪；全局那项和本群那项一样的只列一次
        items = C.dedupe(C.visible(rep.get("items"), scope))
        return fk.check_chat(dict(rep, items=items), limit=C.PRIVATE_MAX if private else C.CHAT_MAX,
                             panel=bool(getattr(self.host, "web_ok", False)), tips=2, panel_at=self.host.panel_at())

    def deny_private(self):
        """私聊里不是 AstrBot 管理员：拒绝，再说一句怎么成为 AstrBot 管理员（出厂的「管理员 ID」里没有 QQ 号，照 README 私聊发一定被拒）"""
        return (C.DENY + "私聊里只认 AstrBot 管理员：要先把自己的 QQ 号加进「管理员 ID」（"
                + self.host.where("astrbot:admins_id") + "；给机器人私聊发 /sid 能看到自己的号）。")

    async def summary_line(self, event=None):
        """「/表情包 统计」第一行加的那句（fishkit.check_status_line）：「体检：正常」/「体检：有 1 件事要处理（发 /表情包 体检 看）」；出错 → ''"""
        try:
            rep = await self.report(event)
            _k, scope = self._scope_of(event) if event is not None else ("", "global")
            return fk.check_status_line(fk.check_counts(C.visible(rep.get("items"), scope)), C.CMD)
        except Exception as e:  # noqa: BLE001
            self.host.warn_once("doctor_sum", f"体检汇总出错（不影响统计）：{e!r}"[:200], 600)
            return ""

    async def boot(self, why="开机"):
        """开机 / 热重载 / 平台加载完：跑一遍全局的，日志里只写要处理、建议（一条一行，fishkit.check_log；提示不写成警告）+ 一行汇总 → 写了哪几行"""
        try:
            rep = await asyncio.wait_for(self.report(None, force=True), BOOT_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning(f"{TAG} 体检没跑完（超过 {int(BOOT_TIMEOUT)} 秒，不影响使用）：发 /表情包 体检 再查")
            return []
        except Exception as e:  # noqa: BLE001
            logger.warning(f"{TAG} 体检出错（不影响使用）：{e!r}"[:200])
            return []
        items = list(rep.get("items") or [])
        new = [x for x in items if (x.get("id"), x.get("status")) not in self.logged]  # 这次运行里写过的不再写（汇总照全部算）
        lines = fk.check_log(dict(rep, items=new), cmd=C.CMD, why=why)[:-1] + fk.check_log(rep, cmd=C.CMD, why=why)[-1:]
        for x in items:
            if C.level(x) in ("error", "warn"):
                self.logged.add((x.get("id"), x.get("status")))
        for ln in lines[:-1]:
            logger.warning(f"{TAG} {ln}")
        if lines:
            logger.info(f"{TAG} {lines[-1]}")
        return lines

    def platform_loaded(self):
        """on_platform_loaded：BOOT_DELAY 秒以后再查一遍（等协议端连上；几个平台接连加载只查一次）"""
        t = self._later_task
        if t is not None and not t.done():
            t.cancel()
        try:
            self._later_task = self.host.spawn(self._later("平台加载完"))
        except Exception:  # noqa: BLE001  没有事件循环（单测直接调）
            self._later_task = None
        return self._later_task

    async def _later(self, why):
        await asyncio.sleep(BOOT_DELAY)
        await self.boot(why)

    # ───────── 面板（批次 9 做页面；这里先把数据备好）─────────
    def brief(self):
        """state 里顺带的体检汇总（面板外壳的状态块读 doctor 接口；这份给别的地方看）：最近一次全局体检的五级个数、
        一句话状态（headline）、头几条要处理 / 建议的标题、「/表情包 统计」那句（line）；没跑过 → None（不在这里跑）"""
        rep = self.last
        if not isinstance(rep, dict):
            return None
        items = list(rep.get("items") or [])
        c = fk.check_counts(items)
        probs = C.problems(items)
        return {"at": rep.get("at"), "summary": c, "headline": C.scrub(fk.check_headline(c, items)),
                "top": [{"id": x.get("id"), "status": x.get("status"), "title": x.get("title")} for x in probs[:3]],
                "line": fk.check_status_line(c, C.CMD)}

    def alerts(self, vision=None):
        """面板顶部三种醒目提示要的数据（批次 9 显示）→ [{"id", "level", "text"}]：
        stream = 会走流式但这一轮不发图（「开着流式输出时也发」关着 / 包不上 send_streaming）；vision = 没有能看图的模型；
        empty = 能发的 0 张、又没导入过。vision 不给 = 用上一次选的（learn.picked；没选过就不报这一条）"""
        h = self.host
        out = []
        try:
            ps = self.profiles()
            streams = isinstance(ps, list) and any(streaming_on((cfg or {}).get("provider_settings") or {}) for _n, cfg in ps)
            serve_on = h.flag("serve", "streaming", True)
            wrap = h.serve.stream_cap().get("ok")
            since = h.lib.now() - ALERT_SEC  # 最近一小时里真有流式那一轮没给候选的群（改好以后旧记录不再一直挂着）
            seen = [r.get("where") for r in h.serve.turns.rows(None, 200)
                    if r.get("code") in ("stream_off", "stream_nowrap") and float(r.get("t") or 0) >= since]
            if (streams and (not serve_on or wrap is False)) or seen:
                why = "「开着流式输出时也发」关着" if not serve_on else ("这一版 AstrBot 包不上 send_streaming" if wrap is False else "流式那一轮没给候选")
                where = "、".join(dict.fromkeys(w for w in seen if w))[:60]
                out.append({"id": "stream", "level": "error",
                            "text": f"开着流式输出，这个插件现在不发图（{why}）" + (f"：最近 {where}" if where else "")
                            + f"。改：{h.where('plugin:serve.streaming')}→ 打开；或者关掉 AstrBot 的「流式输出」"
                            + f"（{h.where('astrbot:provider_settings.streaming_response')}）"})
        except Exception:  # noqa: BLE001
            pass
        v = vision if isinstance(vision, dict) else (h.learn.picked or {})
        if v and not v.get("ok"):
            out.append({"id": "vision", "level": "error",
                        "text": "没有能看图的模型：新图认不了（只能用看图懂梗认过的）。改：" + h.where(C.VISION) + "→ 选一个能看图的便宜模型"})
        try:
            c = h.lib.counts()
            if not int(c.get("ok") or 0) and not int((c.get("src") or {}).get("import") or 0):
                out.append({"id": "empty", "level": "info",
                            "text": "库里能发的 0 张、也没导入过：群里有几个人发过同一张才会认；装了表情包管理器的话，把它的包文件夹复制到 "
                                    f"{C.DATA_DIR}import_packs/ 下，再在「表情包库」页签最下面「导入」一键导"})
        except Exception:  # noqa: BLE001
            pass
        return [dict(a, text=fk.scrub_digits(a["text"])) for a in out]

    async def panel_data(self, force=False):
        """面板 doctor 接口（十.2）：全局体检（public：五级 summary、要处理 / 建议的项带 faq、peers）+ headline（一句话状态，
        fishkit.check_headline：跟「/表情包 体检」第一行同一句）+ 最近几轮（所有群，新的在前）。不再带「哪里不对」那张表（十.2：页签去掉了）"""
        rep = await self.report(None, force=force)
        items = list(rep.get("items") or [])
        d = C.public(rep, headline=C.scrub(fk.check_headline(fk.check_counts(items), items)))
        # 十一.2：每一项的「去改」（go）从 ref 推 —— 白名单里的项面板就地改（选模型带 models），别的给直达地址 + 点法；
        # go 里有现在的值：不进体检缓存，每次现算
        h = self.host
        d = fk.check_attach(d, schema=self.load_schema(), plugin=PLUGIN_NAME, name=C.NAME, astrbot=h.astrbot_ver(),
                            conf=h.confedit(), models=fk.model_choices(h.context, value=str(h.sub("learn").get("vision_provider_id") or "")))
        d["turns"] = self.turns_view()
        return d

    def turns_view(self, n=30, refs=False):
        """最近几轮（面板「最近几轮」那一栏）：[{t, where, code, label, text, kind, no, name, steps}] + 每个群的汇总；只有群#编号，不带存档键。
        refs（批次 9；不给 = 跟以前一样）：每行、每个群多一个 ref —— turnlog 的键就是 masker.key（「g:」/「u:」+ 12 个字母，
        跟面板 ref 一个写法、没有数字），面板「显示完整号码」（full=1）时 panel_mod 拿它换原号；不像这个样子的键不给"""
        tl = self.host.serve.turns
        rows = []
        for r in tl.rows(None, n):
            k = str(r.pop("key", "") or "")
            if refs and _REF.fullmatch(k):
                r["ref"] = k
            rows.append(r)
        groups = []
        for g in tl.groups()[:20]:
            s = tl.summary(g["key"])
            one = {"where": g["where"], "n": g["n"], "brief": T.brief(s), "sent": s["sent"]}
            k = str(g.get("key") or "")
            if refs and _REF.fullmatch(k):
                one["ref"] = k
            groups.append(one)
        return {"rows": rows, "groups": groups, "total": tl.total}

    # ───────── 「/表情包 试 <一句话>」─────────
    async def try_cmd(self, event, text=""):
        """→ 回执（最多 TRY_LINES 行、打码）；没权限 → TRY_DENY（同一个群 30 秒内只回一次拒绝）"""
        ok, _role, label = self.who(event)
        gkey, _scope = self._scope_of(event)
        if not ok:
            if self._gated(gkey, "deny"):
                return ""
            logger.info(f"{TAG} {self.host.serve._where(event)} 有人想用「/表情包 试」（{label}）：没权限")
            return C.TRY_DENY
        said = said_of(getattr(event, "message_str", ""), text)
        if not said:
            return USAGE
        res = self.host.serve.explain(event, said)
        return self.try_text(res, said)

    @staticmethod
    def _one(r, score=True):
        s = f"#{r.get('no') or '-'}「{fk.clip(r.get('name') or '', NAME_SHOW) or '?'}」"
        if score and r.get("score") is not None:
            s += f"{float(r['score']):.2f} 分"
        if r.get("code") == "cool" and r.get("ago") is not None:
            s += f"（{C.ago(r['ago'])}发过）"
        return s

    def _names(self, rows, score=False):
        shown = "、".join(self._one(r, score) for r in rows[:TRY_NAMES])
        return shown + (f" 等 {len(rows)} 张" if len(rows) > TRY_NAMES else "")

    def try_text(self, res, said):
        """lib.explain 的结果 → 最多 TRY_LINES 行：头一行（试的哪句、在哪、只读）、会给 / 不给、别的为什么没给（一类一行）"""
        rows = list(res.get("rows") or [])
        lines = [f"（系统提示）试「{fk.clip(said, 20)}」（{res.get('where') or '?'}；只读：不调模型、不发图）"]
        if res.get("gate"):
            lines.append("这一轮根本不给：" + res["gate"])
        give = [r for r in rows if r.get("code") == "give"]
        how = str(res.get("how") or "match")
        rate = res.get("rate") or {}
        if give:
            head = {"hot": "要图、跟聊天对不上：按这个群发得多的挑", "hot_all": "要图、跟聊天对不上：按大家发得多的挑"}.get(how, "按聊天对上的")
            lines.append(f"会给 {len(give)} 张（{head}）：" + self._names(give, score=how not in ("hot", "hot_all")))
        elif rate.get("hit"):
            would = [r for r in rows if r.get("would")]
            lines.append(f"不给：最近 {int(rate.get('window') or 0) // 60} 分钟已经发了 {int(rate.get('sent') or 0)} 张（到上限，限频）"
                         + ("；不算上限会给：" + self._names(would, score=True) if would else ""))
        else:
            scope = "私聊只发通用的图（至少 2 个群用过的、导入的），库里没有" if res.get("private") else "能发的都不在这个群的范围里"
            why = {"empty": "库里还没有能发的（不想等：导入一个包，或者回复一张图发「/表情包 收」）", "scope": scope}.get(
                str(res.get("why") or ""), "一张都对不上")
            lines.append("不给：" + why)
        body, counts = [], []  # 一类一行；不算候选的两类（不收、还没认）只说几张，合成最后一句
        for code, say in LIB.EXPLAIN.items():
            if code == "give" or (code == "rate" and rate.get("hit")):
                continue
            got = [r for r in rows if r.get("code") == code]
            if not got:
                continue
            if code in ("reject", "unlearned"):
                counts.append(f"{say} {len(got)} 张")
            else:
                body.append((code, say, got))
        hidden = int(res.get("hidden") or 0)
        # 群里不点别的群专属的那几张（名字常带别的群的梗、外号）：只报个数（AstrBot 管理员私聊里看得到全部）
        other = f"另有 {hidden} 张只在别的群用过（群里不列名字）" if hidden else ""
        room = TRY_LINES - len(lines)
        tail = "；".join(x for x in ((("不算候选的：" + "、".join(counts)) if counts else ""), other) if x)
        if len(body) + (1 if tail else 0) <= room:
            lines += [f"{say}：" + self._names(got, score=code in ("low", "rate")) for code, say, got in body]
            if tail:
                lines.append(tail)
        else:
            keep = max(0, room - 1)
            lines += [f"{say}：" + self._names(got, score=code in ("low", "rate")) for code, say, got in body[:keep]]
            lines.append("还有：" + "、".join([f"{say} {len(got)} 张" for _c, say, got in body[keep:]] + counts + ([other] if other else [])))
        return fk.scrub_digits("\n".join(lines[:TRY_LINES]))
