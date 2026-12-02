# -*- coding: utf-8 -*-
"""收进库的另外两条路（sticker-03，批次 7）：冷启动导入、管理员「/表情包 收」。外加按来源整批禁用 / 解禁、导入的原图被清掉后补回来。

导入（面板：op packs 列包、op import 导入；core/importer 是纯函数）：
- 只读本插件数据目录里的 import_packs/<id>/（表情包管理器的包格式；v0.2.1 起不再去读它的目录 data/plugin_data/meme_manager/packs/：
  插件市场规则是插件只读写自己的 data/plugin_data/<插件名>/，它也没有列包、读图的公开接口 —— 用户把包文件夹复制进来再导），
  不下载、不调模型、不花钱。import_packs/ 开机时建好（空的），用户好找。
- 第一次调（不带确认码）= 预览：看一遍包、在线程里分析每张图，按规矩分好 → 「会导入哪个包、能导几张、几张会被挡（像截图 / 照片 / 字太多、
  分类名或描述里有不收的词）、几张库里已经有了」+ 一个 60 秒有效的确认码（core/confirm）；带上确认码再调才真导（统一做法一.4）。
  预览时的分析结果跟确认码放在一起：执行时文件没变（相对路径 + 大小 + 修改时间）的不再分析。
- 执行：原图再读一遍（核 md5）、复制到临时目录（线程里），再在事件循环里逐张去重（md5、长相指纹：库这会儿可能变了，同一个包里前面
  刚导进来的也算）、挪进 stickers/、lib.add_import 建条目（词条 src = import、把握 60、算通用的图）；动态记录写一条汇总（谁：面板）。
  同一时间只导一个包。一次最多 300 张（以前从这个包导过的不算数：再点一次接着导剩下的）。
- 导入的和管理员收的图照样过两道过滤（像素规则 + BAD 词），人数门槛（keep_strengths #1）只对自动收的图有用：这两条路是管理员明确的动作。
「/表情包 收」（指令，main.cmd_take）：
- 只认 AstrBot 管理员和 QQ 群主、群管理员（fishkit.authority：看 OneBot 原始消息里的 sender.role，名片、昵称冒充的不算）；
  私聊里只认 AstrBot 管理员（直接把图跟指令一起发就行）。「开启」关着、群不在「只在这些群里开」里、面板「这一阵」设了这个群先别学新的：不收。
- 找图：同一条消息里带的图 → 回复的那条（OneBot get_msg；拿不到退回 AstrBot 收消息时取过的那条）里的第一张；什么图都行（不看 sub_type）。
  回复的那条是说了「别记我」/ 在 collect.skip_users 里的人发的：不收。
- 下载（照样算每天的下载数）→ 分析 → 去重（库里有了就按它现在的状态回）→ 新的建条目、过第一道规则 → 标 taken、force（跳过人数门槛）
  → 存图 → 交给「认」（admin=False：照样扣 learn 的名额、受熔断 / 每小时上限约束，过第二道过滤）→ 回执写结果。
- 复查：taken 记下是在哪收的（lib.mark_taken：gs = 群号列表，这几个群当成「本群用过」，默认范围「本群用过的 + 通用的」里就有它；
  不改真人用过的次数、人数，候选行写「管理员收的」）；AstrBot 管理员私聊收的算通用的（common）。库里已经能发的那张也记一笔
  （别的群学的、只在别的群用过的：收了以后本群就能发）。回执按本群现在给不给它照实写（_serve_note）。
  审核：只有 AstrBot 管理员收的跳过「认好的图先审再发」和「待审满了先不认新的」；群主 / 群管理员收的照档位走（统一做法一.8）。
按来源整批禁用 / 解禁（面板 op ban_source：src = import / take，可选 pack）：同样先预览、再带确认码执行；动态记录写一条汇总。
补回（host 的后台循环）：导入的原图被清掉了（存的原图太多时），有空位就从 import_packs/ 里的原包读回来（核 md5；包里没了 / 换了 /
没复制过来的这次运行不再试）。
日志、回执里只写身份和「群#xxxx」，不写名字、号码；包名、分类名过 fishkit.clip（长数字打掉）。
"""

import asyncio
import hashlib
import os
import shutil
from collections import Counter

from astrbot.api import logger

