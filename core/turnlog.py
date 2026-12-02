# -*- coding: utf-8 -*-
"""每一轮为什么没发（sticker-10）：内存里的环形记录，每个群最多 PER 轮，重启清空（复核：够用）。

- 键：调用方给 masker.key（「g:」+ 12 个字母，没有号码）；显示：调用方给「群#xxxx」/「私聊（人#xxxx）」。这里不碰号码。
- 一轮一行：回话请求那一步开一行（begin），后面每个决策点记一步（step）—— 最后一步就是这一轮的结果。
  一行最多记 STEPS 步（多的丢最早的，结果照样更新）。
- 只记我们自己写的原因、库里的编号、表情包的名字（5 位以上的数字打掉、截短）、给了几张候选；
  不记群友说的话、不记号码（面板、「/表情包 体检」直接拿去显示）。
- 结果分三类（CODES 的第二项）：sent 发了 / offer 给了候选、还没到发送那一步 / skip 没发（原因见 CODES）。
群太多时最久没动静的那个群整个丢掉（MAX_GROUPS）。不 import fishkit / astrbot（core 按顶层包导入）。
"""

import re
import time
from collections import OrderedDict, deque

PER = 20  # 每个群最多记几轮
MAX_GROUPS = 300  # 最多记几个群（私聊按人算一个）
STEPS = 8  # 一轮最多记几步
TEXT_MAX = 80  # 每一步的说明最多几个字
NAME_MAX = 16  # 表情包名字最多几个字

# 代码 → (一句话, 类)。类：sent 发了 / offer 给了候选、还没定 / skip 没发
CODES = {
    "off": ("「开启 鱼力max · 表情包懂你」关着", "skip"),
    "group_off": ("这个群没开（不在「只在这些群里开 / 发」的名单里）", "skip"),
    "paused": ("面板「这一阵」设了先别发表情包", "skip"),
    "private_off": ("私聊里不发（「私聊里也发」关着）", "skip"),
    "plugin": ("别的插件 / 定时任务让模型回话：不给候选", "skip"),
    "stream_off": ("流式输出、「开着流式输出时也发」关着：不给候选", "skip"),
    "stream_nowrap": ("流式输出、包不上 send_streaming：不给候选", "skip"),
    "no_temp": ("拿不到本轮临时段：不给候选", "skip"),
    "empty": ("库里还没有能发的", "skip"),
    "scope": ("能发的都不在这个群的范围里", "skip"),
    "nomatch": ("跟聊天对不上", "skip"),
    "held": ("对得上的被挡掉了（冷却 / 本群禁了 / 范围 / 没原图）", "skip"),
    "rate": ("到上限了：这个群最近发得太多", "skip"),
    "offered": ("给了候选", "offer"),
    "hot": ("对不上、按这个群发得多的给了候选", "offer"),
    "none": ("给了候选，模型没选", "skip"),
    "picked": ("模型选了一张", "offer"),
    "sent": ("发了", "sent"),
    "blocked": ("模型选了，发之前被挡住", "skip"),
    "yielded": ("让给了别的插件", "skip"),
    "tool_media": ("模型这一轮已经用工具发过图", "skip"),
    "error": ("这一条是报错：不补图", "skip"),
    "send_fail": ("补发没发出去", "skip"),
    "stopped": ("这一条被别的插件停下了：不补", "skip"),
    "braked": ("活人感刹车 / 叫停了这一轮：不补图", "skip"),
    "said_by_tool": ("这段话模型已经用工具发过：不放图", "skip"),
}
SKIP_CODES = tuple(c for c, (_t, k) in CODES.items() if k == "skip")
_LONG = re.compile(r"\d{5,}")
_WS = re.compile(r"\s+")


def clean(s, n=TEXT_MAX):
    """进记录的字：压掉空白、5 位以上的数字换成 #、截到 n 个字（名字、模型写的东西里万一带着号码）"""
    s = _LONG.sub("#", _WS.sub(" ", str(s if s is not None else "")).strip())
    return s if len(s) <= n else s[: max(1, n - 1)] + "…"


def label(code):
    return CODES.get(str(code or ""), (str(code or ""), "skip"))[0]


def kind(code):
    return CODES.get(str(code or ""), ("", "skip"))[1]


