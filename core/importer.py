# -*- coding: utf-8 -*-
"""冷启动导入（sticker-03）：读「表情包管理器」（meme_manager）格式的包。纯函数：不依赖 AstrBot、不下载、不调模型。

v0.2.1 起只读本插件自己数据目录里的 import_packs/<包 id>/（packs_root）：插件市场规则是插件只读写自己的 data/plugin_data/<插件名>/，
表情包管理器也没有给别的插件列包、读图的公开接口，所以不再去读它的目录 —— 用户把它的包文件夹整个复制进 import_packs/ 再导。
包的格式照它 config.py 的 PACKS_DIR、backend/packs/storage.py 读的那几样（只读数据文件，不 import、不执行它的代码）：
  manifest.json      name、categories {分类: {description}}
  memes_data.json    分类 → 描述（它面板里改过的描述存在这，比 manifest 新：两边都有时用它；它填的「请添加描述」当没写）
  memes/<分类>/<图>  图（只看这一层）
规矩：
- 路径：包 id 只能是一层目录名（不能空、不能是 . / ..、不带 / \\ : 和控制字符）；包目录、memes、分类目录、每张图都要
  解析（跟着链接走到底）以后还落在 import_packs 目录 / 这个包里面 —— 指到外面的链接一律不认（算在 outside 里）；
- 一次最多 LIMIT 张（以前从这个包导过的那几张不算数：导完再点一次接着导剩下的）；单张超过 MAX_BYTES 的不收；
  扩展名不是图片的不看；读进来以后还要 imgfeat 认得出是图（文件头 + Pillow 打得开），不然不收；
- 分类名当名字、描述当意思（都过 inject.clean_quote：去掉方括号、我们的段头和标记，长数字换成 #；截短），
  把握记 CONF，没调模型的那几项空着；收不收照样过两道：第一道像素规则（judge_feat，像截图 / 照片 / 字太多）、
  第二道词条里的 BAD 词（judge_entry：分类名、描述里写着截图、引流这类的）—— verdict；
- 跟库里的去重（md5、长相指纹）要看库，由调用方做（modules/intake_mod）。
分析、复制都在线程里跑（analyze_files / stage）。
"""

import hashlib
import json
from pathlib import Path

from . import imgfeat
from .inject import clean_quote
from .rules import judge_entry, judge_feat

IMPORT_DIR = "import_packs"  # 本插件数据目录下面：用户把要导入的包（表情包管理器的包文件夹）复制到这里
FROM = "meme_manager"  # 包的格式（写进 e["imported"]["from"]）
WHERE = "data/plugin_data/astrbot_plugin_fatfish_sticker/import_packs/"  # 给用户看的：包往哪放（AstrBot 目录下面的相对路径）
HOW = (f"{IMPORT_DIR}/ 里还没有包：把表情包管理器的包文件夹（在 data/plugin_data/meme_manager/packs/ 下面）整个复制到 {WHERE} 下面，"
       "再点一次（本插件只读写自己的数据目录，不去别的插件那里读）")
SRC = "import"  # 词条的 src
LIMIT = 300  # 一次最多导几张
MAX_BYTES = imgfeat.MAX_BYTES  # 单张最大（6MB）
CONF = 60  # 导入的词条记多少把握（够发：≥ entry.MIN_CONF；「拿不准的先审」按 70 算，但导入的不审）
PLACEHOLDERS = ("请添加描述",)  # 它给没写描述的分类填的
JSON_MAX = {"manifest.json": 4 << 20, "memes_data.json": 16 << 20}  # 比它自己的上限还小一点也够用
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
NAME_MAX, DESC_MAX = 20, 60  # 名字、意思最多几个字（跟认图拆出来的词条一样）
LIST_MAX = 50  # 面板列包：最多列几个包
COUNT_MAX = 5000  # 面板列包：一个包最多数到几张


def packs_root(data_dir):
    """本插件的数据目录（data/plugin_data/<本插件>）→ 找包的地方 data/plugin_data/<本插件>/import_packs（只在本插件目录里）"""
    return Path(data_dir) / IMPORT_DIR


def inside(p, root):
    """p 跟着链接走到底以后还在 root 里面（root 自己也算）"""
    try:
        rp, rr = Path(p).resolve(), Path(root).resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return rp == rr or rr in rp.parents


def safe_id(pack_id):
    """包 id 只能是一层目录名：不合规 → ''"""
    s = str(pack_id or "").strip()
    if not s or s in (".", "..") or len(s) > 128 or s.startswith("."):
        return ""
    if any(ch in s for ch in "/\\:") or any(ord(ch) < 32 for ch in s):
        return ""
    return s if Path(s).name == s else ""