from .. import fishkit as fk
from ..core import importer as IM
from ..core import imgfeat
from ..core import segs as SG
from ..core.confirm import Confirm, new_code
from ..core.rules import judge_feat

TAG = "[表情包懂你]"
GET_MSG_TIMEOUT = 5.0
REFILL_BATCH = 10  # 一次最多从原包补回几张
SOURCES = {"import": "导入的", "take": "管理员收的"}


def show(s, n=30):
    """包名、分类名这类别人写的字：截短、长数字打掉"""
    return fk.clip(str(s or ""), n)


class IntakeMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.codes = Confirm(clock=lambda: self.lib.now())  # 跟库同一个钟（单测换 lib.clock 就能拨时间）
        self.running = False  # 正在导入（同一时间只导一个包）
        self._refill_skip = set()  # 这次运行里从原包补不回来的
        try:  # 找包的地方（本插件数据目录里的 import_packs/）先建好：用户知道往哪放
            self.root().mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    # ───────── 小工具 ─────────
    def root(self):
        """找包的地方：本插件数据目录里的 import_packs/（只在本插件目录里）"""
        return IM.packs_root(self.host.data_dir)

    def rules(self):
        h = self.host
        return {
            "screenshot": h.flag("collect", "rule_screenshot", True),
            "text": h.flag("collect", "rule_text", True),
            "photo": h.flag("collect", "rule_photo", True),
        }

    def done_rels(self, pack):
        """以前从这个包导过的那几张（包里的相对路径）：再导一次时不算数，接着导剩下的"""
        out = set()
        for e in self.lib.items.values():
            m = e.get("imported")
            if isinstance(m, dict) and m.get("pack") == pack and m.get("rel"):
                out.add(str(m["rel"]))
        return out

    def dup_of(self, info, seen=()):
        """跟库里的（或者这一批前面的）是同一张 → (原因, "重")；不是 → ("", "")。按 md5，再按长相指纹（lib.near）"""
        md5 = str((info or {}).get("md5") or "")
        if md5 and md5 in seen:
            return "包里重复的", "重"
        eid = self.lib.by_key("m:" + md5) if md5 else None
        if not eid:
            eid = self.lib.near((info or {}).get("dh"), info)
        if eid:
            return f"库里已经有了（#{(self.lib.get(eid) or {}).get('no') or '-'}）", "重"
        return "", ""

    # ───────── 导入 ─────────
    async def packs(self):
        """import_packs/ 里放了哪些包 → [{"id", "name", "categories", "images"}]（名字过 show）"""
        rows = await asyncio.to_thread(IM.list_packs, self.root())
        return [dict(r, name=show(r.get("name")), show=show(r.get("id"))) for r in rows]

    async def _plan(self, pid, cache=None):
        """看一遍包 + 线程里分析每张 + 按规矩和库里的分好 → (scan 的结果, [(file, info, 原因, 哪一道)])"""
        sc = await asyncio.to_thread(IM.scan, self.root(), pid, IM.LIMIT, IM.MAX_BYTES, self.done_rels(pid))
        if not sc["ok"]:
            return sc, []
        infos = await asyncio.to_thread(IM.analyze_files, sc["files"], cache)
        rows, seen, r = [], set(), self.rules()
        for i, (f, info) in enumerate(zip(sc["files"], infos)):
            why, how = IM.verdict(info, IM.entry_of(f["cat"], f["desc"]), **r)
            if not why:
                why, how = self.dup_of(info, seen)
            if info:
                seen.add(info.get("md5"))
            rows.append((f, info, why, how))
            if i % 25 == 24:
                await asyncio.sleep(0)
        return sc, rows

    @staticmethod
    def summary(sc, rows):
        """预览 / 执行的数：found 包里一共几张、checked 这次看了几张、will 能导、blocked 会被挡（why：最常见的几个原因）、dup 库里有了，
        加上 scan 的 outside / big / done / over"""
        blocked = Counter(w for _f, _i, w, h in rows if w and h != "重")
        return {
            "pack": sc.get("pack"),
            "name": show(sc.get("name")),
            "found": int(sc.get("found") or 0),
            "checked": len(rows),
            "will": sum(1 for _f, _i, w, _h in rows if not w),
            "blocked": sum(blocked.values()),
            "dup": sum(1 for _f, _i, w, h in rows if w and h == "重"),
            "why": [f"{show(w, 24)} {n} 张" for w, n in blocked.most_common(3)],
            **{k: int(v) for k, v in (sc.get("skipped") or {}).items()},
        }

    @staticmethod
    def _tail(s):
        """超过上限、太大、链接到外面、以前导过的：一句话里的后半截"""
        bits = []
        if s.get("dup"):
            bits.append(f"{s['dup']} 张库里已经有了")
        if s.get("done"):
            bits.append(f"{s['done']} 张以前从这个包导过")
        if s.get("big"):
            bits.append(f"{s['big']} 张超过 {IM.MAX_BYTES >> 20}MB 不收")
        if s.get("outside"):
            bits.append(f"{s['outside']} 个链接指到包外面、不认")
        if s.get("over"):
            bits.append(f"{s['over']} 张超过一次 {IM.LIMIT} 张的上限（导完再点一次接着导）")
        return "；".join(bits)

    async def import_pack(self, pack, code="", who="面板"):
        """面板「导入」：不带 code = 预览（回数和确认码）；带 code = 真导 → {"ok", "msg", "import": 数}"""
        pid = IM.safe_id(pack)
        if not pid:
            return {"ok": False, "msg": f"包的名字不对（只能是 {IM.IMPORT_DIR} 下面一层目录的名字）"}
        if self.running:
            return {"ok": False, "msg": "正在导入另一个包：等它导完再点"}
        if not code:
            sc, rows = await self._plan(pid)
            if not sc["ok"]:
                return {"ok": False, "msg": sc["why"]}
            s = self.summary(sc, rows)
            tail = self._tail(s)
            if not s["will"]:
                why = "；".join(s["why"])
                return {"ok": False, "msg": f"包「{s['name']}」里没有能导入的（一共 {s['found']} 张" + (f"；会被挡：{why}" if why else "")
                        + (f"；{tail}" if tail else "") + "）", "import": s}
            cache = {IM.file_sig(f): info for f, info, _w, _h in rows if info}
            s["code"] = self.codes.issue("import", pid, {"cache": cache})
            s["ttl"] = int(self.codes.ttl)
            msg = (f"包「{s['name']}」：一共 {s['found']} 张，这次看了 {s['checked']} 张 —— 能导入 {s['will']} 张"
                   + (f"，{s['blocked']} 张会被挡（{'；'.join(s['why'])}）" if s["blocked"] else "")
                   + (f"；{tail}" if tail else "")
                   + f"。分类名当名字、分类描述当意思，不调模型。确认码 {s['code']}：{s['ttl']} 秒内点「确认导入」才真导。")
            return {"ok": True, "msg": msg, "import": s}
        ok, data = self.codes.take("import", pid, code)
        if not ok:
            return {"ok": False, "msg": data}
        self.running = True
        try:
            return await self._run(pid, (data or {}).get("cache"), who)
        finally:
            self.running = False

    async def _run(self, pid, cache, who):
        sc, rows = await self._plan(pid, cache)
        if not sc["ok"]:
            return {"ok": False, "msg": sc["why"]}
        todo = [(f, info) for f, info, why, _h in rows if not why]
        stage_dir = self.host.tmp_dir / f"import-{new_code()}"
        done, failed, late = [], 0, 0
        try:
            staged = await asyncio.to_thread(IM.stage, todo, stage_dir)
            r, seen = self.rules(), set()
            for i, ((f, _info), st) in enumerate(zip(todo, staged)):
                if st is None:
                    failed += 1
                    continue
                info, ent = st["info"], IM.entry_of(f["cat"], f["desc"])
                why, _how = IM.verdict(info, ent, **r)
                if not why:
                    why, _how = self.dup_of(info, seen)  # 库这会儿可能变了；同一个包里前面刚导进来的也算
                seen.add(info.get("md5"))
                if why:
                    late += 1
                    continue
                keys = ["m:" + info["md5"]]
                eid = self.lib.new_id(keys, info)
                name = f"{eid}{st['ext']}"
                try:  # 同一个盘上挪文件（很快）；挪完马上建条目，中间不让出事件循环
                    os.replace(st["img"], self.host.img_dir / name)
                    if st["thumb"]:
                        os.replace(st["thumb"], self.host.thumb_dir / f"{eid}.jpg")
                except OSError:
                    failed += 1
                    continue
                self.lib.add_import(eid, keys, info, ent, name, {"pack": pid, "rel": f["rel"]})
                done.append(eid)
                if i % 25 == 24:
                    await asyncio.sleep(0)
        finally:
            await asyncio.to_thread(shutil.rmtree, stage_dir, True)
        s = self.summary(sc, rows)
        s.update(imported=len(done), failed=failed, late=late)  # done 是 scan 的「以前导过的」：这次导了几张叫 imported
        if done:
            self.lib.note("import", f"从表情包管理器的包「{s['name']}」导入了 {len(done)} 张（{who}）")
            self.host.save()
        logger.info(f"{TAG} 从表情包管理器的包「{s['name']}」导入了 {len(done)} 张（{who}）：挡掉 {s['blocked']}、库里已有 {s['dup'] + late}、"
                    f"没读成 {failed}")
        tail = self._tail(s)
        msg = (f"导入了 {len(done)} 张（包「{s['name']}」）" + (f"，{s['blocked']} 张被挡（{'；'.join(s['why'])}）" if s["blocked"] else "")
               + (f"，{late} 张这会儿已经有了" if late else "") + (f"，{failed} 张没读成" if failed else "")
               + (f"；{tail}" if tail else "") + "。导入的算通用的图（哪个群都能发），候选里写着是导入的。")
        return {"ok": True, "msg": msg, "import": s}

    # ───────── 按来源整批禁用 / 解禁 ─────────
    def ban_source(self, src, on=True, pack="", code="", who="面板"):
        """面板「按来源整批禁用 / 解禁」：不带 code = 预览（会改几张 + 确认码）；带 code = 真改 → {"ok", "msg", "batch"}"""
        src = str(src or "")
        if src not in SOURCES:
            return {"ok": False, "msg": "来源只认 import（导入的）/ take（管理员收的）"}
        pid = IM.safe_id(pack) if pack else ""
        if pack and not pid:
            return {"ok": False, "msg": "包的名字不对"}
        label = SOURCES[src] + (f"（包「{show(pid)}」）" if pid else "")
        verb = "禁用" if on else "解禁"
        key = f"{src}|{pid}|{int(bool(on))}"
        change = [k for k in self.lib.source_ids(src, pid) if bool((self.lib.get(k) or {}).get("ban")) != bool(on)]
        if not code:
            if not change:
                return {"ok": False, "msg": f"{label}没有要{verb}的"}
            c = self.codes.issue("ban_source", key, None)
            return {"ok": True, "msg": f"会把{label} {len(change)} 张整批{verb}。确认码 {c}：{int(self.codes.ttl)} 秒内点「确认」才真改。",
                    "batch": {"src": src, "pack": pid, "on": bool(on), "n": len(change), "code": c, "ttl": int(self.codes.ttl)}}
        ok, why = self.codes.take("ban_source", key, code)
        if not ok:
            return {"ok": False, "msg": why}
        n = self.lib.ban_many(change, on, who=who, what=label)
        if n:
            self.host.save()
        logger.info(f"{TAG} {label} {n} 张整批{verb}（{who}）")
        return {"ok": True, "msg": f"{label} {n} 张整批{verb}了。", "batch": {"src": src, "pack": pid, "on": bool(on), "n": n}}

    # ───────── 补回清掉的原图 ─────────
    async def refill(self, room, n=REFILL_BATCH):
        """导入的、原图被清掉了的：有空位（room = 还能存几张原图）就从原包里读回来（线程里读、核 md5）→ 补回了几张"""
        todo = self.lib.refill_todo(min(int(room or 0), int(n)), skip=self._refill_skip)
        if not todo:
            return 0
        root = self.root()
        jobs = [(eid, (self.lib.get(eid) or {}).get("imported") or {}) for eid in todo]
        datas = await asyncio.to_thread(lambda: [IM.read_pack_file(root, m.get("pack"), m.get("rel")) for _e, m in jobs])
        done = 0
        for (eid, _m), data in zip(jobs, datas):
            e = self.lib.get(eid)
            if not e or not data or hashlib.md5(data).hexdigest() != str(e.get("md5") or ""):
                self._refill_skip.add(eid)  # 包里没了 / 换了：这次运行不再试
                continue
            if await self.host.store(eid, data):
                done += 1
        if done:
            logger.info(f"{TAG} 从 {IM.IMPORT_DIR}/ 里的原包补回了 {done} 张导入的原图")
        return done

    async def refill_one(self, eid):
        """（面板「重新认」用）导入的这一张原图没存着：现在就从原包读回来（线程里读、核 md5）→ 补回来了没有"""
        e = self.lib.get(eid) or {}
        m = e.get("imported")
        if not isinstance(m, dict) or not m.get("pack") or not m.get("rel") or self.host.has_file(e):
            return False
        data = await asyncio.to_thread(IM.read_pack_file, self.root(), m.get("pack"), m.get("rel"))
        if not data or hashlib.md5(data).hexdigest() != str(e.get("md5") or ""):
            self._refill_skip.add(eid)
            return False
        return bool(await self.host.store(eid, data))

    # ───────── 「/表情包 收」─────────
    def who(self, event):
        """→ (能不能, 身份名)。群里：AstrBot 管理员、群主、群管理员；私聊：只认 AstrBot 管理员"""
        gid = fk.group_id_of(event)
        allow = ("astrbot", "owner", "admin") if gid else ("astrbot",)
        ok, _role, label, _rank = fk.authority(event, self.host.context, allow=allow)
        return ok, label

    async def _get_msg(self, event, rid):
        """OneBot get_msg（被回复的那条）→ 原样的 dict；拿不到 bot / 不是数字编号 / 出错 / 超时 → None"""
        try:
            mid = int(str(rid))
        except (TypeError, ValueError):
            return None
        bot = fk.bot_of(self.host.context, event=event)
        if bot is None or not callable(getattr(bot, "call_action", None)):
            return None
        fn = getattr(self.host, "note_api", None)  # 给体检（批次 8）：get_msg 调没调通
        try:
            d = await fk.call_onebot(bot, "get_msg", self_id=fk.self_id_of(event), timeout=GET_MSG_TIMEOUT, message_id=mid)
        except Exception:  # noqa: BLE001
            if callable(fn):
                fn("get_msg", False)
            return None
        if callable(fn):
            fn("get_msg", True)
        return d if isinstance(d, dict) else None

    @staticmethod
    def _from_component(event, rid):
        """AstrBot 收消息时取过的那条（message_obj.message 里的 Reply 组件）里的第一张图 → 跟 find 一样的 dict；没有 → None。
        只认网址 / base64 的图（不读本机路径）"""
        comps = getattr(getattr(event, "message_obj", None), "message", None)
        if not isinstance(comps, list):
            return None
        for c in comps:
            if type(c).__name__ != "Reply" or str(getattr(c, "id", "") or "") != str(rid):
                continue
            sid = getattr(c, "sender_id", None)
            sender = "" if sid in (None, 0, "0") else str(sid).strip()
            for x in getattr(c, "chain", None) or []:
                if type(x).__name__ != "Image":
                    continue
                for k in ("url", "file"):
                    v = str(getattr(x, k, "") or "").strip()
                    if v.startswith(("http://", "https://", "base64://")):
                        name = str(getattr(x, "file", "") or "")
                        key = "f:" + name[:100] if SG.key_ok(name) else ""
                        return {"key": key, "kind": "image", "url": v, "file": name, "name": "", "ref": v, "sender": sender, "how": "reply"}
        return None

    async def find(self, event):
        """要收的那张 → {"key", "kind", "url", "file", "name", "ref": 下载用的, "sender": 那条是谁发的（同一条消息里的 = ''）, "how"}；
        没有 → None。先看同一条消息里带的图，再看回复的那条（get_msg → AstrBot 取过的 Reply 组件）"""
        segs = SG.raw_segs(fk.raw_message(event))
        here = SG.images_in(segs)
        if here:
            x = here[0]
            return dict(x, ref=x["url"] or x["file"], sender="", how="here")
        rid = SG.reply_id(segs)
        if not rid:
            return None
        d = await self._get_msg(event, rid)
        if d is not None:
            imgs = SG.images_in(SG.msg_segs(d))
            if imgs:
                x = imgs[0]
                return dict(x, ref=x["url"] or x["file"], sender=(SG.msg_info(d) or {}).get("sender") or "", how="reply")
        return self._from_component(event, rid)

    def refuse(self, private):
        if private:  # 出厂的「管理员 ID」里没有 QQ 号：照 README 私聊发一定被拒 —— 说一句怎么成为 AstrBot 管理员（排查表 23）
            return ("（系统提示）私聊里只有 AstrBot 管理员能收表情包（要先把自己的 QQ 号加进「管理员 ID」："
                    + (self.host.where("astrbot:admins_id") or "WebUI 的「管理员 ID」") + "；给机器人私聊发 /sid 能看到自己的号）；"
                    "群主、群管理员在自己群里回复那张图发「/表情包 收」。")
        return "（系统提示）只有群主、群管理员或 AstrBot 管理员能收表情包。"

    @staticmethod
    def _name(e):
        L = (e or {}).get("learned") or {}
        return show(L.get("name") or (e or {}).get("mface") or "", 16)

    def _serve_note(self, e, gid, ok=""):
        """收完以后，这个群（私聊：私聊里）现在给不给它 → 回执后半句（照实写，批次 7 复查）：给 → ok；不给 → 为什么"""
        h, lib = self.host, self.lib
        if gid:
            if not h.serve_on(gid):
                return "（这个群不在「只在这些群里发」的名单里：本群不发）"
            if not lib.in_scope(e, gid, h.serve.scope()):
                return "（按「表情包在哪些群能发」那一项，本群现在不给它）"
            return ok
        if not h.serve.private_on():
            return "（「私聊里也发」关着：私聊不发，群里照常）"
        if not lib.in_scope(e, "", None, private=True):
            return "（私聊只发通用的图，这张还不算）"
        return ok

    async def take(self, event):
        """「/表情包 收」→ 回执（系统口吻，不带名字、号码）"""
        gid = fk.group_id_of(event)
        where = self.host.serve._where(event)
        ok, label = self.who(event)
        if not ok:
            logger.info(f"{TAG} {where} 有人想收表情包（{label}）：没权限")
            return self.refuse(not gid)
        if not self.host.on():
            return f"（系统提示）「开启 鱼力max · 表情包懂你」关着：不收（打开：{self.host.where('plugin:basic.enabled')}）。"
        if gid and not self.host.group_on(gid):
            return "（系统提示）这个群不在「只在这些群里开」的名单里：不收。"
        hold = self.host.hold_why("nolearn", gid) if gid else ""  # 面板「这一阵」设了先别学新的：群里的人改不松（谁更严听谁的）
        if hold:
            return f"（系统提示）{hold}：这个群先不收新表情包。到点自己恢复，要提前收就让 AstrBot 管理员在面板「这一阵」里撤销。"
        found = await self.find(event)
        if not found or not found.get("ref"):
            return "（系统提示）没找到要收的图：回复那张图发「/表情包 收」，或者把图跟「/表情包 收」一起发。"
        if found.get("sender") and self.host.collect.skipped(found["sender"]):
            return "（系统提示）这张不收：发图的人不想被记（「/表情包 别记我」）。"
        lib, col = self.lib, self.host.collect
        is_admin = label == fk.ROLE_LABEL["astrbot"]
        eid = lib.by_key(found["key"]) if found.get("key") else None
        data = None
        if not eid:
            if not col._dl_ok():
                return "（系统提示）今天下载新图到上限了，明天再收。"
            data = await col.fetch(found["ref"])
            if not data:
                return "（系统提示）这张图下载不下来（链接过期了？重新发一次再回复它收）。"
            info = await asyncio.to_thread(imgfeat.analyze, data)
            if not info:
                return "（系统提示）下载下来的认不出是图片：不收。"
            keys = [x for x in (found.get("key"), "m:" + info["md5"]) if x]
            eid = lib.by_key("m:" + info["md5"]) or lib.near(info.get("dh"), info)
            if eid:
                lib.add_keys(eid, keys)
                lib.set_dh2(eid, info.get("dh2"))
            else:
                eid = lib.create(keys, found.get("kind") or "image", info, mface=found.get("name") or "")
                if found.get("kind") != "mface":  # 商城表情是 QQ 官方的，跟自动收一样不过第一道
                    why = judge_feat(info, **self.rules())
                    if why:
                        lib.reject(eid, why, "规则")
                        self.host.save()
                        logger.info(f"{TAG} {label}在 {where} 收了一张：{why}，不收")
                        return f"（系统提示）不收：{why}（截图、照片、字太多的不收）。"
        e = lib.get(eid) or {}
        n, st = e.get("no") or "-", lib.state_of(e)
        if st == "ban":
            return f"（系统提示）这张以前禁用了（#{n}「{self._name(e)}」）：要发先 /表情包 解禁 {n}。"
        if st == "reject":
            return f"（系统提示）这张以前判了不收（{show(e.get('reject'), 24)}）：要再认就去面板点「重新认」。"
        if st == "pending":
            return f"（系统提示）这张在待审里（#{n}「{self._name(e)}」）：AstrBot 管理员发 /表情包 通过 {n} 就能发。"
        if gid and lib.is_local(e) and not lib.used_in(e, gid) and not is_admin:
            return f"（系统提示）#{n}「{self._name(e)}」AstrBot 管理员设了「只在原群发」：本群不发（要发找 AstrBot 管理员）。"
        # 记下是在哪收的（批次 7 复查）：这个群当成「本群用过」—— 默认范围「本群用过的 + 通用的」里有它；AstrBot 管理员私聊收的算通用的
        lib.mark_taken(eid, gid, label, admin=is_admin, common=is_admin and not gid)
        if st == "ok":
            self.host.save()
            return f"（系统提示）库里已经有了：#{n}「{self._name(e)}」，" + self._serve_note(e, gid, ok="能发。")
        learned = bool(e.get("learned"))
        if learned and not lib.needs_file(eid):  # 认过、只是把握不够：重新认一次（照样扣名额）
            lib.redo(eid)
            learned = False
        elif not learned:
            e["force"] = True  # 跳过人数门槛
        lib.mark()
        if not self.host.has_file(e):
            if data is None:
                if not col._dl_ok():
                    return "（系统提示）今天下载新图到上限了，明天再收。"
                data = await col.fetch(found["ref"])
            if not data or not await self.host.store(eid, data):
                if not learned:
                    lib.fail(eid, "图没存下来", hard=False)
                self.host.save()
                return "（系统提示）收下了，但图没存下来：下次有人发这张时再认。"
        e = lib.get(eid) or {}
        lib.note("take", f"#{e.get('no') or '-'} 是{label}收进来的" + (f"（在 {where}）" if gid else "（私聊）"), eid)  # 审计：只写身份和群#编号
        if learned:  # 认好的、只是原图没存着：存回来就能发
            self.host.save()
            e = lib.get(eid) or {}
            logger.info(f"{TAG} {label}在 {where} 收了一张：#{e.get('no') or '-'}（补回原图）")
            return f"（系统提示）收好了：#{e.get('no') or '-'}「{self._name(e)}」原图补回来了" + (
                "，" + self._serve_note(e, gid, ok="能发。") if lib.usable(e) else "。")
        msg = await self.host.learn.learn(eid)
        e = lib.get(eid) or {}
        n, st = e.get("no") or "-", lib.state_of(e)
        logger.info(f"{TAG} {label}在 {where} 收了一张：#{n}（{fk.clip(msg, 30)}）")
        if st == "ok":
            mean = show((e.get("learned") or {}).get("meaning"), 24)
            note = self._serve_note(e, gid, ok="")
            return f"（系统提示）收好了：#{n}「{self._name(e)}」" + (f"—— {mean}" if mean else "") + "。" + note
        if st == "pending":
            return f"（系统提示）认好了，先进待审（#{n}「{self._name(e)}」）：AstrBot 管理员发 /表情包 通过 {n}，或者在面板「表情包库」→「待审」里点通过才发。"
        if st == "reject":
            return f"（系统提示）认完判了不收：{show(e.get('reject'), 30)}（原图删了）。"
        if st == "weak":
            return f"（系统提示）认了，但把握不够（{int((e.get('learned') or {}).get('conf') or 0)}）：#{n} 先不发。"
        return f"（系统提示）收下了 #{n}，还没认好：{show(msg, 40)}（排着，有名额了接着认）。"
