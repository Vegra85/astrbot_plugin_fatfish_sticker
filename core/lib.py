# -*- coding: utf-8 -*-
"""表情包库（不依赖 AstrBot）+ 存档的写盘（Writer）

每张表情包一条：凭据（QQ 文件名 / 商城表情 id / 内容 md5）、长相指纹、真人用过几次、几个不同的人、在哪些群、
最近几次「发之前在聊什么 / 发图的人说了什么 / 之后谁接了什么」、认好的词条、存下来的图、禁没禁、机器人发过几次。

- 谁发的只记加了盐的哈希（数人头用，不存 QQ 号）；每句只留 30 个字、每张只留最近 8 次。
- 被 ≥ min_people 个不同的真人用过 → 该认了（due）；每天认几张有上限（按北京时间分天）。
- 找：BM25 打分（search.py）→ 去掉冷却中的、这个群（私聊按人，见 conv_key）发得太多就整轮不给。
"""

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import entry as E
from .imgfeat import flat_hash, ham
from .search import BM25, grams, query_of, rank

SCHEMA = 1
BEIJING = timezone(timedelta(hours=8), "北京时间")
CTX_KEEP = 8  # 每张最多记几次「真人怎么用它」
PEOPLE_KEEP = 50  # 人头只数到这么多（够判断「几个人用过」就行）
AFTER_SEC = 60  # 发完这张以后多久内别人接的那句，算「之后谁接了什么」
NEAR_BITS = 6  # 长相指纹差几位以内算同一张（QQ 压缩 / 改尺寸一般差 0~4 位）
SNIP = 30  # 每句最多记几个字
SENT_KEEP_SEC = 86400
LOG_KEEP = 60
FEAT_KEYS = ("w", "h", "frames", "fmt", "bytes", "flat", "zero", "soft", "lines")


def day_of(t):
    """哪一天：按北京时间（服务器在国外 / Docker 默认 UTC 时，每天的名额也别错开）"""
    return datetime.fromtimestamp(float(t), BEIJING).strftime("%Y-%m-%d")


def snip(s, n=SNIP):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def conv_key(umo, gid="", platform=""):
    """冷却、频率上限、「最近发过几张」按哪个键记：群里按群；私聊照旧按人（unified_msg_origin）。
    为什么不直接用 unified_msg_origin：开了 AstrBot 的「会话隔离」，群里它会变成「发送者_群号」，
    按它记就成了每人各算 —— 5 个人轮流 @ 就发 5 倍、同一张对每个人各发一次。
    群的键写成「平台:GroupMessage:群号」，跟没开会话隔离时的 unified_msg_origin 一样"""
    gid = str(gid or "")
    if not gid:
        return str(umo or "")
    plat = str(platform or "") or str(umo or "").split(":", 1)[0]
    return f"{plat}:GroupMessage:{gid}"


