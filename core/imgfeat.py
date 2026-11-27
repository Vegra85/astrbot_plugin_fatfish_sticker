# -*- coding: utf-8 -*-
"""一张图的几样「不用调模型就能算」的东西（只用 Pillow，AstrBot 自己带着）

- 是不是真的图片（文件头 + Pillow 打得开）：过期链接给的网页不算一张；
- 长相指纹 dHash（第一帧 9×8 灰度 → 64 位）：同一张表情被 QQ 压缩 / 改了尺寸，文件名和 md5 都变了，指纹几乎不变；
- 第二道指纹 dh2（配字区，sticker-15）：熊猫头这类「同一张脸配不同的字」的系列，64 位指纹只差几位（字在 8 行里只占一行），
  会被当成同一张。dh2 只看图的下面 35%（配字一般在这儿）：切成 32×8 格，横着、竖着各比一遍相邻两格的亮度 ——
  亮得多 / 暗得多 / 差不多（差不到 DH2_DEAD 算差不多：JPEG 压出来的细噪点落在这一档，不会翻来翻去）。
  换了字 → 字那几格整片不一样；QQ 压缩 / 改尺寸 → 只零星几格不一样。比法（几格算同一张）在 lib.near。
  为什么不用 16×16 的整图 dHash：在程序画的样图上，换字的只差 4~27 位、压缩的差到 30 位，分不开（tests/test_dhash.py 有数）。
- 不收的规矩要用的：尺寸、帧数、颜色多不多、大块纯色占多少、有几行「像字的横条」。
算这些要几十毫秒：外面放到线程里跑（asyncio.to_thread），别卡住收消息。
"""

import base64
import hashlib
import io

