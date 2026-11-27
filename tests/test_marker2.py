#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""标记的近似写法（sticker-19）的单测：python tests/test_marker2.py [插件目录 默认上一层]
不用装 AstrBot（只看 core/marker.py）。
- 给了 3 张候选、loose=True：「［表情包：１］」「[表情包 1]」「（表情包：1）」「【表情包：2】」都认；转成半角以后超出范围的不认、原样留着
- 没给候选（n=0）：loose=True 也只认严格写法
- test_sticker [4] 的 KEEP 表里另外 13 种写法：loose 模式下也逐个原样不动
- 默认参数（loose=False）：跟老单测一模一样（[4] 的每一条都照抄过来再查一遍）
"""

import sys
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))

from core import marker as M  # noqa: E402

RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


PH = lambda i: M.PH_L + str(i) + M.PH_R  # noqa: E731

# test_sticker [4] 的 KEEP 表（照抄）：严格模式下 16 种全部原样
KEEP = [
    "[表情:微笑]", "[贴图]", "【表情包】今天也要开心", "[表情包]", "[表情包:狗头]", "[表情:2]", "[贴图:3]", "（表情包：1）",
    "[[表情包:1]]", "［表情包：１］", "[表情包 1]", "[表情包:1号]", "哈哈[表情]", "看[图片]", "&&happy&&", "我[笑]了",
]
NOW_OURS = ["（表情包：1）", "［表情包：１］", "[表情包 1]"]  # 给过候选时这三种算我们的了
OTHERS = [k for k in KEEP if k not in NOW_OURS]

# ═════════════════════════════════════════════════════════════════════════
print("[1 给了 3 张候选：近似写法都认]")
for text, want in [
    ("［表情包：１］", 1),
    ("[表情包 1]", 1),
    ("（表情包：1）", 1),
    ("【表情包：2】", 2),
    ("(表情包:3)", 3),
    ("[ 表情包 ： 2 ]", 2),
    ("［表情包：３］", 3),
    ("[表情包：1）", 1),
]:
    out, picks = M.resolve(text, 3, loose=True)
    check(picks == [want] and M.split(out) == [1], f"「{text}」→ 第 {want} 张", (out, picks))
out, picks = M.resolve("我也想摸鱼（表情包：2）", 3, loose=True)
check(picks == [2] and M.split(out) == ["我也想摸鱼", 1], "前面有话：话照留，标记换成占位符", (out, picks))
out, picks = M.resolve("好的［表情包：１］[表情包:2]", 3, loose=True)
check(picks == [1] and out.count(M.PH_L) == 1 and "表情包" not in out, "近似写法在前、严格写法在后：只发第一张，第二个去掉", (out, picks))
check(M.has_marker("（表情包：1）", loose=True, n=3) and M.strip_all("好（表情包：1）的", loose=True, n=3) == "好的", "has_marker / strip_all 也认（编号在范围里）")

print("\n[2 转成半角以后超出范围的：不是我们的，原样留着]")
for text in ["（表情包：4）", "［表情包：９］", "[表情包 0]", "【表情包：12】", "（表情包：５）哈哈"]:
    same = M.resolve(text, 3, loose=True) == (text, []) and not M.has_marker(text, loose=True, n=3) and M.strip_all(text, loose=True, n=3) == text
    check(same, f"「{text}」原样（3 张候选里没有这个编号）", (M.resolve(text, 3, loose=True), M.strip_all(text, loose=True, n=3)))
out, picks = M.resolve("前面 [表情包:7] 后面", 3, loose=True)
check(picks == [] and out == "前面 后面", "严格写法超出范围的照旧去掉（跟以前一样）", (out, picks))
out, picks = M.resolve("（表情包：9）好的[表情包:1]", 3, loose=True)
check(picks == [1] and out.startswith("（表情包：9）好的"), "超出范围的近似写法留着，后面严格写法的照常认", (out, picks))

print("\n[3 没给候选（n=0）：loose 也只认严格写法]")
for text in NOW_OURS + ["【表情包：2】"]:
    same = M.resolve(text, 0, loose=True) == (text, []) and not M.has_marker(text, loose=True, n=0) and M.strip_all(text, loose=True, n=0) == text
    check(same, f"没给候选：「{text}」原样", M.resolve(text, 0, loose=True))
check(M.resolve("我也想摸鱼[表情包:1]", 0, loose=True) == ("我也想摸鱼", []), "没给候选：严格写法照旧只是去掉、不发图")
check(M.strip_all("好的[表情包:1]（表情包：1）", loose=True, n=0) == "好的（表情包：1）", "没给候选的 strip_all：只去严格写法")

print("\n[4 KEEP 表里另外 13 种写法：loose 模式下也逐个原样不动]")
check(len(OTHERS) == 13, f"另外 {len(OTHERS)} 种（16 种去掉现在算我们的那 3 种）", OTHERS)
for keep in OTHERS:
    same = all(M.resolve(keep, n, loose=True) == (keep, []) for n in (0, 3)) and not M.has_marker(keep, loose=True, n=3) and M.strip_all(keep, loose=True, n=3) == keep
    check(same, f"loose：「{keep}」原样不动（给没给候选都一样）", [M.resolve(keep, n, loose=True) for n in (0, 3)])
for extra in ["（（表情包：1））", "［［表情包：１］］", "【【表情包：2】】", "[表情包:1]]", "（表情包：1）)", "表情包1", "[表情包:１号]", "[表情包: 狗头 ]"]:
    same = M.resolve(extra, 3, loose=True) == (extra, []) and M.strip_all(extra, loose=True, n=3) == extra
    check(same, f"loose：「{extra}」原样（双层括号 / 没括号 / 数字后面还有字）", M.resolve(extra, 3, loose=True))

print("\n[5 默认参数（loose=False）：跟老单测一模一样]")
for text, want, parts in [
    ("我也想摸鱼[表情包:1]", [1], ["我也想摸鱼", 1]),
    ("[表情包：2]", [2], [1]),
    ("[表情包:3]好吧", [3], [1, "好吧"]),
    ("a [表情包:1] b", [1], ["a", 1, "b"]),
]:
    out, picks = M.resolve(text, 3)
    check(picks == want and M.split(out) == parts, f"默认：「{text}」→ 第 {want} 张", (out, picks))
for keep in KEEP:
    same = all(M.resolve(keep, n) == (keep, []) for n in (0, 3)) and not M.has_marker(keep) and M.strip_all(keep) == keep
    check(same, f"默认：「{keep}」原样不动（16 种全部）", [M.resolve(keep, n) for n in (0, 3)])
check(M.resolve("我也想摸鱼[表情包:1]", 0) == ("我也想摸鱼", []) and M.resolve("[表情包:1]", 0) == ("", []), "默认：没给候选只是去掉")
out, picks = M.resolve("[表情包:1][表情包:2]", 3)
check(picks == [1] and out.count(M.PH_L) == 1, "默认：写了两张只发第一张", (out, picks))
check(M.strip_all("好的 [表情包:1] " + PH(1) + " 嗯") == "好的 嗯", "默认：兜底的 strip_all 照旧")
check(M.resolve("（表情包：1）", 3) == ("（表情包：1）", []) and not M.has_marker("［表情包：１］") and M.strip_all("[表情包 1]") == "[表情包 1]",
      "默认（loose=False）就算给了候选也不认近似写法：老调用点一个都不变")

print("\n[6 全角数字、流式要用的前缀判断]")
check(M.num("１２") == 12 and M.num("7") == 7 and M.num("０３") == 3, "全角数字转成半角再比")
for pre in ["[", "[表", "[表情包", "[表情包:", "[表情包:1", "[表情包:12", "[表情包:1]"]:
    check(M.PRE_STRICT.fullmatch(pre) is not None, f"「{pre}」还可能是严格写法（流式扣着）")
for pre in ["[表情包:123", "[表情包 ", "[表情包：狗", "[[", "[表情包:1]]"]:
    check(M.PRE_STRICT.fullmatch(pre) is None, f"「{pre}」不可能是严格写法了")
for pre in ["（", "（表", "（表情包", "（表情包：", "（表情包：１", "（表情包：１）", "[表情包 1", "【 表情包 ： 2 】"]:
    check(M.PRE_LOOSE.fullmatch(pre) is not None, f"「{pre}」还可能是近似写法")
for pre in ["（笑", "（表情包：狗", "（表情包：123", "（   表情包", "（表情包：1号"]:
    check(M.PRE_LOOSE.fullmatch(pre) is None, f"「{pre}」不可能是近似写法了")
check(len("[表情包:12]") == M.MAX_STRICT and len("（  表情包  ：  12  ）") == M.MAX_LOOSE, "MAX_STRICT / MAX_LOOSE 就是最长的那种写法有几个字")

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
