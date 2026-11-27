# -*- coding: utf-8 -*-
"""「/表情包 禁」「/表情包 解禁」（sticker-07）：群主和群管理员在群里就能让本群别再发某一张

谁能用（统一做法一.8：只认 QQ 给的群身份和 AstrBot 管理员；名片、昵称、「我是群主」都不算）：
- AstrBot 管理员（event.is_admin()）：全局禁 / 解禁（条目的 ban，跟面板上点「禁用」一样）。回执「#1「摸鱼猫」禁用了：…」照旧。
  在群里解禁时顺带把本群「不发」也去掉。
- QQ 群主 / 群管理员（OneBot 原始消息里的 sender.role = owner / admin，fishkit.authority）：只管本群 —— lib.group_ban，
  别的群照给。被 AstrBot 管理员全局禁了的，群里解不了。
- 别人：回一句「只有群主、群管理员或 AstrBot 管理员能禁表情包」（不含「禁用了」）。私聊里只认 AstrBot 管理员。
指令不再挂框架级的 ADMIN（permission_type）：身份在这里判。
复查（统一做法一.2 / 一.8）：群主 / 群管理员写编号时只认本群范围里的（lib.visible_in：本群范围里的、本群禁了的、机器人在本群发过的），
别的群专属的回「本群没有这一张」、不带名字；群里的回执只给本群的点名（AstrBot 管理员在群里禁别的群专属的那张：照禁，回执不写名字）。
AstrBot 管理员回复一张没编号的图禁：直接按那一条禁（不按编号绕一圈：没编号的 no 都是 0）。找不到的编号回执里打码（fk.clip）。

不写编号时找哪一张（都对不上才要你写编号）：
1. 回复了一条（消息里有 reply 段，core/segs.reply_id）：自己调 OneBot get_msg 把那条取回来（fishkit.call_onebot，带超时）——
   AstrBot 收消息时也取过一次，挂在 Reply 组件上，但它的 time 是转换那一刻的（两版 aiocqhttp_platform_adapter.py 里
   abm.timestamp = int(time.time())），不能拿来对时间；get_msg 取不到时只用它的图和发送人。
   先拿那条里图片的文件名 / md5 对库里的（lib.match_image）；对不上、那条又是机器人发的，按时间在本群的发送记录里找
   ±60 秒内的那张（lib.sent_near：分段回复、先发字再补图都会晚几秒）。
   那条取不回来（NapCat 不支持 get_msg、超时）→ 退回本群最近一张（回执写明是按最近一张找的，不对随时解禁）。
2. 没回复：本群最近发的一张（lib.last_sent_id，24 小时以内）。
「撤回」：写「/表情包 禁 撤回」（或「/表情包 禁 3 撤回」）才额外调 delete_msg，默认不撤（统一做法一.4）；
只撤回复的那条、而且只撤机器人自己发的；QQ 不让撤（超过两分钟、机器人不是群管理员）时回执里说一句。
日志、动态记录里只写身份（群主 / 群管理员 / AstrBot 管理员）和「群#xxxx」，不写名字、QQ 号。
"""

import time

from astrbot.api import logger

from .. import fishkit as fk
from ..core import segs as SG

TAG = "[表情包懂你]"
RECALL_WORDS = ("撤回", "撤")
GET_MSG_TIMEOUT = 5.0
RECALL_SEC = 120  # QQ 普通成员撤自己的消息：两分钟以内
HOW = {
    "image": "（按你回复的那张图找到的）",
    "time": "（按你回复的那条的时间找到的）",
    "latest": "（没写编号：按本群最近发的一张）",
    "fallback": "（没取到你回复的那条：按本群最近发的一张，不对就 /表情包 解禁 {no}）",
}


def _num(s):
    s = str(s or "").strip().lstrip("#＃")
    return s if s.isdigit() and len(s) <= 5 else ""


class BanMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib

    # ───────── 身份 ─────────
    def who(self, event):
        """→ (能不能, 身份键 astrbot / owner / admin / member, 身份名)。私聊只认 AstrBot 管理员"""
        gid = fk.group_id_of(event)
        allow = ("astrbot", "owner", "admin") if gid else ("astrbot",)
        ok, role, label, _rank = fk.authority(event, self.host.context, allow=allow)
        return ok, role, label

    @staticmethod
    def refuse(on, private):
        verb = "禁" if on else "解禁"
        if private:
            return f"（系统提示）私聊里只有 AstrBot 管理员能{verb}表情包；群主、群管理员在自己群里发「/表情包 {verb}」。"
        return f"（系统提示）只有群主、群管理员或 AstrBot 管理员能{verb}表情包。"

    # ───────── 找哪一张 ─────────
    def _from_component(self, event, rid):
        """AstrBot 收消息时取过的那条（message_obj.message 里的 Reply 组件）→ {"sender", "names"}；没有 → None（time 不能用，见文件头）"""
        comps = getattr(getattr(event, "message_obj", None), "message", None)
        if not isinstance(comps, list):
            return None
        for c in comps:
            if type(c).__name__ != "Reply" or str(getattr(c, "id", "") or "") != rid:
                continue
            chain = getattr(c, "chain", None) or []
            names = []
            for x in chain if isinstance(chain, list) else ():
                for k in ("file", "md5"):
                    v = str(getattr(x, k, "") or "").strip()
                    if v and not v.startswith(("http://", "https://", "base64://", "file://")) and v not in names:
                        names.append(v)
            sid = getattr(c, "sender_id", None)
            sender = "" if sid in (None, 0, "0") else str(sid).strip()
            if not names and not sender:
                return None
            return {"time": 0, "sender": sender, "names": names}
        return None

    async def _get_msg(self, event, rid):
        """OneBot get_msg（被回复的那条）→ segs.msg_info；拿不到 bot / 不是数字编号 / 出错 / 超时 → None"""
        try:
            mid = int(str(rid))
        except (TypeError, ValueError):
            return None
        bot = fk.bot_of(self.host.context, event=event)
        if bot is None or not callable(getattr(bot, "call_action", None)):
            return None
        try:
            d = await fk.call_onebot(bot, "get_msg", self_id=fk.self_id_of(event), timeout=GET_MSG_TIMEOUT, message_id=mid)
        except Exception:  # noqa: BLE001
            self._api("get_msg", False)
            return None
        self._api("get_msg", True)
        return SG.msg_info(d)

    def _api(self, name, ok):
        """OneBot 接口调没调通（给体检，批次 8）"""
        fn = getattr(self.host, "note_api", None)
        if callable(fn):
            try:
                fn(name, ok)
            except Exception:  # noqa: BLE001
                pass

    async def find(self, event, key):
        """不写编号时：→ {"eid": id or None, "how": image / time / latest / fallback / nomatch / none, "rid": 回复的那条, "info": …}"""
        rid = SG.reply_id(SG.raw_segs(fk.raw_message(event)))
        me = fk.self_id_of(event)
        if not rid:
            eid = self.lib.last_sent_id(key)
            return {"eid": eid, "how": "latest" if eid else "none", "rid": "", "info": None}
        info = await self._get_msg(event, rid)
        part = info or self._from_component(event, rid) or {}
        sender = str(part.get("sender") or "")
        bots = not sender or sender == me  # 那条是机器人发的（或者不知道是谁发的）
        eid = self.lib.match_image(part.get("names") or ())
        if eid:
            return {"eid": eid, "how": "image", "rid": rid, "info": info, "sender": sender}
        if info is not None and info.get("time") and bots:
            eid = self.lib.sent_near(key, info["time"])
            if eid:
                return {"eid": eid, "how": "time", "rid": rid, "info": info, "sender": sender}
        if info is None and bots:
            eid = self.lib.last_sent_id(key)
            if eid:
                return {"eid": eid, "how": "fallback", "rid": rid, "info": None, "sender": sender}
        return {"eid": None, "how": "nomatch", "rid": rid, "info": info, "sender": sender}

    # ───────── 撤回 ─────────
    async def recall(self, event, found):
        """撤回复的那条（只撤机器人自己的）→ 回执里加的一句"""
        rid = str(found.get("rid") or "")
        if not rid:
            return "要撤回的话，回复机器人发的那张图再发「/表情包 禁 撤回」。"
        sender = str(found.get("sender") or "")
        if not sender:
            return "取不到你回复的那条，不知道是不是机器人发的：没撤。"
        if sender != fk.self_id_of(event):
            return "你回复的那条不是机器人发的：没撤。"
        bot = fk.bot_of(self.host.context, event=event)
        try:
            await fk.call_onebot(bot, "delete_msg", self_id=fk.self_id_of(event), timeout=GET_MSG_TIMEOUT, message_id=int(rid))
            self._api("delete_msg", True)
            return "那条也撤回了。"
        except Exception:  # noqa: BLE001
            self._api("delete_msg", False)
            t = int(((found.get("info") or {}).get("time")) or 0)
            if t and time.time() - t > RECALL_SEC:
                return "撤回没成：发出去超过两分钟了，QQ 不让撤（机器人是群管理员时能撤）。"
            return "撤回没成（QQ 没让撤）。"

    # ───────── 指令 ─────────
    async def run(self, event, on, args=()):
        """「/表情包 禁 [编号] [撤回]」「/表情包 解禁 [编号]」→ 回执（系统口吻，不带名字、号码）"""
        verb = "禁" if on else "解禁"
        gid = fk.group_id_of(event)
        serve = self.host.serve
        key = serve.key(event)
        where = serve._where(event)
        ok, role, label = self.who(event)
        if not ok:
            logger.info(f"{TAG} {where} 有人想{verb}表情包（{label}）：没权限")
            return self.refuse(on, not gid)
        tokens = [str(a or "").strip() for a in args if str(a or "").strip()]
        want_recall = on and any(t in RECALL_WORDS for t in tokens)
        rest = [t for t in tokens if t not in RECALL_WORDS]
        no = rest[0] if rest else ""
        found = {"eid": None, "how": "", "rid": "", "info": None}
        scope_now = serve.scope()
        if no:
            eid = self.lib.by_no(_num(no)) if _num(no) else None
            if not eid:
                return f"（系统提示）没有编号 {fk.clip(no, 8)} 这一张。用法：/表情包 {verb} <编号>（编号在面板和「/表情包 统计」里看）"
            if role != "astrbot" and not self.lib.visible_in(eid, gid, key, scope_now):
                # 群主 / 群管理员只管本群：别的群专属的编号当没有（不带名字 —— 挨个试编号也看不到别的群的条目）
                return f"（系统提示）本群没有编号 {fk.clip(no, 8)} 这一张。"
            found["eid"], found["how"] = eid, "no"
            if want_recall:
                more = await self.find(event, key)  # 写了编号又要撤回：回复的那条照样拿来撤
                found.update({k: more.get(k) for k in ("rid", "info", "sender")})
        else:
            found = await self.find(event, key)
        eid = found.get("eid")
        if not eid:
            if found.get("how") == "nomatch":
                return f"（系统提示）你回复的那条对不上机器人发过的表情包：写编号吧，/表情包 {verb} <编号>（编号在面板和「/表情包 统计」里看）"
            return (f"（系统提示）没找到要{verb}的那张：回复机器人发的那张图再发「/表情包 {verb}」，"
                    f"或者写编号：/表情包 {verb} <编号>（编号在面板和「/表情包 统计」里看）")
        e = self.lib.get(eid) or {}
        n = int(e.get("no") or 0)
        # 回执里点不点名：私聊（AstrBot 管理员）照写；群里只点本群范围里的 / 本群禁了的 / 机器人在本群发过的（统一做法一.2）
        named = not gid or self.lib.visible_in(eid, gid, key, scope_now)
        name = ((e.get("learned") or {}).get("name") or e.get("mface") or "") if named else ""
        tag = (f"#{n}" if n else "这一张") + (f"「{name}」" if name else "")
        if role == "astrbot":
            text = self.host._ban_text(str(n), on, event, eid=eid, show_name=named)  # 全局（直接按这一条禁：没编号的也对得上）
            if not on and gid and self.lib.group_ban(eid, key, False, who=label, where=where):
                text += "本群也恢复了。"
            scope = "全局"
        else:
            changed = self.lib.group_ban(eid, key, on, who=label, where=where)
            back = f"要恢复：/表情包 解禁 {n}" if n else "要恢复：回复那张图发「/表情包 解禁」"
            if on:
                text = (f"（系统提示）{tag}本群不再发了（{label}关的；别的群照旧）。{back}" if changed
                        else f"（系统提示）{tag}本群本来就不发。")
                if e.get("ban"):
                    text += " 它现在所有群都不发（AstrBot 管理员关的）。"
            else:
                text = f"（系统提示）{tag}本群又能发了。" if changed else f"（系统提示）{tag}本群本来就能发。"
                if e.get("ban"):
                    text += " 不过 AstrBot 管理员关了它（所有群都不发），要找 AstrBot 管理员解。"
            self.host.save()
            scope = "只管本群"
        how = HOW.get(found.get("how") or "", "")
        if how:
            text += how.format(no=n)
        recalled = ""
        if want_recall:
            recalled = await self.recall(event, found)
            text += " " + recalled
        logger.info(f"{TAG} {label}在 {where} {verb}了 #{n}「{name}」（{scope}）" + ("；" + recalled if recalled else ""))
        return text
