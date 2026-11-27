# -*- coding: utf-8 -*-
"""测试用的图（全是程序画的，不用真图、不用字体）：表情包、动图、长截图、字很多的图、照片。
单测和 e2e 都用它：python 里 import fakeimg（tests 目录）"""

import io
import random

from PIL import Image, ImageDraw


def _glyph(d, x, y, s, rnd, color=(20, 20, 20)):
    """画一个「像字」的方块：几笔横竖撇（不用字体，哪台机器上画出来都一样）"""
    w = max(1, s // 9)
    for _ in range(rnd.randint(3, 6)):
        k = rnd.random()
        if k < 0.4:
            yy = y + rnd.randint(1, s - 2)
            d.line([(x + rnd.randint(0, s // 3), yy), (x + s - rnd.randint(1, s // 3), yy)], fill=color, width=w)
        elif k < 0.8:
            xx = x + rnd.randint(1, s - 2)
            d.line([(xx, y + rnd.randint(0, s // 3)), (xx, y + s - rnd.randint(1, s // 3))], fill=color, width=w)
        else:
            d.line([(x + rnd.randint(0, s // 2), y), (x + s - 1, y + s - 1)], fill=color, width=w)


def text_line(d, x, y, n, s, rnd, color=(20, 20, 20)):
    for i in range(n):
        _glyph(d, x + i * (s + max(2, s // 6)), y, s, rnd, color)


def _bytes(im, fmt="PNG", **kw):
    buf = io.BytesIO()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def sticker(seed=1, size=240, caption=1, bg=(255, 255, 255), face=(250, 200, 60)):
    """画的表情包：纯色底 + 一张圆脸 + 底下一两行字"""
    rnd = random.Random(seed)
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    r = size // 3
    cx, cy = size // 2 + rnd.randint(-10, 10), size // 2 - size // 10
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=face, outline=(40, 30, 20), width=3)
    ex = r // 2
    d.ellipse([cx - ex - 8, cy - 12, cx - ex + 8, cy + 4], fill=(30, 30, 30))
    d.ellipse([cx + ex - 8, cy - 12, cx + ex + 8, cy + 4], fill=(30, 30, 30))
    if rnd.random() < 0.5:
        d.arc([cx - r // 2, cy, cx + r // 2, cy + r // 2], 10, 170, fill=(120, 40, 40), width=4)
    else:
        d.line([(cx - r // 2, cy + r // 3), (cx + r // 2, cy + r // 3 + rnd.randint(-8, 8))], fill=(120, 40, 40), width=4)
    for k in range(rnd.randint(2, 4)):
        x0, y0 = rnd.randint(0, size - 30), rnd.randint(0, size // 3)
        d.rectangle([x0, y0, x0 + rnd.randint(8, 26), y0 + rnd.randint(8, 26)], fill=(rnd.randint(0, 255), rnd.randint(0, 255), rnd.randint(0, 255)))
    gs = max(14, size // 11)
    for i in range(caption):
        n = rnd.randint(3, 6)
        x = (size - n * (gs + gs // 6)) // 2
        text_line(d, max(2, x), size - (caption - i) * (gs + 8) - 6, n, gs, rnd)
    return im


def sticker_png(seed=1, **kw):
    return _bytes(sticker(seed, **kw), "PNG")


def sticker_variant(seed=1, caption_seed=1, size=240, caption=1, bg=(255, 255, 255), face=(250, 200, 60)):
    """同一张底图换配字（熊猫头、猫猫头这类系列）：脸和装饰跟 sticker(seed) 一模一样（同一个 seed），
    底下的字用独立的随机数（caption_seed 定）—— 换了 caption_seed 就是换了一句字，脸一笔不变"""
    im = sticker(seed, size=size, caption=0, bg=bg, face=face)  # caption=0：只画脸（随机数的用法跟画字之前一样）
    rnd = random.Random(f"caption-{seed}-{caption_seed}")
    d = ImageDraw.Draw(im)
    gs = max(14, size // 11)
    for i in range(caption):
        n = rnd.randint(3, 6)
        x = (size - n * (gs + gs // 6)) // 2
        text_line(d, max(2, x), size - (caption - i) * (gs + 8) - 6, n, gs, rnd)
    return im


def sticker_variant_png(seed=1, caption_seed=1, **kw):
    return _bytes(sticker_variant(seed, caption_seed, **kw), "PNG")


def recompress(data, size=None, quality=60):
    """同一张图被 QQ 压缩过一遍：改个尺寸、存成 JPEG（文件名、md5 都变了）"""
    im = Image.open(io.BytesIO(data)).convert("RGB")
    if size:
        im = im.resize((size, size), Image.BICUBIC)
    return _bytes(im, "JPEG", quality=quality)


def anim_gif(seed=3, size=200, n=4):
    frames = []
    for i in range(n):
        im = sticker(seed, size=size, caption=1, face=(250, 200 - i * 30, 60 + i * 40))
        frames.append(im.convert("P", palette=Image.ADAPTIVE))
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=120, loop=0)
    return buf.getvalue()


def screenshot(seed=5, w=1080, h=2340):
    """手机聊天记录截图：白底、顶栏、一个个气泡，每个气泡里一两行字"""
    rnd = random.Random(seed)
    im = Image.new("RGB", (w, h), (237, 237, 237))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, 180], fill=(250, 250, 250))
    text_line(d, w // 2 - 120, 70, 5, 44, rnd)
    y = 240
    gs = 40
    while y < h - 260:
        left = rnd.random() < 0.5
        nlines = rnd.randint(1, 3)
        bw = rnd.randint(360, 760)
        bh = nlines * (gs + 18) + 30
        x0 = 150 if left else w - 150 - bw
        d.ellipse([x0 - 130 if left else w - 130, y, x0 - 30 if left else w - 30, y + 100], fill=(rnd.randint(80, 200), 120, 160))
        d.rounded_rectangle([x0, y, x0 + bw, y + bh], 20, fill=(255, 255, 255) if left else (149, 236, 105))
        for i in range(nlines):
            text_line(d, x0 + 24, y + 18 + i * (gs + 18), max(3, (bw - 48) // (gs + 7)), gs, rnd)
        y += bh + rnd.randint(40, 70)
    d.rectangle([0, h - 160, w, h], fill=(247, 247, 247))
    return _bytes(im, "PNG")


def wordy(seed=7, size=500, lines=7):
    """一张图上写了一大段字（字太多）：白底，顶上一个小画，下面好几行"""
    rnd = random.Random(seed)
    im = Image.new("RGB", (size, size), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse([size // 2 - 40, 10, size // 2 + 40, 90], fill=(250, 200, 60), outline=(0, 0, 0), width=3)
    gs = 30
    for i in range(lines):
        text_line(d, 20, 110 + i * (gs + 22), (size - 40) // (gs + 5), gs, rnd)
    return _bytes(im, "PNG")


def photo(seed=9, w=800, h=600):
    """照片：大片渐变 + 噪点、没有纯色块（真人照片、生活照的样子），存成 JPEG"""
    rnd = random.Random(seed)
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            r = int(120 + 80 * (x / w) + rnd.randint(-25, 25))
            g = int(90 + 60 * (y / h) + rnd.randint(-25, 25))
            b = int(70 + 50 * ((x + y) / (w + h)) + rnd.randint(-25, 25))
            px[x, y] = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))
    d = ImageDraw.Draw(im)
    d.ellipse([w // 3, h // 5, 2 * w // 3, 4 * h // 5], fill=(224, 172, 138))
    im = im.resize((w, h))
    return _bytes(im, "JPEG", quality=85)
