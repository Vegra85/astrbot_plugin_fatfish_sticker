# -*- coding: utf-8 -*-
"""流式输出时边收边去掉表情包标记（sticker-04；纯函数类，不碰 AstrBot）

开了流式输出（QQ 下是「实时分段回复」）时字是边生成边发出去的，等不到「模型回完」「发送前」那两步。
modules/serve_mod 给这一轮的 event.send_streaming 包一层，生成器里每一块的字（只有 Plain）按顺序交给 StreamFilter：

- feed(字) → 现在就能放出去的字。只暂扣尾部「还可能长成一个标记」的那几个字（从左括号开始、照 marker 的 PRE_STRICT /
  PRE_LOOSE 判断；标记前面紧挨着的一个空格也一起扣着，去掉标记时连它一起去，跟不流式时一样），最多 max_hold 个
  （严格写法 9 个、近似写法 17 个）；后面不可能是标记的字一个都不多等。
- 完整的标记去掉，记下第一个合法编号（picks：1~n 里的、最多 limit 个，跟 marker.resolve 一样按出现顺序）；
  编号不在候选里的严格写法也去掉（不记）；近似写法只在 n > 0 时认，编号不在范围里的原样留着。
- 已经完整的标记要再等一个字：确认后面没有再套一层右括号（[[表情包:1]] 不是我们的）；流结束时 flush() 把扣着的放出去 / 去掉。
- 去掉的标记前面已经放出去一个空格（上一块的末尾）、或者它在整段最前面：把它后面紧跟的空格也去掉（不留双空格、不留开头的空格）。
没有标记的字一个都不改。n = 0（这一轮没给候选）：只去掉严格写法，什么都不记（模型照着以前的对话记录写出来的那种）。
"""

from . import marker as M

LEAD = 1  # 标记前面最多一起扣几个空格


class StreamFilter:
    def __init__(self, n=0, loose=True, limit=1):
        self.limit = max(0, int(limit))
        self.picks = []  # 记下的合法编号（从 1 数）
        self.removed = 0  # 一共去掉了几个标记
        self.buf = ""  # 扣着的尾巴
        self.prev = ""  # 已经放出去的原文的最后一个字（看前面是不是又套了一层括号、是不是空格）
        self.shown = False  # 放出去过不是空白的字没有
        self.eat = False  # 下一段放出去的字开头的空格要不要去掉（上一段末尾刚去掉一个标记）
        self._set(n, loose)

    def _set(self, n, loose=True):
        self.n = max(0, int(n or 0))
        self.loose = bool(loose) and self.n > 0
        self.max_hold = (M.MAX_LOOSE if self.loose else M.MAX_STRICT) + LEAD
        self._rx = M.EITHER if self.loose else M.MARK

    def fresh(self):
        """还一个字都没收到（没扣着的、没放出去过、没去掉过）"""
        return not (self.buf or self.prev or self.shown or self.removed or self.picks)

    def retarget(self, n, loose=True):
        """还没收到字的时候换编号范围 → 换了没有（收过字了就不换：前面按老范围判的不能翻）。
        4.30：send_streaming 的包装在等待调模型那一步就装好了，候选要等之后的回话请求（后台任务里）才定 —— 第一块字到了再按候选定 n"""
        if not self.fresh():
            return False
        self._set(n, loose)
        return True

    # ───────── 对外 ─────────
    def feed(self, text):
        """新来的一段字 → 现在能放出去的字（可能是空的：整段都扣着）"""
        s = self.buf + str(text or "")
        k = self._tail(s)
        out = self._apply(s, k)
        if k > 0:
            self.prev = s[k - 1]
        self.buf = s[k:]
        return out

    def flush(self):
        """流结束了（或者后面跟着的是图、分段信号这些不是字的块）：扣着的尾巴判完放出去"""
        s, self.buf = self.buf, ""
        out = self._apply(s, len(s))
        if s:
            self.prev = s[-1]
        return out

    # ───────── 里面 ─────────
    def _viable(self, s, k):
        """从 s[k]（一个左括号）开始到结尾，还可能是（或者已经是）一个标记"""
        ch, t = s[k], s[k:]
        before = s[k - 1] if k > 0 else self.prev  # 空 = 整段最前面（注意 "" in 任何字符串 都是 True，要单独判）
        if ch == "[" and before != "[" and M.PRE_STRICT.fullmatch(t):
            return True
        if not self.loose or ch not in M.LEFTS or (before and before in M.LEFTS):
            return False
        return M.PRE_LOOSE.fullmatch(t) is not None

    def _tail(self, s):
        """要扣住的尾巴从哪开始（= len(s)：不用扣）"""
        n = len(s)
        for k in range(max(0, n - self.max_hold), n):
            if s[k] in M.LEFTS and self._viable(s, k):
                j = k
                while j > 0 and k - j < LEAD and s[j - 1] in " \t":
                    j -= 1
                return j
        return n

    def _num(self, m):
        strict = m.group(1) is not None
        return strict, M.num(m.group(1) if strict else m.group(m.re.groups))

    def _take(self, m):
        """一个完整的标记 → 去不去掉（近似写法、编号不在候选里 → 不是我们的，留着）；顺便记编号"""
        strict, i = self._num(m)
        if not strict and not 1 <= i <= self.n:
            return False
        if 1 <= i <= self.n and i not in self.picks and len(self.picks) < self.limit:
            self.picks.append(i)
        self.removed += 1
        return True

    def _emit(self, piece):
        if self.eat:
            piece = piece.lstrip(" \t")
            if piece:
                self.eat = False
        if piece.strip():
            self.shown = True
        return piece

    def _apply(self, s, k):
        """s[:k] 里的标记判完、去掉 → 放出去的字。s[k:] 是扣着的尾巴，这次不碰（它前面那个字已经是原文了，看得到）"""
        p, off = self.prev + s, len(self.prev)
        end = off + k
        out, last = [], off
        for m in self._rx.finditer(p, off):
            if m.end() > end:
                break
            if not self._take(m):
                continue
            out.append(self._emit(p[last : m.start()]))
            last = m.end()
            lead = m.group(0)[:1] in (" ", "\t")
            before = p[m.start() - 1] if m.start() > 0 else ""
            if not lead and (before in (" ", "\t") or not self.shown):
                self.eat = True  # 前面的空格早放出去了 / 在最前面：后面紧跟的空格去掉
        out.append(self._emit(p[last:end]))
        return "".join(out)
