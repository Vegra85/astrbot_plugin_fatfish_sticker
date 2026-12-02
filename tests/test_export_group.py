#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出按意思归类（sticker-23，批次 7）的单测：python tests/test_export_group.py [插件目录 默认上一层]
不用装 AstrBot（插件那几项走 tests/astrbot_stub.py 的假包）；要 Pillow（造样图）。
- 默认（mode = each）照旧一张一个分类（单测 [9]、e2e I 不变）
- mode = group：用口语归一表把每张归进 30 个以内的分类，分类描述取这一类里最常见的 2~3 条意思（过 scrub）
- 同时导出两次：临时文件不撞（哪怕给的是同一个路径）；插件里落盘的文件名带时间戳，给用户下载的文件名不变
- 两种导出都用批次 5 那份自写的校验（tests/test_pack_validate.py 里照表情包管理器 5.5 的规则写的 validate_zip）验一遍
号码只用编的；名字用编的。
"""

import asyncio
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import export as X  # noqa: E402
from core import search as S  # noqa: E402
from core.lib import Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


def pack_rules():
    """批次 5 那份照表情包管理器规则自己写的校验（validate_zip 等）：只拿 test_pack_validate.py 开头定义函数的那一段来跑，
    不跑它后面的检查（那边单独跑）"""
    p = Path(__file__).resolve().parent / "test_pack_validate.py"
    src = p.read_text(encoding="utf-8")
    head = src.split('\nprint("[1 ', 1)[0]
    ns = {"__file__": str(p), "__name__": "pack_rules"}
    exec(compile(head, str(p), "exec"), ns)  # noqa: S102 —— 自己仓库里的测试代码
    return ns


R = pack_rules()
N9 = "8" * 9  # 像号码的长数字（拼出来的：源码里不写 6 位以上的数字）


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stock(imgs, rows):
    """rows：[(名字, 意思)] → lib 里的条目（存了图、能发）"""
    lib = Library(min_people=1)
    out = []
    for i, (name, mean) in enumerate(rows):
        e = lib.create([f"f:{'K' * 26}{i:05d}.png"], "image", {"md5": f"{i:05d}".rjust(32, "e"), "dh": ""})
        lib.set_file(e, e + ".png")
        lib.set_learned(e, learned(name, mean), "model")
        (imgs / f"{e}.png").write_bytes(I.sticker_png(i % 40, size=64))
        out.append(lib.items[e])
    return out


def validate(path):
    try:
        man, cats, files, transfer = R["validate_zip"](Path(path).read_bytes())
        return man, cats, files, transfer, ""
    except R["Bad"] as e:
        return {}, {}, {}, None, str(e)


# ═════════════════════════════════════════════════════════════════════════
print("[1 归到哪一组（口语归一表）]")
cases = [
    (("摸鱼猫", "偷懒摸鱼"), "摸鱼"),
    (("笑死我了", "太好笑了"), "笑死"),
    (("无语猫", "无语，服了"), "无语"),
    (("委屈狗", "委屈想哭"), "委屈"),
    (("下班猫", "终于解放了"), X.OTHER),
]
for (name, mean), want in cases:
    got = X.group_of({"learned": learned(name, mean)})
    check(got == want, f"「{name}」「{mean}」→ {want}", got)
check(X.group_of({"learned": learned("", ""), "mface": "开心"}) == "开心", "商城表情的名字也算（跟打分索引同一套权重）")
check(len(S.NORM_GROUPS) > X.GROUP_MAX - 1 and X.GROUP_MAX == 30, f"归一表一共 {len(S.NORM_GROUPS)} 组（比 30 多：超了要并组）")

# ═════════════════════════════════════════════════════════════════════════
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    imgs = tmp / "stickers"
    imgs.mkdir()
    print("\n[2 默认（each）：一张一个分类，跟以前一样]")
    ents = stock(imgs, [("摸鱼猫", "偷懒"), ("摸鱼狗", "偷懒"), ("划水鱼", "摸鱼"), ("开心狗", "开心"), ("下班猫", "终于解放了")])
    got = X.build(ents, imgs, tmp / "each.zip")
    man, cats, files, _t, err = validate(tmp / "each.zip")
    check(not err and got["mode"] == "each" and got["n"] == 5 and len(cats) == 5 and all(len(v) == 1 for v in files.values()),
          "不给 mode：一张一个分类（5 张 → 5 个分类），按批次 5 的校验全过", (err, got["n"], files))
    check(X.build(ents, imgs, tmp / "bad.zip", mode="随便写")["mode"] == "each", "认不出的 mode：按一张一个分类")

    print("\n[3 group：按意思归成 30 类以内，分类描述 = 这一类里最常见的几条意思]")
    rows = [("摸鱼猫", "偷懒"), ("摸鱼狗", "偷懒"), ("划水鱼", "摸鱼"), ("躺平猫", "不想上班"), ("摆烂狗", "开摆"),
            ("开心狗", "开心"), ("好耶", "高兴"), ("下班猫", "终于解放了"), ("客服猫", f"加群 {N9} 一起斗图")]
    ents = stock(imgs, rows)
    got = X.build(ents, imgs, tmp / "group.zip", scrub=lambda s: re.sub(r"\d{5,}", "[号]", str(s)), mode="group")
    man, cats, files, _t, err = validate(tmp / "group.zip")
    check(not err and got["mode"] == "group" and got["n"] == 9, "按意思归类的包：按批次 5 的校验全过（memes/<分类>/ 下多张图也认）", err)
    check(set(cats) == {"摸鱼", "开心", X.OTHER} and len(files["摸鱼"]) == 5 and len(files["开心"]) == 2 and len(files[X.OTHER]) == 2,
          "9 张 → 3 个分类：摸鱼（5 张）、开心（2 张）、其他（2 张）", {k: len(v) for k, v in files.items()})
    check(cats["摸鱼"] == "偷懒；摸鱼；不想上班", "分类描述：这一类里最常见的几条意思（「偷懒」两张排第一，其余按先后，最多 3 条）", cats["摸鱼"])
    check(N9 not in json.dumps(cats, ensure_ascii=False) and "[号]" in cats[X.OTHER], "描述过 scrub（长数字打掉）", cats[X.OTHER])
    with zipfile.ZipFile(tmp / "group.zip") as z:
        md = json.loads(z.read("memes_data.json"))
        tr = json.loads(z.read("meme_pack_export.json"))
        names = z.namelist()
    check(md == cats and tr["features"]["semantic_metadata"] is False and "semantic_metadata.json" not in names,
          "memes_data.json 跟 manifest 一致；不写 semantic_metadata.json（没在真的 meme_manager 里验证过）", names)
    check("按意思归成 3 类" in man.get("description", ""), "包的说明写着是按意思归的", man.get("description"))

    print("\n[4 超过 30 组：最小的几组并进「其他」]")
    rows = [(g[0] + "图", g[1]) for g in S.NORM_GROUPS] + [("下班猫", "终于解放了")]
    pre = {X.group_of({"learned": learned(n, m)}) for n, m in rows}
    check(len(pre) == len(S.NORM_GROUPS) + 1, f"（每组造一张：{len(pre)} 个不同的组 + 其他）", sorted(pre))
    big = stock(imgs, rows)
    got = X.build(big, imgs, tmp / "cap.zip", mode="group")
    man, cats, files, _t, err = validate(tmp / "cap.zip")
    check(not err and len(cats) == X.GROUP_MAX == 30 and X.OTHER in cats and sum(len(v) for v in files.values()) == len(rows),
          f"{len(rows)} 张、{len(pre)} 组 → 正好 30 个分类（多的并进「其他」），一张都没丢", (err, len(cats)))
    check(list(cats)[-1] == X.OTHER and [k for k in cats if k != X.OTHER] == [g[0] for g in S.NORM_GROUPS][:29],
          "分类按归一表的先后排、「其他」在最后（一样大的组留表里靠前的）", list(cats))

    print("\n[5 同时导出两次：临时文件不撞]")

    async def twice(out):
        return await asyncio.gather(
            asyncio.to_thread(X.build, ents, imgs, out), asyncio.to_thread(X.build, ents, imgs, out, mode="group")
        )

    a, b = asyncio.run(twice(tmp / "same.zip"))
    _m, cats2, _f, _t, err = validate(tmp / "same.zip")
    check(a["n"] == b["n"] == 9 and not err and not list(tmp.glob("same.zip*.tmp")),
          "两次同时往同一个路径写：都写成了，最后留下的是一份完整的包，没有残留的 .tmp", (err, list(tmp.glob("*.tmp"))))
    check(re.fullmatch(r"[a-z]{8}", X.uniq()) and X.uniq() != X.uniq(), "临时文件名的后缀是随机小写字母（不带数字）")


# ═════════════════════════════════════════════════════════════════════════
async def part_plugin(tmp):
    print("\n[6 插件：两个导出按钮、文件名带时间戳、超过 60 张提示]")
    pl, _m = stub.plugin(tmp, config={})
    pl._closed = True
    rows = [(f"猫{i}", "偷懒" if i % 2 else "开心") for i in range(X.EACH_WARN + 1)]
    for i, (name, mean) in enumerate(rows):
        e = pl.lib.create([f"f:{'Q' * 26}{i:05d}.png"], "image", {"md5": f"{i:05d}".rjust(32, "d"), "dh": ""})
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 40, size=64))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(name, mean), "model")
    exp = pl.data_dir / "exports"
    exp.mkdir(parents=True, exist_ok=True)
    old = time.time() - 3600
    for i in range(7):
        p = exp / f"fatfish_sticker_meme_pack-old-{X.uniq(4)}.zip"
        p.write_bytes(b"x")
        os.utime(p, (old + i, old + i))
    legacy = exp / "fatfish_sticker_meme_pack.zip"  # 以前固定名字的那份
    legacy.write_bytes(b"x")
    os.utime(legacy, (old - 10, old - 10))
    (p1, m1), (p2, m2) = await asyncio.gather(pl.panel.export_now("each"), pl.panel.export_now("group"))
    check(p1 and p2 and p1 != p2 and p1.is_file() and p2.is_file(), "两个人同时导出：落盘的是两个文件（不撞车）", (p1, p2))
    check(all(re.fullmatch(r"fatfish_sticker_meme_pack-\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-[a-z]{4}\.zip", p.name) for p in (p1, p2)),
          "落盘的文件名带时间戳 + 随机后缀（没有 5 位以上的连续数字）", (p1.name, p2.name))
    e1, e2 = validate(p1)[4], validate(p2)[4]
    check(not e1 and not e2, "两份都按批次 5 的校验全过", (e1, e2))
    check(f"超过 {X.EACH_WARN} 张" in m1 and "按意思归类" in m1, "一张一个分类超过 60 张：提示会撑大 meme_manager 每轮的提示、建议按意思归类", m1)
    check("按意思归成" in m2 and "类" in m2, "按意思归类：说归成了几类", m2)
    left = sorted(x.name for x in exp.glob("fatfish_sticker_meme_pack*"))
    check(len(left) == 5 and p1.name in left and p2.name in left and legacy.name not in left, "exports/ 里只留最近 5 份（老的、以前固定名字的那份清掉了）", left)
    _p, m3 = await pl.panel.export_now("乱写")
    check("一张一个分类" in m3, "认不出的写法：按一张一个分类", m3)
    snap = pl.panel.snapshot()
    check(snap["config"]["export_warn"] == X.EACH_WARN, "面板 config 里带着 60（超过时页面上提示）")
    html = (D / "views" / "panel" / "index.html").read_text(encoding="utf-8")
    check('data-sk-export="group"' in html and 'data-sk-export="each"' in html and "按意思归类（图多时推荐）" in html and "一张一个分类" in html
          and "{ mode: mode }" in html, "面板页（v0.3.0 的「表情包库」页签）：两个按钮（一张一个分类 / 按意思归类），下载时带 mode")
    check('["pending", "", "待审"' in html and "data-sk-packs" in html, "面板页：「待审」筛选、「导入」那一块")
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_plugin(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
