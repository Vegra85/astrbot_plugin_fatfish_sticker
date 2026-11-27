# -*- coding: utf-8 -*-
"""预览 + 确认码（统一做法一.4 / 四.6）：批量写操作（导入一个包、按来源整批禁用 / 解禁）第一次调用只回「会动哪些、多少」
和一个确认码，带上这个确认码再调一次才真做。

- 确认码是 6 个小写字母（不带数字：日志兜底会把 5 位以上的连续数字当号码打掉，面板 JSON 里也不该有长数字），
  TTL 秒（60）以后过期，用一次就作废；
- 绑在「做什么（op）+ 对哪个（key）」上：拿「导入 A 包」的码去导 B 包、去整批禁用，都不认；
- 预览时算好的东西（data，比如每张图的分析结果）跟码放在一起，执行时拿回来接着用；
- 只在内存里（重启就没了：重新预览一次就行）；最多同时记 cap 个，多了先丢最早的。
不依赖 AstrBot。
"""

import secrets
import time

TTL = 60.0  # 确认码多久过期（秒）
CAP = 50  # 最多同时记几个没用掉的码
LETTERS = "abcdefghijkmnpqrstuvwxyz"  # 不要 l（跟 1 像）
CODE_LEN = 6


def new_code(n=CODE_LEN):
    return "".join(secrets.choice(LETTERS) for _ in range(max(4, int(n))))


class Confirm:
    def __init__(self, ttl=TTL, clock=time.time, cap=CAP):
        self.ttl = float(ttl)
        self.clock = clock
        self.cap = max(1, int(cap))
        self._d = {}  # 码 -> {"op", "key", "until", "data"}

    def _now(self, now=None):
        return float(self.clock() if now is None else now)

    def _prune(self, now):
        for c in [c for c, v in self._d.items() if v["until"] <= now]:
            self._d.pop(c, None)
        while len(self._d) >= self.cap:
            self._d.pop(min(self._d, key=lambda c: self._d[c]["until"]), None)

    def issue(self, op, key="", data=None, now=None):
        """预览完：发一个码 → 码（6 个小写字母）。同一个 op + key 以前发过、还没用的码作废（只认最新那次预览）"""
        now = self._now(now)
        self._prune(now)
        op, key = str(op), str(key)
        for c in [c for c, v in self._d.items() if v["op"] == op and v["key"] == key]:
            self._d.pop(c, None)
        code = new_code()
        while code in self._d:
            code = new_code()
        self._d[code] = {"op": op, "key": key, "until": now + self.ttl, "data": data}
        return code

    def take(self, op, key, code, now=None):
        """执行前：→ (True, 预览时放的 data) / (False, 一句为什么不行)。对上了就作废（一个码只能用一次）"""
        now = self._now(now)
        code = str(code or "").strip().lower()
        if not code:
            return False, "没带确认码：先预览一次，60 秒内带上确认码再点"
        v = self._d.get(code)
        if v is None:
            return False, "确认码不对或者已经用过了：重新预览一次"
        if v["until"] <= now:
            self._d.pop(code, None)
            return False, f"确认码过期了（{int(self.ttl)} 秒内有效）：重新预览一次"
        if v["op"] != str(op) or v["key"] != str(key):
            return False, "这个确认码不是给这一步的：重新预览一次"
        self._d.pop(code, None)
        return True, v["data"]

    def left(self, code, now=None):
        """这个码还剩几秒；没有 / 过期 → 0"""
        v = self._d.get(str(code or "").strip().lower())
        return max(0.0, v["until"] - self._now(now)) if v else 0.0