def pack_dir(root, pack_id):
    """这个包的目录（在 packs 里面、真的是个目录、没链接到外面）；不合规 / 没有 → None"""
    pid = safe_id(pack_id)
    if not pid:
        return None
    d = Path(root) / pid
    try:
        ok = d.is_dir() and inside(d, root)
    except OSError:
        ok = False
    return d if ok else None


def _load_json(p, limit):
    try:
        if not p.is_file() or p.stat().st_size > limit:
            return None
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _desc(v):
    s = str((v.get("description") if isinstance(v, dict) else v) or "").strip()
    return "" if s in PLACEHOLDERS else s


def descriptions(pdir):
    """这个包每个分类的描述 {分类: 描述}：manifest.json 的 categories，再用 memes_data.json 盖上（它写了「请添加描述」的不盖）"""
    pdir = Path(pdir)
    out = {}
    man = _load_json(pdir / "manifest.json", JSON_MAX["manifest.json"])
    cats = man.get("categories") if isinstance(man, dict) else None
    if isinstance(cats, dict):
        for k, v in cats.items():
            out[str(k)] = _desc(v)
    md = _load_json(pdir / "memes_data.json", JSON_MAX["memes_data.json"])
    if isinstance(md, dict):
        for k, v in md.items():
            d = _desc(v)
            if d or str(k) not in out:
                out[str(k)] = d
    return out


def pack_name(pdir):
    """包的名字（manifest.json 的 name；没有就用目录名）"""
    man = _load_json(Path(pdir) / "manifest.json", JSON_MAX["manifest.json"])
    name = str(man.get("name") or "").strip() if isinstance(man, dict) else ""
    return name or Path(pdir).name


