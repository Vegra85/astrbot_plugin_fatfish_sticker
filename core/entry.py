# -*- coding: utf-8 -*-
"""认一张表情包：给看图模型的话、把它的回复拆成词条、把「看图懂梗」词典里的词条换成我们的格式

照看图懂梗的「表情包词典」（deep_rules / parse_deep / clean_text）：名字 / 字 / 画面 / 梗 / 意思 / 一般用来 / 跟你 / 坑 / 把握，
多一项「收不收」（照参考实现的收录条件：截图、聊天记录、真人照片、擦边、带隐私、字太多的 → 不收）。
看图模型的回复只是数据，拆的时候每项都截短。
"""

import re

# 动图拼图角上的帧号「1、2、3、4」、角落的「AI生成」水印，看图模型会照抄成图里的字
TEXT_NOT = "（动图拼成的那张：角上的小数字是帧的顺序，不是图里的字；角落里「AI生成」这种水印也不算字）"
_FRAME_NUMS = re.compile(r"^\s*\d{1,2}(\s*[、,，.。\s]\s*\d{1,2}){2,}\s*$")
_WATERMARK = re.compile(r"[（(]?\s*AI\s*生成\s*[)）]?", re.I)
# 以前只对上发色就认成机器人自己（别的蓝发角色被认成它）：认长相要对上两样
SELF_RULE = (
    "图里画的是它本人（它的 Q 版、群友给它画的图）、或者图里写着它的名字 / 外号，才算是在画它。"
    "认长相要对上它至少两样明显的特征（发色发型、头饰、耳朵、尾巴、标志性的配饰这些）才算；只对上一样（只是发色像、只是衣服像）不算。"
    "别的角色、动物照常按你认得的写，别因为颜色、形状有点像就往它身上靠。"
)
MIN_CONF = 50  # 把握低于这个的词条不拿来发（面板里看得到，能点「重新认」）


def clean_text(t):
    """图里的字：帧号、单独一段的「AI生成」水印不算"""
    t = str(t or "").strip()
    q = "「」“”\"'"
    if _FRAME_NUMS.match(t.strip(q)):
        return ""
    segs = [
        x
        for x in re.split(r"\s*[；;/|｜]\s*", t)
        if x.strip(q + " ") and not _WATERMARK.fullmatch(x.strip(q + " "))
    ]
    return "；".join(segs).strip()


def learn_prompt(names=(), look="", usage=(), mface="", anim=False):
    """给看图模型的话（认一次、记成词条）。usage：群里真人几次发它时前后在说什么（只给它参考意思）"""
    names = "、".join(dict.fromkeys(str(x).strip() for x in names or () if str(x).strip())) or "这个机器人"
    p = (
        "这是 QQ 群里好几个人都发过的一张表情包"
        + (f"（QQ 官方表情「{mface}」）" if mface else "")
        + "。要把它收进一个群聊机器人的表情包库：以后机器人按你写的名字和意思挑图发，写错了会一直挑错，请认真认。\n"
        + f"机器人叫「{names}」"
        + (f"，长这样：{look}。" if look else "。")
        + SELF_RULE
        + "\n"
    )
    usage = [str(x)[:120] for x in usage or () if x][-6:]
    if usage:
        p += "群里真人发它的那几次（前后在说什么）：\n" + "\n".join(f"- {x}" for x in usage) + "\n"
    p += (
        "按下面的格式，一行一项（没有的写「无」）：\n"
        "名字：大家会怎么叫它（短；没有通用叫法就按画面起个短名；画的是机器人本人就按画面起，别用别的作品里长得像的角色的名字）\n"
        "字：图里所有的字，逐字照抄（看不清的用▢）" + TEXT_NOT + "\n"
        "画面：谁 / 什么东西、在做什么、什么表情和动作（只写要紧的）\n"
        "梗：是哪个梗 / 哪部作品 / 哪个名场面 / 哪个固定的表情包系列、出处；不认得写「不确定」（别编）\n"
        "意思：它在群聊里表达什么情绪 / 态度（有真人用它的上下文就照那个来）\n"
        "一般用来：一般什么时候发它（一句）\n"
        "跟你：图里画的就是机器人本人（照上面的规矩认），或者图里的字明着说 AI、机器人、它的名字 才写；没关系写「无」\n"
        "坑：有擦边、挖坑、钓鱼的地方才写\n"
        "收不收：适不适合机器人自己拿来当表情包发。截图、聊天记录、真人照片、擦边、带别人隐私、一大段字的写「不收：原因」；能当普通表情包用的写「收」\n"
        "把握：0~100，你对名字、梗、意思有几成把握"
    )
    if anim:
        p += "\n注意：这是一张动图（按顺序抽了几帧拼成一张）。画面那项当成一个动作过程来说（一开始…然后…最后…），不要一格一格分开讲，不要提「拼图」「第几帧」。"
    return p


