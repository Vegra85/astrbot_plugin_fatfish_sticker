# -*- coding: utf-8 -*-
"""不收的规矩（照参考实现的收录条件）：截图、聊天记录、真人照片、擦边、字太多的不收。

两道：
1. 下载下来就看（不调模型、不花钱）：尺寸、颜色、有几行「像一整行字」的横条 → 像截图 / 像照片 / 字太多就不收；
2. 认图以后看词条：看图模型说「不收」、写着有坑（擦边、挖坑）、名字 / 画面 / 意思里写着截图、照片、血腥、引流、赌博这类词、
   图里的字太长。血腥暴力恐怖、广告引流、赌博、辱骂歧视这几类主要靠认图提示里的「收不收」（entry.learn_prompt）让看图模型判，
   这里的正则只补不会误伤的词。
第一道是粗估，宁可放过（第二道还会再看一遍），也别把正常的表情包挡掉。商城表情（QQ 官方的）只过第二道。
"""

import re

# 手机 / 电脑屏幕常见的分辨率（整屏截图原样发出来就是这个尺寸）
SCREEN_SIZES = {
    (720, 1280), (720, 1600), (750, 1334), (828, 1792), (1080, 1920), (1080, 2160),
    (1080, 2340), (1080, 2400), (1125, 2436), (1170, 2532), (1179, 2556), (1242, 2688),
    (1284, 2778), (1290, 2796), (1440, 2560), (1440, 3200), (1366, 768), (1440, 900),
    (1536, 864), (1600, 900), (1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600),
}
TEXT_LINES_MAX = 4  # 一张图里「像一整行字」的横条超过这么多 → 字太多（表情包配字一般一两行）
TEXT_CHARS_MAX = 24  # 认图抄出来的字超过这么多 → 字太多


def judge_feat(f, screenshot=True, text=True, photo=True):
    """第一道（不调模型）：图的样子 → 不收的原因；收 → \"\""""
    if not f:
        return ""
    w, h = int(f.get("w") or 0), int(f.get("h") or 0)
    anim = int(f.get("frames") or 1) > 1
    lines = int(f.get("lines") or 0)
    lo, hi = min(w, h), max(w, h)
    if photo and not anim and lo >= 200:
        if float(f.get("zero", 1)) < 0.75 and float(f.get("soft", 0)) >= 0.2 and float(f.get("flat", 1)) < 0.25:
            return "像照片（到处是渐变和噪点、没有大块纯色）"
    if screenshot and not anim:
        if (w, h) in SCREEN_SIZES or (h, w) in SCREEN_SIZES:
            return f"像截图（{w}×{h} 跟屏幕一样大）"
        if lo >= 480 and hi >= 900 and hi / max(1, lo) >= 1.7 and lines >= 3:
            return f"像截图（又长又大，{lines} 行字）"
        if hi >= 600 and lines >= 6:
            return f"像聊天记录 / 长截图（{lines} 行字）"
    if text and lines > TEXT_LINES_MAX:
        return f"字太多（大约 {lines} 行字）"
    return ""


# 照参考实现的收录条件：词条里写着这些的不收。
# 后加的（sticker-14）只放不会撞上梗名的词：血腥、引流、拉群、赌博 / 博彩。
# 「暴力」「恐怖」「辱骂」「歧视」不进来：「暴力熊」「恐怖如斯」这类梗名和意思天天有，判了不收会连原图一起删，
# 重新认又被同一条规则挡掉（误杀是粘住的）—— 这几类交给看图模型的「收不收」（认图提示里写明了）。
# 「加群」也不进来：欢迎新人的表情包，「一般用来」常写「有新人加群的时候」
BAD = re.compile(r"截图|聊天记录|真人|照片|自拍|证件|二维码|色情|擦边|裸露?|政治|隐私|身份证|手机号|血腥|引流|拉群|赌博|博彩")


def judge_entry(e, text_max=TEXT_CHARS_MAX):
    """第二道（认图以后）：词条 → 不收的原因；收 → \"\""""
    if not e:
        return ""
    if e.get("ok") is False:
        why = str(e.get("why") or "").strip()
        return "看图模型说不收" + (f"：{why[:30]}" if why else "")
    if e.get("trap"):
        return f"有坑：{str(e['trap'])[:30]}"
    blob = " ".join(str(e.get(k) or "") for k in ("name", "scene", "meme", "meaning", "usage"))
    m = BAD.search(blob)
    if m:
        return f"认图结果里写着「{m.group(0)}」"
    chars = re.sub(r"[\s▢，。、！？,.!?…~～「」“”\"'：:；;（）()]", "", str(e.get("text") or ""))
    if len(chars) > text_max:
        return f"字太多（图里有 {len(chars)} 个字）"
    return ""