class Library:
    def __init__(self, min_people=2, daily=10, keep=3000, clock=time.time):
        self.clock = clock
        self.items, self.alias, self.days, self.sent, self.stats, self.log = {}, {}, {}, {}, {}, []
        self.salt = os.urandom(8).hex()
        self.next_no = 1
        self.pending = {}  # 群 -> (那一次用法, 时间, 谁发的)：等「之后谁接了什么」
        self.rev = 0  # 词条增删改（要马上重建打分的索引）
        self.ctx_rev = 0  # 只是多记了几次用法（不急着重建）
        self._idx, self._idx_rev, self._idx_ctx, self._idx_t = None, -1, -1, 0.0
        self.dirty = False
        self.dirty_since = 0.0  # 第一次变脏是什么时候（外面脏满几秒才写一次盘）
        self.configure(min_people, daily, keep)

    def configure(self, min_people=2, daily=10, keep=3000):
        self.min_people = max(1, int(min_people))
        self.daily = max(0, int(daily))
        self.keep = max(50, int(keep))

    # ───────── 小工具 ─────────
    def now(self, t=None):
        return float(self.clock() if t is None else t)

    def hid(self, uid):
        """QQ 号 → 加了盐的短哈希（只拿来数「几个不同的人」）"""
        return hashlib.sha1((self.salt + str(uid)).encode("utf-8")).hexdigest()[:12]

    def mark(self):
        """有变化了（要存）；什么时候写盘外面定（save_due）"""
        if not self.dirty:
            self.dirty_since = self.now()
        self.dirty = True

    def save_due(self, delay=5.0, t=None):
        """脏了满 delay 秒：该写一次盘了（中间再怎么变也只写这一次）"""
        return self.dirty and self.now(t) - self.dirty_since >= delay

    def saved(self):
        self.dirty, self.dirty_since = False, 0.0

    def _touch(self, structural=True):
        self.mark()
        if structural:
            self.rev += 1
        else:
            self.ctx_rev += 1

    def today(self, t=None):
        d = day_of(self.now(t))
        if not isinstance(self.stats, dict) or self.stats.get("day") != d:
            self.stats = {"day": d}
        for k in ("seen", "new", "rejected", "learned", "offered", "sent", "dropped"):
            if not isinstance(self.stats.get(k), int):
                self.stats[k] = 0
        return self.stats

    def note(self, kind, text, eid="", t=None):
        self.log.append({"t": int(self.now(t)), "kind": kind, "text": str(text)[:120], "id": eid})
        del self.log[:-LOG_KEEP]
        self.mark()

    # ───────── 查 ─────────
    def get(self, eid):
        return self.items.get(str(eid or ""))

    def by_key(self, key):
        eid = self.alias.get(str(key or ""))
        return eid if eid in self.items else None

    def by_no(self, no):
        try:
            no = int(str(no).strip().lstrip("#＃"))
        except (TypeError, ValueError):
            return None
        return next((k for k, e in self.items.items() if int(e.get("no") or 0) == no), None)

    def near(self, dh, feat=None):
        """长得几乎一样的那条（QQ 压缩过、改了尺寸的同一张）；没有 → None。
        纯色、几乎没图案的指纹谁跟谁都像，不合并；动图和静图、长宽比差很多的也不合并"""
        if not dh or flat_hash(dh):
            return None
        feat = feat or {}
        anim = int(feat.get("frames") or 1) > 1
        ar = (float(feat.get("w") or 1) / max(1.0, float(feat.get("h") or 1))) if feat.get("w") else None
        best, bd = None, NEAR_BITS + 1
        for k, e in self.items.items():
            o = e.get("dh") or ""
            if not o or flat_hash(o):
                continue
            of = e.get("feat") or {}
            if (int(of.get("frames") or 1) > 1) != anim:
                continue
            if ar and of.get("w") and of.get("h"):
                oar = float(of["w"]) / max(1.0, float(of["h"]))
                if abs(oar - ar) > 0.15 * max(oar, ar):
                    continue
            d = ham(dh, o)
            if d < bd:
                best, bd = k, d
        return best if bd <= NEAR_BITS else None

    # ───────── 收 ─────────
    def create(self, keys, kind="image", info=None, mface="", t=None):
        keys = [k for k in keys if k]
        info = info or {}
        now = self.now(t)
        base = keys[0] if keys else ("m:" + str(info.get("md5") or now))
        eid = "s" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:10]
        while eid in self.items:  # 撞了（几乎不会）：换一个
            eid = "s" + hashlib.sha1((eid + base).encode("utf-8")).hexdigest()[:10]
        self.items[eid] = {
            "id": eid,
            "no": 0,
            "kind": kind,
            "keys": [],
            "mface": snip(mface, 20),
            "md5": str(info.get("md5") or ""),
            "dh": str(info.get("dh") or ""),
            "feat": {k: info[k] for k in FEAT_KEYS if k in info},
            "n": 0,
            "people": [],
            "groups": {},
            "first": int(now),
            "last": int(now),
            "ctx": [],
            "file": "",
            "learned": None,
            "reject": "",
            "reject_by": "",
            "ban": False,
            "want": False,
            "force": False,
            "fails": 0,
            "sent": 0,
            "sent_t": 0,
        }
        self.add_keys(eid, keys + (["m:" + info["md5"]] if info.get("md5") else []))
        self.today(now)["new"] += 1
        self._touch()
        self.prune()
        return eid

    def add_keys(self, eid, keys):
        e = self.items.get(eid)
        if not e:
            return
        for k in keys or ():
            if k and self.alias.get(k) != eid:
                self.alias[k] = eid
                if k not in e["keys"]:
                    e["keys"] = (e["keys"] + [k])[-8:]
                self.mark()

    def make_ctx(self, gid, uid_h, before=(), said="", t=None):
        """这一次用法的记录（谁、哪个群、发之前在聊什么、发图的人说了什么），同时等着记「之后谁接了什么」。
        收到消息就建好：图还在下载的时候别人已经接话了，也能记上"""
        now = self.now(t)
        c = {
            "t": int(now),
            "g": str(gid or ""),
            "u": uid_h,
            "before": [snip(x) for x in list(before or ())[-2:] if snip(x)],
            "said": snip(said),
            "after": "",
            "au": "",
        }
        if c["g"]:
            self.pending[c["g"]] = (c, now, uid_h)
        return c

    def use(self, eid, c):
        """有个真人发了这张 → 记一次（c 是 make_ctx 建的那条）"""
        e = self.items.get(eid)
        if not e or not isinstance(c, dict):
            return False
        gid, uid_h = str(c.get("g") or ""), str(c.get("u") or "")
        e["n"] = int(e.get("n", 0)) + 1
        e["last"] = max(int(e.get("last") or 0), int(c.get("t") or 0))
        if uid_h and uid_h not in e["people"]:
            e["people"] = (e["people"] + [uid_h])[-PEOPLE_KEEP:]
        if gid:
            e["groups"][gid] = int(e["groups"].get(gid, 0)) + 1
        e["ctx"] = (e.get("ctx") or []) + [c]
        del e["ctx"][:-CTX_KEEP]
        self.today(c.get("t"))["seen"] += 1
        self._touch(structural=False)
        return True

    def after(self, gid, uid_h, text, t=None):
        """发完表情包以后（60 秒内）别人说的第一句 → 记成「之后谁接了什么」（发图的人自己接着说的不算）"""
        p = self.pending.get(str(gid or ""))
        text = snip(text)
        if not p or not text or uid_h == p[2]:
            return False
        self.pending.pop(str(gid), None)
        if self.now(t) - p[1] > AFTER_SEC:
            return False
        c = p[0]
        if not c.get("after"):
            c["after"], c["au"] = text, uid_h
            self._touch(structural=False)
            return True
        return False

    def people(self, eid):
        return len((self.items.get(eid) or {}).get("people") or [])

    def due(self, eid):
        """该认了：够了几个人用过（或者管理员点了「重新认」）、还没认、没被判不收、没禁"""
        e = self.items.get(eid)
        if not e or e.get("ban") or e.get("reject"):
            return False
        if e.get("learned") and not e.get("force"):
            return False
        return bool(e.get("force")) or self.people(eid) >= self.min_people

    def needs_file(self, eid):
        """认好了、能用，只是原图没存着（库太大时清掉过 / 文件被删了）：下次有人发时存回来，不用再认"""
        e = self.items.get(eid)
        return bool(e) and not e.get("ban") and not e.get("reject") and not e.get("file") and E.usable(e.get("learned"))

    def stale_files(self, keep):
        """存着原图的超过 keep 张：最没用的那些（禁用了的先、机器人发得少、用的人少、最久没见）→ 该清掉原图的 id"""
        rows = [e for e in self.items.values() if e.get("file")]
        if len(rows) <= keep:
            return []
        rows.sort(key=lambda e: (not e.get("ban"), int(e.get("sent") or 0), len(e.get("people") or []), int(e.get("last") or 0)))
        return [e["id"] for e in rows[: len(rows) - keep]]

    # ───────── 认 ─────────
    def quota_left(self, t=None):
        return max(0, self.daily - int(self.days.get(day_of(self.now(t)), 0)))

    def charge(self, t=None):
        """真的去调看图模型了：今天的名额 -1（只留最近 7 天）"""
        now = self.now(t)
        keep = day_of(now - 7 * 86400)
        self.days = {d: n for d, n in self.days.items() if d >= keep}
        d = day_of(now)
        self.days[d] = int(self.days.get(d, 0)) + 1
        self.mark()

    def set_file(self, eid, name):
        e = self.items.get(eid)
        if not e:
            return
        e["file"] = str(name or "")
        if name and not int(e.get("no") or 0):
            e["no"] = self.next_no
            self.next_no += 1
        self._touch()

    def set_learned(self, eid, ent, src="model", t=None, model=""):
        e = self.items.get(eid)
        if not e or not ent:
            return
        now = self.now(t)
        e["learned"] = dict(ent, src=src, t=int(now), model=str(model or "")[:60])
        e["want"] = e["force"] = False
        e["fails"] = 0
        self.today(now)["learned"] += 1
        name = ent.get("name") or ent.get("meaning") or eid
        how = {"seememe": "用了看图懂梗词典里的", "model": "看图模型认的"}.get(src, src)
        self.note("learn", f"#{e.get('no') or '-'}「{name}」（{how}，把握 {ent.get('conf', 0)}）", eid, now)
        self._touch()

    def reject(self, eid, why, by="规则", t=None):
        e = self.items.get(eid)
        if not e:
            return
        now = self.now(t)
        e["reject"], e["reject_by"] = str(why)[:60], by
        e["want"] = e["force"] = False
        self.today(now)["rejected"] += 1
        self.note("reject", f"不收（{by}）：{why}", eid, now)
        self._touch()

    def fail(self, eid, why=""):
        e = self.items.get(eid)
        if e:
            e["fails"] = int(e.get("fails") or 0) + 1
            e["want"] = True
            self.mark()

    def ban(self, eid, on=True, who=""):
        e = self.items.get(eid)
        if not e:
            return False
        e["ban"] = bool(on)
        self.note("ban" if on else "unban", f"#{e.get('no') or '-'} {'禁用' if on else '解禁'}" + (f"（{who}）" if who else ""), eid)
        self._touch()
        return True

    def redo(self, eid):
        """重新认：清掉以前的结论（词条、不收），下次有图就认（不扣「几个人用过」，管理员点的）"""
        e = self.items.get(eid)
        if not e:
            return False
        e["learned"] = None
        e["reject"] = e["reject_by"] = ""
        e["force"] = e["want"] = True
        e["fails"] = 0
        self.note("redo", f"#{e.get('no') or '-'} 重新认", eid)
        self._touch()
        return True

    def usage_lines(self, eid, n=6):
        """给看图模型参考：群里真人几次发它时前后在说什么"""
        out = []
        for c in ((self.items.get(eid) or {}).get("ctx") or [])[-n:]:
            s = "之前：" + (" / ".join(c.get("before") or []) or "（没人说话）")
            if c.get("said"):
                s += f"；发图的人说：{c['said']}"
            if c.get("after"):
                s += f"；之后有人接：{c['after']}"
            out.append(s)
        return out

    # ───────── 找 ─────────
    def usable(self, e):
        """能拿来发：认好了、把握够、没判不收、没禁、图存着"""
        return bool(e) and not e.get("ban") and not e.get("reject") and bool(e.get("file")) and E.usable(e.get("learned"))

    def doc(self, e):
        L = e.get("learned") or {}
        toks = []
        toks += grams(L.get("name")) * 3
        toks += grams(e.get("mface")) * 2
        for k in ("text", "meaning", "usage"):
            toks += grams(L.get(k)) * 2
        toks += grams(L.get("meme"))
        extra = []
        for c in reversed(e.get("ctx") or []):  # 真人用法：最近的优先，最多 300 个词（别让聊天把名字、意思淹了）
            extra += grams(" ".join([c.get("said") or "", c.get("after") or ""] + list(c.get("before") or [])[-1:]))
            if len(extra) >= 300:
                break
        return toks + extra[:300]

    def index(self, t=None):
        """打分的索引：词条变了马上重建；只是多记了几次用法，最多 2 分钟重建一次"""
        now = self.now(t)
        stale = self._idx_ctx != self.ctx_rev and now - self._idx_t >= 120
        if self._idx is None or self._idx_rev != self.rev or stale:
            self._idx = BM25({k: self.doc(e) for k, e in self.items.items() if self.usable(e)})
            self._idx_rev, self._idx_ctx, self._idx_t = self.rev, self.ctx_rev, now
        return self._idx

    def sent_count(self, key, window, t=None):
        now = self.now(t)
        return sum(1 for x in self.sent.get(str(key), ()) if now - float(x[0]) < window)

    def last_sent(self, key, t=None):
        rows = self.sent.get(str(key)) or []
        return (self.now(t) - float(rows[-1][0])) if rows else None

    def blocked(self, eid, key, cooldown=1800, rate_max=2, window=600, t=None):
        """现在能不能把这张发到这个群（key = conv_key）：不能 → 原因；能 → \"\"。
        给候选时查一次；放图之前紧挨着再查一次（同一个群两条回复几乎同时完成时，别同一张连发、别超上限一张）"""
        now = self.now(t)
        e = self.items.get(eid)
        if not e or not self.usable(e):
            return "这张不能发了（禁了 / 不收了 / 图没了）"
        if any(x[1] == eid and now - float(x[0]) < cooldown for x in self.sent.get(str(key), ())):
            return "这张刚发过"
        if rate_max > 0 and self.sent_count(key, window, now) >= rate_max:
            return f"最近 {int(window // 60)} 分钟已经发了 {rate_max} 张"
        return ""

    def note_sent(self, eid, key, t=None):
        now = self.now(t)
        e = self.items.get(eid)
        if e:
            e["sent"] = int(e.get("sent") or 0) + 1
            e["sent_t"] = int(now)
        rows = [x for x in self.sent.get(str(key), []) if now - float(x[0]) < SENT_KEEP_SEC]
        rows.append([int(now), eid])
        self.sent[str(key)] = rows[-200:]
        self.today(now)["sent"] += 1
        self.note("send", f"在 {str(key).split(':')[-1]} 发了 #{(e or {}).get('no') or '-'}「{((e or {}).get('learned') or {}).get('name', '')}」", eid, now)

    def candidates(self, key, current, recent=(), k=3, cooldown=1800, rate_max=2, window=600, drop=(), exists=None, t=None):
        """→ (候选 id 列表, 为什么没有)：rate = 这个对话最近发得太多；nomatch = 跟聊天对不上；empty = 库里还没有能发的"""
        now = self.now(t)
        if rate_max > 0 and self.sent_count(key, window, now) >= rate_max:
            return [], "rate"
        idx = self.index(now)
        if not idx.n:
            return [], "empty"
        cool = {x[1] for x in self.sent.get(str(key), ()) if now - float(x[0]) < cooldown}
        if exists is not None:
            cool |= {k2 for k2 in idx.tf if not exists(self.items.get(k2))}
        wear = {k2: int((self.items.get(k2) or {}).get("sent") or 0) for k2 in idx.tf}
        got = rank(idx, query_of(current, recent, drop), k=k, wear=wear, skip=cool)
        return [d for d, _s in got], ("" if got else "nomatch")

    def local(self, eid, gid):
        """这个群里：几个人发过、发过几次、发之前在聊什么（最近两句）"""
        e = self.items.get(eid) or {}
        cs = [c for c in e.get("ctx") or [] if c.get("g") == str(gid)]
        snips = []
        for c in reversed(cs):
            s = (c.get("before") or [""])[-1] or c.get("said") or ""
            s = snip(s, 14)
            if s and s not in snips:
                snips.append(s)
            if len(snips) >= 2:
                break
        return {
            "n": int((e.get("groups") or {}).get(str(gid), 0)),
            "people": len({c.get("u") for c in cs if c.get("u")}),
            "snips": snips,
        }

    # ───────── 面板 / 统计 ─────────
    def state_of(self, e):
        if e.get("ban"):
            return "ban"
        if e.get("reject"):
            return "reject"
        if self.usable(e):
            return "ok"
        if e.get("learned"):
            return "weak"  # 认了，暂时不能发：把握不够 / 原图没存着（下次有人发时存回来）
        if self.due(e["id"]):
            return "wait"
        return "track"

    def counts(self, t=None):
        c = {"track": 0, "ok": 0, "ban": 0, "reject": 0, "wait": 0, "weak": 0}
        for e in self.items.values():
            c[self.state_of(e)] += 1
        c["total"] = len(self.items)
        c["quota_left"] = self.quota_left(t)
        c["today"] = dict(self.today(t))
        return c

    def listing(self, state="", limit=60, offset=0):
        rows = []
        for e in self.items.values():
            st = self.state_of(e)
            if state and st != state:
                continue
            if not state and st == "track" and len(e.get("people") or []) < 2 and not e.get("file"):
                continue  # 「全部」里不列只见过一个人发的（太多了），想看点「在跟踪」
            L = e.get("learned") or {}
            rows.append(
                {
                    "id": e["id"],
                    "no": int(e.get("no") or 0),
                    "state": st,
                    "kind": e.get("kind"),
                    "name": L.get("name") or e.get("mface") or "",
                    "text": L.get("text") or "",
                    "meaning": L.get("meaning") or "",
                    "usage": L.get("usage") or "",
                    "meme": L.get("meme") or "",
                    "you": L.get("you") or "",
                    "conf": int(L.get("conf") or 0),
                    "src": L.get("src") or "",
                    "people": len(e.get("people") or []),
                    "uses": int(e.get("n") or 0),
                    "groups": len(e.get("groups") or {}),
                    "sent": int(e.get("sent") or 0),
                    "reject": e.get("reject") or "",
                    "reject_by": e.get("reject_by") or "",
                    "file": bool(e.get("file")),
                    "fails": int(e.get("fails") or 0),
                    "last": int(e.get("last") or 0),
                }
            )
        order = {"ok": 0, "weak": 1, "wait": 2, "ban": 3, "reject": 4, "track": 5}
        rows.sort(key=lambda r: (order.get(r["state"], 9), -r["sent"], -r["people"], -r["last"]))
        return rows[offset : offset + limit], len(rows)

    def prune(self):
        """太多了：先扔没存图、没认、只有一个人用过、最久没见的；认过的、禁了的、存了图的不扔"""
        over = len(self.items) - self.keep
        if over <= 0:
            return
        cand = [k for k, e in self.items.items() if not e.get("file") and not e.get("learned") and not e.get("ban")]
        cand.sort(key=lambda k: (len(self.items[k].get("people") or []), self.items[k].get("last", 0)))
        dead = set(cand[:over])
        for k in dead:
            self.items.pop(k, None)
        self.alias = {a: k for a, k in self.alias.items() if k not in dead}
        self._touch()

    # ───────── 存档 ─────────
    def dump(self):
        return {
            "schema": SCHEMA,
            "salt": self.salt,
            "next_no": self.next_no,
            "items": self.items,
            "alias": self.alias,
            "days": self.days,
            "sent": self.sent,
            "stats": self.stats,
            "log": self.log[-LOG_KEEP:],
        }

    def dump_pieces(self, chunk=200):
        """存档分块编码：一块几百条（几毫秒），外面每块之间让出事件循环、最后在线程里写盘。
        为什么不整份 json.dumps 丢进线程：json 的 C 编码器整段拿着 GIL，放线程里一样卡住事件循环（几 MB 要几十毫秒）。
        块和块之间库变了没关系：每一块自己是一致的，读的时候认不出的凭据、编号都会重算 / 丢掉，下一次写盘再补上"""
        head = {k: v for k, v in self.dump().items() if k != "items"}
        yield json.dumps(head, ensure_ascii=False)[:-1] + ', "items": {'
        rows, first = list(self.items.items()), True
        for i in range(0, len(rows), max(1, int(chunk))):
            body = json.dumps(dict(rows[i : i + chunk]), ensure_ascii=False)[1:-1]
            if body:
                yield ("" if first else ", ") + body
                first = False
        yield "}}"

    def load(self, d):
        if not isinstance(d, dict):
            return
        if isinstance(d.get("salt"), str) and d["salt"]:
            self.salt = d["salt"]
        try:
            self.next_no = max(1, int(d.get("next_no") or 1))
        except (TypeError, ValueError):
            self.next_no = 1
        items = d.get("items")
        if isinstance(items, dict):
            self.items = {}
            for k, v in items.items():
                if not isinstance(v, dict):
                    continue
                v.setdefault("id", str(k))
                for f, dv in (("keys", []), ("people", []), ("groups", {}), ("ctx", []), ("feat", {})):
                    if not isinstance(v.get(f), type(dv)):
                        v[f] = type(dv)()
                self.items[str(k)] = v
            top = max([int(v.get("no") or 0) for v in self.items.values()] + [0])
            self.next_no = max(self.next_no, top + 1)
        alias = d.get("alias")
        if isinstance(alias, dict):
            self.alias = {str(a): str(k) for a, k in alias.items() if str(k) in self.items}
        days = d.get("days")
        if isinstance(days, dict):
            self.days = {str(x): int(n) for x, n in days.items() if str(n).isdigit()}
        sent = d.get("sent")
        if isinstance(sent, dict):
            self.sent = {
                str(u): [list(x)[:2] for x in rows if isinstance(x, (list, tuple)) and len(x) >= 2]
                for u, rows in sent.items()
                if isinstance(rows, list)
            }
        if isinstance(d.get("stats"), dict):
            self.stats = d["stats"]
        if isinstance(d.get("log"), list):
            self.log = [x for x in d["log"] if isinstance(x, dict)][-LOG_KEEP:]
        self._touch()
        self.saved()


class Writer:
    """原子地写 library.json（先写 .tmp 再换过去），带序号：后台那次写在线程里还没轮到、关插件那次已经写了最新的，
    晚到的旧快照就不写了（不然关之前最后几秒的变化会被旧的盖掉）。
    ticket() 在事件循环里拿（编码之前）；write() 可以在线程里跑"""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.seq = 0  # 发出去的最大序号
        self.done = 0  # 已经写到盘上的最大序号

    def ticket(self):
        self.seq += 1
        return self.seq

    def write(self, text, seq):
        """→ 写了 True；比已经写过的旧 → False（不写）"""
        with self.lock:
            if seq <= self.done:
                return False
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.path)
            self.done = seq
            return True
