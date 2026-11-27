# -*- coding: utf-8 -*-
"""按最近几句聊天给词条打分：字符双字词（「上班好累」→ 上班 / 班好 / 好累）+ BM25，不用装 jieba。

为什么用双字词：中文不分词也能对上「摸鱼」「好累」这种词；单字太泛（「的」「我」到处都是）。
一段连着的中文只有一个字时保留这个字（「笑」「草」单独一句也算数）；英文 / 数字按整个词算（ok、233、xswl）。

批次 6（挑图更准）加的，全走新加的可选参数 —— 不给 = 跟以前一个字不差（单测 [1][5][8][12] 照旧）：
- 口语归一（sticker-05）：query_of(expand=True) —— 话里有 NORM_GROUPS 某一组的词（「好累」），同组只有一个双字词的那几个
  （「疲惫」「心累」…）按原词权重的 EXPAND_W 倍加进查询，不盖掉原词。文档那一侧不改；不用 embedding（复核）。
- 本群热度 + 新鲜度（sticker-06 / 21）：rank(boost=…) 乘一个系数（lib 按 heat_factor × fresh_factor 算，常量在下面）。
- 「对上」的底线（sticker-C3）：rank(floor=True) —— 至少一个对上的词来自词条本身（名字、商城名、图上的字、意思、一般用来、
  梗、接在），或者只在真人用法里对上、但对上了至少 FLOOR_CTX_TERMS 个库里不是到处都有的词（文档频率 ≤ FLOOR_CTX_DF）；
  再加一个相对下限：分数不到「这句话自己能拿到的最高分」（ideal）的 REL_FLOOR 就不给。
- 要图（sticker-17）：wants_sticker(text) 认「来张表情包」「发个表情」「整点图」「斗图」这类说法；对不上时 lib 退回按热度挑。
挑图的门槛和加权都是下面这一块常量（只在程序画的图和合成库上调过，到了真群偏松 / 偏紧改这里）。
"""

import math
import re

_CJK = "㐀-䶿一-鿿豈-﫿"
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

# ───────── 挑图的门槛和加权（批次 6；都在这一处）─────────
EXPAND_W = 0.5  # 口语归一：同组的词按原词权重的几倍加进查询（他这句 ×2 的词 → 同组的词 ×1）
HEAT_N = 0.3  # 本群热度：× (1 + HEAT_N·log1p(本群发过几次))
HEAT_P = 0.2  # 本群热度：× (1 + HEAT_P·log1p(本群几个人发过))
FRESH_MIN = 0.6  # 新鲜度：最低乘到这么多（发得少的小群，图别都被压下去）
FRESH_HALF_DAYS = 60.0  # 新鲜度：距最近一次真人用每过这么多天，系数减半（到 FRESH_MIN 为止）
COMMON_GROUPS = 2  # 「通用的图」：至少几个群都有人发过（导入的也算通用）
FLOOR_CTX_TERMS = 2  # 只在真人用法里对上的：至少要对上几个不同的词
FLOOR_CTX_DF = 0.3  # ……而且这些词在库里出现的比例不超过这么多（库很小时至少放过只在一张里有的词）
REL_FLOOR = 0.2  # 分数不到「这句话自己能拿到的最高分」的这么多，就不给
HIT_SHOW = 3  # 候选行「跟最近聊的对上：」最多列几段
HIT_WIDTH = 8  # ……每段最多几个字

