# -*- coding: utf-8 -*-
"""照表情包管理器（meme_manager）5.5 的规则自己写的导入包校验（不是它的代码，不 import、不执行它）。
依据：它的 backend/packs/protocol.py（validate_pack_id / validate_transfer_manifest / validate_pack_manifest /
validate_pack_directory）和 backend/packs/storage.py 导入 zip 时的检查（安全解压、找 manifest 根目录、JSON 大小上限、不收可执行脚本）。
tests/test_pack_validate.py（单测：先用故意做坏的包证明它会报错，再验 core/export 导出的包）和 tests/e2e_*.py（真 AstrBot 面板导出的包）共用。
只用标准库。"""

import io
import json
import re
import string
import zipfile
from pathlib import Path, PurePosixPath

TRANSFER_FORMAT = "astrbot-meme-pack"
TRANSFER_MAX = 2  # 它现在最高认 format_version 2
TRANSFER_FILE = "meme_pack_export.json"
EXPORT_MODES = {"share", "backup"}
ID_CHARS = set(string.ascii_lowercase + string.digits + "._-")  # 小写字母、数字、点、下划线、横线（不在源码里写一长串数字）
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
SCRIPT_EXT = {".exe", ".bat", ".cmd", ".ps1", ".sh"}
JSON_LIMITS = {"manifest.json": 4 << 20, TRANSFER_FILE: 1 << 20, "memes_data.json": 16 << 20}


class Bad(ValueError):
    pass


def need_str(d, key, ctx):
    v = str(d.get(key) or "").strip()
    if not v:
        raise Bad(f"{ctx} 缺少字段 {key}")
    return v


def validate_pack_id(pid, ctx="pack"):
    pid = str(pid or "").strip()
    if not pid:
        raise Bad(f"{ctx} 的 id 不能为空")
    if pid.endswith("."):
        raise Bad(f"{ctx} 的 id 不能以点结尾")
    if not 2 <= len(pid) <= 64:
        raise Bad(f"{ctx} 的 id 长度不对")
    if any(ch not in ID_CHARS for ch in pid):
        raise Bad(f"{ctx} 的 id 有不认的字符")
    return pid


def validate_transfer(d, ctx="导出信息"):
    if not isinstance(d, dict):
        raise Bad(f"{ctx} 必须是对象")
    if str(d.get("format") or "") != TRANSFER_FORMAT:
        raise Bad(f"{ctx}.format 不认")
    try:
        v = int(d.get("format_version", 0) or 0)
    except (TypeError, ValueError):
        raise Bad(f"{ctx}.format_version 不是数")
    if not 1 <= v <= TRANSFER_MAX:
        raise Bad(f"{ctx}.format_version {v} 不支持")
    if str(d.get("export_mode") or "share").strip().lower() not in EXPORT_MODES:
        raise Bad(f"{ctx}.export_mode 不认")
    feats = d.get("features", {})
    if not isinstance(feats, dict):
        raise Bad(f"{ctx}.features 必须是对象")
    return v


def validate_manifest(m, ctx="manifest"):
    if not isinstance(m, dict):
        raise Bad(f"{ctx} 必须是对象")
    validate_pack_id(need_str(m, "id", ctx), ctx)
    need_str(m, "name", ctx)
    need_str(m, "version", ctx)
    cats = m.get("categories")
    if not isinstance(cats, dict) or not cats:
        raise Bad(f"{ctx}.categories 不能为空")
    out = {}
    for name, meta in cats.items():
        name = str(name or "").strip()
        if not name:
            raise Bad(f"{ctx}.categories 有空分类名")
        if name in {".", ".."} or "/" in name or "\\" in name or Path(name).name != name:
            raise Bad(f"{ctx}.categories 分类名不合法：{name}")
        desc = str((meta.get("description") if isinstance(meta, dict) else meta) or "").strip()
        out[name] = desc  # 它对空描述会补「请添加描述」；我们这边要求每个分类都有自己的描述（单测另查）
    if m.get("source") is not None:
        raise Bad(f"{ctx}.source 我们不该带（只有它的社区 GitHub 包才有）")
    return out


def validate_zip(raw):
    """zip 的字节 → (manifest, 分类 → 描述, 分类 → 图片文件名列表, transfer)；不合规 → Bad"""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise Bad("不是 zip")
    names = [i.filename for i in z.infolist()]
    for i in z.infolist():
        p = PurePosixPath(i.filename)
        if p.is_absolute() or ".." in p.parts or "\\" in i.filename or re.match(r"^[A-Za-z]:", i.filename):
            raise Bad(f"非法路径：{i.filename}")
        if p.suffix.lower() in SCRIPT_EXT:
            raise Bad(f"带了可执行脚本：{i.filename}")
        lim = JSON_LIMITS.get(p.name)
        if lim and i.file_size > lim:
            raise Bad(f"{p.name} 太大")
    roots = [n for n in names if PurePosixPath(n).name == "manifest.json" and len(PurePosixPath(n).parts) <= 2]
    if len(roots) != 1:
        raise Bad(f"manifest.json 要正好一个（根目录或下一层）：{roots}")
    base = str(PurePosixPath(roots[0]).parent)
    pre = "" if base in (".", "") else base + "/"
    man = json.loads(z.read(pre + "manifest.json").decode("utf-8-sig"))
    cats = validate_manifest(man, "manifest")
    transfer = None
    if pre + TRANSFER_FILE in names:
        transfer = json.loads(z.read(pre + TRANSFER_FILE).decode("utf-8-sig"))
        validate_transfer(transfer)
    memes = [n for n in names if n.startswith(pre + "memes/") and not n.endswith("/")]
    if not memes:
        raise Bad("没有 memes 目录（或者里面是空的）")
    files = {}
    for n in memes:
        parts = PurePosixPath(n[len(pre):]).parts
        if len(parts) != 3:
            raise Bad(f"图要放在 memes/<分类>/<图> 里：{n}")
        if PurePosixPath(n).suffix.lower() not in IMAGE_EXT:
            raise Bad(f"不是它认的图片格式：{n}")
        files.setdefault(parts[1], []).append(parts[2])
    if set(files) != set(cats):
        raise Bad(f"memes/ 下的分类目录跟 manifest 的分类对不上：{sorted(set(files) ^ set(cats))}")
    return man, cats, files, transfer


def must_fail(raw, word):
    try:
        validate_zip(raw)
    except Bad as e:
        return word in str(e), str(e)
    return False, "没报错"


def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v if isinstance(v, (bytes, str)) else json.dumps(v, ensure_ascii=False))
    return buf.getvalue()


def check_zip(raw):
    """→ (过没过, 那句报错 / '', (manifest, 分类 → 描述, 分类 → 图片, transfer) 或 None)：e2e 用"""
    try:
        got = validate_zip(raw)
    except Bad as e:
        return False, str(e), None
    except Exception as e:  # noqa: BLE001  JSON 坏了这种
        return False, f"{type(e).__name__}: {e}", None
    return True, "", got
