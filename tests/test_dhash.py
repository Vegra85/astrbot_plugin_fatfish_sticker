#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""长相指纹的第二道（sticker-15）的单测：python tests/test_dhash.py [插件目录 默认上一层]
不用装 AstrBot（插件那几项走 tests/astrbot_stub.py 的假包）；要 Pillow（图都是 tests/fakeimg.py 画的）。
- 同一张底图换了配字（fakeimg.sticker_variant：脸一笔不变，字用独立的随机数）：64 位指纹大多只差几位，以前会被合成一条；
  加了配字区指纹（图的下面 35%）以后各对都不合并
- 同一张图压成 JPEG 30 / 55 / 80、缩到 120 / 200 / 300：照样合并（keep_strengths #7：QQ 压缩过的同一张按指纹合并再数人头）
- 单测 [2] 的那几条原样过；e2e A 那张（摸鱼猫，被 QQ 压缩过的那份）照样合并
- 没有 dh2 的老条目按老规矩比（只看 64 位）；存着原图的，后台能补算出 dh2（补了以后换了字的就不合并了）
门槛（lib.NEAR2_MIN / NEAR2_RATIO）只在这些程序画的图上调过：到了真群偏松 / 偏紧改那两个常量。
"""

import asyncio
import itertools
import re
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import imgfeat as F  # noqa: E402
from core import lib as LIB  # noqa: E402
from core.lib import Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


class Clock:
    def __init__(self, t=1_762_600_000.0):
        self.t = t

    def __call__(self):
        return self.t


def key(i):
    return f"f:{'D' * 27}{i:05d}.png"


def no_dh2(info):
    """模拟批次 3 以前存下来的条目：没有第二道指纹"""
    return {k: v for k, v in info.items() if k != "dh2"}


COMPRESS = {
    "JPEG 30": dict(quality=30),
    "JPEG 55": dict(quality=55),
    "JPEG 80": dict(quality=80),
    "缩到 120": dict(size=120),
    "缩到 200": dict(size=200),
    "缩到 300": dict(size=300),
}

# ═════════════════════════════════════════════════════════════════════════
print("[1 第二道指纹长什么样]")
a = F.analyze(I.sticker_variant_png(1, 1))
check(F.dh2_ok(a.get("dh2")) and a["dh2"].startswith(F.DH2_TAG), "analyze 多给一个 dh2（在线程里跟别的一起算）", a.get("dh2", "")[:30])
check(re.fullmatch(r"[a-z2-7]+", a["dh2"]) and not re.search(r"\d{5,}", a["dh2"]), "只有 a~z 和 2~7：存档里拼不出 5 位以上的连续数字（不会被当成号码）", a["dh2"][:40])
check(len(a["dh2"]) < 220, f"一张 {len(a['dh2'])} 个字符（每张多存这么多，库大了也有限）")
check(F.dh2_diff(a["dh2"], a["dh2"])[0] == 0 and F.dh2_diff(a["dh2"], "") is None and F.dh2_diff("x" + a["dh2"][1:], a["dh2"]) is None,
      "自己跟自己差 0 格；有一边没有 / 版本不对 → None（按老规矩比）")
check(F.dh2_of(b"<html>gone</html>") == "" and F.dh2_of(b"") == "", "不是图 → 空的（不抛错）")
same = I.sticker_variant(5, 9)
check(same.tobytes() == I.sticker_variant(5, 9).tobytes() and same.tobytes() != I.sticker_variant(5, 8).tobytes(), "sticker_variant 画出来是确定的；换 caption_seed 就换了一句字")
top = I.sticker_variant(5, 9).crop((0, 0, 240, 150)).tobytes()
check(top == I.sticker_variant(5, 8).crop((0, 0, 240, 150)).tobytes() == I.sticker(5, caption=1).crop((0, 0, 240, 150)).tobytes(),
      "换了字的两张：上面的脸一个像素都不差（跟 sticker(seed) 也一样）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[2 同一张底图换了配字：不合并]")
old_merges, pairs, bad = 0, 0, []
for caption in (1, 2):
    for seed in range(1, 13):
        infos = {c: F.analyze(I.sticker_variant_png(seed, c, caption=caption)) for c in (1, 2, 3)}
        for x, y in itertools.combinations(infos, 2):
            pairs += 1
            if F.ham(infos[x]["dh"], infos[y]["dh"]) <= LIB.NEAR_BITS:
                old_merges += 1
            lib = Library(clock=Clock())
            e1 = lib.create([key(1)], "image", infos[x])
            got, why = lib.near_detail(infos[y]["dh"], infos[y])
            if got is not None:
                bad.append((caption, seed, x, y, why))
check(old_merges >= pairs // 2, f"回退检查：只看 64 位指纹的话，{pairs} 对里有 {old_merges} 对会被当成同一张（熊猫头换了字也合成一条）", old_merges)
check(not bad, f"{pairs} 对（一行字、两行字，12 张脸各换 3 句字）：加了配字区指纹，一对都不合并", bad[:5])
lib = Library(clock=Clock())
i1, i2 = F.analyze(I.sticker_variant_png(3, 1)), F.analyze(I.sticker_variant_png(3, 2))
e1 = lib.create([key(2)], "image", i1)
got, why = lib.near_detail(i2["dh"], i2)
check(got is None and "配字区不一样" in why and "#" in why, "不合并的原因写得出来（给以后的体检 /「/表情包 试」看）", why)
check(lib.near_log and lib.near_log[-1]["same"] is False and {"bits", "cap", "act"} <= set(lib.near_log[-1]), "最近几次怎么判的留在内存里（只有数字和编号）", list(lib.near_log)[-1:])
e2 = lib.create([key(3)], "image", i2)
i2b = F.analyze(I.recompress(I.sticker_variant_png(3, 2), size=200, quality=55))
check(lib.near(i2b["dh"], i2b) == e2, "换了字的那张自己被压缩过：合进它自己那条（不会被并到长得更像的另一句字那条）", (e1, e2))

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 同一张被压缩 / 改尺寸：照样合并（keep_strengths #7）]")
miss = []
n = 0
for caption in (1, 2):
    for seed in range(1, 13):
        orig = I.sticker_variant_png(seed, 1, caption=caption)
        fo = F.analyze(orig)
        lib = Library(clock=Clock())
        eid = lib.create([key(4)], "image", fo)
        for name, kw in COMPRESS.items():
            n += 1
            fc = F.analyze(I.recompress(orig, **kw))
            got, why = lib.near_detail(fc["dh"], fc)
            if got != eid:
                miss.append((caption, seed, name, why))
check(not miss, f"{n} 份（JPEG 30 / 55 / 80、缩到 120 / 200 / 300）：都合进原来那条", miss[:5])
for seed in (1, 2, 5, 9):
    orig = I.sticker_png(seed, caption=2)
    lib = Library(clock=Clock())
    eid = lib.create([key(5)], "image", F.analyze(orig))
    got = [lib.near(fc["dh"], fc) for fc in (F.analyze(I.recompress(orig, **kw)) for kw in COMPRESS.values())]
    check(all(g == eid for g in got), f"sticker_png({seed}, 两行字)：压缩 / 改尺寸的 6 份都合并", got)

# ═════════════════════════════════════════════════════════════════════════
print("\n[4 单测 [2] 原样过；e2e A 的那张照样合并]")
orig = I.sticker_png(1)
small = I.recompress(orig, size=200, quality=55)
other = I.sticker_png(2, caption=2)
fo, fs, ft = F.analyze(orig), F.analyze(small), F.analyze(other)
lib = Library(min_people=2, clock=Clock())
e1 = lib.create(["f:" + "A1" * 10 + ".png"], "image", fo)
check(lib.near(fs["dh"], fs) == e1, "压缩过的那份 → 找到原来那条")
check(lib.near(ft["dh"], ft) is None, "别的表情包 → 找不到（新建一条）")
gif = F.analyze(I.anim_gif(seed=1, size=240))
check(lib.near(gif["dh"], gif) is None, "动图和静图长得再像也不合并")
check(lib.near(fs["dh"], dict(fs, w=400, h=200)) is None, "长宽比差很多的不合并")
moyu = I.sticker_png(21, bg=(200, 230, 255))  # 跟 e2e_astrbot.py 的 MOYU_BG 一样
lib = Library(clock=Clock())
em = lib.create([key(6)], "image", F.analyze(moyu))
fq = F.analyze(I.recompress(moyu, size=200, quality=55))
check(lib.near(fq["dh"], fq) == em, "e2e A：老王发的「被 QQ 压缩过的同一张」照样合进摸鱼猫那条（3 个人）")
g1, g2 = I.anim_gif(seed=4, size=200), I.anim_gif(seed=4, size=200, n=3)
lib = Library(clock=Clock())
eg = lib.create([key(7)], "image", F.analyze(g1))
check(lib.near(F.analyze(g2)["dh"], F.analyze(g2)) == eg, "动图：第一帧一样（帧数不同）照样合并（第二道也看第一帧）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[5 没有 dh2 的老条目：按老规矩比（只看 64 位）]")
i1, i2 = F.analyze(I.sticker_variant_png(4, 1)), F.analyze(I.sticker_variant_png(4, 2))
pair_old = F.ham(i1["dh"], i2["dh"])
lib = Library(clock=Clock())
legacy = lib.create([key(8)], "image", no_dh2(i1))
check(lib.items[legacy]["dh2"] == "", "老条目（批次 3 以前存的）没有 dh2", lib.items[legacy].get("dh2"))
got, why = lib.near_detail(i2["dh"], i2)
check((got == legacy) == (pair_old <= LIB.NEAR_BITS) and (got is None or "老规矩" in why),
      f"新来的有 dh2、老条目没有：按老规矩（64 位差 {pair_old} 位）—— 跟以前一样", (got, why))
fresh = lib.create([key(9)], "image", i2)
i2c = F.analyze(I.recompress(I.sticker_variant_png(4, 2), quality=55))
check(lib.near(i2c["dh"], i2c) == fresh, "又有一条带 dh2、对得上的：先合进第二道也对上的那条（不进老条目）", (legacy, fresh))
d0 = Library(clock=Clock())
d0.load({"schema": 2, "items": {"s1": {"id": "s1", "dh": i1["dh"], "feat": {}}}})
check(d0.items["s1"]["dh2"] == "" and d0.items["s1"]["fails_day"] == "" and not d0.dirty,
      "读老存档：dh2、fails_day 补上默认值（不算「脏了」：下次正常写盘时一起存）", d0.items["s1"])
check(d0.dh2_todo() == [], "没存原图的老条目：不在后台补算的名单里（下次存图时再补）")


# ═════════════════════════════════════════════════════════════════════════
async def plugin_part(tmp):
    print("\n[6 插件里：存着原图的老条目后台补算 dh2；存图时也补]")
    pl, main = stub.plugin(tmp)
    pl._closed = True
    v1, v2 = I.sticker_variant_png(6, 1), I.sticker_variant_png(6, 2)
    i1, i2 = F.analyze(v1), F.analyze(v2)
    olds = []
    for j in range(3):
        e = pl.lib.create([key(20 + j)], "image", no_dh2(F.analyze(I.sticker_variant_png(7 + j, 1))))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_variant_png(7 + j, 1))
        pl.lib.set_file(e, f"{e}.png")
        olds.append(e)
    legacy = pl.lib.create([key(30)], "image", no_dh2(i1))
    (pl.img_dir / f"{legacy}.png").write_bytes(v1)
    pl.lib.set_file(legacy, f"{legacy}.png")
    broken = pl.lib.create([key(31)], "image", no_dh2(F.analyze(I.sticker_variant_png(13, 1))))
    pl.lib.set_file(broken, f"{broken}.png")  # 文件不在盘上
    check(set(pl.lib.dh2_todo()) == set(olds + [legacy, broken]), "后台补算的名单：存着原图、还没有 dh2 的", pl.lib.dh2_todo())
    rev0 = pl.lib.rev
    n1 = await pl.backfill_dh2(n=2)
    check(n1 == 2 and len(pl.lib.dh2_todo(skip=pl._dh2_skip)) == 3, "一批最多 n 张（这里 2）：补了 2 张", n1)
    n2 = await pl.backfill_dh2()
    check(n2 == 2 and broken in pl._dh2_skip and pl.lib.dh2_todo(skip=pl._dh2_skip) == [],
          "下一批补完剩下的；原图读不了的那张记下来，这次运行不再每轮去读", (n2, pl._dh2_skip))
    want = F.dh2_of(v1)
    check(pl.lib.items[legacy]["dh2"] == want, "补出来的就是按原图算的那个", pl.lib.items[legacy]["dh2"][:20])
    got, why = pl.lib.near_detail(i2["dh"], i2)
    check(got is None and "配字区不一样" in why, "补完以后：同一张底图换了字的那张不再合进老条目", why)
    fc = F.analyze(I.recompress(v1, size=200))
    check(pl.lib.near(fc["dh"], fc) == legacy, "压缩过的同一张照样合进老条目")
    check(pl.lib.rev == rev0, "补指纹不是词条内容：不让索引重建", (rev0, pl.lib.rev))

    e3 = pl.lib.create([key(40)], "image", no_dh2(F.analyze(I.sticker_variant_png(11, 1))))
    ok = await pl.store(e3, I.sticker_variant_png(11, 1))
    check(ok and pl.lib.items[e3]["dh2"] == F.dh2_of(I.sticker_variant_png(11, 1)), "存图的时候：这条还没有 dh2 → 拿这份原图补上", pl.lib.items[e3].get("dh2", "")[:20])
    keep = pl.lib.items[e3]["dh2"]
    check(not pl.lib.set_dh2(e3, F.dh2_of(I.recompress(I.sticker_variant_png(11, 1), quality=30))) and pl.lib.items[e3]["dh2"] == keep,
          "已经有了就不换（合并的基准别跟着压缩过的那份漂）")

    print("\n[7 收图走一遍：先来的一句字、后来换了字的、再来一份压缩过的]")
    seg = lambda name, url: {"type": "image", "data": {"file": name, "sub_type": 1, "url": url}}  # noqa: E731
    imgs = {"http://127.0.0.1:9/a.png": I.sticker_variant_png(12, 1), "http://127.0.0.1:9/b.png": I.sticker_variant_png(12, 2),
            "http://127.0.0.1:9/c.jpg": I.recompress(I.sticker_variant_png(12, 1), size=200, quality=55)}

    async def fake_fetch(ref):
        await asyncio.sleep(0)
        return imgs.get(ref)

    pl.collect.fetch = fake_fetch
    names = ["A" * 31 + "1.png", "B" * 31 + "2.png", "C" * 31 + "3.jpg"]
    for i, (name, url) in enumerate(zip(names, imgs)):
        await pl.on_group(stub.FakeEvent("7001", f"1000{i + 1}", "", segs=[seg(name, url)], mid=300 + i))
        while pl._tasks:
            await asyncio.gather(*list(pl._tasks), return_exceptions=True)
    ea, eb, ec = (pl.lib.by_key("f:" + nm) for nm in names)
    check(ea and eb and ea != eb, "换了字的那张：新建了一条（不跟第一句字的合并）", (ea, eb))
    check(ec == ea and pl.lib.people(ea) == 2 and pl.lib.people(eb) == 1, "压缩过的那份：合进第一句字那条（2 个人）；换了字的那条自己 1 个人", (ec, pl.lib.people(ea), pl.lib.people(eb)))
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(Path(td)))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
