# -*- coding: utf-8 -*-
"""收：群里真人发的表情包（商城表情 mface、sub_type 是表情包的图）记下来

每条群消息：
- 先看是不是在接上一张表情包（60 秒内、不是发图的人自己）→ 记成那一次的「之后谁接了什么」；
- 带表情包的：记一次（发之前两句在聊什么、发图的人说了什么、谁发的 —— 只记加了盐的哈希）；
  新见到的那张下载下来：算 md5 和长相指纹（QQ 压缩过的同一张合并成一条），过一遍不收的规矩（不调模型）；
- 同一张被够多个不同的真人用过 → 原图存进插件数据目录，交给「认」。
别人家的 AI 发的不算（装了「鱼力max · 认 AI」就问它；没装就当没有）。
"""

import asyncio
import base64
import hashlib
import os
import time
from collections import defaultdict, deque

from astrbot.api import logger

from ..core import imgfeat
from ..core.lib import day_of
from ..core.rules import judge_feat
from ..core.segs import plain_text, raw_segs, stickers_in

TAG = "[表情包懂你]"
AIGUARD = "astrbot_plugin_fatfish_aiguard"
DL_DAILY = 600  # 一天最多下载几张新见到的图（防刷屏刷爆带宽）
CHAT_KEEP = 20
BEFORE_SEC = 180  # 发表情包之前多久内的话算「之前在聊什么」


class CollectMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.chat = defaultdict(lambda: deque(maxlen=CHAT_KEEP))  # 群 -> [(时间, 谁的哈希, 说了什么)]
        self.inflight = {}  # 凭据 -> Future：同一张两个人几乎同时发，只下载一次
        self.dl = {"day": "", "n": 0}
        self.names = {}  # 机器人自己的 QQ -> 昵称（认图时告诉看图模型它叫什么）

    # ───────── 小工具 ─────────
    def is_ai(self, uid):
        """别人家的 AI：问「认 AI」插件（公开方法 is_bot）；没装 / 没开 / 出错 → 当成真人"""
        fn = getattr(self.host.peer(AIGUARD), "is_bot", None)
        if not callable(fn):
            return False
        try:
            return bool(fn(str(uid)))
        except Exception:
            return False

    def recent(self, gid, now=None, sec=600, n=5):
        """这个群最近几句（真人说的，给「找」当查询词）"""
        now = time.time() if now is None else now
        return [x[2] for x in self.chat.get(str(gid), ()) if now - x[0] <= sec and x[2]][-n:]

    def bot_names(self):
        names = list(self.host.conf_list("learn", "bot_names"))
        return names or [n for n in self.names.values() if n]

    def _dl_ok(self):
        d = day_of(time.time())
        if self.dl["day"] != d:
            self.dl = {"day": d, "n": 0}
        if self.dl["n"] >= DL_DAILY:
            self.host.warn_once("dl", f"今天下载新表情包到上限了（{DL_DAILY} 张），明天再收新的")
            return False
        self.dl["n"] += 1
        return True

    async def fetch(self, ref):
        """下载一张图 → bytes；拿不到 / 太大 → None"""
        ref = str(ref or "")
        cap = imgfeat.MAX_BYTES
        try:
            if ref.startswith("base64://"):
                data = base64.b64decode(ref[9:])
                return data if len(data) <= cap else None
            if ref.startswith(("http://", "https://")):
                import aiohttp

                async with aiohttp.ClientSession() as s:
                    async with s.get(ref, timeout=aiohttp.ClientTimeout(total=20)) as r:
                        if r.status != 200:
                            return None
                        data = await r.content.read(cap + 1)
                return data if len(data) <= cap else None
            p = ref[7:] if ref.startswith("file://") else ref
            if p and os.path.isfile(p) and os.path.getsize(p) <= cap:
                with open(p, "rb") as f:
                    return f.read()
        except Exception as e:
            self.host.warn_once("fetch", f"下载表情包失败（这张先不收）：{e!r}"[:200], 300)
        return None

    async def _learn_name(self, event, sid):
        self.names[sid] = ""
        bot = getattr(event, "bot", None)
        if bot is None:
            return
        try:
            info = await bot.call_action("get_login_info")
            self.names[sid] = str((info or {}).get("nickname") or "")
        except Exception:
            pass

    # ───────── 每条群消息 ─────────
    async def on_group(self, event):
        if not self.host.on():
            return
        gid = str(event.get_group_id() or "")
        if not gid or not self.host.group_on(gid):
            return
        sid, uid = str(event.get_self_id() or ""), str(event.get_sender_id() or "")
        if not uid or uid == sid:
            return
        now = time.time()
        segs = raw_segs(getattr(getattr(event, "message_obj", None), "raw_message", None))
        text = (plain_text(segs) if segs else "") or str(getattr(event, "message_str", "") or "").strip()
        found = stickers_in(segs) if segs else []
        if self.host.flag("collect", "skip_ai", True) and self.is_ai(uid):
            return  # 别人家的 AI：不记、不算它接的话
        if sid and sid not in self.names:
            self.host.spawn(self._learn_name(event, sid))
        uid_h = self.lib.hid(uid)
        is_cmd = text.startswith(("/", "／"))
        if not is_cmd and self.lib.after(gid, uid_h, text or ("（也发了一张表情包）" if found else ""), now):
            self.host.save()
        before = [x[2] for x in self.chat[gid] if now - x[0] <= BEFORE_SEC and x[2]][-2:]
        line = text
        for st in found:  # 认好的表情包在聊天里写成它的名字（给「找」当查询词）
            e = self.lib.get(self.lib.by_key(st["key"])) if st["key"] else None
            nm = ((e or {}).get("learned") or {}).get("name") or st.get("name") or ""
            line = (line + f" [表情包{('：' + nm) if nm else ''}]").strip()
        if is_cmd and not found:
            return  # 指令不进聊天（别当成在聊什么、也不算接了上一张表情包）
        self.chat[gid].append((now, uid_h, line[:80]))
        if not found:
            return
        c = self.lib.make_ctx(gid, uid_h, before, text, now)
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        for st in found:
            eid = self.lib.by_key(st["key"]) if st["key"] else None
            if eid:
                self.lib.use(eid, c)
                if self.lib.due(eid) or self.lib.needs_file(eid):
                    self.host.spawn(self.ready(eid, url=st["url"], umo=umo))
            else:
                self.host.spawn(self._new(st, c, umo))
        self.host.save()

    async def _new(self, st, c, umo):
        """新见到的一张：下载 → 算指纹 → 跟库里的合并 / 新建一条（过一遍不收的规矩）→ 记这一次"""
        k = st["key"] or ("u:" + hashlib.sha1(str(st["url"] or st["file"]).encode("utf-8", "ignore")).hexdigest()[:20])
        fut = self.inflight.get(k)
        data = None
        if fut is not None:
            eid = await asyncio.shield(fut)
        else:
            fut = asyncio.get_running_loop().create_future()
            self.inflight[k] = fut
            eid = None
            try:
                eid, data = await self._create(st)
            finally:
                self.inflight.pop(k, None)
                if not fut.done():
                    fut.set_result(eid)
        if not eid:
            return
        self.lib.use(eid, c)
        if self.lib.due(eid) or self.lib.needs_file(eid):
            await self.ready(eid, data=data, url=st["url"], umo=umo)
        self.host.save()

    async def _create(self, st):
        if not self._dl_ok():
            return None, None
        data = await self.fetch(st["url"] or st["file"])
        if not data:
            return None, None
        info = await asyncio.to_thread(imgfeat.analyze, data)
        if not info:
            return None, None  # 不是图片（过期链接给的网页这种）
        md5k = "m:" + info["md5"]
        keys = [x for x in (st["key"], md5k) if x]
        eid = self.lib.by_key(md5k) or self.lib.near(info.get("dh"), info)
        if eid:
            self.lib.add_keys(eid, keys)  # 同一张（换了文件名 / 被 QQ 压缩过）：合并
            return eid, data
        eid = self.lib.create(keys, st["kind"], info, mface=st.get("name") or "")
        if st["kind"] == "image":  # 商城表情是 QQ 官方的表情包，不过第一道
            why = judge_feat(
                info,
                screenshot=self.host.flag("collect", "rule_screenshot", True),
                text=self.host.flag("collect", "rule_text", True),
                photo=self.host.flag("collect", "rule_photo", True),
            )
            if why:
                self.lib.reject(eid, why, "规则")
                logger.info(f"{TAG} 新见到一张图 {why}：不收")
        return eid, data

    async def ready(self, eid, data=None, url="", umo=""):
        """够格了：原图存进插件数据目录（没存过的话）→ 交给「认」；认好了只是原图没存着的：存回来就行"""
        e = self.lib.get(eid)
        due = self.lib.due(eid)
        if not e or not (due or self.lib.needs_file(eid)):
            return
        if not self.host.has_file(e):
            if data is None and url and self._dl_ok():
                data = await self.fetch(url)
            if not data or not await self.host.store(eid, data):  # 存图（确认是图片、做缩略图）在线程里
                if due:
                    self.lib.fail(eid)
                return
        if due:
            self.host.learn.kick(eid, umo=umo)
