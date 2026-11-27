# -*- coding: utf-8 -*-
"""回复里的「[表情包:编号]」→ 换成图

严格写法（默认只认它）：半角方括号、「表情包」、冒号（半角全角都行）、阿拉伯数字，比如「[表情包:1]」「[表情包：2]」。
别的一律不碰 ——「[表情:微笑]」「[贴图]」「【表情包】…」「[[表情包:1]]」都可能是模型本来就想说的话、或者别的插件的标记，
宽松去认会把它们删掉（整条只有「[贴图]」时整条都不发了）。
这一轮给过候选：认出来的第一张换成占位符（两个私用区字符夹着序号），别的（编号不在候选里、第二张起）去掉；
这一轮没给候选（插件关着、群没开、私聊、跟聊天对不上）：严格写法的也只是去掉，不发图。

近似写法（loose=True，sticker-19）：中文模型常把半角写成全角、多打一个空格 ——「［表情包：１］」「[表情包 1]」「（表情包：1）」
「【表情包：2】」。只在「这一轮给过候选、数字（全角的先转成半角）落在候选范围里」时才算我们的标记：
左括号 [［【(（ 之一 + 最多两个空格 +「表情包」+ 最多两个空格 + 可选的冒号 + 最多两个空格 + 1~2 位半角或全角数字 + 最多两个空格
+ 右括号 ]］】)）之一。编号超出范围的、外面又套一层括号的（[[表情包:1]]、（（表情包：1））、不带数字的（[表情包]、
【表情包】今天…）、数字后面还有别的字的（[表情包:1号]）、不是数字的（[表情包:狗头]）照旧原样不动。没给候选的轮次只认严格写法。
默认参数（loose=False）下 resolve / has_marker / strip_all 跟以前一模一样。

为什么先换成占位符：表情包管理器（meme_manager）开了「过滤所有标签」/「移除无效备用标记」时，
会在模型回完那一步把回复里所有方括号删掉 —— 我们的标记就没了。所以在它之前（模型回完、优先级比它高）先换成
它不认的占位符，发送前再把占位符换成图。它的「&&分类&&」我们不碰。

流式输出时（core/stream_filter）边收边认：PRE_STRICT / PRE_LOOSE 判断「这段尾巴还可能长成一个标记」，
MAX_STRICT / MAX_LOOSE 是标记最长几个字（扣住的尾巴不会比它长）。
"""

import re

PH_L, PH_R = chr(0xE6A0), chr(0xE6A1)  # 私用区的两个字：模型、别的插件都不会写、不会删（用 chr 写：源码里看不见的字容易被编辑器弄丢）
_PH = re.compile(PH_L + r"(\d{1,2})" + PH_R)
# 前后再套一层方括号的（[[表情包:1]]）不算：那不是这个写法
MARK = re.compile(r"[ \t]*(?<!\[)\[表情包[:：]([0-9]{1,2})\](?!\])")

LEFTS = "[［【(（"  # 近似写法认的左括号
RIGHTS = "]］】)）"  # 近似写法认的右括号
_LB = r"[\[［【(（]"
_RB = r"[\]］】)）]"
_SP = "[ \t" + chr(0x3000) + "]{0,2}"  # 括号、「表情包」、冒号、数字之间最多两个空格（半角、全角、tab）
_DG = r"[0-9０-９]"
LOOSE = re.compile(
    r"[ \t]*(?<!" + _LB + r")" + _LB + _SP + r"表情包" + _SP + r"[:：]?" + _SP + r"(" + _DG + r"{1,2})" + _SP + _RB + r"(?!" + _RB + r")"
)
# 严格写法在前：同一个位置两种都对得上时按严格的算（结果一样，只是走哪一组）
EITHER = re.compile(MARK.pattern + "|" + LOOSE.pattern)
_FW = {0xFF10 + d: 0x30 + d for d in range(10)}  # 全角数字 → 半角（源码里不写一长串数字：隐私扫描按它认号码）

# 流式用：一段尾巴（从左括号开始）还可能长成一个标记（含已经完整、只等下一个字确认后面没再套一层括号的）
PRE_STRICT = re.compile(r"\[(?:表(?:情(?:包(?:[:：](?:[0-9](?:[0-9]?(?:\])?)?)?)?)?)?)?")
PRE_LOOSE = re.compile(
    _LB + r"(?:" + _SP + r"(?:表(?:情(?:包(?:" + _SP + r"(?:[:：]?(?:" + _SP + r"(?:" + _DG + r"(?:" + _DG + r"?(?:" + _SP
    + r"(?:" + _RB + r")?)?)?)?)?)?)?)?)?)?)?"
)
MAX_STRICT = 8  # 「[表情包:12]」
MAX_LOOSE = 16  # 左括号 + 2 空格 +「表情包」+ 2 空格 + 冒号 + 2 空格 + 2 位数字 + 2 空格 + 右括号


def num(s):
    """「１２」「12」→ 12（全角数字先转成半角）"""
    return int(str(s).translate(_FW))


def _on(loose, n):
    """这一轮认不认近似写法：要 loose 开着、而且这一轮给过候选"""
    return bool(loose) and int(n or 0) > 0


def resolve(text, n, limit=1, loose=False):
    """→ (换好的文字, picks)。n：这一轮给了几张候选（0 = 没给）；picks：选中的候选编号（从 1 数，按出现顺序，最多 limit 个）。
    第 i 个选中的那处换成占位符 PH_L + i + PH_R，其余严格写法的标记去掉。一个严格写法的标记都没有 → 原样返回。
    loose=True（而且 n > 0）：近似写法、编号在 1~n 里的也算（跟严格写法一样选中 / 去掉）；编号不在范围里的近似写法原样留着"""
    text = str(text or "")
    if not _on(loose, n):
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

    n = int(n)
    if not EITHER.search(text):
        return text, []
    picks = []

    def sub2(m):
        strict = m.group(1) is not None
        i = num(m.group(1) if strict else m.group(2))
        if not strict and not 1 <= i <= n:
            return m.group(0)  # 近似写法、编号不在候选里：不是我们的，原样留着
        if 1 <= i <= n and i not in picks and len(picks) < limit:
            picks.append(i)
            return " " + PH_L + str(len(picks)) + PH_R
        return ""

    new = EITHER.sub(sub2, text)
    if new == text:  # 只有编号不在范围里的近似写法：一个字都不动（连两头的空白也不去）
        return text, []
    return new.strip(), picks


def has_marker(text, loose=False, n=0):
    """有我们的占位符，或者有严格写法的标记；loose=True 且 n > 0 时，编号在 1~n 里的近似写法也算"""
    s = str(text or "")
    if _PH.search(s) or MARK.search(s):
        return True
    if _on(loose, n):
        return any(1 <= num(m.group(1)) <= int(n) for m in LOOSE.finditer(s))
    return False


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


def strip_all(text, loose=False, n=0):
    """占位符和严格写法的标记全去掉（兜底：这一轮不发图）；什么都没有 → 原样。
    loose=True 且 n > 0：编号在 1~n 里的近似写法也去掉（编号不在范围里的原样留着）"""
    s = str(text or "")
    if not has_marker(s, loose, n):
        return s
    if not _on(loose, n):
        return MARK.sub("", _PH_SP.sub("", s)).strip()
    n = int(n)

    def sub(m):
        if m.group(1) is None and not 1 <= num(m.group(2)) <= n:
            return m.group(0)
        return ""

    return EITHER.sub(sub, _PH_SP.sub("", s)).strip()