# 口语情绪归一表（sticker-05，约 30 组）：同一行里的词意思差不多。话里出现了某个词（几个字的词要它的双字词都在），
# 这一组里「只有一个双字词」的那些（2 个字的、或者一个英文 / 数字词）加进查询；更长的（「不想上班」）只用来认、不往里加。
# 不收：哈哈、好的、嗯、不行、不要、完了这类谁都在说的（sticker-C3：别单靠它们凑候选）。
NORM_GROUPS = (
    ("开心", "高兴", "好耶", "快乐", "太好了", "美滋滋", "乐了", "好爽", "开森"),
    ("笑死", "笑哭", "爆笑", "绷不住", "蚌埠住", "笑不活", "xswl"),
    ("无语", "服了", "麻了", "醉了", "离谱", "无奈", "绝了", "裂开", "无言"),
    ("好累", "累死", "疲惫", "心累", "累了", "没力气", "身心俱疲", "累趴"),
    ("好困", "困了", "犯困", "想睡", "困死", "睡不醒"),
    ("摸鱼", "摆烂", "偷懒", "躺平", "划水", "开摆", "不想上班", "不想干活"),
    ("生气", "气死", "愤怒", "火大", "暴躁", "恼火", "怒了", "破防"),
    ("委屈", "难过", "伤心", "想哭", "哭了", "呜呜", "心碎", "难受", "emo"),
    ("震惊", "卧槽", "我靠", "天哪", "吓死", "惊了", "吃惊", "啊这"),
    ("疑惑", "问号", "什么鬼", "看不懂", "懵了", "一脸懵", "啥意思", "黑人问号"),
    ("害羞", "脸红", "羞涩", "捂脸", "羞羞", "害臊"),
    ("厉害", "牛逼", "太强", "强啊", "佩服", "大佬", "膜拜", "点赞", "666", "nb", "yyds"),
    ("谢谢", "感谢", "多谢", "谢了", "感恩", "thx", "3q"),
    ("晚安", "睡了", "睡觉", "去睡", "好梦", "安安"),
    ("早安", "早上好", "早啊", "起床", "醒了"),
    ("拒绝", "才不", "达咩", "没门", "休想", "不干"),
    ("阴阳怪气", "呵呵", "好家伙", "嘲讽", "阴阳"),
    ("尴尬", "社死", "脚趾抠地", "冷场", "无言以对"),
    ("害怕", "好怕", "吓人", "怕了", "瑟瑟发抖", "恐怖"),
    ("期待", "等不及", "好想要", "眼馋", "馋了", "盼着"),
    ("好饿", "饿了", "饿死", "想吃", "干饭", "开饭"),
    ("加油", "冲鸭", "冲冲冲", "奥利给", "打气", "鼓励"),
    ("抱抱", "摸摸头", "安慰", "没事的", "别难过", "贴贴"),
    ("喜欢", "爱了", "爱你", "心动", "好可爱", "可爱", "awsl"),
    ("得意", "嘚瑟", "骄傲", "炫耀", "嘿嘿", "叉腰"),
    ("嫌弃", "辣眼睛", "恶心", "受不了", "嫌恶"),
    ("再见", "拜拜", "溜了", "告辞", "撤了"),
    ("无聊", "好闲", "闲得慌", "发呆", "没劲"),
    ("紧张", "慌了", "心慌", "焦虑", "急了", "着急"),
    ("完蛋", "寄了", "凉凉", "没救了", "要完"),
    ("羡慕", "嫉妒", "酸了", "眼红", "柠檬精"),
    ("吃瓜", "看戏", "围观", "看热闹", "瓜来了"),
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


def _norm_table():
    """NORM_GROUPS → [(这一组每个词的双字词集合, 这一组能加进查询的词)]（只算一次）"""
    out = []
    for group in NORM_GROUPS:
        words = []
        for w in group:
            gs = tuple(dict.fromkeys(grams(w)))
            if gs:
                words.append((w, gs))
        adds = tuple(dict.fromkeys(gs[0] for _w, gs in words if len(gs) == 1))
        out.append((tuple(words), adds))
    return tuple(out)


NORM = _norm_table()


class BM25:
    """docs：{词条 id: 词表（字段权重靠重复几遍：名字 ×3、字 / 意思 / 一般用来 ×2、真人用法 ×1）}。
    entry（可选，批次 6）：{词条 id: 来自词条本身的词}（名字、商城名、图上的字、意思、一般用来、梗、接在）——「对上」的底线要分清
    对上的是词条里的词还是只在真人用法里；不给 = 当全是词条里的。df：每个词在几张里有"""

    def __init__(self, docs, k1=1.2, b=0.75, entry=None):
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
        self.df = df
        self.entry = entry if isinstance(entry, dict) else None

    def _norm(self, d):
        return self.k1 * (1 - self.b + self.b * (self.len[d] / (self.avg or 1.0)))

    def scores(self, query):
        """query：{词: 权重} → {词条 id: 分}（只有对上了的）"""
        out = {}
        if not self.n or not query:
            return out
        for d, c in self.tf.items():
            norm = self._norm(d)
            s = 0.0
            for t, w in query.items():
                f = c.get(t)
                if f:
                    s += w * self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + norm)
            if s > 0:
                out[d] = s
        return out

    def contrib(self, query, d):
        """这一张每个对上的词各拿了多少分 → {词: 分}（跟 scores 同一个算法；没对上 / 没这张 → {}）"""
        c = self.tf.get(d)
        if not c or not query:
            return {}
        norm = self._norm(d)
        out = {}
        for t, w in query.items():
            f = c.get(t)
            if f:
                out[t] = w * self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + norm)
        return out


