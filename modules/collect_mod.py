# -*- coding: utf-8 -*-
"""收：群里真人发的表情包（商城表情 mface、sub_type 是表情包的图）记下来

每条群消息：
- 先看是不是在接上一张表情包（60 秒内、不是发图的人自己）→ 记成那一次的「之后谁接了什么」；
- 带表情包的：记一次（发之前两句在聊什么、发图的人说了什么、谁发的 —— 只记加了盐的哈希）；
  新见到的那张下载下来：算 md5 和长相指纹（QQ 压缩过的同一张合并成一条），过一遍不收的规矩（不调模型）；
- 同一张被够多个不同的真人用过 → 原图存进插件数据目录，交给「认」。
别人家的 AI 发的不算（装了「鱼力max · 认 AI」就问它；没装就当没有）。

下载要读完整（sticker-01）：aiohttp 的 read(n) 只给已经到了的那一截（真实 HTTPS 图床上几十 KB 的图第一次多半只拿到开头），
所以按块读到完（iter_chunked），边读边数：Content-Length 超过上限的不读、读到一半超了立刻停；
有 Content-Length 但实际少了 = 没下完；断流、超时、没下完都再试一次（每次最多 20 秒）。
一天最多下载 DL_DAILY 张新见到的图：计数存在 state.json 的「dl」里（重启不清零），「今天」按 AstrBot 设置的时区。

撤回（sticker-C4，统一做法一.2 / 八）：
- QQ 的通知（撤回、戳一戳、进群……）在 aiocqhttp 上也变成一条「群消息」进来（字是空的）：on_group 最前面先用 fishkit.notice_of
  分出去，不进聊天缓存（以前会塞一行空的）。
- 收消息时，这次用法、聊天缓存里的每一句、「之后谁接了什么」都记一个消息编号的哈希 lib.hid(范围|消息编号)（范围 = fishkit.recall_scope：
  平台:机器人号|g:群号，多号部署不会撞；存档里只有哈希）。
- 撤回通知（fishkit.recall_of）→ RecallBook 记 10 分钟（通知比消息先到 / 图还在下载时撤回，消息一到就认得出：当没发过）
  + lib.recall：撤回的是表情包那条 → 这次用法作废（人数、次数减掉，够不够格重新算；已经认好的照旧能发、不重认）；
  撤回的是一句话 → 从聊天缓存和各次用法的「之前 / 之后」里删掉（认图提示、候选段里都不再出现）。
  还没认、撤回以后又不够格了的那张，存着的原图删掉（下次够格了再下载）。

批次 7（sticker-C7）：
- 在哪些群收：host.collect_on（basic.groups 是外边界，collect.groups 空 = 跟它一样，两边都填取交集）。
- 不想被记的人：collect.skip_users（配置里填的 QQ 号，只在配置里；运行时按 lib.hid 比，日志、面板里一律不出现）
  和说了「/表情包 别记我」的（lib.optout，只存 hid）—— 他们发的表情包、说的话都不记：不进聊天缓存（别人的「之前在聊」里也没有），
  不算人头、不算接了上一张。一个人进了名单（配置里新加的、刚说了别记我的）：库里他已有的用法、他接的话、别人用法里「之前」那几句里
  他说的、人头里的他都清掉（lib.forget_person），人数按剩下的算；还没认、又不够格了的那张原图删掉；已经认好的照旧能发。
  「/表情包 可以记我」撤销（只撤自己说的；管理员配置的名单要管理员改）。群里的回执不带名字和号码。
- 记用法时多记一列 bu：「之前」那几句各是谁说的（hid）—— 有人说别记我时，连他在别人用法里的话一起清掉。
- 消息里的图给的是本机路径（v0.2.1）：只读本插件数据目录、系统临时目录、AstrBot 的数据目录（get_astrbot_data_path）里的
  （local_ok，按真实路径算：链接指出去的不算）；指到别处的不读，日志说一次。
- 面板「这一阵」的「先别学新的」（v0.3.0，统一做法十一.4）：这个群 / 所有群设着时，群友发的表情包不记用法、不下载、不算人头
  （host.hold_why：到点自己恢复）；聊天照样进缓存（给「找」当查询词），已经认好的照发。
"""

