#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出给表情包管理器（meme_manager）的包，按它的校验规则验一遍（sticker-18）：python tests/test_pack_validate.py [插件目录 默认上一层]
不 import、不执行它的代码：照着表情包管理器 5.5 的 backend/packs/protocol.py（validate_pack_id / validate_transfer_manifest /
validate_pack_manifest / validate_pack_directory）和 backend/packs/storage.py 导入 zip 时的检查（安全解压、找 manifest 根目录、
JSON 大小上限、不收可执行脚本）读懂规则，在这里自己写一份 validate_*；先用几个故意做坏的包证明这份校验真的会报错，再验 X.build 导出的包。
不用装 AstrBot；要 Pillow（造样图）。
"""

import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import export as X  # noqa: E402
from core.lib import Library  # noqa: E402

import fakeimg as I  # noqa: E402

RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


# ═════════════════ 照表情包管理器 5.5 的规则写的校验（不是它的代码）═════════════════
# 校验本身挪进了 tests/mm_rules.py（e2e 拿真 AstrBot 面板导出的包也用这一份），规则一个字没改
from mm_rules import (  # noqa: E402
    TRANSFER_FILE,
    TRANSFER_FORMAT,
    Bad,
    make_zip,
    must_fail,
    validate_pack_id,
    validate_transfer,
    validate_zip,
)


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


# ═════════════════════════════════════════════════════════════════════════
print("[1 先证明这份校验会报错（故意做坏的包）]")
png = I.sticker_png(3)
good_man = {"id": "fatfish-sticker-export", "name": "导出", "version": "1.0.0", "categories": {"摸鱼猫": {"description": "偷懒"}}}
good_tr = {"format": TRANSFER_FORMAT, "format_version": 2, "export_mode": "share", "features": {"semantic_metadata": False, "vectors": False}}
base = {"manifest.json": good_man, TRANSFER_FILE: good_tr, "memes/摸鱼猫/a.png": png}
check(validate_zip(make_zip(base))[1] == {"摸鱼猫": "偷懒"}, "做对的包：过")
for why, change, word in [
    ("id 有大写", {"manifest.json": dict(good_man, id="Fatfish")}, "id"),
    ("id 只有一个字", {"manifest.json": dict(good_man, id="f")}, "长度"),
    ("id 以点结尾", {"manifest.json": dict(good_man, id="fatfish.")}, "点结尾"),
    ("id 有中文", {"manifest.json": dict(good_man, id="表情包")}, "字符"),
    ("没有 version", {"manifest.json": {k: v for k, v in good_man.items() if k != "version"}}, "version"),
    ("没有 name", {"manifest.json": dict(good_man, name="  ")}, "name"),
    ("分类是空的", {"manifest.json": dict(good_man, categories={})}, "categories"),
    ("分类名带斜杠", {"manifest.json": dict(good_man, categories={"a/b": {"description": "x"}})}, "不合法"),
    ("format 不对", {TRANSFER_FILE: dict(good_tr, format="other")}, "format"),
    ("format_version 太新", {TRANSFER_FILE: dict(good_tr, format_version=3)}, "不支持"),
    ("export_mode 不认", {TRANSFER_FILE: dict(good_tr, export_mode="sync")}, "export_mode"),
    ("features 不是对象", {TRANSFER_FILE: dict(good_tr, features=[1])}, "features"),
]:
    ok, msg = must_fail(make_zip({**base, **change}), word)
    check(ok, f"{why}：报错", msg)
for why, files, word in [
    ("图直接放在 memes/ 下", {"manifest.json": good_man, "memes/a.png": png}, "memes/<分类>/<图>"),
    ("分类目录跟 manifest 对不上", {"manifest.json": good_man, "memes/狗头/a.png": png}, "对不上"),
    ("不是图片", {"manifest.json": good_man, "memes/摸鱼猫/a.txt": b"x"}, "图片格式"),
    ("带了脚本", {"manifest.json": good_man, "memes/摸鱼猫/a.png": png, "run.sh": b"echo"}, "脚本"),
    ("路径里有 ..", {"manifest.json": good_man, "memes/摸鱼猫/../../a.png": png}, "非法路径"),
    ("两个 manifest 根", {"manifest.json": good_man, "x/manifest.json": good_man, "memes/摸鱼猫/a.png": png}, "正好一个"),
    ("没有 memes", {"manifest.json": good_man}, "memes"),
]:
    ok, msg = must_fail(make_zip(files), word)
    check(ok, f"{why}：报错", msg)

# ═════════════════════════════════════════════════════════════════════════
print("\n[2 X.build 导出的包：按它的规则全过]")


def lib_with(rows):
    lib = Library(min_people=1)
    ids = []
    for key, L in rows:
        e = lib.create([key], "image", {"md5": key[-1].lower() * 32})
        lib.set_file(e, e + ".png")
        lib.set_learned(e, L, "model")
        ids.append(e)
    return lib, ids


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    imgs = tmp / "stickers"
    imgs.mkdir()
    lib, ids = lib_with([
        ("f:" + "A" * 20 + ".png", learned("摸鱼猫", "表示自己在偷懒", "上班累的时候")),
        ("f:" + "B" * 20 + ".png", learned("摸鱼猫", "也是偷懒")),
        ("f:" + "C" * 20 + ".png", learned("狗头[保命]/&&（笑）", "开玩笑别当真")),
        ("f:" + "D" * 20 + ".png", learned("..", "")),
        ("f:" + "E" * 20 + ".png", learned("", "没有名字的那张")),
        ("f:" + "F" * 20 + ".png", learned("群 12345 专用", "号码 67890 不能进导出")),
    ])
    for i, eid in enumerate(ids):
        (imgs / f"{eid}.png").write_bytes(I.sticker_png(20 + i))
    got = X.build([lib.items[k] for k in ids], imgs, tmp / "out.zip", "1.0.0")
    raw = (tmp / "out.zip").read_bytes()
    try:
        man, cats, files, transfer = validate_zip(raw)
        err = ""
    except Bad as e:
        man, cats, files, transfer, err = {}, {}, {}, None, str(e)
    check(not err, "导出的 zip 按它的规则全过（安全路径、manifest 根、id、必填项、分类名、memes/<分类>/ 结构、导出说明）", err)
    check(validate_pack_id(man.get("id")) == man.get("id") and re.fullmatch(r"[a-z0-9._-]{2,64}", man.get("id", "")), "id：小写字母数字点横线、2~64 个字", man.get("id"))
    check(all(str(man.get(k) or "").strip() for k in ("id", "name", "version")), "manifest 必填的 id / name / version 都有")
    check(got["n"] == 6 and len(cats) == 6 and all(len(v) == 1 for v in files.values()), "默认一张一个分类：6 张 → 6 个分类、每个分类一张图", (got["n"], files))
    check(all(cats[k] for k in cats), "每个分类都有自己的描述（它那边空描述会变成「请添加描述」）", cats)
    check(all(not re.search(r"[&\[\]()（）/\\:：]", k) and k not in (".", "..") for k in cats), "分类名去掉了它当标记用的符号和路径符号", list(cats))
    check(transfer is not None and transfer["format"] == TRANSFER_FORMAT and validate_transfer(transfer) == 2
          and transfer.get("export_mode") == "share" and isinstance(transfer.get("features"), dict),
          "meme_pack_export.json：format = astrbot-meme-pack、format_version = 2、export_mode = share、features 是对象", transfer)
    md = json.loads(zipfile.ZipFile(io.BytesIO(raw)).read("memes_data.json"))
    check(md == cats, "旧版的 memes_data.json（分类 → 描述）跟 manifest 一致", md)
    X.build([lib.items[k] for k in ids], imgs, tmp / "scrub.zip", "1.0.0", lambda s: re.sub(r"\d{5,}", "[号]", str(s)))
    raw2 = (tmp / "scrub.zip").read_bytes()
    try:
        _man2, cats2, _f2, _t2 = validate_zip(raw2)
        err2 = ""
    except Bad as e:
        cats2, err2 = {}, str(e)
    check(not err2 and not re.search(r"\d{5,}", json.dumps(cats2, ensure_ascii=False)), "插件里打码导出（scrub）的包：照样全过，里面没有 5 位以上的数字", (err2, cats2))
    check(X.build([], imgs, tmp / "none.zip")["n"] == 0 and not (tmp / "none.zip").exists(), "一张能发的都没有：不写文件（不会导出一个它不收的空包）")

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
