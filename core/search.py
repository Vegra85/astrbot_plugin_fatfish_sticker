# -*- coding: utf-8 -*-
"""按最近几句聊天给词条打分：字符双字词（「上班好累」→ 上班 / 班好 / 好累）+ BM25，不用装 jieba。

为什么用双字词：中文不分词也能对上「摸鱼」「好累」这种词；单字太泛（「的」「我」到处都是）。
一段连着的中文只有一个字时保留这个字（「笑」「草」单独一句也算数）；英文 / 数字按整个词算（ok、233、xswl）。
"""

import math
import re

_CJK = "㐀-䶿一-鿿豈-﫿"
_TOK = re.compile(f"[{_CJK}]+|[a-z0-9]+")
# 太常见、谁都对得上的双字词（加上「表情 / 情包」：聊天记录里的「[表情包]」不算数）
STOP = set(
    (
        "我们 你们 他们 她们 它们 咱们 大家 自己 别人 有人 这个 那个 一个 哪个 什么 怎么 怎样 为什 "
        "就是 还是 也是 都是 只是 然后 但是 因为 所以 而且 不过 其实 可以 可能 应该 已经 还有 没有 "
        "不是 是不 是我 是你 是他 我的 你的 他的 她的 的人 的话 的时 时候 一下 一点 有点 这么 那么 "
        "这样 那样 现在 今天 知道 觉得 真的 一般 用来 表示 表达 意思 一些 有些 之后 以后 之前 "
        "了吗 了吧 了啊 吗吗 啊啊 嗯嗯 表情 情包 图片 机器 器人"
    ).split()
)


def grams(text):
    """一段话 → 词表（有重复）"""
    out = []
    for m in _TOK.finditer(str(text or "").lower()):
        s = m.group(0)
        if s[0].isascii():
            if len(s) >= 2 or s.isdigit():
                out.append(s)
        elif len(s) == 1:
            out.append(s)
        else:
            out.extend(s[i : i + 2] for i in range(len(s) - 1))
    return [t for t in out if t not in STOP]


class BM25:
    """docs：{词条 id: 词表（字段权重靠重复几遍：名字 ×3、字 / 意思 / 一般用来 ×2、真人用法 ×1）}"""

    def __init__(self, docs, k1=1.2, b=0.75):
        self.k1, self.b = k1, b
        self.tf, self.len = {}, {}
        df = {}
        for d, toks in docs.items():
            c = {}
            for t in toks:
                c[t] = c.get(t, 0) + 1
            self.tf[d], self.len[d] = c, len(toks)
            for t in c:
                df[t] = df.get(t, 0) + 1
        self.n = len(docs)
        self.avg = (sum(self.len.values()) / self.n) if self.n else 0.0
        # 加 1 的 IDF（总是正的）：库里只有一两张时也能打出分
        self.idf = {t: math.log(1 + (self.n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query):
        """query：{词: 权重} → {词条 id: 分}（只有对上了的）"""
        out = {}
        if not self.n or not query:
            return out
        for d, c in self.tf.items():
            norm = self.k1 * (1 - self.b + self.b * (self.len[d] / (self.avg or 1.0)))
            s = 0.0
            for t, w in query.items():
                f = c.get(t)
                if f:
                    s += w * self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + norm)
            if s > 0:
                out[d] = s
        return out


def query_of(current, recent=(), drop=()):
    """这一轮的查询词：他这句话里的词 ×2，前面几句 ×1；drop = 机器人自己的名字（「小柿子你看」别对上画着柿子的图）"""
    def clean(s):
        s = str(s or "")
        for n in drop or ():
            if n and len(n) >= 2:
                s = s.replace(n, " ")
        return s

    q = {}
    for t in grams(clean(current)):
        q[t] = 2.0
    for line in recent or ():
        for t in grams(clean(line)):
            q.setdefault(t, 1.0)
    return q


def rank(index, query, k=3, wear=None, keep=0.1, skip=()):
    """→ [(词条 id, 分)]，最多 k 个。只留对上了的，而且不低于最高分的 keep 倍（别凑数）。
    keep 不能太高：库小的时候，大家都有的词（三张都叫「摸鱼×」）IDF 很低，太高会把同样对得上的砍掉。
    wear：{id: 机器人发过几次}，发得多的稍微往后排（老是那几张也腻）；skip：这一轮不给的（冷却中、图没了）"""
    sc = {d: s for d, s in index.scores(query).items() if d not in skip}
    if not sc:
        return []
    top = max(sc.values())
    wear = wear or {}
    rows = [
        (d, s * max(0.4, 1 - 0.15 * math.log1p(int(wear.get(d, 0) or 0))))
        for d, s in sc.items()
        if s >= keep * top
    ]
    rows.sort(key=lambda x: (-x[1], x[0]))
    return rows[: max(0, int(k))]
