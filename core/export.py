# -*- coding: utf-8 -*-
"""导出成「表情包管理器」（meme_manager，MIT）能导入的包（zip）

它的包很简单：manifest.json（id / name / version / categories{分类: {description}}）+ memes/<分类>/<图>，
旧版还认 memes_data.json（分类 → 描述）；新版导出多一个 meme_pack_export.json（format: astrbot-meme-pack）。
我们一张表情包一个分类：分类名 = 名字，描述 = 意思 + 一般用来 —— 在它那边模型写「&&名字&&」就发这一张。
分类名去掉它当标记用的符号（& [ ] ( ) :）和路径不允许的符号。格式照它 5.3.x 的 backend/packs 写的。
"""

import json
import re
import zipfile
from pathlib import Path

PACK_FORMAT = "astrbot-meme-pack"
PACK_ID = "fatfish-sticker-export"
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
_BAD = re.compile(r"[\\/:：*?？\"<>|&\[\]［］【】()（）\x00-\x1f\s]")


def cat_name(name, used):
    s = _BAD.sub("", str(name or "")).strip(".")[:24] or "表情包"
    base, i = s, 2
    while s in used:
        s = f"{base}{i}"
        i += 1
    used.add(s)
    return s


def build(entries, files_dir, out_path, version="1.0.0"):
    """entries：能发的词条（lib 里的 dict，带 file / learned）→ 写 zip 到 out_path；→ {"n": 几张, "categories": {...}}；一张都没有 → n = 0、不写文件"""
    files_dir, out_path = Path(files_dir), Path(out_path)
    picked = []
    used = set()
    for e in entries:
        L = e.get("learned") or {}
        src = files_dir / str(e.get("file") or "")
        if not e.get("file") or not src.is_file() or src.suffix.lower() not in IMG_EXT:
            continue
        cat = cat_name(L.get("name") or e.get("mface") or e.get("id"), used)
        desc = "；".join(
            x for x in (L.get("meaning") or "", ("一般用来：" + L["usage"]) if L.get("usage") else "") if x
        )[:120] or cat
        picked.append((cat, desc, src, f"{e.get('id')}{src.suffix.lower()}"))
    if not picked:
        return {"n": 0, "categories": {}}
    cats = {cat: {"description": desc} for cat, desc, _s, _n in picked}
    manifest = {
        "schema_version": 1,
        "id": PACK_ID,
        "name": "鱼力max · 表情包懂你导出",
        "version": str(version or "1.0.0"),
        "description": "群里真人常用、认过意思的表情包（一张一个分类，分类描述 = 意思和一般什么时候发）",
        "categories": cats,
    }
    transfer = {
        "format": PACK_FORMAT,
        "format_version": 2,
        "export_mode": "share",
        "features": {"semantic_metadata": False, "vectors": False},
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for cat, _desc, src, name in picked:
            z.write(src, f"memes/{cat}/{name}")
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr(
            "memes_data.json",
            json.dumps({k: v["description"] for k, v in cats.items()}, ensure_ascii=False, indent=2),
        )
        z.writestr("meme_pack_export.json", json.dumps(transfer, ensure_ascii=False, indent=2))
    tmp.replace(out_path)
    return {"n": len(picked), "categories": cats}