class Query(dict):
    """query_of(detail=True / expand=True) 的结果：还是 {词: 权重}（BM25 照样用），另外带
    lines：每一句各自的 {词: 权重}（他这句在第一个）；alts：{原词: [归一表加进来的词]}；src：{归一表加进来的词: 原话里那个词}"""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.lines, self.alts, self.src = [], {}, {}


def _expand(q, line):
    """（query_of 用）一句话的词 → 加进 q 的同组词（不盖原词；同一个词从几组来取大的权重）"""
    have = set(line)
    for words, adds in NORM:
        hit = [(w, gs) for w, gs in words if all(g in have for g in gs)]
        if not hit:
            continue
        w0, gs0 = max(hit, key=lambda x: min(line[g] for g in x[1]))
        wt = EXPAND_W * min(line[g] for g in gs0)
        for a in adds:
            if a in have:
                continue
            for g in gs0:
                alts = q.alts.setdefault(g, [])
                if a not in alts:
                    alts.append(a)
            if a in q and a not in q.src:  # 原话里本来就有（别的句子）：不盖
                continue
            if wt > q.get(a, 0.0):
                q[a] = wt
                q.src[a] = w0


def query_of(current, recent=(), drop=(), expand=False, detail=False):
    """这一轮的查询词：他这句话里的词 ×2，前面几句 ×1；drop = 机器人自己的名字（「小柿子你看」别对上画着柿子的图）。
    expand（批次 6，sticker-05）：加上口语归一表里同组的词（原词权重 × EXPAND_W，不盖原词）。
    detail：带上每一句各自的词（Query.lines，算「这句话自己能拿到的最高分」用）。两个都不给 = 跟以前一样的普通 dict"""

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
    if not (expand or detail):
        return q
    Q = Query(q)
    Q.lines = [{t: 2.0 for t in grams(clean(current))}] + [{t: 1.0 for t in grams(clean(x))} for x in recent or ()]
    if expand:
        for line in Q.lines:
            if line:
                _expand(Q, line)
    return Q


def ideal(index, query):
    """「这句话自己能拿到的最高分」：要是有一张图把他这句话的每个词都对上一次（长度跟库里平均一样），能拿多少分 ——
    每个词按它在库里的 IDF × 权重算（归一表加进来的同组词算这个词的另一种对法，取大的）；库里根本没有的词算 0。
    他这句一个库里有的词都没有（「嗯」）：退回前面几句里最高的那一句"""
    lines = getattr(query, "lines", None) or [dict(query or {})]
    alts = getattr(query, "alts", None) or {}

    def one(line):
        s = 0.0
        for t, w in line.items():
            best = w * index.idf.get(t, 0.0)
            for a in alts.get(t, ()):
                best = max(best, EXPAND_W * w * index.idf.get(a, 0.0))
            s += best
        return s

    cur = one(lines[0]) if lines else 0.0
    if cur > 0:
        return cur
    return max([one(x) for x in lines[1:]] + [0.0])


