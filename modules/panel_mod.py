# -*- coding: utf-8 -*-
"""面板（AstrBot WebUI → 插件 → 打开页面）和指令的文字

面板接口（register_web_api，跟活人感一样）：
  GET  state  ?state=ok|wait|weak|ban|reject|track &page=0 → 状态 + 库里的表情包（带缩略图）
  POST action {op: ban / unban / redo, id} → 禁用 / 解禁 / 重新认
  GET  export → 导出成表情包管理器（meme_manager）的包（zip 下载）
"""

import asyncio
import base64
import time

from ..core import export as X
from ..core.lib import day_of

PAGE = 40
PEERS = {
    "astrbot_plugin_fatfish_seememe": "看图懂梗（认过的直接用它的词条）",
    "astrbot_plugin_fatfish_aiguard": "认 AI（别人家的 AI 发的不算）",
    "meme_manager": "表情包管理器（标记不打架，见 README）",
}
STATE_NAME = {
    "ok": "能发",
    "weak": "认了但把握不够",
    "wait": "够格了、等着认",
    "ban": "禁用了",
    "reject": "不收",
    "track": "在跟踪（用的人还不够）",
}


class PanelMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib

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

    async def snapshot_async(self, state="", page=0):
        """状态 + 这一页的缩略图（读文件放线程）"""
        d = self.snapshot(state, page)
        rows = d["list"]
        paths = [self.host.thumb_path(self.lib.get(r["id"])) if r.get("file") else None for r in rows]
        for r, th in zip(rows, await asyncio.to_thread(self._read_thumbs, paths)):
            r["thumb"] = th
        d["vision"] = await self.vision_label()
        return d

    def snapshot(self, state="", page=0):
        """状态 + 这一页的列表（不带缩略图：缩略图要读文件，snapshot_async 在线程里读）"""
        now = time.time()
        rows, total = self.lib.listing(state, limit=PAGE, offset=max(0, int(page)) * PAGE)
        for r in rows:
            r["thumb"] = ""
            r["state_name"] = STATE_NAME.get(r["state"], r["state"])
        k, cool, rmax, win = self.host.serve.conf()
        return {
            "version": self.host.version,
            "enabled": self.host.on(),
            "groups": self.host.conf_list("basic", "groups"),
            "counts": self.lib.counts(now),
            "config": {
                "min_people": self.lib.min_people,
                "daily": self.lib.daily,
                "cands": k,
                "cooldown_min": cool // 60,
                "rate_max": rmax,
                "rate_window_min": win // 60,
                "use_seememe": self.host.flag("learn", "use_seememe", True),
                "skip_ai": self.host.flag("collect", "skip_ai", True),
                "rules": {
                    "screenshot": self.host.flag("collect", "rule_screenshot", True),
                    "text": self.host.flag("collect", "rule_text", True),
                    "photo": self.host.flag("collect", "rule_photo", True),
                },
            },
            "peers": [{"name": n, "label": lab, "on": self.host.peer(n) is not None} for n, lab in PEERS.items()],
            "list": rows,
            "total": total,
            "page": int(page),
            "page_size": PAGE,
            "log": self.lib.log[-30:][::-1],
            "day": day_of(now),
        }

    async def vision_label(self):
        try:
            return await self.host.learn.vision_pid(self.host.learn.last_umo) or ""
        except Exception:
            return ""

    async def web_state(self):
        from astrbot.api.web import request

        try:
            st = str(request.query.get("state", "") or "")
            page = int(request.query.get("page", 0, type=int) or 0)
        except Exception:
            st, page = "", 0
        if st not in STATE_NAME:
            st = ""
        return {"status": "ok", "data": await self.snapshot_async(st, page)}

    async def web_action(self):
        from astrbot.api.web import request

        body = await request.json({})
        body = body if isinstance(body, dict) else {}
        op, eid = str(body.get("op") or ""), str(body.get("id") or "")
        e = self.lib.get(eid)
        if not e:
            return {"status": "error", "message": "库里没有这一张（可能被清理了）"}
        msg = ""
        if op == "ban":
            self.lib.ban(eid, True, "面板")
            msg = "禁用了：以后不给模型看、不发"
        elif op == "unban":
            self.lib.ban(eid, False, "面板")
            msg = "解禁了"
        elif op == "redo":
            self.lib.redo(eid)
            if self.host.has_file(e):
                msg = await self.host.learn.learn(eid, admin=True)
            else:
                msg = "图没存着：下次有人在群里发这张时再认"
        else:
            return {"status": "error", "message": f"不认识的操作：{op[:20]}"}
        self.host.save()
        try:
            page = int(body.get("page") or 0)
        except (TypeError, ValueError):
            page = 0
        d = await self.snapshot_async(str(body.get("state") or ""), page)
        d["msg"] = msg
        return {"status": "ok", "data": d}

    async def export_now(self):
        """→ (zip 路径 or None, 一句说明)。打 zip 放线程：先在事件循环里抄一份要导出的（别在线程里读正在变的库）"""
        entries = [
            {"id": e["id"], "file": e.get("file"), "mface": e.get("mface") or "", "learned": dict(e.get("learned") or {})}
            for e in self.lib.items.values()
            if self.lib.usable(e) and self.host.has_file(e)
        ]
        out = self.host.data_dir / "exports" / "fatfish_sticker_meme_pack.zip"
        got = await asyncio.to_thread(X.build, entries, self.host.img_dir, out, time.strftime("1.0.%Y%m%d"))
        if not got["n"]:
            return None, "库里还没有能发的表情包，没什么可导出的"
        return out, f"导出了 {got['n']} 张（一张一个分类）"

    async def web_export(self):
        from astrbot.api.web import error_response, file_response

        path, msg = await self.export_now()
        if path is None:
            return error_response(msg)
        return file_response(path, filename="fatfish_sticker_meme_pack.zip", content_type="application/zip")

    # ───────── 指令的文字（系统口吻）─────────
    def stats_text(self):
        c = self.lib.counts()
        t = c["today"]
        top = sorted(
            (e for e in self.lib.items.values() if int(e.get("sent") or 0) > 0),
            key=lambda e: -int(e.get("sent") or 0),
        )[:3]
        lines = [
            f"（系统提示）鱼力max · 表情包懂你 v{self.host.version}" + ("" if self.host.on() else "（总开关关着：不收、不给、不发）"),
            f"库里能发的 {c['ok']} 张 · 等着认 {c['wait']} · 把握不够 {c['weak']} · 禁用 {c['ban']} · 不收 {c['reject']} · 一共跟踪 {c['total']} 张",
            f"今天：真人发表情包 {t['seen']} 次 · 认了 {t['learned']} 张（今天还能认 {c['quota_left']} 张）· 不收 {t['rejected']} 张 · "
            f"给过候选 {t['offered']} 轮 · 机器人发了 {t['sent']} 张",
        ]
        if top:
            lines.append(
                "发得最多："
                + " · ".join(f"#{e.get('no')}「{(e.get('learned') or {}).get('name', '')}」{e.get('sent')} 次" for e in top)
            )
        return "\n".join(lines)
