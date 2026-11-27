# -*- coding: utf-8 -*-
"""导出成「表情包管理器」（meme_manager，MIT）能导入的包（zip）

它的包很简单：manifest.json（id / name / version / categories{分类: {description}}）+ memes/<分类>/<图>，
旧版还认 memes_data.json（分类 → 描述）；新版导出多一个 meme_pack_export.json（format: astrbot-meme-pack）。
两种分法（mode）：
- each（默认，跟以前一样）：一张表情包一个分类，分类名 = 名字，描述 = 意思 + 一般用来 —— 在它那边模型写「&&名字&&」就发这一张。
  它每轮都把所有有图的分类连同描述拼进提示（开着 send_meme 还要再拼一份），图一多（EACH_WARN 张以上）每轮就多带几百条分类。
- group（批次 7，sticker-23；图多时推荐）：用口语归一表（search.NORM_GROUPS，sticker-05 那张）把每张归到一组情绪里，
  组的第一个词当分类名（「开心」「无语」「摸鱼」…），对不上的进「其他」；最多 GROUP_MAX 个分类（多了把最小的几组并进「其他」）。
  分类描述 = 这一类里最常见的 2~3 条意思。在它那边只能按类随机发（它的发图方式定的，我们改不了）。
分类名去掉它当标记用的符号（& [ ] ( ) :）和路径不允许的符号。格式照它的 backend/packs 写的（5.5 的校验规则单测里自己写了一份，
tests/test_pack_validate.py）。不写 semantic_metadata.json（没在真的 meme_manager 里验证过：写错了反而导不进去）。
导出文件一律打码（统一做法一.2）：调用方给 scrub（插件里传 fishkit 的 scrub_digits），分类描述、分类名里 5 位以上的数字都打掉；
不给 = 原样（单测里的老规矩）。
写 zip 先写到同一个目录下带随机后缀的临时文件、写完再换过去：两个人同时导出（哪怕给的是同一个 out_path）也不会写坏同一个文件。
"""

import json
import os
import random
import re
import string
import zipfile
from collections import Counter
from pathlib import Path

from .search import NORM, NORM_GROUPS, grams

PACK_FORMAT = "astrbot-meme-pack"
PACK_ID = "fatfish-sticker-export"
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
_BAD = re.compile(r"[\\/:：*?？\"<>|&\[\]［］【】()（）\x00-\x1f\s]")
MODES = ("each", "group")
GROUP_MAX = 30  # 按意思归类：最多几个分类
EACH_WARN = 60  # 一张一个分类超过这么多张：提示「会撑大它每轮的提示」
OTHER = "其他"  # 归不进任何一组的
DESC_TOP = 3  # 分类描述取这一类里最常见的几条意思
_RND = random.SystemRandom()


def cat_name(name, used):
    s = _BAD.sub("", str(name or "")).strip(".")[:24] or "表情包"
    base, i = s, 2
    while s in used:
        s = f"{base}{i}"
        i += 1
    used.add(s)
    return s


def uniq(n=8):
    """一串随机小写字母（临时文件、导出文件名用：不带数字）"""
    return "".join(_RND.choice(string.ascii_lowercase) for _ in range(max(4, int(n))))


def _tokens(e):
    """一张图的词（跟打分索引里「来自词条本身的词」同一套权重：名字 ×3、商城名 ×2、意思 / 一般用来 / 图上的字 ×2、梗 ×1）"""
    L = e.get("learned") or {}
    toks = grams(L.get("name")) * 3 + grams(e.get("mface")) * 2
    for k in ("meaning", "usage", "text"):
        toks += grams(L.get(k)) * 2
    return toks + grams(L.get("meme"))


def group_of(e):
    """一张图归到口语归一表的哪一组 → 组的第一个词（分类名）；一组都对不上 → OTHER。
    一组的分 = 这组里对上的词（几个字的词要它的双字词都在）各自出现了几次加起来；一样高取表里靠前的那组"""
    c = Counter(_tokens(e))
    best, top = None, 0
    for i, (words, _adds) in enumerate(NORM):
        s = sum(min(c[g] for g in gs) for _w, gs in words if gs and all(g in c for g in gs))
        if s > top:
            best, top = i, s
    return NORM_GROUPS[best][0] if best is not None else OTHER