MAGIC = (
    (b"\x89PNG", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF8", ".gif"),
    (b"RIFF", ".webp"),
    (b"BM", ".bmp"),
)
MAX_BYTES = 6 * 1024 * 1024  # 表情包没有这么大的：再大多半是原图 / 长截图，不收也不下载
# 第二道指纹（配字区）的形状：改了任何一个，DH2_TAG 也要换（老的会被当成「没有」，后台按原图重算）
DH2_TAG = "c"  # 版本：c = 下面 35%、32×8、横竖两向、死区 16
DH2_FRAC = 0.35  # 配字区：图的下面这么多
DH2_W, DH2_H = 32, 8  # 切成几列 × 几行
DH2_DEAD = 16  # 相邻两格亮度差不到这么多算「差不多」（0~255）
DH2_CELLS = 2 * DH2_W * DH2_H  # 横着比 + 竖着比，一共几格
_DH2_BYTES = DH2_CELLS // 8  # 一个平面几个字节（「亮得多」「暗得多」各一个平面）


def ext_of(data):
    """文件头 → 扩展名；认不出 → \"\""""
    head = bytes(data[:16]) if data else b""
    for magic, ext in MAGIC:
        if head[: len(magic)] == magic:
            if ext == ".webp" and head[8:12] != b"WEBP":
                return ""
            return ext
    return ""


def _pil():
    try:
        from PIL import Image

        return Image
    except Exception:  # 没有 Pillow（AstrBot 自己就带着，一般不会）
        return None


def _rs(name):
    Image = _pil()
    r = getattr(Image, "Resampling", Image)
    return getattr(r, name)


def _px(im):
    """像素列表：Pillow 13 起 getdata() 要退休了（14 删掉），有新名字就用新名字"""
    fn = getattr(im, "get_flattened_data", None)
    return list(fn() if callable(fn) else im.getdata())


def is_image(data):
    """真的是图片：文件头对得上、Pillow 打得开"""
    if not data or not ext_of(data):
        return False
    Image = _pil()
    if Image is None:
        return True
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        return True
    except Exception:
        return False


def _first_rgb(im):
    """第一帧，透明的地方垫白底（人看到的样子），转成 RGB"""
    Image = _pil()
    try:
        im.seek(0)
    except Exception:
        pass
    fr = im.convert("RGBA")
    bg = Image.new("RGBA", fr.size, (255, 255, 255, 255))
    bg.alpha_composite(fr)
    return bg.convert("RGB")


def dhash_rgb(rgb):
    """64 位差值哈希（十六进制 16 位）"""
    g = rgb.convert("L").resize((9, 8), resample=_rs("LANCZOS"))
    px = _px(g)
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return f"{bits:016x}"


def dhash(data):
    Image = _pil()
    if Image is None or not data:
        return ""
    try:
        with Image.open(io.BytesIO(data)) as im:
            return dhash_rgb(_first_rgb(im))
    except Exception:
        return ""


def ham(a, b):
    """两个指纹差几位；坏的 → 64"""
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except (TypeError, ValueError):
        return 64


def dh2_rgb(rgb):
    """第二道指纹（配字区）：图的下面 35% → 32×8 格，横着、竖着比相邻两格 → 「亮得多」「暗得多」两个平面 → 字符串。
    写成 DH2_TAG + base32 小写（只有 a~z 和 2~7：存档里拼不出 5 位以上的号码那种连续数字）"""
    g = rgb.convert("L")
    w, h = g.size
    cut = max(1, int(round(h * DH2_FRAC)))
    band = g.crop((0, h - cut, w, h))
    hz = _px(band.resize((DH2_W + 1, DH2_H), resample=_rs("LANCZOS")))
    vt = _px(band.resize((DH2_W, DH2_H + 1), resample=_rs("LANCZOS")))
    diffs = [hz[y * (DH2_W + 1) + x] - hz[y * (DH2_W + 1) + x + 1] for y in range(DH2_H) for x in range(DH2_W)]
    diffs += [vt[y * DH2_W + x] - vt[(y + 1) * DH2_W + x] for y in range(DH2_H) for x in range(DH2_W)]
    pos = neg = 0
    for d in diffs:
        pos = (pos << 1) | (1 if d > DH2_DEAD else 0)
        neg = (neg << 1) | (1 if d < -DH2_DEAD else 0)
    raw = pos.to_bytes(_DH2_BYTES, "big") + neg.to_bytes(_DH2_BYTES, "big")
    return DH2_TAG + base64.b32encode(raw).decode("ascii").rstrip("=").lower()


def dh2_planes(s):
    """dh2 字符串 → (亮得多, 暗得多) 两个整数；没有 / 坏的 / 老版本的 → None"""
    s = str(s or "")
    if not s.startswith(DH2_TAG):
        return None
    body = s[len(DH2_TAG) :].upper()
    try:
        raw = base64.b32decode(body + "=" * (-len(body) % 8))
    except (ValueError, TypeError):
        return None
    if len(raw) != 2 * _DH2_BYTES:
        return None
    return int.from_bytes(raw[:_DH2_BYTES], "big"), int.from_bytes(raw[_DH2_BYTES:], "big")


def dh2_ok(s):
    """是现在这一版、能用的第二道指纹（老条目没有 / 版本不对 → False：后台按原图补算）"""
    return dh2_planes(s) is not None


def dh2_diff(a, b):
    """两个第二道指纹 → (差几格, 两张里至少一张「有边」的格子一共几格)；有一边没有 / 坏的 → None（按老规矩比）"""
    pa, pb = dh2_planes(a), dh2_planes(b)
    if pa is None or pb is None:
        return None
    diff = (pa[0] ^ pb[0]) | (pa[1] ^ pb[1])
    act = pa[0] | pa[1] | pb[0] | pb[1]
    return bin(diff).count("1"), bin(act).count("1")


def dh2_of(data):
    """一张图的第二道指纹；不是图 / 没有 Pillow → \"\"（在线程里跑：存图时补算、后台补老条目用）"""
    Image = _pil()
    if Image is None or not data:
        return ""
    try:
        with Image.open(io.BytesIO(data)) as im:
            return dh2_rgb(_first_rgb(im))
    except Exception:
        return ""


def dh2_files(paths):
    """（在线程里跑）一批原图文件 → 各自的第二道指纹（读不了 / 不是图的给 \"\"）"""
    out = []
    for p in paths:
        try:
            with open(p, "rb") as f:
                data = f.read(MAX_BYTES + 1)
        except (OSError, TypeError, ValueError):
            out.append("")
            continue
        out.append(dh2_of(data) if len(data) <= MAX_BYTES else "")
    return out


def flat_hash(dh):
    """几乎全 0 / 全 1 的指纹（纯色、几乎没有图案）：这种谁跟谁都像，不拿来合并"""
    try:
        n = bin(int(dh, 16)).count("1")
    except (TypeError, ValueError):
        return True
    return n <= 3 or n >= 61


def text_bands(gray, width=360, thr=48, row_min=0.09):
    """「像一整行字」的横条有几条 → (几条, 像字的行占多少)
    做法：缩到 360 宽 → 每一行数相邻两点亮度差很大的地方（字的笔画一行里会切出很多次）→ 这种行连成的横条，
    高度像一行字（不是一大片花纹）就算一行。只是粗估：拿来挡「整屏都是字」的截图和长文，不拿来认字。
    row_min 0.09：截图、长文里一整行字切出来大约 0.13~0.2；表情包底下一句短配字只有 0.05~0.08（JPEG 压过的也是）"""
    from PIL import ImageChops

    w, h = gray.size
    if w < 16 or h < 8:
        return 0, 0.0
    W = min(w, width)
    H = min(1600, max(8, round(h * W / w)))
    g = gray.resize((W, H), resample=_rs("BILINEAR"))
    a = g.crop((0, 0, W - 1, H))
    b = g.crop((1, 0, W, H))
    edge = ImageChops.difference(a, b).point(lambda v: 255 if v >= thr else 0)
    col = edge.resize((1, H), resample=_rs("BOX"))
    on = [v / 255.0 >= row_min for v in _px(col)]
    tall = max(12, int(0.3 * H))  # 比这还高的一大片是花纹 / 照片里的纹理，不是一行字
    lines, y = 0, 0
    while y < H:
        if not on[y]:
            y += 1
            continue
        end = y
        while True:
            if end + 1 < H and on[end + 1]:
                end += 1
            elif end + 2 < H and on[end + 2]:  # 中间断了一行也算同一条（字的横笔画那一行可能没切到）
                end += 2
            else:
                break
        if 2 <= end - y + 1 <= tall:
            lines += 1
        y = end + 1
    return lines, round(sum(on) / H, 3)


def smoothness(gray, width=160):
    """→ (平的, 软的)：缩到 160 宽后，左右相邻两点的亮度差 ≤2 的占多少、3~24 的占多少。
    画出来的表情包大片纯色 + 清楚的边：平的占八九成（JPEG 压得很狠也有 0.85）；
    照片到处是渐变和噪点：平的只有五六成、软的占三四成。"""
    from PIL import ImageChops

    w, h = gray.size
    if w < 8 or h < 4:
        return 1.0, 0.0
    W = min(w, width)
    H = max(4, round(h * W / w))
    s = gray.resize((W, H), resample=_rs("BOX"))
    hist = ImageChops.difference(s.crop((0, 0, W - 1, H)), s.crop((1, 0, W, H))).histogram()
    n = float(sum(hist)) or 1.0
    return round(sum(hist[:3]) / n, 3), round(sum(hist[3:25]) / n, 3)


def analyze(data):
    """→ {w, h, frames, fmt, bytes, md5, dh, dh2, flat, zero, soft, lines, text_rows}；不是图片 → None"""
    if not data or len(data) > MAX_BYTES or not is_image(data):
        return None
    Image = _pil()
    md5 = hashlib.md5(data).hexdigest()
    if Image is None:
        return {"w": 0, "h": 0, "frames": 1, "fmt": ext_of(data)[1:], "bytes": len(data), "md5": md5, "dh": "", "dh2": ""}
    try:
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
            frames = int(getattr(im, "n_frames", 1) or 1)
            fmt = str(im.format or ext_of(data)[1:]).lower()
            rgb = _first_rgb(im)
        small = rgb.resize((64, 64), resample=_rs("BILINEAR"))
        cnt = {}
        for r, g, b in _px(small):
            k = (r >> 4, g >> 4, b >> 4)
            cnt[k] = cnt.get(k, 0) + 1
        gray = rgb.convert("L")
        zero, soft = smoothness(gray)
        lines, text_rows = text_bands(gray)
        dh = dhash_rgb(rgb)
        dh2 = dh2_rgb(rgb)
    except Exception:
        return None
    return {
        "w": w,
        "h": h,
        "frames": frames,
        "fmt": fmt,
        "bytes": len(data),
        "md5": md5,
        "dh": dh,
        "dh2": dh2,
        "flat": round(max(cnt.values()) / 4096.0, 3),  # 最多的那一种颜色占多少（大块纯色底）
        "zero": zero,
        "soft": soft,
        "lines": lines,
        "text_rows": text_rows,
    }


def thumb_jpeg(data, size=120):
    """面板用的缩略图（第一帧，白底，JPEG）；做不了 → None"""
    Image = _pil()
    if Image is None or not data:
        return None
    try:
        with Image.open(io.BytesIO(data)) as im:
            rgb = _first_rgb(im)
        rgb.thumbnail((size, size), resample=_rs("LANCZOS"))
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=80)
        return buf.getvalue()
    except Exception:
        return None