def floor_why(index, query, d, s, base=None):
    """sticker-C3 的底线：这一张能不能算「对上了」→ 不能的原因 / ''（能）。s = 这张的 BM25 分；base = ideal（不给就现算）"""
    tf = index.tf.get(d) or {}
    hit = [t for t in query if t in tf]
    if not hit:
        return "一个词都没对上"
    ent = index.entry.get(d) if isinstance(index.entry, dict) else None
    if ent is not None and not any(t in ent for t in hit):
        lim = max(1.0, FLOOR_CTX_DF * index.n)
        rare = sorted({t for t in hit if index.df.get(t, 0) <= lim})
        if len(rare) < FLOOR_CTX_TERMS:
            return f"只在群友闲聊里对上了常见的词（{len(hit)} 个，不常见的 {len(rare)} 个）"
    if base is None:
        base = ideal(index, query)
    if base > 0 and s < REL_FLOOR * base:
        return f"分数不到这句话能拿到的 {int(REL_FLOOR * 100)}%（{s:.2f} / {base:.2f}）"
    return ""


def rank(index, query, k=3, wear=None, keep=0.1, skip=(), boost=None, floor=False, stats=None):
    """→ [(词条 id, 分)]，最多 k 个。只留对上了的，而且不低于最高分的 keep 倍（别凑数）。
    keep 不能太高：库小的时候，大家都有的词（三张都叫「摸鱼×」）IDF 很低，太高会把同样对得上的砍掉。
    wear：{id: 机器人发过几次}，发得多的稍微往后排（老是那几张也腻）；skip：这一轮不给的（冷却中、图没了）。
    批次 6（不给 = 跟以前一样）：boost：{id: 系数} 或 callable(id) → 系数（本群热度 × 新鲜度，排序用，不影响 keep）；
    floor：先过 floor_why 的底线（没过的当没对上）；stats：给个 dict 就填 {"dropped": 底线挡掉几张, "ideal": …, "why": {id: 原因}}"""
    sc = {d: s for d, s in index.scores(query).items() if d not in skip}
    if not sc:
        return []
    if floor:
        base = ideal(index, query)
        why = {d: floor_why(index, query, d, s, base) for d, s in sc.items()}
        if isinstance(stats, dict):
            bad = {d: w for d, w in why.items() if w}
            stats.update(dropped=len(bad), ideal=base, why=dict(sorted(bad.items())[:10]))
        sc = {d: s for d, s in sc.items() if not why[d]}
        if not sc:
            return []
    top = max(sc.values())
    wear = wear or {}
    rows = [
        (d, s * max(0.4, 1 - 0.15 * math.log1p(int(wear.get(d, 0) or 0))))
        for d, s in sc.items()
        if s >= keep * top
    ]
    if boost is not None:
        get = boost if callable(boost) else (lambda d: boost.get(d, 1.0))
        rows = [(d, v * float(get(d) or 1.0)) for d, v in rows]
    rows.sort(key=lambda x: (-x[1], x[0]))
    return rows[: max(0, int(k))]


# ───────── 热度 / 新鲜度的系数（lib 给数，这里只管公式）─────────
def heat_factor(n, people):
    """本群热度：本群发过 n 次、people 个人 → (1 + HEAT_N·log1p(n))·(1 + HEAT_P·log1p(people))（没发过 = 1）"""
    n, people = max(0, int(n or 0)), max(0, int(people or 0))
    return (1 + HEAT_N * math.log1p(n)) * (1 + HEAT_P * math.log1p(people))