_THINK = re.compile(r"<(think|thinking)>.*?</\1>", re.S | re.I)
_KEYS = {
    "名字": "name",
    "一般用来": "usage",
    "画面": "scene",
    "意思": "meaning",
    "跟你": "you",
    "把握": "conf",
    "收不收": "ok",
    "梗": "meme",
    "坑": "trap",
    "字": "text",
}
_FIELD = re.compile(
    r"(?:^|(?<=[\n。；;]))[ \t>\-*•·\d.、]*\**\s*(名字|一般用来|画面|意思|跟你|把握|收不收|梗|坑|字)\s*\**\s*[:：]"
)
_EMPTY = re.compile(r"^(无|没有|不确定|不知道|看不出|认不出|不清楚|暂无|—+|-+|/|n/?a|none)", re.I)
_NONE_YOU = re.compile(r"^(无|没|不是|与你无|和你无|跟你无|不涉及|不相关|纯(属)?(搞笑|玩梗|逗))")
_LIMIT = {"name": 20, "text": 80, "scene": 80, "meme": 60, "meaning": 60, "usage": 60, "you": 40, "trap": 40}


def _ok_of(v):
    """「收」/「不收：原因」→ (收不收, 原因)；看不懂 → (None, \"\")"""
    v = str(v or "").strip().strip("「」*")
    if not v:
        return None, ""
    if re.match(r"^(不收|不适合|不行|不能|不可以|否|别收|拒)", v):
        why = re.sub(r"^(不收|不适合|不行|不能|不可以|否|别收|拒绝?)\s*[:：，,。]?\s*", "", v)
        return False, why[:40]
    if re.match(r"^(收|适合|可以|能|行|是|ok)", v, re.I):
        return True, ""
    return None, ""


def parse_entry(raw):
    """看图模型的回复 → 词条 {name, text, scene, meme, meaning, usage, you, trap, ok, why, conf}；一项都拆不出 → None"""
    raw = _THINK.sub("", str(raw or ""))
    ms = list(_FIELD.finditer(raw))
    if not ms:
        return None
    e = {v: "" for v in _KEYS.values()}
    e.update(conf=0, ok=None, why="")
    seen = set()
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(raw)
        v = re.sub(r"\s+", " ", raw[m.end() : end]).strip().strip("*").strip().strip("。；;").strip()
        k = _KEYS[m.group(1)]
        if k in seen:  # 同一项写了两遍：只认第一遍
            continue
        seen.add(k)
        if k == "conf":
            d = re.search(r"\d{1,3}", v)
            e["conf"] = max(0, min(100, int(d.group(0)))) if d else 0
            continue
        if k == "ok":
            e["ok"], e["why"] = _ok_of(v)
            continue
        if k == "text":
            v = clean_text(v.strip("「」\"“”"))
        if k == "name":
            v = _WATERMARK.sub("", v).strip("「」\"“” ") or v
        if _EMPTY.match(v) or (k in ("you", "trap") and _NONE_YOU.match(v)):
            v = ""
        e[k] = v[: _LIMIT.get(k, 60)]
    if not any(e[k] for k in ("name", "text", "scene", "meme", "meaning")):
        return None
    return e


def from_seememe(dp):
    """「看图懂梗」词典里的词条（deep）→ 我们的格式；把握不够 / 不像样 → None
    它的词条没有「收不收」：第二道规矩（rules.judge_entry）照样会看名字、画面、意思里有没有截图、照片这类词"""
    if not isinstance(dp, dict):
        return None
    try:
        conf = max(0, min(100, int(dp.get("conf") or 0)))
    except (TypeError, ValueError):
        conf = 0
    e = {k: str(dp.get(k) or "").strip()[: _LIMIT.get(k, 60)] for k in _LIMIT}
    e["text"] = clean_text(e["text"])
    if not any(e[k] for k in ("name", "meaning", "scene")):
        return None
    e.update(conf=conf, ok=None, why="")
    return e


def usable(e):
    """认好的词条能不能拿来发：有名字或意思、把握够"""
    return bool(e) and bool(e.get("name") or e.get("meaning")) and int(e.get("conf") or 0) >= MIN_CONF