import asyncio
import base64
import contextlib
import hashlib
import os
import re
import tempfile
import time
from collections import defaultdict, deque

from astrbot.api import logger

from .. import fishkit as fk
from ..core import imgfeat
from ..core.rules import judge_feat
from ..core.segs import plain_text, raw_segs, stickers_in

TAG = "[表情包懂你]"
AIGUARD = "astrbot_plugin_fatfish_aiguard"
DL_DAILY = 600  # 一天最多下载几张新见到的图（防刷屏刷爆带宽）
CHAT_KEEP = 20
BEFORE_SEC = 180  # 发表情包之前多久内的话算「之前在聊什么」
CHUNK = 65536  # 下载时一块读多少
HTTP_TIMEOUT = 20  # 一次下载最多等多久（秒，整段读完都算在里面）
TRIES = 2  # 断流 / 超时 / 没下完：一共试几次（= 重试 1 次）
RECALL_KEEP = 600.0  # 撤回通知记多久（通知比消息先到时，消息一到就认得出）
_NAME_BAD = re.compile(r"[「」『』\[\]［］【】()（）\s]")  # 拼进聊天缓存的名字里去掉这些（别凑出括号、引号）


def _clen(r):
    """响应头里的 Content-Length（aiohttp：r.content_length）；没有 / 认不出 → None"""
    try:
        v = getattr(r, "content_length", None)
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _encoded(r):
    """压缩过的响应（Content-Encoding: gzip 这种）：aiohttp 会自动解压，Content-Length 是压缩后的大小，不拿来比"""
    try:
        enc = str((getattr(r, "headers", None) or {}).get("Content-Encoding") or "").strip().lower()
    except Exception:
        enc = ""
    return enc not in ("", "identity")


async def read_full(r, cap=imgfeat.MAX_BYTES, chunk=CHUNK):
    """把响应体读完整 → (bytes, "")；不行 → (None, 原因)：big = 太大（不读 / 读到一半超了立刻停），short = 比 Content-Length 少（没下完）。
    r 只要有 content_length 和 content.iter_chunked(n)（aiohttp 的 ClientResponse；单测给假的）"""
    n = _clen(r)
    if n is not None and n > cap:
        return None, "big"
    buf = bytearray()
    async for piece in r.content.iter_chunked(int(chunk)):
        buf += piece
        if len(buf) > cap:
            return None, "big"
    if n is not None and len(buf) < n and not _encoded(r):
        return None, "short"
    return bytes(buf), ""


@contextlib.asynccontextmanager
async def _aiohttp_get(url):
    import aiohttp

    async with aiohttp.ClientSession() as s:
        async with s.get(url, timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT)) as r:
            yield r


async def fetch_http(url, cap=imgfeat.MAX_BYTES, opener=None, tries=TRIES):
    """下载一张图 → (bytes, "") / (None, 原因)。不是 200、太大 → 不再试；断流、超时、没下完 → 再试一次。
    opener(url)：给一个 async with 用的、产出响应的东西（默认 aiohttp；单测给假的）"""
    why = ""
    for _ in range(max(1, int(tries))):
        try:
            async with (opener or _aiohttp_get)(url) as r:
                status = int(getattr(r, "status", 0) or 0)
                if status != 200:
                    return None, f"HTTP {status}"
                data, why = await read_full(r, cap)
            if data is not None:
                return data, ""
            if why == "big":
                return None, why
        except asyncio.CancelledError:
            raise
        except Exception as e:  # 断流（ClientPayloadError）、超时、连不上：再试一次
            why = type(e).__name__
    return None, why or "没下完"


class CollectMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.chat = defaultdict(lambda: deque(maxlen=CHAT_KEEP))  # 群 -> [(时间, 谁的哈希, 说了什么, 消息编号哈希)]
        self.inflight = {}  # 凭据 -> Future：同一张两个人几乎同时发，只下载一次
        self.names = {}  # 机器人自己的 QQ -> 昵称（认图时告诉看图模型它叫什么）
        self.opener = None  # 下载用的（None = aiohttp；单测换成假的）
        self.book = fk.RecallBook(keep=RECALL_KEEP)  # 最近 10 分钟撤回了哪些（按范围 + 消息编号；只在内存里）
        self.recalls = 0  # 这次运行里处理了几次撤回（面板 / 体检看）
        self._skip_raw = None  # collect.skip_users 上一次读到的样子（变了才重算哈希、清新加的人）
        self._skip_salt = None
        self._skip_h = set()  # collect.skip_users 里的人的 lib.hid（只在内存里）

    @property
    def dl(self):
        """今天下载了几张新图 {"day", "n"}：存在 state.json 里（重启不清零）；坏了 / 不是今天 → 从 0 算"""
        data = self.host.state.data
        d = data.get("dl")
        day = self.lib.day_key()
        if not isinstance(d, dict) or d.get("day") != day or not isinstance(d.get("n"), int):
            d = data["dl"] = {"day": day, "n": 0}
        return d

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

    # ───────── 不想被记的人（sticker-C7）─────────
    def skip_hids(self):
        """collect.skip_users（配置里填的 QQ 号）→ 他们的 lib.hid。配置变了才重算；新加进来的人，库里他已有的马上清掉
        （第一次算的时候名单里的都清一遍：清过的再清什么都不动）。号码只在这里过一下，不进日志、面板、存档"""
        raw = tuple(self.host.conf_list("collect", "skip_users"))
        if raw != self._skip_raw or self._skip_salt != self.lib.salt:
            self._skip_raw, self._skip_salt = raw, self.lib.salt
            new = {self.lib.hid(x) for x in raw if x}
            added = new - self._skip_h if self._skip_h else new
            self._skip_h = new
            n = 0
            for h in added:
                got = self.purge(h)
                n += got["uses"] + got["lines"]
            if n:
                logger.info(f"{TAG} 「这些人发的不记」名单里有人新加进来：库里清掉了 {n} 处他们的用法和话（已经认好的图照旧能发）")
        return self._skip_h

    def skipped(self, uid):
        """这个人发的不记：在 collect.skip_users 里，或者说过「/表情包 别记我」"""
        uid = str(uid or "").strip()
        if not uid:
            return False
        h = self.lib.hid(uid)
        return h in self.lib.optout or h in self.skip_hids()

    def purge(self, h):
        """一个人不想被记了：库里（lib.forget_person）和聊天缓存里他的都清掉 → forget_person 的结果 + chat（缓存里删了几句）"""
        got = self.lib.forget_person(h)
        n_chat = 0
        for rows in self.chat.values():
            keep = [x for x in rows if not (len(x) > 1 and x[1] == h)]
            if len(keep) != len(rows):
                n_chat += len(rows) - len(keep)
                rows.clear()
                rows.extend(keep)
        for eid in got["ids"]:
            e = self.lib.get(eid)
            if e and not e.get("learned") and not self.lib.due(eid) and e.get("file") and eid not in self.host.learn.busy:
                self.host.drop_files(eid)  # 还没认、又不够格了：原图不留（下次够格了再下载）
        if got["ids"] or n_chat:
            self.host.save()
        got["chat"] = n_chat
        return got

    async def opt_out_cmd(self, event, on=True):
        """「/表情包 别记我」（on）/「/表情包 可以记我」→ 回执（系统口吻，不带名字和号码）。谁都能用，只管自己：按 QQ 给的发送者号算"""
        uid = fk.sender_id_of(event)
        where = self.host.serve._where(event)
        if not uid:
            return "（系统提示）认不出是谁发的，没改。"
        h = self.lib.hid(uid)
        if on:
            self.lib.set_optout(h, True)
            got = self.purge(h)
            self.lib.note("optout", f"有人说了「别记我」：清掉了 {got['uses']} 次用法、{got['lines']} 句话")
            self.host.save()
            logger.info(f"{TAG} {where} 有人说了「别记我」：清掉 {got['uses']} 次用法、{got['lines']} 句话（不记名字）")
            # 更早记下的「之前在聊」那几句（批次 7 以前收的没记是谁说的）认不出是不是他说的：清不掉，照实说
            old = self.lib.unattributed_lines()
            return (
                "（系统提示）好的：以后不记你发的表情包和说的话（机器人照常回你）。"
                f"库里你以前的 {got['uses']} 次用法、{got['lines']} 句话清掉了，已经认好的图照旧能发。"
                + ("更早记下的、别人发图之前大家说的几句话没记是谁说的，里面要是有你的话没法单独清（要全清找管理员）。" if old else "")
                + "想恢复发「/表情包 可以记我」。"
            )
        was = self.lib.set_optout(h, False)
        if was:
            self.lib.note("optin", "有人说了「可以记我」：以后照常记")
            self.host.save()
            logger.info(f"{TAG} {where} 有人说了「可以记我」（不记名字）")
        if h in self.skip_hids():
            return "（系统提示）你在管理员配置的「这些人发的不记」名单里：要照常记，找管理员把你从名单里拿掉。"
        if not was:
            return "（系统提示）本来就照常记着（你没说过「别记我」）。"
        return "（系统提示）好的：以后照常记你发的表情包（以前清掉的不会回来）。"

    def bot_names(self):
        names = list(self.host.conf_list("learn", "bot_names"))
        return names or [n for n in self.names.values() if n]

    def _dl_ok(self):
        dl = self.dl
        if dl["n"] >= DL_DAILY:
            self.host.warn_once("dl", f"今天下载新表情包到上限了（{DL_DAILY} 张），明天再收新的")
            return False
        dl["n"] += 1
        self.host.state.mark()
        return True

    def local_roots(self):
        """消息里的本机图片只读这几个目录里的：本插件数据目录、系统临时目录、AstrBot 的数据目录（AstrBot 官方函数给的路径；
        两版都有：4.29.4 | 4.30 core/utils/astrbot_path.py:39）。拿不到 AstrBot 的就只认前两个"""
        roots = [str(self.host.data_dir), tempfile.gettempdir()]
        try:
            from astrbot.core.utils.astrbot_path import get_astrbot_data_path  # noqa: PLC0415

            roots.append(str(get_astrbot_data_path()))
        except Exception:  # noqa: BLE001
            pass
        return roots

    def local_ok(self, path):
        """这个本机文件在不在 local_roots 里（按真实路径算：软链接指出去的不算）"""
        try:
            real = os.path.normcase(os.path.realpath(path))
        except (OSError, ValueError, TypeError):
            return False
        for r in self.local_roots():
            try:
                root = os.path.normcase(os.path.realpath(r))
                if root and os.path.commonpath([real, root]) == root:
                    return True
            except (OSError, ValueError, TypeError):
                continue
        return False

    async def fetch(self, ref):
        """下载一张图 → bytes；拿不到 / 太大 / 没下完 → None（_create 和 ready 都走这里）"""
        ref = str(ref or "")
        cap = imgfeat.MAX_BYTES
        try:
            if ref.startswith("base64://"):
                data = base64.b64decode(ref[9:])
                return data if len(data) <= cap else None
            if ref.startswith(("http://", "https://")):
                data, why = await fetch_http(ref, cap, opener=self.opener)
                if data is None:
                    if why == "big":  # 表情包没有这么大的（原图 / 长截图）：本来就不收
                        logger.debug(f"{TAG} 这张图超过 {cap // (1024 * 1024)}MB：不下载")
                    else:  # 不是 200（多半是链接过期）不重试；断流、超时、没下完重试过一次
                        how = "" if why.startswith("HTTP") else f"，试了 {TRIES} 次"
                        self.host.warn_once("fetch", f"下载表情包没成（这张先不收{how}）：{why}"[:200], 300)
                return data
            p = ref[7:] if ref.startswith("file://") else ref
            if p and os.path.isfile(p) and os.path.getsize(p) <= cap:
                if not self.local_ok(p):
                    self.host.warn_once("localpath", "有一张表情包给的是本机别的目录里的文件（不在 AstrBot 的数据目录、系统临时目录、"
                                                     "本插件数据目录里）：不读，这张先不收", 3600)
                    return None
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

    # ───────── 撤回 ─────────
    def mid_hash(self, scope, mid):
        """消息编号 → 存档里记的哈希（库自己的盐 + 范围 + 编号；只存这个，不存编号）；没编号 → \"\""""
        mid = str(mid or "").strip()
        return self.lib.hid(f"{scope}|{mid}") if mid else ""

    def on_notice(self, event):
        """QQ 通知（撤回、戳一戳、进群……）：只管群里的撤回，别的什么都不做（也不进聊天缓存）"""
        r = fk.recall_of(event)
        if not r or r.get("kind") != "group" or r.get("of_bot"):
            return None  # 不是群里的撤回 / 撤回的是机器人自己的（它发的本来就不记）
        gid = str(r.get("group_id") or "")
        if not gid or not self.host.on() or not self.host.collect_on(gid):
            return None
        self.book.note(r["message_id"], scope=r["scope"])
        return self.forget(gid, self.mid_hash(r["scope"], r["message_id"]))

    def forget(self, gid, mh):
        """撤回的那条（哈希 mh）不再算数：聊天缓存里删掉；库里作废那次用法 / 删掉那句（lib.recall）→ lib.recall 的结果"""
        if not mh:
            return None
        rows = self.chat.get(gid)
        n_chat = 0
        if rows:
            keep = [x for x in rows if not (len(x) > 3 and x[3] == mh)]
            n_chat = len(rows) - len(keep)
            if n_chat:
                rows.clear()
                rows.extend(keep)
        got = self.lib.recall(mh)
        got["chat"] = n_chat
        self.recalls += 1
        if got["uses"] or got["lines"] or n_chat:
            for eid in got["voided"]:
                self._after_void(eid)
            self.host.save()
            logger.info(
                f"{TAG} {self.host.masker.gid(gid)} 有人撤回了一条：作废 {got['uses']} 次用法、删了 {got['lines']} 句"
                f"（聊天缓存 {n_chat} 句）—— 不再算数、不再拿给模型看"
            )
        return got

    def _after_void(self, eid):
        """作废了一次用法的那张：记一笔（面板「最近」，只有编号和人数）；还没认、又不够格了的，存着的原图删掉（下次够格了再下载）。
        已经认好的照旧能发（人数掉到门槛以下也一样，只是那次用法不再算数）"""
        e = self.lib.get(eid)
        if not e:
            return
        if not e.get("learned") and not self.lib.due(eid) and e.get("file") and eid not in self.host.learn.busy:
            self.host.drop_files(eid)
        if int(e.get("no") or 0) or e.get("learned"):  # 没编号、没认的（只是在跟踪）不往面板「最近」里写
            self.lib.note("recall", f"#{e.get('no') or '-'} 有人撤回了发它的那条：那次不算（还剩 {len(e.get('people') or [])} 个人用过）", eid)

    def recalled(self, mid, scope):
        """这条消息（编号 mid）是不是已经撤回了（通知比消息先到 / 图还在下载时撤回的）"""
        return bool(mid) and self.book.recalled(mid, scope=scope)

    # ───────── 每条群消息 ─────────
    async def on_group(self, event):
        if fk.notice_of(event) is not None:  # 通知（撤回、戳一戳……）：分出去，不当成有人说话
            self.on_notice(event)
            return
        if not self.host.on():
            return
        gid = str(event.get_group_id() or "")
        if not gid or not self.host.collect_on(gid):
            return
        sid, uid = str(event.get_self_id() or ""), str(event.get_sender_id() or "")
        if not uid or uid == sid:
            return
        if self.skipped(uid):
            return  # 不想被记的人（collect.skip_users / 说了「别记我」）：发的表情包、说的话都不记，也不算接了上一张
        mid, scope = fk.message_id_of(event), fk.recall_scope(event, gid)
        if self.recalled(mid, scope):
            return  # 撤回通知比这条先到：当没发过（不进聊天缓存、不记用法）
        mh = self.mid_hash(scope, mid)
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
        if not is_cmd and self.lib.after(gid, uid_h, text or ("（也发了一张表情包）" if found else ""), now, m=mh):
            self.host.save()
        rows = [x for x in self.chat[gid] if now - x[0] <= BEFORE_SEC and x[2]][-2:]
        before, bm, bu = [x[2] for x in rows], [x[3] if len(x) > 3 else "" for x in rows], [x[1] for x in rows]
        line = text
        for st in found:  # 认好的表情包在聊天里写成它的名字（给「找」当查询词）
            e = self.lib.get(self.lib.by_key(st["key"])) if st["key"] else None
            nm = _NAME_BAD.sub("", ((e or {}).get("learned") or {}).get("name") or st.get("name") or "")[:20]
            # 不用方括号写（以前是「[表情包：名字]」）：它会变成下一张图的「发之前在聊」，方括号还像我们的标记
            line = (line + (f" （表情包「{nm}」）" if nm else " （表情包）")).strip()
        if is_cmd and not found:
            return  # 指令不进聊天（别当成在聊什么、也不算接了上一张表情包）
        self.chat[gid].append((now, uid_h, line[:80], mh))
        if not found:
            return
        hold = self.host.hold_why("nolearn", gid)  # 面板「这一阵」（v0.3.0）：这个群 / 所有群先别学新的 —— 表情包不记、不下载、不算人头
        if hold:  # （聊天照样记着给「找」当查询词；已经认好的照发）
            logger.debug(f"{TAG} {self.host.masker.gid(gid)} 有人发了表情包，没记：{hold}")
            return
        c = self.lib.make_ctx(gid, uid_h, before, text, now, m=mh, bm=bm, bu=bu)
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        for st in found:
            eid = self.lib.by_key(st["key"]) if st["key"] else None
            if eid:
                self.lib.use(eid, c)
                if self.lib.due(eid) or self.lib.needs_file(eid):
                    self.host.spawn(self.ready(eid, url=st["url"], umo=umo))
            else:
                self.host.spawn(self._new(st, c, umo, rk=(mid, scope)))
        self.host.save()

    async def _new(self, st, c, umo, rk=("", "")):
        """新见到的一张：下载 → 算指纹 → 跟库里的合并 / 新建一条（过一遍不收的规矩）→ 记这一次。
        rk = (消息编号, 范围)：下载的这会儿发图的人撤回了 → 不记这一次"""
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
        if self.recalled(*rk):
            return  # 图还在下载的时候撤回了：这次不算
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
        if not info:  # 不是图片（过期链接给的网页这种）、没下完的半张、Pillow 打不开的格式
            self.host.warn_once(
                "analyze", "下载下来的认不出是图片（过期链接给的网页、没下完的半张、或者格式不认识）：这张先不收", 600
            )
            return None, None
        md5k = "m:" + info["md5"]
        keys = [x for x in (st["key"], md5k) if x]
        eid = self.lib.by_key(md5k)
        if eid:  # 一模一样的字节（只是换了文件名）：老条目没有第二道指纹的，顺手补上（同一份数据，算出来就是它的）
            self.lib.set_dh2(eid, info.get("dh2"))
        else:
            eid, why = self.lib.near_detail(info.get("dh"), info)
            if not eid and "配字区" in why:
                logger.debug(f"{TAG} 新见到一张：{why}")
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
                    self.lib.fail(eid, "图没存下来", hard=False)  # 下载不下来多半是链接过期 / 网络：下次有人发再存，不算这张认失败
                return
        if due:
            self.host.learn.kick(eid, umo=umo)
