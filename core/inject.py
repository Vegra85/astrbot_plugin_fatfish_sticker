# -*- coding: utf-8 -*-
"""给模型看的那段（只给这一轮，不进聊天记录）

作者的规矩 E1：上游给状态，下游模型自己定怎么说。这里只写事实（候选是哪几张、各是什么意思、这个群里大家什么时候发它、
你最近发过几张）和规矩（标记怎么写、一条最多一张）；不写什么时候该发、不写「适当发个表情包」这类话、不写示范句。
发不发、发哪张，模型自己看着办。
"""

HEAD = "[表情包懂你]"
MECH = (
    "发法：在回复里写「[表情包:编号]」（编号是上面的阿拉伯数字，只认这一种写法），发出去的时候这个标记换成那张图；没写就不发。"
    "一条回复最多一张，写了上面没有的编号会被去掉。"
)


def cand_line(i, L, loc):
    """一张候选 → 一行。L：词条；loc：这个群里的用法（lib.local）"""
    L, loc = L or {}, loc or {}
    parts = []
    if L.get("text"):
        parts.append(f"图上的字「{str(L['text'])[:20]}」")
    if L.get("meaning"):
        parts.append("意思：" + str(L["meaning"])[:40])
    if L.get("usage"):
        parts.append("一般用来：" + str(L["usage"])[:40])
    if int(loc.get("n") or 0):
        s = f"这个群里 {int(loc.get('people') or 0)} 个人发过 {int(loc['n'])} 次"
        if loc.get("snips"):
            s += "，发之前在聊「" + "」「".join(str(x) for x in loc["snips"][:2]) + "」"
        parts.append(s)
    else:
        parts.append("这个群里还没人发过（别的群有人发）")
    if L.get("you"):
        parts.append("画的是你（" + str(L["you"])[:20] + "）")
    return f"{i}. 「{str(L.get('name') or '没名字的那张')[:20]}」：" + "；".join(parts)


def block(lines, sent_n, window_min, last_ago=None):
    """lines：cand_line 排好的几行；sent_n：这个群最近 window_min 分钟机器人发过几张；last_ago：上一张是几秒前（没发过 None）"""
    if not lines:
        return ""
    out = [f"{HEAD} 这一轮能发的表情包（都是群里真人发过的图，按最近几句聊天挑的）："]
    out += list(lines)
    out.append(MECH)
    fact = f"现在：这个群最近 {int(window_min)} 分钟你发过 {int(sent_n)} 张表情包"
    if last_ago is not None and last_ago < 86400:
        m = int(last_ago // 60)
        fact += "（上一张是刚才发的）" if m < 1 else f"（上一张是 {m} 分钟前）"
    return "\n".join(out + [fact + "。"])
