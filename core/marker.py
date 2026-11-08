# -*- coding: utf-8 -*-
"""回复里的「[表情包:编号]」→ 换成图

只认一种写法：半角方括号、「表情包」、冒号（半角全角都行）、阿拉伯数字，比如「[表情包:1]」「[表情包：2]」。
别的一律不碰 ——「[表情:微笑]」「[贴图]」「【表情包】…」「[[表情包:1]]」都可能是模型本来就想说的话、或者别的插件的标记，
宽松去认会把它们删掉（整条只有「[贴图]」时整条都不发了）。
这一轮给过候选：认出来的第一张换成占位符（两个私用区字符夹着序号），别的（编号不在候选里、第二张起）去掉；
这一轮没给候选（插件关着、群没开、私聊、跟聊天对不上）：严格写法的也只是去掉，不发图。

为什么先换成占位符：表情包管理器（meme_manager）开了「过滤所有标签」/「移除无效备用标记」时，
会在模型回完那一步把回复里所有方括号删掉 —— 我们的标记就没了。所以在它之前（模型回完、优先级比它高）先换成
它不认的占位符，发送前再把占位符换成图。它的「&&分类&&」我们不碰。
"""

import re

PH_L, PH_R = "", ""  # 私用区的两个字：模型、别的插件都不会写、不会删
_PH = re.compile(PH_L + r"(\d{1,2})" + PH_R)
# 前后再套一层方括号的（[[表情包:1]]）不算：那不是这个写法
MARK = re.compile(r"[ \t]*(?<!\[)\[表情包[:：]([0-9]{1,2})\](?!\])")


def resolve(text, n, limit=1):
    """→ (换好的文字, picks)。n：这一轮给了几张候选（0 = 没给）；picks：选中的候选编号（从 1 数，按出现顺序，最多 limit 个）。
    第 i 个选中的那处换成占位符 PH_L + i + PH_R，其余严格写法的标记去掉。一个严格写法的标记都没有 → 原样返回"""
    text = str(text or "")
    if not MARK.search(text):
        return text, []
    picks = []

    def sub(m):
        i = int(m.group(1))
        if 1 <= i <= int(n or 0) and i not in picks and len(picks) < limit:
            picks.append(i)
            return " " + PH_L + str(len(picks)) + PH_R
        return ""

    return MARK.sub(sub, text).strip(), picks


def has_marker(text):
    """有我们的占位符，或者有严格写法的标记"""
    s = str(text or "")
    return bool(_PH.search(s) or MARK.search(s))


def split(text):
    """「我也想摸鱼 + 占位符 1」→ ["我也想摸鱼", 1]（数字 = 第几个选中的；空字符串去掉、两边的空白去掉）"""
    out = []
    for i, part in enumerate(_PH.split(str(text or ""))):
        if i % 2:
            out.append(int(part))
        elif part.strip():
            out.append(part.strip())
    return out


_PH_SP = re.compile(r"[ \t]?" + PH_L + r"\d{1,2}" + PH_R)  # 连着 resolve 加在前面的那个空格一起去掉


def strip_all(text):
    """占位符和严格写法的标记全去掉（兜底：这一轮不发图）；什么都没有 → 原样"""
    s = str(text or "")
    if not has_marker(s):
        return s
    return MARK.sub("", _PH_SP.sub("", s)).strip()
