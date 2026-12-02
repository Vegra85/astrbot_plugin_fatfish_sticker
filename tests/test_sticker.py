#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表情包懂你的单测（不用装 AstrBot，几秒钟；要 Pillow）：python tests/test_sticker.py [插件目录 默认上一层]
图都是程序画的（tests/fakeimg.py），人名、群号、QQ 号都是编的。"""

import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import entry as E  # noqa: E402
from core import export as X  # noqa: E402
from core import imgfeat as F  # noqa: E402
from core import inject as INJ  # noqa: E402
from core import marker as M  # noqa: E402
from core import rules as R  # noqa: E402
from core import search as S  # noqa: E402
from core import segs as SG  # noqa: E402
from core.lib import Library, Writer, conv_key, day_of  # noqa: E402
from core.conf import streaming_on  # noqa: E402

import fakeimg as I  # noqa: E402

RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0  # 一个固定的时刻（2025-11 某天，北京时间白天）
G1, G2 = "7001", "7002"
U1, U2, U3, U4 = "10001", "20002", "30003", "40004"
UMO1, UMO2 = "napcat:GroupMessage:7001", "napcat:GroupMessage:7002"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def learned(name, meaning="", usage="", text="", conf=80, **kw):
    d = {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}
    d.update(kw)
    return d


def lib_with(entries, clock=None, min_people=2):
    """entries：[(凭据, 词条, [上下文 said…])] → 一个都认好、存了图的库"""
    lib = Library(min_people=min_people, daily=10, clock=clock or Clock())
    ids = []
    for key, L, said in entries:
        eid = lib.create([key], "image", {"md5": key[-8:] * 4, "dh": ""})
        for i, s in enumerate(said or []):
            lib.use(eid, lib.make_ctx(G1, lib.hid(f"u{i}"), [], s))
        lib.set_file(eid, eid + ".png")
        lib.set_learned(eid, L, "model")
        ids.append(eid)
    return lib, ids


# ═════════════════════════════════════════════════════════════════════════
print("[1 字符双字词 + BM25 打分和排序]")
g = S.grams("上班好累想摸鱼 ok 233 啊")
check(
    {"上班", "好累", "摸鱼"} <= set(g) and "ok" in g and "233" in g and "啊" in g and "上" not in g,
    "「上班好累想摸鱼」→ 上班 / 好累 / 摸鱼 …（双字词）；英文数字整词；单独一个字的保留",
    g,
)
check("我们" not in S.grams("我们去吃饭") and "表情" not in S.grams("[表情包]"), "太常见的双字词（我们）、聊天里的「[表情包]」不算数")
lib, (a, b, c) = lib_with(
    [
        ("f:AAAAAAAAAAAAAAAAAAAA.png", learned("摸鱼猫", "表示自己在偷懒摸鱼", "有人说上班好累不想干活的时候", "摸鱼中"), ["又要开会了", "不想上班"]),
        ("f:BBBBBBBBBBBBBBBBBBBB.png", learned("狗头", "开玩笑别当真", "说完玩笑话保命"), ["你是笨蛋吧"]),
        ("f:CCCCCCCCCCCCCCCCCCCC.png", learned("翻白眼", "无语、懒得理", "听到离谱的话"), ["这也太离谱了"]),
    ]
)
got, why = lib.candidates(UMO1, "上班好累 想摸鱼", t=T0)
check(got and got[0] == a, "「上班好累 想摸鱼」→ 摸鱼猫排第一", (got, why))
got, _ = lib.candidates(UMO1, "开玩笑的啦 别当真", t=T0)
check(got and got[0] == b, "「开玩笑的啦 别当真」→ 狗头排第一", got)
got, _ = lib.candidates(UMO1, "这也太离谱了吧", t=T0)
check(got and got[0] == c, "「这也太离谱了吧」→ 翻白眼排第一（真人用法里的话也算数）", got)
got, why = lib.candidates(UMO1, "今天天气不错", t=T0)
check(got == [] and why == "nomatch", "跟聊天对不上的不凑数：没有候选（nomatch）", (got, why))
got, _ = lib.candidates(UMO1, "嗯", recent=["不想上班 好累"], t=T0)
check(got and got[0] == a, "他这句没对上、前面几句对上了：也给（最近几句都算）", got)
q = S.query_of("想摸鱼", ["上班好累"], drop=())
check(q.get("摸鱼") == 2.0 and q.get("上班") == 1.0, "他这句话里的词权重 ×2、前面几句 ×1", q)
q = S.query_of("小柿子你好呀", drop=["小柿子"])
check("柿子" not in q and "小柿" not in q and "你好" in q, "机器人自己的名字不算查询词（「小柿子你好」别对上画着柿子的图）", q)
# 名字里有 > 只有真人用法里有
lib2, (x1, x2) = lib_with(
    [
        ("f:DDDDDDDDDDDDDDDDDDDD.png", learned("摸鱼", "偷懒"), []),
        ("f:EEEEEEEEEEEEEEEEEEEE.png", learned("加油", "鼓励"), ["别摸鱼了快干活"]),
    ]
)
got = S.rank(lib2.index(), S.query_of("摸鱼"), k=5)
check(got and got[0][0] == x1 and (len(got) == 1 or got[0][1] > got[1][1]), "名字里就是「摸鱼」的比只在真人用法里提过的分高（名字权重 ×3）", got)
# 发得多的往后排
lib3, (y1, y2) = lib_with(
    [
        ("f:FFFFFFFFFFFFFFFFFFFF.png", learned("好耶", "开心"), []),
        ("f:GGGGGGGGGGGGGGGGGGGG.png", learned("好耶", "开心"), []),
    ]
)
lib3.items[y1]["sent"] = 30
got = S.rank(lib3.index(), S.query_of("好耶"), k=2, wear={y1: 30, y2: 0})
check(got and got[0][0] == y2, "一样对得上：机器人发得少的那张排前面（老是那几张也腻）", got)
docs = {"m": "摸鱼猫 表示自己在偷懒摸鱼".split(), "g": "狗头 开玩笑别当真".split()}
check(
    not (set("上班好累想摸鱼".split()) & set(docs["m"])) and "摸鱼" in S.grams("上班好累想摸鱼"),
    "回退检查：按空格分词（不装 jieba 又不切双字词）「上班好累想摸鱼」一个词都对不上；双字词对得上",
)

# ═════════════════════════════════════════════════════════════════════════
print("\n[2 dHash 合并（QQ 压缩过的同一张）]")
orig = I.sticker_png(1)
small = I.recompress(orig, size=200, quality=55)
other = I.sticker_png(2, caption=2)
fo, fs, ft = F.analyze(orig), F.analyze(small), F.analyze(other)
check(fo["md5"] != fs["md5"], "压缩过的那份 md5 不一样（按内容哈希认不出是同一张）")
check(F.ham(fo["dh"], fs["dh"]) <= 6, f"长相指纹只差 {F.ham(fo['dh'], fs['dh'])} 位（≤ 6 算同一张）")
check(F.ham(fo["dh"], ft["dh"]) > 6, f"另一张表情包差 {F.ham(fo['dh'], ft['dh'])} 位：不算同一张")
lib = Library(min_people=2, clock=Clock())
e1 = lib.create(["f:" + "A1" * 10 + ".png"], "image", fo)
check(lib.near(fs["dh"], fs) == e1, "压缩过的那份 → 找到原来那条")
check(lib.near(ft["dh"], ft) is None, "别的表情包 → 找不到（新建一条）")
solid = F.analyze(I._bytes(I.Image.new("RGB", (120, 120), (200, 30, 30))))
lib.create(["f:" + "B2" * 10 + ".png"], "image", solid)
solid2 = F.analyze(I._bytes(I.Image.new("RGB", (100, 100), (30, 200, 30))))
check(F.flat_hash(solid["dh"]) and lib.near(solid2["dh"], solid2) is None, "纯色、没图案的（指纹全 0）谁跟谁都像：不合并")
gif = F.analyze(I.anim_gif(seed=1, size=240))
check(lib.near(gif["dh"], gif) is None, "动图和静图长得再像也不合并")
wide = dict(fs, w=400, h=200)
check(lib.near(fs["dh"], wide) is None, "长宽比差很多的不合并")
# 走一遍：两个人各发一份（一份原图、一份压缩过的）→ 合成一条、够两个人 → 该认了
lib = Library(min_people=2, clock=Clock())
k1, k2 = "f:" + "C3" * 10 + ".png", "f:" + "D4" * 10 + ".jpg"
eid = lib.create([k1, "m:" + fo["md5"]], "image", fo)
lib.use(eid, lib.make_ctx(G1, lib.hid(U1), ["又要开会了"], ""))
check(not lib.due(eid), "第一个人发了：还不该认（默认要 2 个人）")
check(lib.by_key(k2) is None and lib.by_key("m:" + fs["md5"]) is None, "回退检查：只按文件名 / md5 认，压缩过的那份对不上（会被当成另一张，各只有 1 个人）")
same = lib.near(fs["dh"], fs)
lib.add_keys(same, [k2, "m:" + fs["md5"]])
lib.use(same, lib.make_ctx(G1, lib.hid(U2), ["好困"], ""))
check(same == eid and lib.people(eid) == 2 and lib.due(eid), "第二个人发的是压缩过的那份：按指纹合进同一条，够 2 个人了 → 该认了")
check(lib.by_key(k2) == eid and lib.by_key("m:" + fs["md5"]) == eid, "以后这份的文件名、md5 也直接认得出")

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 不收的规矩：不调模型先用规则挡]")
cases = {
    "画的表情包（PNG）": (I.sticker_png(1), ""),
    "表情包两行配字、500×500": (I.sticker_png(3, size=500, caption=2), ""),
    "被 QQ 压得很狠的表情包（JPEG 30）": (I.recompress(I.sticker_png(5, size=300, caption=2), quality=30), ""),
    "动图表情包": (I.anim_gif(), ""),
    "三行字的文字表情包": (I.wordy(lines=3), ""),
    "整屏手机截图 1080×2340": (I.screenshot(), "截图"),
    "裁过的聊天记录截图 1080×1200": (I.screenshot(seed=6, h=1200), "截图"),
    "一大段字（7 行）": (I.wordy(lines=7), "字太多"),
    "照片 800×600": (I.photo(), "照片"),
    "小照片 300×300": (I.photo(w=300, h=300), "照片"),
}
for name, (data, want) in cases.items():
    why = R.judge_feat(F.analyze(data))
    ok = (not why) if not want else (want in why)
    check(ok, f"{name} → {why or '收'}", F.analyze(data))
f_shot = F.analyze(I.screenshot())
check(R.judge_feat(f_shot, screenshot=False, text=False) == "", "把「截图」「字太多」两个开关关掉：截图也收（开关管用）")
check(R.judge_feat(F.analyze(I.photo()), photo=False) == "", "把「照片」开关关掉：照片也收")
check(F.analyze(b"<html>expired</html>") is None and not F.is_image(b"GIF89a-not-really"), "下下来的不是图片（过期链接给的网页）：不算一张")
print("  —— 第二道（认图以后看词条）——")
check("不收" in R.judge_entry(learned("聊天截图", ok=False, why="是聊天记录")), "看图模型说「不收：是聊天记录」→ 不收")
check("坑" in R.judge_entry(learned("某图", trap="擦边")), "写着有坑（擦边）→ 不收")
check("写着「自拍」" in R.judge_entry(learned("某人自拍", meaning="一张猫")), "名字里写着自拍 → 不收（照参考实现的收录条件）")
check("写着「照片」" in R.judge_entry(learned("某图", meaning="一张生活照片")), "意思里写着照片 → 不收")
check("字太多" in R.judge_entry(learned("长文", text="今天我要说一件很重要的事情大家都给我听好了千万不要走开")), "图里的字超过 24 个 → 字太多")
check(R.judge_entry(learned("狗头", "开玩笑", text="保命")) == "", "正常的表情包词条：收")

# ═════════════════════════════════════════════════════════════════════════
print("\n[4 标记：只认「[表情包:数字]」这一种写法，别的一律不碰]")
for text, want, parts in [
    ("我也想摸鱼[表情包:1]", [1], ["我也想摸鱼", 1]),
    ("[表情包：2]", [2], [1]),
    ("[表情包:3]好吧", [3], [1, "好吧"]),
    ("a [表情包:1] b", [1], ["a", 1, "b"]),
]:
    out, picks = M.resolve(text, 3)
    check(picks == want and M.split(out) == parts, f"「{text}」→ 第 {want} 张（半角 / 全角冒号都认）", (out, picks))
KEEP = [
    "[表情:微笑]",
    "[贴图]",
    "【表情包】今天也要开心",
    "[表情包]",
    "[表情包:狗头]",
    "[表情:2]",
    "[贴图:3]",
    "（表情包：1）",
    "[[表情包:1]]",
    "［表情包：１］",
    "[表情包 1]",
    "[表情包:1号]",
    "哈哈[表情]",
    "看[图片]",
    "&&happy&&",
    "我[笑]了",
]
for keep in KEEP:
    same = all(M.resolve(keep, n) == (keep, []) for n in (0, 3)) and not M.has_marker(keep) and M.strip_all(keep) == keep
    check(same, f"不是这个写法：「{keep}」原样不动（给没给候选都一样）", [M.resolve(keep, n) for n in (0, 3)])
check(not M.has_marker("[贴图]") and M.resolve("[贴图]", 0) == ("[贴图]", []), "整条只有「[贴图]」：整条照发（不会被清空、不会整条不发）")
check(M.resolve("我也想摸鱼[表情包:1]", 0) == ("我也想摸鱼", []), "这一轮没给候选（插件关着 / 群没开 / 私聊 / 对不上）：严格写法的也只是去掉、不发图")
check(M.resolve("[表情包:1]", 0) == ("", []), "没给候选、整条只有严格写法的标记：去掉以后是空的（这一轮不发）")
out, picks = M.resolve("前面 [表情包:7] 后面", 3)
check(picks == [] and out == "前面 后面", "编号不在候选里（7）：去掉，前后的话接上", (out, picks))
out, picks = M.resolve("[表情包:1][表情包:2]", 3)
check(picks == [1] and out.count(M.PH_L) == 1, "写了两张：只发第一张，第二个标记去掉", (out, picks))
check(M.split(M.resolve("[表情包:1]", 3)[0]) == [1], "整条只剩标记 → 只剩一张图（没有空的文字段）")
check(M.strip_all("好的 [表情包:1] " + M.PH_L + "1" + M.PH_R + " 嗯") == "好的 嗯", "兜底：占位符和标记一起去掉")
# v0.1.0 的宽松认法（原样抄过来）：全角括号、【】、「表情」「贴图」、没编号的都当成我们的标记删掉
OLD = re.compile(r"[ \t]*[\[［【〔〖]{1,2}\s*(表情包?|贴图)\s*([:：#＃\-—_\s]*)([^\[\]［］【】〔〕〖〗\n]{0,16}?)\s*[\]］】〕〗]{1,2}")
eaten = [k for k in ("[表情:微笑]", "[贴图]", "【表情包】今天也要开心") if any(not (m.group(1) == "表情" and not m.group(3).strip()) for m in OLD.finditer(k))]
check(len(eaten) == 3, "回退检查：v0.1.0 的宽松认法会把「[表情:微笑]」「[贴图]」「【表情包】…」当成标记删掉（整条只有「[贴图]」就整条不发）", eaten)
# 表情包管理器开了「过滤所有标签」：在模型回完那一步把 && && / [] / () / :: 都删掉（照它 5.3.x 的正则写的）
MM = re.compile(r"&&[^&\r\n]{1,256}&&|\[[^\[\]\r\n]{1,256}\]|\([^()\r\n]{1,256}\)|(?<![\w:]):[^:\s]{1,256}:(?![\w:])")
raw = "我也想摸鱼[表情包:1]"
check(M.resolve(MM.sub("", raw), 3)[1] == [], "回退检查：标记原样留到发送前的话，表情包管理器的「过滤所有标签」先把它删了 → 发不出图")
out, picks = M.resolve(raw, 3)
check(M.split(MM.sub("", out)) == ["我也想摸鱼", 1], "先换成占位符：它删完方括号，占位符还在 → 照样换成图")

# ═════════════════════════════════════════════════════════════════════════
print("\n[5 冷却和频率上限]")
clock = Clock()
lib, (a, b, c) = lib_with(
    [
        ("f:HHHHHHHHHHHHHHHHHHHH.png", learned("摸鱼猫", "偷懒摸鱼", "上班累的时候"), []),
        ("f:IIIIIIIIIIIIIIIIIIII.png", learned("摸鱼狗", "摸鱼被抓", "上班摸鱼的时候"), []),
        ("f:JJJJJJJJJJJJJJJJJJJJ.png", learned("摸鱼鱼", "摸鱼", "想摸鱼的时候"), []),
    ],
    clock=clock,
)
kw = dict(k=5, cooldown=30 * 60, rate_max=2, window=10 * 60)
got, _ = lib.candidates(UMO1, "想摸鱼", **kw)
check(set(got) == {a, b, c}, "三张都对得上：都给", got)
lib.note_sent(a, UMO1)
got, _ = lib.candidates(UMO1, "想摸鱼", **kw)
check(a not in got and set(got) == {b, c}, "刚在这个群发过摸鱼猫：30 分钟内不再给它，别的照给", got)
got, _ = lib.candidates(UMO2, "想摸鱼", **kw)
check(a in got, "别的群不受影响", got)
check(lib.sent_count(UMO1, 600) == 1 and abs(lib.last_sent(UMO1) - 0) < 1, "这个群最近 10 分钟发过 1 张、上一张是刚才")
clock.t += 60
lib.note_sent(b, UMO1)
got, why = lib.candidates(UMO1, "想摸鱼", **kw)
check(got == [] and why == "rate", "10 分钟里已经发了 2 张：这一轮一张都不给（rate）", (got, why))
clock.t += 10 * 60
got, why = lib.candidates(UMO1, "想摸鱼", **kw)
check(c in got and a not in got and b not in got, "过了 10 分钟：频率放开；摸鱼猫、摸鱼狗还在 30 分钟冷却里", got)
clock.t += 30 * 60
got, _ = lib.candidates(UMO1, "想摸鱼", **kw)
check(a in got and b in got, "冷却过了：又能给了", got)
got, why = lib.candidates(UMO1, "想摸鱼", **dict(kw, rate_max=0))
check(got and why == "", "频率上限填 0 = 不限")
lib.ban(c, True)
got, _ = lib.candidates(UMO1, "想摸鱼", **kw)
check(c not in got, "禁用了的不给", got)
lib.ban(c, False)
got, _ = lib.candidates(UMO1, "想摸鱼", exists=lambda e: e and e["id"] != c, **kw)
check(c not in got, "图文件没了的不给", got)

print("  —— 按群记：开了 AstrBot 的「会话隔离」，群里 unified_msg_origin 是「发送者_群号」——")
ISO_A, ISO_B = "napcat:GroupMessage:10001_7001", "napcat:GroupMessage:20002_7001"
kA, kB = conv_key(ISO_A, G1, "napcat"), conv_key(ISO_B, G1, "napcat")
check(kA == kB == UMO1, "同一个群里两个人：同一个键（跟没开会话隔离时的一样）", (kA, kB))
check(conv_key(ISO_A, G1, "") == UMO1, "拿不到平台 id：从 unified_msg_origin 里取")
check(conv_key("napcat:FriendMessage:10001", "", "napcat") == "napcat:FriendMessage:10001", "私聊照旧按人")
clock = Clock()
lib, (a, b) = lib_with(
    [
        ("f:RRRRRRRRRRRRRRRRRRRR.png", learned("摸鱼猫", "偷懒摸鱼", "上班累的时候"), []),
        ("f:SSSSSSSSSSSSSSSSSSSS.png", learned("摸鱼狗", "摸鱼被抓", "上班摸鱼的时候"), []),
    ],
    clock=clock,
)
lib.note_sent(a, kA)  # 阿木 @ 了一次，机器人发了摸鱼猫
got, _ = lib.candidates(kB, "想摸鱼", **kw)
check(a not in got and lib.sent_count(kB, 600) == 1, "小橙紧接着 @：这个群刚发过摸鱼猫 → 不给它；「这个群最近发过 1 张」", (got, lib.sent_count(kB, 600)))
lib.note_sent(b, kB)
got, why = lib.candidates(conv_key("napcat:GroupMessage:30003_7001", G1, "napcat"), "想摸鱼", **kw)
check(got == [] and why == "rate", "第三个人 @：这个群 10 分钟已经 2 张了 → 一张都不给", (got, why))
got, _ = lib.candidates(ISO_B.replace("20002", "40004"), "想摸鱼", **kw)
check(a in got, "回退检查：v0.1.0 按 unified_msg_origin 记 → 换个人就是新的键，同一张又给、上限每人各算", got)

print("  —— 放图之前再查一次：同一个群两条回复几乎同时完成 ——")
clock = Clock()
lib, (a, b) = lib_with(
    [
        ("f:TTTTTTTTTTTTTTTTTTTT.png", learned("摸鱼猫", "偷懒摸鱼"), []),
        ("f:UUUUUUUUUUUUUUUUUUUU.png", learned("摸鱼狗", "摸鱼被抓"), []),
    ],
    clock=clock,
)
bk = dict(cooldown=30 * 60, rate_max=1, window=10 * 60)
r1, r2 = lib.blocked(a, UMO1, **bk), lib.blocked(a, UMO1, **bk)
check(r1 == "" and r2 == "", "回退检查：两条回复都是在谁都还没放图的时候「模型回完」→ 只在那时查一次的话两条都能发（同一张连发）")
lib.note_sent(a, UMO1)  # 第一条放了图
check("刚发过" in lib.blocked(a, UMO1, **bk), "第二条放图之前紧挨着再查：这张刚发过 → 只去掉标记、不放图", lib.blocked(a, UMO1, **bk))
check("已经发了 1 张" in lib.blocked(b, UMO1, **bk), "换一张也不行：这个群的上限（10 分钟 1 张）满了", lib.blocked(b, UMO1, **bk))
check(lib.blocked(a, UMO2, **bk) == "", "别的群不受影响")
lib.ban(b, True)
check("不能发" in lib.blocked(b, UMO2, **bk), "禁用了的：放图之前也挡住")

# ═════════════════════════════════════════════════════════════════════════
print("\n[6 词条解析]")
raw = (
    "<think>先看看</think>名字：摸鱼猫\n字：「摸鱼中」\n画面：一只猫趴在键盘上睡觉\n梗：上班摸鱼\n意思：表示自己在偷懒\n"
    "一般用来：有人说上班好累的时候\n跟你：无\n坑：无\n收不收：收\n把握：85"
)
e = E.parse_entry(raw)
check(
    e and e["name"] == "摸鱼猫" and e["text"] == "摸鱼中" and e["meme"] == "上班摸鱼" and e["usage"].startswith("有人说")
    and e["you"] == "" and e["trap"] == "" and e["ok"] is True and e["conf"] == 85,
    "标准格式：每项都拆对；「无」→ 空；<think> 去掉",
    e,
)
e = E.parse_entry("1. **名字**：狗头\n2. **意思**：开玩笑\n3. **把握**：150\n4. **收不收**：收（普通表情包）")
check(e and e["name"] == "狗头" and e["meaning"] == "开玩笑" and e["conf"] == 100 and e["ok"] is True, "编号列表 + 加粗的写法也认；把握超过 100 按 100", e)
e = E.parse_entry("名字：聊天截图。字：1、2、3、4。意思：不确定。收不收：不收：是聊天记录截图。把握：30")
check(e and e["text"] == "" and e["meaning"] == "" and e["ok"] is False and "聊天记录" in e["why"], "一行写完也认；帧号「1、2、3、4」不算字；「不收：原因」拆出原因", e)
e = E.parse_entry("名字：哭哭（AI生成）\n字：AI生成\n画面：一个人在哭")
check(e and e["name"] == "哭哭" and e["text"] == "", "角落的「AI生成」水印不算字、不进名字", e)
e = E.parse_entry("名字：某图\n跟你：图里画的就是机器人本人，发色和猫耳发箍都对上了")
check(e and e["you"].startswith("图里画的"), "「跟你」写了就留着（画的是机器人自己）", e)
check(E.parse_entry("抱歉，我无法查看这张图片。") is None and E.parse_entry("") is None, "拆不出任何一项（模型拒绝了 / 空的）→ None")
check(E.usable(learned("x", conf=60)) and not E.usable(learned("x", conf=30)), "把握 < 50 的不拿来发")
dp = {"name": "摸鱼鱼", "text": "1、2、3", "scene": "一条鱼躺着", "meme": "上班摸鱼", "meaning": "偷懒", "usage": "上班时", "conf": 80, "cap": "…"}
s = E.from_seememe(dp)
check(s and s["name"] == "摸鱼鱼" and s["text"] == "" and s["conf"] == 80 and s["ok"] is None, "看图懂梗词典里的词条 → 我们的格式（帧号照样去掉）", s)
check(E.from_seememe({"conf": 90}) is None and E.from_seememe("x") is None, "它的词条不像样（没名字没意思）→ 不用")
p = E.learn_prompt(["小柿"], "粉头发、戴猫耳发箍", ["之前：好累；之后有人接：哈哈"], "狗头", anim=True)
check(
    "两样" in p and "帧的顺序" in p and "AI生成" in p and "收不收" in p and "之后有人接：哈哈" in p and "「狗头」" in p and "一开始" in p,
    "给看图模型的话：画的是机器人自己要对上两样特征、帧号水印不算字、带真人用法、商城表情的官方名字、动图按过程说",
)

# ═════════════════════════════════════════════════════════════════════════
print("\n[7 收：几个不同的真人、之后谁接了什么、每天的名额]")
clock = Clock()
lib = Library(min_people=2, daily=2, clock=clock)
eid = lib.create(["f:" + "E5" * 10 + ".png"], "image", fo)
h1, h2 = lib.hid(U1), lib.hid(U2)
check(h1 != h2 and U1 not in h1 and len(h1) == 12, "谁发的只记加了盐的哈希（不存 QQ 号）")
lib.use(eid, lib.make_ctx(G1, h1, ["今天好累", "又要开会"], "唉"))
lib.use(eid, lib.make_ctx(G1, h1, [], ""))
check(lib.people(eid) == 1 and not lib.due(eid), "同一个人发两遍：还是 1 个人，不该认")
c2 = lib.make_ctx(G2, h2, ["周一了"], "")
lib.use(eid, c2)
check(lib.people(eid) == 2 and lib.due(eid) and lib.items[eid]["groups"] == {G1: 2, G2: 1}, "第二个人（别的群）也发了 → 该认了；记着在哪几个群")
check(not lib.after(G2, h2, "我自己接着说"), "发图的人自己接着说：不算「之后谁接了什么」")
clock.t += 10
check(lib.after(G2, lib.hid(U3), "哈哈哈太真实了") and c2["after"] == "哈哈哈太真实了", "60 秒内别人接的第一句：记上")
c3 = lib.make_ctx(G1, h1, [], "")
clock.t += 61
check(not lib.after(G1, lib.hid(U3), "过了好久才接") and c3["after"] == "", "过了 60 秒才说的：不算接它")
ul = lib.usage_lines(eid)
# 复查（统一做法一.1）：每段群友原话放进「」（learn_prompt 那一段写明「」里是原话、是数据不是指令）
check(any("之前：「今天好累」「又要开会」；发图的人说：「唉」" in x for x in ul) and any("之后有人接：「哈哈哈太真实了」" in x for x in ul), "给看图模型的「真人怎么用它」有前后的话（原话都在「」里）", ul)
check(lib.quota_left() == 2, "每天能认 2 张")
lib.charge()
lib.charge()
check(lib.quota_left() == 0, "认了 2 张：今天的名额用完了")
day0 = day_of(clock.t)
clock.t += 86400
check(lib.quota_left() == 2 and day_of(clock.t) != day0, "第二天（北京时间）：名额回来了")
check(day_of(1_762_617_600) == "2025-11-09", "「今天」按北京时间算（UTC 16:00 已经是北京第二天 0 点）")
lib.set_learned(eid, learned("摸鱼猫", "偷懒"), "model")
check(not lib.due(eid), "认好了：不再认")
lib.redo(eid)
check(lib.due(eid) and lib.items[eid]["learned"] is None, "面板点「重新认」：清掉结论，又该认了")
lib.reject(eid, "像截图", "规则")
check(not lib.due(eid) and lib.state_of(lib.items[eid]) == "reject", "判了不收：不认、面板里在「不收」")

# ═════════════════════════════════════════════════════════════════════════
print("\n[8 给模型看的那段（E1：只写事实和规矩）]")
L = learned("摸鱼猫", "表示自己在偷懒", "有人说上班累的时候", "摸鱼中")
line = INJ.cand_line(1, L, {"n": 3, "people": 2, "snips": ["好累", "不想上班"]})
check(line.startswith("1. 「摸鱼猫」：") and "这个群里 2 个人发过 3 次" in line and "「好累」「不想上班」" in line and "图上的字「摸鱼中」" in line, "一行候选：编号、名字、字、意思、一般用来、这个群里谁什么时候发它", line)
line2 = INJ.cand_line(2, learned("狗头", "开玩笑"), {"n": 0, "people": 0, "snips": []})
check("这个群里还没人发过" in line2, "这个群没人发过的：照实说", line2)
blk = INJ.block([line, line2], 0, 10, None)
check(blk.startswith(INJ.HEAD) and "[表情包:1]" in blk and "最近 10 分钟你发过 0 张" in blk and "最多一张" in blk, "整段：候选 + 标记怎么写（例子用这一轮真有的编号）+ 你最近发过几张", blk)
blk2 = INJ.block([line], 1, 10, 125)
check("发过 1 张" in blk2 and "上一张是 2 分钟前" in blk2, "发过的：几张、上一张多久以前", blk2)
bad = ["适当", "可以发", "记得", "试试", "建议", "最好", "应该发", "别忘", "语气", "比如", "例如", "你可以", "活跃气氛", "多发"]
check(not any(w in blk for w in bad), "E1：没有「适当发个表情包」「你可以…」「语气…」这类指令、没有示范句", [w for w in bad if w in blk])
check(INJ.block([], 0, 10) == "", "没候选：什么都不加")

# ═════════════════════════════════════════════════════════════════════════
print("\n[9 导出成表情包管理器的包]")
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    imgs = tmp / "stickers"
    imgs.mkdir()
    lib, ids = lib_with(
        [
            ("f:KKKKKKKKKKKKKKKKKKKK.png", learned("摸鱼猫", "偷懒", "上班累"), []),
            ("f:LLLLLLLLLLLLLLLLLLLL.png", learned("摸鱼猫", "偷懒2"), []),
            ("f:MMMMMMMMMMMMMMMMMMMM.png", learned("狗头[保命]/&&", "开玩笑"), []),
        ]
    )
    for i, eid in enumerate(ids):
        (imgs / (eid + ".png")).write_bytes(I.sticker_png(10 + i))
    got = X.build([lib.items[k] for k in ids], imgs, tmp / "out.zip")
    z = zipfile.ZipFile(tmp / "out.zip")
    man = json.loads(z.read("manifest.json"))
    cats = man.get("categories") or {}
    files = [n for n in z.namelist() if n.startswith("memes/")]
    check(got["n"] == 3 and len(cats) == 3 and len(files) == 3, "三张 → 三个分类、三张图", (got, files))
    check(
        re.fullmatch(r"[a-z0-9._-]{2,64}", man["id"]) and man["name"] and man["version"] and all(isinstance(v, dict) and v.get("description") for v in cats.values()),
        "manifest.json：id 只有小写字母数字点横线、有 name / version、每个分类有描述（照它的校验规则）",
        man,
    )
    check({"摸鱼猫", "摸鱼猫2"} <= set(cats) and all(not re.search(r"[&\[\]()/\\:]", k) for k in cats), "重名的加个 2；分类名里它当标记用的 & [ ] ( ) : 和路径符号都去掉", list(cats))
    check(all(any(f.startswith(f"memes/{k}/") for f in files) for k in cats), "每个分类的图在 memes/<分类>/ 里")
    tr = json.loads(z.read("meme_pack_export.json"))
    check(tr["format"] == "astrbot-meme-pack" and tr["format_version"] == 2 and json.loads(z.read("memes_data.json")), "带新版导出说明（astrbot-meme-pack v2）和旧版的 memes_data.json")
    z.close()  # Windows 上不关的话，删临时目录时 out.zip 还被占着（WinError 32）
    check(X.build([], imgs, tmp / "none.zip")["n"] == 0 and not (tmp / "none.zip").exists(), "一张能发的都没有：不写文件")

# ═════════════════════════════════════════════════════════════════════════
print("\n[10 存档]")
lib, ids = lib_with([("f:NNNNNNNNNNNNNNNNNNNN.png", learned("摸鱼猫", "偷懒"), ["好累"])])
lib.note_sent(ids[0], UMO1)
d = json.loads(json.dumps(lib.dump(), ensure_ascii=False))
lib2 = Library(min_people=2, clock=Clock())
lib2.load(d)
check(
    lib2.salt == lib.salt and lib2.items.keys() == lib.items.keys() and lib2.by_key("f:NNNNNNNNNNNNNNNNNNNN.png") == ids[0]
    and lib2.sent_count(UMO1, 600) == 1 and lib2.usable(lib2.items[ids[0]]),
    "存了再读：词条、凭据、发图记录、盐都在（重启以后冷却照算、人头照数）",
)
d["items"][ids[0]]["people"] = "坏了"
d["items"]["junk"] = "不是字典"
d["sent"] = {"x": "坏了"}
lib3 = Library()
lib3.load(d)
check(ids[0] in lib3.items and "junk" not in lib3.items and isinstance(lib3.items[ids[0]]["people"], list), "存档被手改坏了：坏的项退回默认，不报错")
lib4 = Library()
lib4.load("不是字典")
check(lib4.items == {}, "存档整个坏了：从空的开始")
check(lib2.next_no > max(int(e["no"]) for e in lib2.items.values()), "编号接着往后排，不会跟以前的重")

# ═════════════════════════════════════════════════════════════════════════
print("\n[11 从 NapCat 的消息段里认表情包]")
segs = [
    {"type": "text", "data": {"text": "哈哈"}},
    {"type": "mface", "data": {"emoji_id": "a3c5e8b0d2f4a6c8e0b2d4f6a8c0e2b4", "summary": "[狗头]", "url": "http://x/raw.gif"}},
    {"type": "image", "data": {"file": "A1B2C3D4E5F6A7B8C9D0E1F2A3B4C5D6.jpg", "sub_type": 1, "url": "http://x/a?rkey=1"}},
    {"type": "image", "data": {"file": "F9E8D7C6B5A4F3E2D1C0B9A8F7E6D5C4.jpg", "sub_type": 0, "url": "http://x/b"}},
    {"type": "image", "data": {"file": "image.jpg", "summary": "[动画表情]", "url": "http://x/c"}},
]
st = SG.stickers_in(segs)
check(
    len(st) == 3 and st[0]["kind"] == "mface" and st[0]["key"] == "f:a3c5e8b0d2f4a6c8e0b2d4f6a8c0e2b4" and st[0]["name"] == "狗头",
    "商城表情：凭据用它的 id（跟看图懂梗一样）、官方名字从摘要里拿",
    st,
)
check(st[1]["key"] == "f:A1B2C3D4E5F6A7B8C9D0E1F2A3B4C5D6.jpg", "sub_type=1 的图：凭据用 QQ 给的文件名（内容哈希）")
check(all(x["file"] != "F9E8D7C6B5A4F3E2D1C0B9A8F7E6D5C4.jpg" for x in st), "sub_type=0 的普通图（照片、截图）：不收")
check(st[2]["key"] == "" and st[2]["url"] == "http://x/c", "摘要写着「[动画表情]」也算；文件名「image.jpg」会撞，不当凭据（下载下来按内容算）")
check(SG.plain_text(segs) == "哈哈", "消息里的字")
cq = SG.cq_segs("看[CQ:image,file=ABCDEF01A23B45C67D89ABCDEF01A23B.png,sub_type=1,url=http://x/d&amp;e=1]")
check(len(SG.stickers_in(cq)) == 1 and SG.stickers_in(cq)[0]["url"] == "http://x/d&e=1", "NapCat 配成字符串（CQ 码）上报的也认")
check(SG.stickers_in([{"type": "image", "data": {"sub_type": 1}}]) == [], "没地址也没文件名的：跳过")

# ═════════════════════════════════════════════════════════════════════════
print("\n[12 原图太多：清掉最没用的那些（记录留着，下次有人发时存回来、不用再认）]")
lib, ids = lib_with(
    [
        ("f:OOOOOOOOOOOOOOOOOOOO.png", learned("常用的", "开心"), ["a", "b"]),
        ("f:PPPPPPPPPPPPPPPPPPPP.png", learned("没人用", "难过"), []),
        ("f:QQQQQQQQQQQQQQQQQQQQ.png", learned("禁了的", "生气"), ["c"]),
    ]
)
lib.items[ids[0]]["sent"] = 5
lib.ban(ids[2], True)
check(lib.stale_files(3) == [], "没超上限：一张都不清")
gone = lib.stale_files(1)
check(gone == [ids[2], ids[1]], "超了：先清禁用了的、再清机器人没发过、用的人少的；常用的留着", gone)
lib.set_file(ids[1], "")
check(lib.needs_file(ids[1]) and not lib.due(ids[1]) and lib.state_of(lib.items[ids[1]]) == "weak", "原图清掉的那张：不再认（认过了），等下次有人发时把原图存回来")
check(not lib.needs_file(ids[0]) and not lib.needs_file(ids[2]), "存着原图的、禁用了的：不用存回来")
got, _ = lib.candidates(UMO1, "难过", t=T0)
check(ids[1] not in got, "原图没存着的：不给模型看（发不出去）", got)

# ═════════════════════════════════════════════════════════════════════════
print("\n[13 钩子的先后（跟别的插件一起装）]")
src = (D / "main.py").read_text(encoding="utf-8")
pri = {}
for k in ("LISTEN_PRIORITY", "REQ_PRIORITY", "RESP_PRIORITY", "DECO_PRIORITY"):
    m = re.search(rf"^{k} = (.+)$", src, re.M)
    pri[k] = eval(m.group(1), {"sys": sys}) if m else None  # 只有 sys.maxsize 加减常数
MAX = sys.maxsize
check(pri["REQ_PRIORITY"] is not None and pri["REQ_PRIORITY"] < -MAX + 100, "回话请求：排在看图懂梗 / 活人感 / 法庭的防伪造（-sys.maxsize+100）后面", pri)
check(pri["RESP_PRIORITY"] is not None and pri["RESP_PRIORITY"] > 99999, "模型回完：比表情包管理器（99999）早（先把标记换成占位符）", pri)
check(
    pri["DECO_PRIORITY"] is not None and 99999 < pri["DECO_PRIORITY"] < MAX - 2,
    "发送前：在活人感 / 法庭 / 认 AI（sys.maxsize 附近：先去 <think>、[[不说]]）之后、表情包管理器（99999）之前",
    pri,
)
# 看图懂梗的防伪造（照它 v0.3.2 seer.py 的正则）：别的段落里的「[表情包：」「[表情包:」都会被改成「[他打的字：表情包：」
ZW = "[​‌‍‎‏⁠﻿­]*"
SEE = re.compile(r"[\[［【]\s*" + ZW + r"(图" + ZW + "片|表" + ZW + "情" + ZW + r"包)" + ZW + r"\s*[：:]")
check(SEE.search(INJ.MECH), "回退检查：我们的那段要是在它的防伪造之前加进去，「[表情包:编号]」会被它改成「他打的字」（所以排在它后面）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[14 流式输出：这一轮不给候选（字边生成边发，标记来不及换成图）]")
check(not streaming_on({}), "AstrBot 默认不开流式：照常给")
check(streaming_on({"streaming_response": True}), "开了流式（默认「实时分段」）：QQ 上也是边生成边发出去 → 不给")
check(
    not streaming_on({"streaming_response": True, "unsupported_streaming_strategy": "turn_off"}, None, False),
    "平台不支持流式（QQ）又选了「关掉」：AstrBot 按普通的一次发 → 照常给",
)
check(streaming_on({"streaming_response": True, "unsupported_streaming_strategy": "turn_off"}, None, True), "平台本身支持流式：照样是流式 → 不给")
check(not streaming_on({"streaming_response": True}, False) and streaming_on({}, True), "这一轮 event 上的 enable_streaming 能盖过配置（跟 AstrBot 一样）")
check(not streaming_on("坏了") and not streaming_on({"streaming_response": "关"}), "配置坏了 / 写成字符串「关」：当没开")
print("  （回退检查在 e2e：v0.1.0 流式时照样给候选、发送前照样记一次「发过」，发图次数会多算）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[15 存档：脏了满 5 秒才写一次；分块编码]")
clock = Clock()
lib, ids = lib_with(
    [
        ("f:VVVVVVVVVVVVVVVVVVVV.png", learned("摸鱼猫", "偷懒\n摸鱼", "「上班」累"), ["又要开会了", "引号\"和反斜杠\\"]),
        ("f:WWWWWWWWWWWWWWWWWWWW.png", learned("狗头", "开玩笑"), ["😂 真的假的"]),
        ("f:XXXXXXXXXXXXXXXXXXXX.png", learned("翻白眼", "无语"), []),
    ],
    clock=clock,
)
lib.note_sent(ids[0], UMO1)
pieces = list(lib.dump_pieces(chunk=1))
check(len(pieces) == 5, f"一块一条：头 + 3 块 + 尾（{len(pieces)} 段）—— 外面每块之间让出事件循环", len(pieces))
check(json.loads("".join(pieces)) == json.loads(json.dumps(lib.dump(), ensure_ascii=False)), "分块拼起来跟整份 dump 一模一样（引号、换行、表情符号都对）")
check(json.loads("".join(Library().dump_pieces()))["items"] == {}, "空库也是合法的 JSON")
lib.saved()
t0 = clock.t
lib.use(ids[1], lib.make_ctx(G1, lib.hid(U1), [], ""))
check(lib.dirty and not lib.save_due(5.0), "回退检查：来了一条表情包消息 → 只记「脏了」，不当场写盘（v0.1.0 每条都同步写一整份）")
clock.t = t0 + 3
lib.note_sent(ids[1], UMO1)
clock.t = t0 + 4.9
check(not lib.save_due(5.0), "后面又变了几次：还是从第一次变脏算起，没满 5 秒不写")
clock.t = t0 + 5
check(lib.save_due(5.0), "满 5 秒：写一次（中间变了几次都只写这一次）")
lib.saved()
check(not lib.dirty and not lib.save_due(5.0), "写完：干净了")
direct = [
    f"{p.relative_to(D)}:{n}"
    for p in [D / "main.py", *sorted((D / "core").glob("*.py")), *sorted((D / "modules").glob("*.py"))]
    for n, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
    if re.search(r"\.dirty\s*=\s*True", ln) and not (p.name == "lib.py" and ln.strip() == "self.dirty = True")
]
check(not direct, "改「脏了」都走 lib.mark()（直接写 dirty = True 不记第一次变脏的时间 → 下一秒就写盘，攒不住）", direct)
with tempfile.TemporaryDirectory() as td:
    lj = Path(td) / "library.json"
    w = Writer(lj)
    s_bg = w.ticket()  # 后台那次：先拿号、编码，写盘丢进线程（还没轮到）
    s_end = w.ticket()  # 关插件那次：拿号、马上写最新的
    ok_end = w.write('{"v": "关的时候的"}', s_end)
    ok_bg = w.write('{"v": "后台的旧快照"}', s_bg)  # 线程这时才轮到
    check(ok_end and not ok_bg and json.loads(lj.read_text(encoding="utf-8"))["v"] == "关的时候的", "后台那次比关插件那次晚到：旧快照不写，盘上留的是最新的", lj.read_text(encoding="utf-8"))
    check(not lj.with_suffix(".tmp").exists(), "写完不留 .tmp")
    check(w.write('{"v": "下一次"}', w.ticket()) and json.loads(lj.read_text(encoding="utf-8"))["v"] == "下一次", "之后拿新号照常写")
    lj2 = Path(td) / "old.json"
    for txt in ('{"v": "关的时候的"}', '{"v": "后台的旧快照"}'):  # v0.1.0 那样不带序号：谁后到谁算
        lj2.with_suffix(".tmp").write_text(txt, encoding="utf-8")
        lj2.with_suffix(".tmp").replace(lj2)
    check(json.loads(lj2.read_text(encoding="utf-8"))["v"] == "后台的旧快照", "回退检查：写盘不带序号的话，晚到的后台旧快照会盖掉关插件时写的最新的（最后几秒的变化丢了）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[16 插件里不写本体机器人的名字]")
TEXTS = [x for x in D.rglob("*") if x.is_file() and ".git" not in x.parts and "__pycache__" not in x.parts and x.suffix in (".py", ".md", ".json", ".yaml", ".html")]
own = "汐" + "米"
check(TEXTS and not [str(x.relative_to(D)) for x in TEXTS if own in x.read_text(encoding="utf-8")], "插件跟本体机器人是分开的：代码、注释、文档里都没有它的名字", [str(x.relative_to(D)) for x in TEXTS if own in x.read_text(encoding="utf-8")])
big = "大肥" + "鱼"
left = [str(x.relative_to(D)) for x in TEXTS if big in x.read_text(encoding="utf-8") and x.name not in ("metadata.yaml", "README.md", "详细说明.md")]
check(not left, "系列的旧名只在 metadata 的标签和 docs/详细说明.md 里（只在文末「鱼力max 系列」那一节：tests/test_docs.py 对）", left)

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