def _desc_each(L):
    return "；".join(x for x in (L.get("meaning") or "", ("一般用来：" + L["usage"]) if L.get("usage") else "") if x)


def _pick(entries, files_dir):
    """能导出的：原图在、是它认的图片格式 → [(词条, 原图路径)]"""
    out = []
    for e in entries:
        src = files_dir / str(e.get("file") or "")
        if e.get("file") and src.is_file() and src.suffix.lower() in IMG_EXT:
            out.append((e, src))
    return out


def _each(picked, sc):
    used, rows = set(), []
    for e, src in picked:
        L = e.get("learned") or {}
        cat = cat_name(sc(str(L.get("name") or e.get("mface") or e.get("id") or "")), used)
        desc = sc(_desc_each(L))[:120] or cat
        rows.append((cat, desc, src, f"{e.get('id')}{src.suffix.lower()}"))
    return rows


def _grouped(picked, sc, cap=GROUP_MAX):
    """按意思归类：→ [(分类, 描述, 原图, zip 里的文件名)]"""
    by = {}
    for e, src in picked:
        by.setdefault(group_of(e), []).append((e, src))
    names = [g for g in by if g != OTHER]
    if len(names) + (1 if OTHER in by else 0) > cap:  # 太多了：最小的几组并进「其他」
        names.sort(key=lambda g: (-len(by[g]), [x[0] for x in NORM_GROUPS].index(g)))
        keep, rest = names[: cap - 1], names[cap - 1 :]
        for g in rest:
            by.setdefault(OTHER, []).extend(by.pop(g))
    order = [x[0] for x in NORM_GROUPS if x[0] in by] + ([OTHER] if OTHER in by else [])
    used, rows = set(), []
    for g in order:
        cat = cat_name(sc(g), used)
        means = Counter()
        for e, _src in by[g]:
            m = re.sub(r"\s+", " ", str((e.get("learned") or {}).get("meaning") or "")).strip()
            if m:
                means[m] += 1
        top = [m for m, _n in means.most_common(DESC_TOP)]
        desc = sc("；".join(top))[:120] or cat
        for e, src in by[g]:
            rows.append((cat, desc, src, f"{e.get('id')}{src.suffix.lower()}"))
    return rows


def build(entries, files_dir, out_path, version="1.0.0", scrub=None, mode="each"):
    """entries：能发的词条（lib 里的 dict，带 file / learned）→ 写 zip 到 out_path；→ {"n": 几张, "categories": {...}, "mode"}；
    一张都没有 → n = 0、不写文件。scrub：打码用的函数（字符串 → 字符串），分类描述和分类名都过它；None = 不打。
    mode：each（默认，一张一个分类）/ group（按意思归类，最多 GROUP_MAX 个分类）；认不出的写法按 each"""
    files_dir, out_path = Path(files_dir), Path(out_path)
    sc = scrub if callable(scrub) else (lambda s: s)
    mode = mode if mode in MODES else "each"
    picked = _pick(entries, files_dir)
    if not picked:
        return {"n": 0, "categories": {}, "mode": mode}
    rows = _grouped(picked, sc) if mode == "group" else _each(picked, sc)
    cats = {}
    for cat, desc, _s, _n in rows:
        cats.setdefault(cat, {"description": desc})
    how = (f"按意思归成 {len(cats)} 类，分类描述 = 这一类里最常见的几条意思" if mode == "group"
           else "一张一个分类，分类描述 = 意思和一般什么时候发")
    manifest = {
        "schema_version": 1,
        "id": PACK_ID,
        "name": "鱼力max · 表情包懂你导出",
        "version": str(version or "1.0.0"),
        "description": f"群里真人常用、认过意思的表情包（{how}）",
        "categories": cats,
    }
    transfer = {
        "format": PACK_FORMAT,
        "format_version": 2,
        "export_mode": "share",
        "features": {"semantic_metadata": False, "vectors": False},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(f"{out_path.name}.{uniq()}.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for cat, _desc, src, name in rows:
                z.write(src, f"memes/{cat}/{name}")
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            z.writestr(
                "memes_data.json",
                json.dumps({k: v["description"] for k, v in cats.items()}, ensure_ascii=False, indent=2),
            )
            z.writestr("meme_pack_export.json", json.dumps(transfer, ensure_ascii=False, indent=2))
        os.replace(tmp, out_path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return {"n": len(rows), "categories": cats, "mode": mode}