def _cat_dirs(pdir):
    """memes/ 下面的分类目录（点开头的不要、链接到包外面的不要）"""
    memes = Path(pdir) / "memes"
    try:
        if not memes.is_dir() or not inside(memes, pdir):
            return []
        kids = sorted(memes.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    out = []
    for c in kids:
        try:
            if c.name.startswith(".") or not c.is_dir() or not inside(c, pdir):
                continue
        except OSError:
            continue
        out.append(c)
    return out


def list_packs(root, limit=LIST_MAX, count_max=COUNT_MAX):
    """import_packs 里放了哪些包 → [{"id", "name", "categories": 几个分类, "images": 几张图（数到 count_max 为止）}]；没有 → []"""
    root = Path(root)
    try:
        if not root.is_dir():
            return []
        kids = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    out = []
    for d in kids:
        if len(out) >= limit:
            break
        pid = safe_id(d.name)
        if not pid or pack_dir(root, pid) is None:
            continue
        cats = _cat_dirs(d)
        n = 0
        for c in cats:
            try:
                for f in c.iterdir():
                    if f.suffix.lower() in IMG_EXT and not f.name.startswith("."):
                        n += 1
                        if n >= count_max:
                            break
            except OSError:
                continue
            if n >= count_max:
                break
        out.append({"id": pid, "name": pack_name(d), "categories": len(cats), "images": n})
    return out


def scan(root, pack_id, limit=LIMIT, max_bytes=MAX_BYTES, skip_rels=()):
    """看一遍这个包（只看目录和文件大小，不读图）→
    {"ok", "why", "pack", "name", "found": 一共几张图,
     "files": [{"cat", "desc", "rel": 包里的相对路径, "path", "size", "mtime"}]（最多 limit 张）,
     "skipped": {"outside": 链接到包外面的, "big": 超过 max_bytes 的, "done": 以前从这个包导过的, "over": 超过一次 limit 张的}}"""
    pid = safe_id(pack_id)
    out = {"ok": False, "why": "", "pack": pid, "name": "", "found": 0, "files": [],
           "skipped": {"outside": 0, "big": 0, "done": 0, "over": 0}}
    if not pid:
        out["why"] = "包的名字不对（只能是 import_packs 下面一层目录的名字）"
        return out
    pdir = pack_dir(root, pid)
    if pdir is None:
        out["why"] = f"没找到这个包（要导入的包放在本插件数据目录的 {IMPORT_DIR}/ 下面）"
        return out
    out["name"] = pack_name(pdir)
    descs = descriptions(pdir)
    skip = set(skip_rels or ())
    sk = out["skipped"]
    for cdir in _cat_dirs(pdir):
        cat = cdir.name
        try:
            kids = sorted(cdir.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for f in kids:
            if f.name.startswith(".") or f.suffix.lower() not in IMG_EXT:
                continue
            try:
                if not inside(f, pdir):  # 链接到包外面的（含指到外面的坏链接）
                    sk["outside"] += 1
                    continue
                if not f.is_file():
                    continue
                st = f.stat()
            except OSError:
                continue
            out["found"] += 1
            rel = f"memes/{cat}/{f.name}"
            if rel in skip:
                sk["done"] += 1
                continue
            if st.st_size > max_bytes or st.st_size <= 0:
                sk["big"] += 1
                continue
            if len(out["files"]) >= limit:
                sk["over"] += 1
                continue
            out["files"].append({"cat": cat, "desc": descs.get(cat, ""), "rel": rel, "path": str(f),
                                 "size": int(st.st_size), "mtime": int(st.st_mtime_ns)})
    out["ok"] = True
    return out


def entry_of(cat, desc, conf=CONF):
    """分类名 → 名字、描述 → 意思（都过 clean_quote、截短），把握 conf；别的项空着（没调模型）"""
    return {
        "name": clean_quote(cat, NAME_MAX),
        "text": "",
        "scene": "",
        "meme": "",
        "meaning": clean_quote(desc, DESC_MAX),
        "usage": "",
        "you": "",
        "trap": "",
        "cue": "",
        "ok": None,
        "why": "",
        "conf": int(conf),
    }


def verdict(info, ent, screenshot=True, text=True, photo=True):
    """这一张收不收 → (不收的原因, 哪一道：图 / 规则 / 词)；收 → ("", "")"""
    if not info:
        return "认不出是图片", "图"
    why = judge_feat(info, screenshot=screenshot, text=text, photo=photo)
    if why:
        return why, "规则"
    why = judge_entry(ent)
    if why:
        return why.replace("认图结果里写着", "分类名 / 描述里写着"), "词"
    return "", ""


def file_sig(f):
    """一张图「没变过」的凭据（预览时分析过、执行时还是这个样子就不再分析）"""
    return f"{f.get('rel')}|{f.get('size')}|{f.get('mtime')}"


def read_file(path, max_bytes=MAX_BYTES):
    """读一张（最多 max_bytes）→ bytes；读不了 / 空的 / 太大 → None"""
    try:
        with open(path, "rb") as fh:
            data = fh.read(int(max_bytes) + 1)
    except (OSError, TypeError, ValueError):
        return None
    return data if 0 < len(data) <= int(max_bytes) else None


def analyze_files(files, cache=None, max_bytes=MAX_BYTES):
    """（在线程里跑）每张读出来分析一遍（imgfeat.analyze：是不是图、md5、长相指纹、像素规则要的那几样）
    → [info or None]（跟 files 一一对应）。cache：{file_sig: info}（预览时算过、文件没变的直接用）"""
    out = []
    for f in files:
        sig = file_sig(f)
        if cache and sig in cache:
            out.append(cache[sig])
            continue
        data = read_file(f.get("path"), max_bytes)
        out.append(imgfeat.analyze(data) if data else None)
    return out


def stage(rows, stage_dir, max_bytes=MAX_BYTES):
    """（在线程里跑）要导的那几张：原图再读一遍、核一遍 md5（预览以后被换了的重新分析），原图和缩略图写进 stage_dir
    → [{"img": 原图路径, "thumb": 缩略图路径 or '', "ext", "info"} or None]（跟 rows 一一对应；rows = [(file, info)]）"""
    d = Path(stage_dir)
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (f, info) in enumerate(rows):
        data = read_file(f.get("path"), max_bytes)
        if not data:
            out.append(None)
            continue
        if hashlib.md5(data).hexdigest() != (info or {}).get("md5"):
            info = imgfeat.analyze(data)
            if not info:
                out.append(None)
                continue
        ext = imgfeat.ext_of(data) or ".jpg"
        img = d / f"{i}{ext}"
        try:
            img.write_bytes(data)
            th = imgfeat.thumb_jpeg(data)
            tp = ""
            if th:
                tpp = d / f"{i}.thumb"
                tpp.write_bytes(th)
                tp = str(tpp)
        except OSError:
            out.append(None)
            continue
        out.append({"img": str(img), "thumb": tp, "ext": ext, "info": info})
    return out


def read_pack_file(root, pack_id, rel, max_bytes=MAX_BYTES):
    """（在线程里跑：补回清掉的原图）包里的那张 → bytes；包 / 路径不合规（绝对路径、带 ..）、链接到外面、太大、没了 → None"""
    pdir = pack_dir(root, pack_id)
    rel = str(rel or "")
    if pdir is None or not rel or rel.startswith(("/", "\\")) or ":" in rel or ".." in Path(rel).parts:
        return None
    p = pdir / rel
    try:
        if not inside(p, pdir) or not p.is_file():
            return None
    except OSError:
        return None
    return read_file(p, max_bytes)
