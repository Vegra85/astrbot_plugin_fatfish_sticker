# -*- coding: utf-8 -*-
"""给 + 发

- 给（回话请求，排在最后）：按最近几句聊天挑 3～5 张候选（BM25），冷却中的、这个群最近发得太多就不给；
  这一轮是流式输出（字边生成边发，标记来不及换成图）也不给。
  在这一轮的临时段里列出来（编号、名字、意思、这个群里大家一般什么时候发它）+ 标记怎么写 + 你最近发过几张。
  只写事实和规矩（E1），发不发模型自己定。为什么排在最后：看图懂梗的防伪造会把别的段落里的「[表情包：」改成「他打的字」
  （它那边已经放过「[表情包:数字]」，排在后面当双保险）。
- 冷却、频率上限、「最近发过几张」都按群记（lib.conv_key）：开了 AstrBot 的「会话隔离」，unified_msg_origin 是「发送者_群号」。
- 模型回完（比表情包管理器早）：严格写法的「[表情包:数字]」→ 占位符（它开了过滤标签也删不掉）；编号不在候选里、第二张起去掉；
  别的写法（「[表情:微笑]」「[贴图]」「【表情包】」…）一律不碰。
- 发送前：放图之前紧挨着再查一次冷却和上限（两条回复几乎同时完成时别连发 / 超上限）→ 占位符换成图（Comp.Image），
  图真放进消息链了才记一次发过；流式输出的结果不放图、不记（字早就发出去了）。
"""

import time

import astrbot.api.message_components as Comp
from astrbot.api import logger

from ..core import marker as M
from ..core.angel import release_angel
from ..core.conf import streaming_on
from ..core.inject import block, cand_line
from ..core.lib import conv_key

try:  # 只给这一轮的临时段（不进聊天记录）
    from astrbot.core.agent.message import TextPart
except Exception:
    TextPart = None

TAG = "[表情包懂你]"
CANDS = "fatfish_sticker_cands"  # 这一轮给模型看的候选 [{id, name}]（按编号排）
PICKS = "fatfish_sticker_picks"  # 模型选中、能发的那张 [id]
DONE = "fatfish_sticker_resp"  # 模型回完那一步处理过了


def _part(text):
    if TextPart is not None:
        return TextPart(text=text).mark_as_temp()
    return {"type": "text", "text": text, "_no_save": True}


class ServeMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib

    def conf(self):
        """→ (候选几张, 冷却秒, 每个群最多发几张, 统计窗口秒)"""
        h = self.host
        return (
            h.num("serve", "cands", 4, 1, 8),
            h.num("serve", "cooldown_min", 30, 0, 1440) * 60,
            h.num("serve", "rate_max", 2, 0, 50),
            h.num("serve", "rate_window_min", 10, 1, 1440) * 60,
        )

    @staticmethod
    def _gid(event):
        try:
            return str(event.get_group_id() or "")
        except Exception:
            return ""

    def key(self, event):
        """冷却、频率按群记（会话隔离时 unified_msg_origin 是「发送者_群号」）；私聊按人"""
        try:
            plat = str(event.get_platform_id() or "")
        except Exception:
            plat = ""
        return conv_key(str(event.unified_msg_origin), self._gid(event), plat)

    def streaming(self, event):
        """这一轮 AstrBot 会不会流式输出（跟它自己的判断一样：配置 → 这一轮的 enable_streaming → 平台支不支持）"""
        try:
            ps = (self.host.context.get_config(umo=event.unified_msg_origin) or {}).get("provider_settings") or {}
        except Exception:
            ps = {}
        try:
            override = event.get_extra("enable_streaming")
        except Exception:
            override = None
        meta = getattr(event, "platform_meta", None)
        return streaming_on(ps, override, bool(getattr(meta, "support_streaming_message", False)))

    # ───────── 给 ─────────
    def on_req(self, event, req):
        event.set_extra(CANDS, [])
        if not self.host.on():
            return
        gid = self._gid(event)
        if not gid or not self.host.group_on(gid):
            return
        parts = getattr(req, "extra_user_content_parts", None)
        if parts is None:
            return
        if self.streaming(event):
            logger.debug(f"{TAG} 群 {gid} 这一轮是流式输出（标记来不及换成图）：不给候选")
            return
        key, now = self.key(event), time.time()
        k, cool, rmax, win = self.conf()
        ids, why = self.lib.candidates(
            key,
            str(getattr(event, "message_str", "") or ""),
            self.host.collect.recent(gid, now),
            k=k,
            cooldown=cool,
            rate_max=rmax,
            window=win,
            drop=self.host.collect.bot_names(),
            exists=self.host.has_file,
            t=now,
        )
        if not ids:
            if why == "rate":
                logger.debug(f"{TAG} 群 {gid} 最近 {win // 60} 分钟已经发了 {rmax} 张：这一轮不给候选")
            return
        rows, cands = [], []
        for i, eid in enumerate(ids, 1):
            L = (self.lib.get(eid) or {}).get("learned") or {}
            rows.append(cand_line(i, L, self.lib.local(eid, gid)))
            cands.append({"id": eid, "name": L.get("name") or ""})
        parts.append(_part(block(rows, self.lib.sent_count(key, win, now), win // 60, self.lib.last_sent(key, now))))
        event.set_extra(CANDS, cands)
        self.lib.today(now)["offered"] += 1
        self.host.save()

    def blocked(self, eid, key):
        """这张现在能不能发到这个群：不能 → 原因"""
        _k, cool, rmax, win = self.conf()
        why = self.lib.blocked(eid, key, cool, rmax, win)
        if not why and not self.host.has_file(self.lib.get(eid)):
            why = "图没了"
        return why

    def _pick(self, event, idx, cands):
        c = cands[idx - 1] if 0 < idx <= len(cands) else None
        if not c:
            return None
        why = self.blocked(c["id"], self.key(event))
        if why:
            logger.info(f"{TAG} 模型选了「{c.get('name')}」，没发：{why}")
            return None
        return c["id"]

    # ───────── 模型回完：标记 → 占位符 ─────────
    def on_resp(self, event, resp):
        text = getattr(resp, "completion_text", "") or ""
        if not text or not M.has_marker(text):
            return  # 没有严格写法的标记：一个字都不动
        cands = event.get_extra(CANDS) or []
        new, picks = M.resolve(text, len(cands), limit=1)
        got = [x for x in (self._pick(event, p, cands) for p in picks) if x]
        if picks and not got:
            new = M.strip_all(new)
        event.set_extra(PICKS, got)
        event.set_extra(DONE, True)
        resp.completion_text = new
        if not new.strip():
            # 整条只有发不了的标记：这一轮什么都不发（先替天使之心把这一轮记成结束）
            release_angel(self.host.context, event, "回复里只有发不了的表情包标记")
            self.lib.today()["dropped"] += 1

    # ───────── 发送前：占位符 → 图 ─────────
    def on_deco(self, event):
        res = event.get_result()
        if res is None or not res.chain:
            return
        picks = list(event.get_extra(PICKS) or [])
        plains = [c for c in res.chain if isinstance(c, Comp.Plain)]
        if not picks and not any(M.has_marker(c.text) for c in plains):
            return
        kind = str(getattr(getattr(res, "result_content_type", None), "name", "") or "")
        if kind.startswith("STREAMING"):
            # 流式输出：字早就边生成边发出去了，这条结果不会再发 —— 不放图、不记发过（只把标记 / 占位符擦掉）
            for c in plains:
                c.text = M.strip_all(c.text)
            return
        llm = bool(getattr(res, "is_llm_result", lambda: False)())
        if not llm and not picks:
            return  # 指令回复、别的插件发的话：不动
        cands = event.get_extra(CANDS) or []
        pick = picks[0] if picks else None
        if not event.get_extra(DONE):
            # 兜底：模型回完那一步没处理到（别的插件直接换了结果这种）→ 在这里认
            for c in plains:
                t2, p2 = M.resolve(c.text, len(cands), limit=0 if pick else 1)
                if p2:
                    pick = self._pick(event, p2[0], cands)
                    if not pick:
                        t2 = M.strip_all(t2)
                c.text = t2
        key = self.key(event)
        path = None
        if pick:
            why = self.blocked(pick, key)  # 放图之前紧挨着再查一次（模型回完到现在，同一个群可能已经发了一张）
            if why:
                logger.info(f"{TAG} 放图之前又查了一次，这张不发了：{why}")
            else:
                path = self.host.file_path(self.lib.get(pick))
        chain, placed = [], False
        for comp in res.chain:
            if not isinstance(comp, Comp.Plain) or not M.has_marker(comp.text):
                chain.append(comp)
                continue
            for part in M.split(comp.text if path is not None else M.strip_all(comp.text)):
                if isinstance(part, int):
                    if path is not None and not placed:
                        chain.append(Comp.Image.fromFileSystem(str(path)))
                        placed = True
                else:
                    part = M.strip_all(part)
                    if part:
                        chain.append(Comp.Plain(part))
        if path is not None and not placed and llm:
            chain.append(Comp.Image.fromFileSystem(str(path)))  # 占位符被别的插件弄丢了：图放在最后
            placed = True
        res.chain = chain
        if placed:
            # 图真放进消息链了才记（冷却、上限、统计）；跟上面那次查之间没有 await，不会被别的回复插进来
            self.lib.note_sent(pick, key)
            e = self.lib.get(pick) or {}
            logger.info(f"{TAG} 发表情包 #{e.get('no') or '-'}「{(e.get('learned') or {}).get('name', '')}」→ 群 {key.split(':')[-1]}")
            self.host.save()
        if not chain:
            release_angel(self.host.context, event, "回复里只有发不了的表情包标记")