class TurnLog:
    """每个群最近 per 轮。clock：时刻（单测换成假的；插件里跟库用同一个钟）"""

    def __init__(self, per=PER, max_groups=MAX_GROUPS, clock=time.time):
        self.per = max(1, int(per))
        self.max_groups = max(1, int(max_groups))
        self.clock = clock
        self._d = OrderedDict()  # key → deque[row]
        self._where = {}  # key → 显示名（群#xxxx）
        self.total = 0  # 这次运行里一共记了几轮

    def _now(self, t=None):
        try:
            return float(self.clock() if t is None else t)
        except Exception:  # noqa: BLE001
            return time.time()

    def begin(self, key, where="", t=None):
        """开一行（这一轮）→ 那一行（dict，调用方拿着它记后面几步）"""
        key = str(key or "") or "?"
        q = self._d.get(key)
        if q is None:
            q = self._d[key] = deque(maxlen=self.per)
        self._d.move_to_end(key)
        while len(self._d) > self.max_groups:
            old, _q = self._d.popitem(last=False)
            self._where.pop(old, None)
        w = clean(where, 24)
        if w:
            self._where[key] = w
        self.total += 1
        row = {"t": int(self._now(t)), "seq": self.total, "key": key, "where": w or self._where.get(key, ""), "code": "", "kind": "",
               "label": "", "text": "", "n": 0, "no": 0, "name": "", "steps": []}
        q.append(row)
        return row

    def step(self, row, code, text="", *, n=None, no=None, name=None, t=None):
        """这一轮又走了一步：code 见 CODES，text 一句说明（不写就用 CODES 里那句）→ 那一行"""
        if not isinstance(row, dict):
            return row
        code = str(code or "")
        say = clean(text) or label(code)
        row["code"], row["kind"], row["label"], row["text"] = code, kind(code), label(code), say
        if n is not None:
            try:
                row["n"] = max(0, int(n))
            except (TypeError, ValueError):
                pass
        if no is not None:
            try:
                row["no"] = max(0, int(no))
            except (TypeError, ValueError):
                pass
        if name is not None:
            row["name"] = clean(name, NAME_MAX)
        steps = row.setdefault("steps", [])
        steps.append({"t": int(self._now(t)), "code": code, "text": say})
        del steps[:-STEPS]
        return row

    def note(self, key, where, code, text="", t=None, **kw):
        """一步就定了的那种（开一行、记一步）"""
        return self.step(self.begin(key, where, t), code, text, t=t, **kw)

    def rows(self, key=None, n=PER):
        """最近 n 轮（新的在前）：给了 key 只看这个群；不给 = 所有群混在一起按时间排"""
        if key is not None:
            q = self._d.get(str(key or "") or "?") or ()
            got = list(q)
        else:
            got = [r for q in self._d.values() for r in q]
        got.sort(key=lambda r: (-int(r.get("t") or 0), -int(r.get("seq") or 0)))  # 同一秒里的：后开的在前
        return [dict(r, steps=list(r.get("steps") or [])) for r in got[: max(0, int(n))]]

    def summary(self, key=None, n=PER):
        """最近 n 轮的汇总 → {"turns", "sent", "offer", "skip", "by": {code: 几轮}, "top": [(code, 几轮, 一句话)]（多的在前）, "last"}"""
        rows = self.rows(key, n)
        by = {}
        for r in rows:
            c = str(r.get("code") or "")
            if c:
                by[c] = by.get(c, 0) + 1
        top = sorted(by.items(), key=lambda x: (-x[1], list(CODES).index(x[0]) if x[0] in CODES else 99))
        return {
            "turns": len(rows),
            "sent": sum(1 for r in rows if r.get("kind") == "sent"),
            "offer": sum(1 for r in rows if r.get("kind") == "offer"),
            "skip": sum(1 for r in rows if r.get("kind") == "skip"),
            "by": by,
            "top": [(c, k, label(c)) for c, k in top],
            "last": rows[0] if rows else None,
        }

    def groups(self):
        """记着的那几个群 → [{"key", "where", "n"}]（最近有动静的在前）"""
        return [{"key": k, "where": self._where.get(k, ""), "n": len(q)} for k, q in reversed(self._d.items())]

    def where_of(self, key):
        return self._where.get(str(key or ""), "")

    def clear(self):
        self._d.clear()
        self._where.clear()


def brief(summary, n=4):
    """汇总 → 一句话：「最近 20 轮：发了 3 轮 · 对不上 10 轮 · 到上限 2 轮」；没有记录 → ''"""
    s = summary or {}
    if not s.get("turns"):
        return ""
    bits = []
    for code, k, _say in s.get("top") or []:
        bits.append(f"{SHORT.get(code, label(code))} {k} 轮")
        if len(bits) >= n:
            break
    rest = len(s.get("top") or []) - len(bits)
    return f"最近 {s['turns']} 轮：" + " · ".join(bits) + (f" · 别的 {rest} 种" if rest > 0 else "")


SHORT = {  # 汇总里的短写法
    "off": "「开启」关着",
    "group_off": "群没开",
    "paused": "面板设了先别发",
    "private_off": "私聊关着",
    "plugin": "插件请求",
    "stream_off": "流式不给",
    "stream_nowrap": "流式包不上",
    "no_temp": "拿不到临时段",
    "empty": "库是空的",
    "scope": "不在范围里",
    "nomatch": "对不上",
    "held": "对得上但被挡",
    "rate": "到上限",
    "offered": "给了候选",
    "hot": "按热度给了候选",
    "none": "模型没选",
    "picked": "模型选了",
    "sent": "发了",
    "blocked": "选了被挡",
    "yielded": "让给别的插件",
    "tool_media": "工具发过图",
    "error": "报错不补",
    "send_fail": "补发失败",
    "stopped": "被停下",
    "braked": "活人感叫停",
    "said_by_tool": "工具发过这段话",
}