def fresh_factor(days):
    """新鲜度：距最近一次真人用 days 天 → max(FRESH_MIN, 0.5^(days / FRESH_HALF_DAYS))（不知道 / 负的 = 1）"""
    try:
        days = float(days)
    except (TypeError, ValueError):
        return 1.0
    if days <= 0:
        return 1.0
    return max(FRESH_MIN, 0.5 ** (days / FRESH_HALF_DAYS))


# ───────── 「跟最近聊的对上：…」（sticker-C3）─────────
def _lower_same_len(s):
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in s)


def hit_spans(texts, weights, n=HIT_SHOW, width=HIT_WIDTH):
    """原话（texts）里对上的那几个词连成段 → 最多 n 段（按分排）。weights：{原话里的写法（双字词 / 归一表的原词）: 分}。
    只截原话里被对上的那几个字（「上班」「班好」「好累」挨着 → 「上班好累」），别的字不带；还没洗，调用方过 clean_quote"""
    found = {}
    ws = [(w, float(v)) for w, v in (weights or {}).items() if w]
    for text in texts or ():
        s = str(text or "")
        if not s:
            continue
        low = _lower_same_len(s)
        cover, score = [False] * len(s), [0.0] * len(s)
        for w, v in ws:
            i = low.find(w)
            while i >= 0:
                for j in range(i, min(len(s), i + len(w))):
                    cover[j] = True
                score[i] += v
                i = low.find(w, i + 1)
        i = 0
        while i < len(s):
            if not cover[i]:
                i += 1
                continue
            j, v = i, 0.0
            while j < len(s) and cover[j]:
                v += score[j]
                j += 1
            seg = s[i:j][: max(1, int(width))]
            found[seg] = max(found.get(seg, 0.0), v)
            i = j
    ranked = sorted(found.items(), key=lambda x: (-x[1], x[0]))
    return [w for w, _v in ranked[: max(0, int(n))]]


# ───────── 要图（sticker-17）─────────
_VERB = r"(?:来|发|整|丢|甩|给我)"
_QTY = r"(?:一|两|几|俩|仨|多)?(?:张|个|点|波|套|些|只)?"
_WANT = re.compile(_VERB + _QTY + r"(?:表情包|表情|斗图)")
_WANT_PIC = re.compile(_VERB + r"(?:一|两|几|俩|仨|多)?(?:张|个|点|波|些)图")  # 「图」要带个量词：「发图看看」「我发图了」不算
_NEG = re.compile(r"别|甭|勿|少|不要|不许|不准|不用|不想|不能|禁止|停止|不可以|没必要")
_ZW = "".join(chr(c) for c in (0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF))  # 零宽字符（夹在字中间躲匹配）
_SQUASH = re.compile(r"[\s\[\]【】［］〔〕〖〗()（）「」『』\"'“”‘’<>《》" + _ZW + "]+")
_CLAUSE = re.compile(r"[，,。.！!？?；;~～…、\n]+")


def wants_sticker(text):
    """这句是不是在要表情包：「来张表情包」「发个表情」「整点表情包」「丢个图」「给我来张表情包」「斗图」……→ True。
    前面同一小句里有「别 / 不要 / 不许…」的（「别发表情包了」）、「发了个表情包」「你发的表情包」这种在说事的、
    「发图看看」（没量词的「图」）都不算。只用来在对不上的时候退回按热度给候选（发不发还是模型自己定）"""
    s = _SQUASH.sub("", str(text or "").lower())
    if not s:
        return False
    for part in _CLAUSE.split(s):
        for rx in (_WANT, _WANT_PIC):
            for m in rx.finditer(part):
                if not _NEG.search(part[max(0, m.start() - 4) : m.start()]):
                    return True
        i = part.find("斗图")
        if i >= 0 and not _NEG.search(part[max(0, i - 4) : i]):
            return True
    return False
