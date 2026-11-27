#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流式输出时边收边去掉标记（sticker-04）的单测：python tests/test_stream.py [插件目录 默认上一层]
不用装 AstrBot：core/stream_filter 是纯函数类；一块块的消息链那几项走 tests/astrbot_stub.py 的假包（modules/serve_mod.filter_stream）。
- 标记在任意位置被切成两块（还有一个字一块）时都能去掉，记下第一个合法编号；严格写法、近似写法都覆盖
- 扣住的尾巴不超过标记的最长写法（严格 9 个、近似 17 个，含前面一个空格），普通文字一个字都不多等
- 流结束时 flush；没有标记的文字一个字不改
- 只过 Plain：图、@ 这些组件原样放行（放行之前先把扣着的字放出去，顺序不乱）；分段信号、思考这些块原样放行
"""

import asyncio
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import marker as M  # noqa: E402
from core.stream_filter import StreamFilter  # noqa: E402

import astrbot_stub as stub  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


def run(text, cuts, n=3, loose=True):
    """按 cuts 切开一块块喂进去 → (放出去的字, 记下的编号, 中途最多扣着几个字)"""
    f = StreamFilter(n=n, loose=loose)
    out, held, last = [], 0, 0
    for c in list(cuts) + [len(text)]:
        out.append(f.feed(text[last:c]))
        held = max(held, len(f.buf))
        last = c
    out.append(f.flush())
    return "".join(out), f.picks, held, f


def every_split(text, want, picks, n=3, loose=True, rstrip=False):
    """每个切点切成两块 + 一个字一块：都等于 want、编号都是 picks → 没对上的那些"""
    bad = []
    plans = [[i] for i in range(len(text) + 1)] + [list(range(1, len(text)))]
    for cuts in plans:
        o, p, h, f = run(text, cuts, n, loose)
        if (o.rstrip(" ") if rstrip else o) != want or p != picks or h > f.max_hold:
            bad.append((cuts if len(cuts) < 3 else "一个字一块", o, p, h))
    return bad


# ═════════════════════════════════════════════════════════════════════════
print("[1 标记在任意位置被切成两块（还有一个字一块）：都去掉、记下第一个合法编号]")
CASES = [
    ("我也想摸鱼[表情包:1]", "我也想摸鱼", [1]),
    ("[表情包:2]好吧", "好吧", [2]),
    ("前面[表情包:1]后面", "前面后面", [1]),
    ("a [表情包:1] b", "a b", [1]),
    ("[表情包:1] 好的", "好的", [1]),
    ("[表情包：3]嗯", "嗯", [3]),
    ("前面 [表情包:7] 后面", "前面 后面", []),
    ("[表情包:7][表情包:2][表情包:1]", "", [2]),
    ("好的［表情包：１］", "好的", [1]),
    ("（表情包：2）哈哈", "哈哈", [2]),
    ("【表情包：3】", "", [3]),
    ("[表情包 1]", "", [1]),
    ("（笑）今天（表情包：1）", "（笑）今天", [1]),
    ("嗯[ 表情包 ： 2 ]嗯", "嗯嗯", [2]),
]
for text, want, picks in CASES:
    bad = every_split(text, want, picks)
    check(not bad, f"「{text}」→「{want}」、记下 {picks}（{len(text) + 2} 种切法）", bad[:3])
check(M.strip_all("（表情包：2）哈哈", loose=True, n=3) == "哈哈" and M.resolve("（表情包：2）哈哈", 3, loose=True)[1] == [2], "跟不流式时（resolve / strip_all）的结果一样")
bad = every_split("好的 [表情包:1]", "好的", [1], rstrip=True)
check(not bad, "「好的 [表情包:1]」：标记前面那个空格要是已经跟着上一块放出去了，最多多留一个结尾空格（发出去时会被去掉）", bad[:3])
o, p, _h, _f = run("好的 [表情包:1]", [])
check(o == "好的" and p == [1], "同一块里：空格连着标记一起去掉（跟不流式时一样）", (o, p))

print("\n[2 不是我们的：原样（切成几块也一样）]")
KEEP_ALL = [
    "[表情:微笑]", "[贴图]", "【表情包】今天也要开心", "[表情包]", "[表情包:狗头]", "[表情:2]", "[贴图:3]",
    "[[表情包:1]]", "[表情包:1号]", "哈哈[表情]", "看[图片]", "&&happy&&", "我[笑]了",
    "（表情包：9）哈哈", "（（表情包：1））", "[表情包:1]]",
]
for text in KEEP_ALL:
    bad = every_split(text, text, [])
    check(not bad, f"「{text}」原样不动", bad[:3])
for text in ["（表情包：1）", "［表情包：１］", "[表情包 1]"]:
    bad = every_split(text, text, [], n=0)
    check(not bad, f"没给候选（n=0）：近似写法「{text}」原样", bad[:3])
bad = every_split("好的[表情包:1]", "好的", [], n=0)
check(not bad, "没给候选（n=0）：严格写法照样去掉，什么都不记（模型照着以前的记录写的那种）", bad[:3])

print("\n[3 扣住的尾巴不超过标记的最长写法；普通文字不多等]")
f = StreamFilter(n=3)
check(f.max_hold == M.MAX_LOOSE + 1 and StreamFilter(n=0).max_hold == M.MAX_STRICT + 1, "最多扣：近似写法 17 个、严格写法 9 个（含标记前面一个空格）", (f.max_hold, StreamFilter(n=0).max_hold))
plain = ["今天好累，想摸鱼", "哈哈哈 太真实了", "表情包真好用", "价格是 100 块", "好的。", "嗯 ", "5 个人发过"]
outs = [(t, f.feed(t), f.buf) for t in plain]
check(all(o == t and b == "" for t, o, b in outs), "普通文字：每一块来了马上整块放出去，一个字都不扣", outs)
for tail, kept in [("看这个[", "["), ("好的 [表", " [表"), ("嗯（", "（"), ("嗯（表情包：", "（表情包："), ("嗯[表情包:1", "[表情包:1"), ("嗯[表情包:1]", "[表情包:1]")]:
    g = StreamFilter(n=3)
    o = g.feed(tail)
    check(g.buf == kept and o + g.buf == tail, f"「{tail}」：只扣「{kept}」，前面的马上放出去", (o, g.buf))
g = StreamFilter(n=3)
o = g.feed("嗯（") + g.feed("笑）")
check(o == "嗯（笑）" and g.buf == "", "扣着的「（」等来下一块发现不是标记：马上放出去（只多等了一块）", (o, g.buf))
g = StreamFilter(n=0)
check(g.feed("嗯（") == "嗯（" and g.buf == "", "没给候选（只认严格写法）：全角括号不用扣")
worst = 0
g = StreamFilter(n=3)
for ch in "我也想摸鱼（  表情包  ：  12  ）还有[表情包:3]和【表情包：1】" * 3:
    g.feed(ch)
    worst = max(worst, len(g.buf))
g.flush()
check(worst <= g.max_hold, f"一个字一个字喂：最多扣过 {worst} 个字（≤ {g.max_hold}）", worst)

print("\n[4 流结束时 flush；没有标记的文字一个字不改]")
g = StreamFilter(n=3)
o = g.feed("好的[表情包:1]")
check(o == "好的" and g.buf == "[表情包:1]" and g.picks == [], "完整的标记先扣着（要看下一个字是不是又一层右括号）", (o, g.buf, g.picks))
check(g.flush() == "" and g.picks == [1] and g.buf == "", "流结束：判定是标记 → 去掉、记下编号", g.picks)
g = StreamFilter(n=3)
o = g.feed("最后一个字是（") + g.flush()
check(o == "最后一个字是（", "流结束时扣着的不是标记：原样放出去", o)
texts = ["今天好累\n想摸鱼", "  前后有空格  ", "(笑) [笑] 【好】（嗯）", "[表情包] 和 [表情包:狗头]", "表情包:1 不带括号", "第 12345 个"]
for t in texts:
    bad = every_split(t, t, [])
    check(not bad, f"没有标记：「{t!r}」一个字不改（换行、空格、括号都原样）", bad[:2])

print("\n[5 只过 Plain：别的组件原样放行（modules/serve_mod.filter_stream，假 AstrBot）]")


async def collect(serve, chunks, n=3):
    async def gen():
        for c in chunks:
            yield c

    sf = StreamFilter(n=n)
    out = [c async for c in serve.filter_stream(gen(), sf)]
    return out, sf


def texts_of(chunks):
    return "".join(
        c.text for ch in chunks if ch is not None and getattr(ch, "type", None) in (None, "") for c in ch.chain if isinstance(c, stub.Plain)
    )


async def chain_part():
    serve = stub.load("modules.serve_mod")
    pl, _m = stub.plugin(Path(TMP) / "p")
    sm = pl.serve
    MC, P, Img, At = stub.MessageChain, stub.Plain, stub.Image, stub.At
    img, at = Img(file="file:///x.png"), At(qq="10001")
    chunks = [MC([P("我也想摸鱼[表")]), MC([P("情包:1]")]), MC([img]), MC([P("好的")])]
    out, sf = await collect(sm, chunks)
    check(texts_of(out) == "我也想摸鱼好的" and sf.picks == [1], "字跨块的标记去掉、记下编号", (texts_of(out), sf.picks))
    imgs = [c for ch in out for c in ch.chain if isinstance(c, Img)]
    check(len(imgs) == 1 and imgs[0] is img, "图片组件原样放行（同一个对象）", imgs)
    out, sf = await collect(sm, [MC([P("前面[表情"), at, P("包:1]")])])
    flat = [c for ch in out for c in ch.chain]
    i_at = next((i for i, c in enumerate(flat) if c is at), -1)
    before = "".join(c.text for c in flat[:i_at] if isinstance(c, P))
    after = "".join(c.text for c in flat[i_at + 1:] if isinstance(c, P))
    check(i_at > 0 and before == "前面[表情" and after == "包:1]" and sf.picks == [],
          "Plain 中间夹着 @：扣着的字先放出去、@ 原样（同一个对象），标记不会跨过它（被隔开的就不是标记）", [(type(c).__name__, getattr(c, "text", "")) for c in flat])
    brk = MC([], type="break")
    rsn = MC([P("想想发哪张[表情包:1]")], type="reasoning")
    out, sf = await collect(sm, [MC([P("好的[表")]), brk, rsn, MC([P("嗯")])])
    kinds = [getattr(c, "type", None) for c in out]
    check(brk in out and rsn in out and rsn.chain[0].text == "想想发哪张[表情包:1]", "分段信号、思考这些不是字的块原样放行（不改它们）", kinds)
    i_b = out.index(brk)
    check(texts_of(out[:i_b]) == "好的[表" and texts_of(out) == "好的[表嗯", "分段信号前先把扣着的字放出去（顺序不乱；被隔开的不是标记）", (kinds, texts_of(out)))
    orig = MC([P("没有标记的一句话")])
    out, sf = await collect(sm, [orig, MC([P("第二句")])])
    check(out[0] is orig and out[0].chain[0].text == "没有标记的一句话", "没有标记的块：原样那一块（同一个对象，一个字不改）", out)
    held = MC([P("[表情")])
    out, sf = await collect(sm, [MC([P("嗯")]), held])
    check(texts_of(out) == "嗯[表情", "流结束时扣着的「[表情」：照样放出去", texts_of(out))
    out, _sf = await collect(sm, [MC([P("嗯")]), None, MC([])])
    check(None in out and any(getattr(c, "chain", None) == [] for c in out if c is not None), "None、空块原样放行", out)

    class Boom(stub.Plain):
        @property
        def text(self):
            raise RuntimeError("坏了")

        @text.setter
        def text(self, v):
            pass

    out, _sf = await collect(sm, [MC([P("好的[表")]), MC([Boom("x")]), MC([P("后面")])])
    check(texts_of([o for o in out if not any(isinstance(c, Boom) for c in o.chain)]) == "好的[表后面", "过滤这里出错：扣着的字放出去，这一块和后面的原样放行（不挡流）", texts_of([o for o in out if not any(isinstance(c, Boom) for c in o.chain)]))
    await pl.terminate()


with tempfile.TemporaryDirectory() as TMP:
    asyncio.run(chain_part())

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
