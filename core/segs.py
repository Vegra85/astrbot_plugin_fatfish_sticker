# -*- coding: utf-8 -*-
"""从 NapCat（OneBot v11）的原始消息段里认表情包

为什么看原始消息段：AstrBot 把 QQ 商城表情（mface）整段丢掉，图片段里「是不是表情包」（sub_type）也不留。
凭据跟「看图懂梗」用的一样（「f:」+ QQ 给的文件名 / 商城表情 id）：装了它时能直接拿它词典里的词条。
"""

import hashlib
import re

# QQ 的图片文件名一般是图片内容的哈希（同一张再发一次名字不变）；「image.jpg」「0.png」这种会撞，不能当凭据
_HASHY = re.compile(r"\{?[0-9A-Fa-f][0-9A-Fa-f-]{15,}\}?(\.[A-Za-z0-9]{1,5})?")
_CQ = re.compile(r"\[CQ:(\w+)((?:,[^\]]*)?)\]")


def key_ok(file):
    return bool(file) and bool(_HASHY.fullmatch(str(file)))


def _unescape(s):
    return (
        str(s)
        .replace("&#91;", "[")
        .replace("&#93;", "]")
        .replace("&#44;", ",")
        .replace("&amp;", "&")
    )


def cq_segs(msg):
    """CQ 码字符串（NapCat 配成字符串格式上报时）→ 消息段数组"""
    out, pos = [], 0
    for m in _CQ.finditer(msg or ""):
        if m.start() > pos:
            out.append({"type": "text", "data": {"text": _unescape(msg[pos : m.start()])}})
        data = {}
        for kv in m.group(2).strip(",").split(","):
            if "=" in kv:
                k, v = kv.split("=", 1)
                data[k] = _unescape(v)
        out.append({"type": m.group(1), "data": data})
        pos = m.end()
    if pos < len(msg or ""):
        out.append({"type": "text", "data": {"text": _unescape(msg[pos:])}})
    return out


def raw_segs(raw):
    """AstrBot 留着的原始事件（aiocqhttp 的 Event，像 dict）→ 消息段数组；拿不到 → []"""
    try:
        msg = raw.get("message") if hasattr(raw, "get") else None
    except Exception:
        msg = None
    if isinstance(msg, list):
        return [s for s in msg if isinstance(s, dict)]
    if isinstance(msg, str):
        return cq_segs(msg)
    return []


def is_sticker_image(d):
    """图片段是不是表情包：NapCat 给 sub_type=1，或者摘要写着「[动画表情]」这类"""
    d = d or {}
    return str(d.get("sub_type")) == "1" or "表情" in str(d.get("summary") or "")


def _url_key(url):
    return "u:" + hashlib.sha1(str(url).encode("utf-8", "ignore")).hexdigest()[:20]


def stickers_in(segs, most=3):
    """→ [{"key": 凭据（可能是空的：要下载下来按内容算）, "kind": "mface" / "image", "url": 下载地址,
           "file": QQ 给的文件名, "name": 商城表情的官方名字}]，最多 most 张（一条消息刷屏一样的十张只算前几张）"""
    return _items(segs, most, any_image=False)


def images_in(segs, most=1):
    """消息里的图（批次 7，「/表情包 收」用）：跟 stickers_in 一样的格式，但图片段不看 sub_type（普通图也算，收不收交给规则）"""
    return _items(segs, most, any_image=True)


def _items(segs, most, any_image=False):
    out = []
    for s in segs or ():
        if not isinstance(s, dict):
            continue
        t, d = s.get("type"), s.get("data") or {}
        if not isinstance(d, dict):
            continue
        url = str(d.get("url") or "")
        if t == "mface":
            eid = str(d.get("emoji_id") or "")
            name = str(d.get("summary") or "").strip().strip("[]［］")[:20]
            if key_ok(eid):
                key = "f:" + eid[:100]
            elif url:
                key = _url_key(url)  # 商城表情的地址是固定的（不带一次性的 rkey），能当凭据
            else:
                continue
            out.append({"key": key, "kind": "mface", "url": url, "file": eid, "name": name})
        elif t == "image" and (any_image or is_sticker_image(d)):
            file = str(d.get("file") or "")
            key = "f:" + file[:100] if key_ok(file) else ""
            if not url and not file:
                continue
            out.append({"key": key, "kind": "image", "url": url, "file": file, "name": ""})
        if len(out) >= most:
            break
    return out


def msg_segs(d):
    """OneBot get_msg 的返回 → 那条消息的消息段（数组或 CQ 码字符串都认）；不是 dict → []"""
    if not isinstance(d, dict):
        return []
    msg = d.get("message")
    if isinstance(msg, list):
        return [s for s in msg if isinstance(s, dict)]
    if isinstance(msg, str):
        return cq_segs(msg)
    return []


def plain_text(segs):
    """消息里的字（不含 @、图）"""
    return "".join(
        str((s.get("data") or {}).get("text") or "")
        for s in segs or ()
        if s.get("type") in ("text", "plain")
    ).strip()


def at_ids(segs):
    return [str((s.get("data") or {}).get("qq") or "") for s in segs or () if s.get("type") == "at"]


def reply_id(segs):
    """消息里引用（回复）的那条的消息编号（OneBot reply 段的 data.id，统一成字符串）；没引用 → ''（sticker-07：回复机器人那张图发「禁」）"""
    for s in segs or ():
        if isinstance(s, dict) and s.get("type") == "reply":
            v = (s.get("data") or {}).get("id") if isinstance(s.get("data"), dict) else None
            v = "" if v is None else str(v).strip()
            if v:
                return v
    return ""


def image_names(segs):
    """消息里每张图（图片段 / 商城表情）能拿来对号的字：QQ 给的文件名、md5（有的 NapCat 带）、商城表情 id → 去重的列表"""
    out = []
    for s in segs or ():
        if not isinstance(s, dict) or s.get("type") not in ("image", "mface"):
            continue
        d = s.get("data") if isinstance(s.get("data"), dict) else {}
        for k in ("file", "md5", "file_unique", "emoji_id"):
            v = str(d.get(k) or "").strip()
            if v and v not in out:
                out.append(v)
    return out


def msg_info(d):
    """OneBot get_msg 的返回（被回复的那条）→ {"time": 秒（拿不到 0）, "sender": 谁发的（字符串，拿不到 ''）, "names": image_names}；
    不是 dict → None。message 是消息段数组或 CQ 码字符串都认"""
    if not isinstance(d, dict):
        return None
    try:
        t = int(float(d.get("time") or 0))
    except (TypeError, ValueError, OverflowError):
        t = 0
    sender = d.get("sender") if isinstance(d.get("sender"), dict) else {}
    uid = sender.get("user_id", d.get("user_id"))
    msg = d.get("message")
    segs = [s for s in msg if isinstance(s, dict)] if isinstance(msg, list) else cq_segs(msg) if isinstance(msg, str) else []
    return {"time": t, "sender": "" if uid is None else str(uid).strip(), "names": image_names(segs)}
