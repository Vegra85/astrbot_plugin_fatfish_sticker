#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""面板（批次 9：sticker-09 + 统一做法四）的单测：python tests/test_panel.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包；面板接口的 request 用 stub.web 临时塞一个假的）；
看图模型是假的；要 Pillow。时间用假钟。
- state 默认没有原始群号和名字；full=1 时同一条里多 raw；reveal 只认 Masker 发出去过的 ref；打开那一下记一行不带号码的日志
- q 按名字、图上的字、意思搜（「#12」按编号、字挨得近也算）；src / sub 筛
- 子状态把「把握不够」和「原图没存着」分开，state_of 不变（单测 [12] 那张照旧是 weak）
- edit 写进 learned，manual 记下改过的字段，把握不低于 60；重新认、看图懂梗复用都保留人改的；clear_manual 能清掉
- ban_many、redo_weak：第一次只回预览和确认码，带码才执行，码 60 秒过期；redo_weak 受每日名额限制、记在 learn 用途下
- 不认识的 op 回 error；spend 的结构；e2e I 用的老字段和老行为都还在；页面静态检查
号码只用编的 5 位以内的数，名字用编的。
"""

import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import inject as INJ  # noqa: E402
from core import lib as LIBM  # noqa: E402
from core.lib import Library  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
LM = stub.load("modules.learn_mod")
PM = stub.load("modules.panel_mod")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0
G1, G2 = "7001", "7002"
U1 = "10001"
UMO1 = "napcat:GroupMessage:7001"
SEEMEME = "astrbot_plugin_fatfish_seememe"
GONE = "s" + "x" * 10  # 库里没有的 id（样子跟 lib 的 id 一样：s + 10 个字）
SECRETS = (G1, G2, U1, "阿木", "小橙")


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def strings(o):
    """JSON 里所有的字符串（时间戳这类数字不算）"""
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in strings(k) + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


def leaks(o):
    return [s for s in strings(o) for x in SECRETS if x in s]


def has_key(o, key):
    """JSON 里有没有哪一层带着这个键"""
    if isinstance(o, dict):
        return key in o or any(has_key(v, key) for v in o.values())
    if isinstance(o, (list, tuple)):
        return any(has_key(v, key) for v in o)
    return False


def learned(name, meaning="", conf=80, text="", usage=""):
    return {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "",
            "ok": True, "why": "", "conf": conf}


def reply(name="新猫", meaning="开心得转圈", conf=85, text="无", usage="高兴的时候"):
    return f"名字：{name}\n字：{text}\n画面：一只猫在转圈\n意思：{meaning}\n一般用来：{usage}\n跟你：无\n收不收：收\n把握：{conf}"


def make(tmp, daily=10, ctx=None, groups=None, review=None):
    learn = {"daily": daily, "vision_provider_id": "vis"}
    if review is not None:
        learn["review"] = review
    conf = {"learn": learn}
    if groups:
        conf["basic"] = {"groups": list(groups)}
    pl, _m = stub.plugin(tmp, config=conf, context=ctx if ctx is not None else stub.FakeContext(reply=reply()))
    pl._closed = True
    clock = Clock()
    pl.lib.clock = clock
    pl.learn.last_umo = UMO1
    return pl, clock


def stocked(pl, i, name="摸鱼猫", meaning="表示自己在偷懒", conf=80, file=True, people=2, text="", usage="上班累的时候"):
    """库里的一张：people 个人在 G1 发过、认好了（learned），file = 存着原图（和缩略图）"""
    lib = pl.lib
    e = lib.create([f"f:{'P' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
    for j in range(people):
        lib.use(e, lib.make_ctx(G1, lib.hid(f"u{i}-{j}"), ["今天好累"], ""))
    if file:
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
        (pl.thumb_dir / f"{e}.jpg").write_bytes(b"\xff\xd8\xff\xe0fakejpeg")
        lib.set_file(e, f"{e}.png")
    if name is not None:
        lib.set_learned(e, learned(name, meaning, conf, text, usage), "model")
    return e


async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


class SeeDict:
    """假的看图懂梗词典（duck typing：stickers.get(凭据) / usable）"""

    def get(self, k):
        return {"deep": {"name": "狗头", "meaning": "开玩笑别当真", "scene": "一只狗", "text": "保命", "conf": 90}} if k.startswith("f:") else None

    def usable(self, x):
        return True


# ═════════════════════════════════════════════════════════════════════════
print("[1 子状态：「把握不够」和「原图没存着」分开；state_of 不变]")
lib = Library(min_people=2, clock=Clock())


def mk(lib, i, L=None, file=True):
    e = lib.create([f"f:{'S' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
    for j in range(2):
        lib.use(e, lib.make_ctx(G1, lib.hid(f"s{i}-{j}"), ["今天好累"], ""))
    if file:
        lib.set_file(e, f"{e}.png")
    if L:
        lib.set_learned(e, L, "model")
    return e


a = mk(lib, 1, learned("摸鱼猫", "偷懒", 80))
b = mk(lib, 2, learned("糊图", "看不清", 30))
c = mk(lib, 3, learned("狗头", "开玩笑", 80))
lib.set_file(c, "")  # 原图被清掉了（单测 [12] 那种）
w = mk(lib, 4)
check([lib.state_of(lib.get(x)) for x in (a, b, c, w)] == ["ok", "weak", "weak", "wait"], "state_of 照旧：原图被清掉的那张还是 weak（单测 [12]）")
check([lib.sub_of(lib.get(x)) for x in (a, b, c, w)] == ["", "unsure", "nofile", ""], "子状态：把握不够 = unsure、原图没存着 = nofile；别的状态没有子状态")
cnt = lib.counts()
check(cnt["weak"] == 2 and cnt["sub"] == {"unsure": 1, "nofile": 1}, "counts 里 weak 照旧 2 张，另给 sub 各几张", cnt.get("sub"))
rows, n = lib.listing("weak")
check(n == 2 and {r["id"]: r["sub"] for r in rows} == {b: "unsure", c: "nofile"}, "列表每一行多 sub")
rows, n = lib.listing("weak", sub="nofile")
check(n == 1 and rows[0]["id"] == c, "sub=nofile 只列原图没存着的")
rows, n = lib.listing(sub="unsure")
check(n == 1 and rows[0]["id"] == b, "只给 sub（不给 state）也行：只要 weak 里的那一种")
old, _n = lib.listing()
check(all({"sub", "manual", "queued"} <= set(r) for r in old) and "score" not in old[0], "不带新参数：行照旧（多了三个字段），没有 score")

print("\n[2 搜索 q：名字、图上的字、意思；#编号；字挨得近也算；src 筛]")
lib = Library(min_people=2, clock=Clock())
x1 = mk(lib, 11, learned("摸鱼猫", "表示自己在偷懒", 80, text="下班了吗"))
x2 = mk(lib, 12, learned("狗头", "开玩笑别当真", 80, text="保命要紧"))
x3 = mk(lib, 13, learned("翻白眼", "无语、懒得理你", 80))
x4 = mk(lib, 14, learned("Doge", "阴阳怪气地笑", 80))
no2 = lib.get(x2)["no"]


def ids(q, **kw):
    rows, _n = lib.listing(q=q, **kw)
    return [r["id"] for r in rows]


check(ids("摸鱼") == [x1], "按名字搜到")
check(ids("保命") == [x2], "按图上的字搜到")
check(ids("懒得理") == [x3], "按意思搜到")
check(ids("doge") == [x4] and ids("ＤＯＧＥ") == [x4], "英文不分大小写、全角半角都认（NFKC）")
check(ids("摸猫") == [x1], "字挨得近、顺序对也算（「摸猫」→「摸鱼猫」）")
check(ids(f"#{no2}") == [x2] and ids(str(no2)) == [x2], "「#编号」「编号」按编号找")
check(ids("偷懒 下班") == [x1] and ids("偷懒 狗头") == [], "空格分开的几个词都要对上")
check(ids("没有这种图") == [], "对不上 → 空")
rows, n = lib.listing(q="懒")
check(n == 2 and rows[0]["score"] >= rows[-1]["score"] and {r["id"] for r in rows} == {x1, x3}, "total 按搜到的算；搜的时候按分排", [(r["name"], r.get("score")) for r in rows])
lib.get(x2)["imported"] = {"t": 1, "from": "meme_manager", "pack": "p1"}
check(ids("", src="import") == [x2] and set(ids("", src="group")) == {x1, x3, x4}, "src=import / group：导入的 / 群里学的")
check(ids("", src="乱写") == ids(""), "src 认不出 = 不筛")

print("\n[3 lib.edit：写进 learned、manual 记改过的、把握至少 60；没认过的新建；clear_manual]")
lib = Library(min_people=2, clock=Clock())
e1 = mk(lib, 21, learned("摸鱼猫", "开心", 40))
rev0 = lib.rev
got = lib.edit(e1, {"meaning": "  阴阳怪气\n地 说 好 ", "scene": "不该改的"}, "面板")
L1 = lib.get(e1)["learned"]
check(got == ["meaning"] and L1["meaning"] == "阴阳怪气 地 说 好" and L1["manual"] == ["meaning"] and L1["conf"] == 60,
      "改意思：写进 learned（空白压成一个）、manual = [meaning]、把握 40 → 60；scene 不在能改的里，不管", L1)
check(L1["src"] == "model" and lib.rev > rev0 and lib.usable(lib.get(e1)), "src 照旧（是谁认的底子）；索引马上重建；把握到 60 了：能发")
check(lib.log[-1]["kind"] == "edit" and lib.log[-1]["text"] == f"#{lib.get(e1)['no']} 改了意思（面板）", "动态记录只写编号、改了哪几项、身份（不写改成了什么）", lib.log[-1])
check(lib.edit(e1, {"meaning": "阴阳怪气 地 说 好"}) == [] and lib.edit("没有这张", {"name": "x"}) == [], "没变 / 没这张：什么都不改")
lib.edit(e1, {"name": "怪猫"})
check(lib.get(e1)["learned"]["manual"] == ["meaning", "name"], "再改名字：manual 合在一起（顺序照先后）")
zw = "".join(chr(c) for c in (0x200B, 0xE6A0, 0x7))
lib.edit(e1, {"text": f"下{zw}班"})
check(lib.get(e1)["learned"]["text"] == "下班", "看不见的字（零宽、私用区、控制字符）去掉")
lib.edit(e1, {"usage": "长" * 100})
check(len(lib.get(e1)["learned"]["usage"]) == LIBM.EDIT_LIMIT["usage"], "超长的按上限截（面板那一层会先拦下来说）")
check(lib.hand_edited(lib.get(e1)) and lib.fresh(lib.get(e1), T0 + 400 * 86400) == 1.0, "人改过的：新鲜度不降")
e2 = mk(lib, 22)  # 等着认、还没有词条
lib.edit(e2, {"name": "瘫倒猫"})
L2 = lib.get(e2)["learned"]
check(L2["src"] == "manual" and L2["name"] == "瘫倒猫" and L2["conf"] == 60 and L2["manual"] == ["name"] and lib.state_of(lib.get(e2)) == "ok",
      "还没认过的：新建一条（src = manual、把握 60），存着图就能发；不再排着等看图模型", L2)
check(not lib.due(e2), "有了人写的词条：不再自动去认（省钱；要补全点「重新认」）")
merged = lib.keep_manual(e1, learned("新名字", "新意思", 30, text="新字", usage="新用法"))
check(merged["name"] == "怪猫" and merged["meaning"] == "阴阳怪气 地 说 好" and merged["text"] == "下班" and merged["conf"] == 60
      and merged["manual"] == ["meaning", "name", "text", "usage"], "keep_manual：人改过的几项照旧、manual 带上、把握至少 60", merged)
check(lib.keep_manual(e1, merged) == merged and lib.keep_manual(a, {"name": "x"}) == {"name": "x"}, "幂等；没人改过的原样")
lib.redo(e1)
check(lib.get(e1)["learned"] is None and lib.manual_fields(lib.manual_src(lib.get(e1))) == ["meaning", "name", "text", "usage"],
      "重新认到一半（learned 空着）：从 prev 里的旧词条找人改的")
lib.set_learned(e1, learned("模型的名字", "模型的意思", 90), "model")
L1 = lib.get(e1)["learned"]
check(L1["name"] == "怪猫" and L1["meaning"] == "阴阳怪气 地 说 好" and L1["conf"] == 90 and "prev" not in lib.get(e1),
      "set_learned 也合一遍：重新认回来，人改的几项不被盖掉（把握按新的 90）", L1)
check(lib.clear_manual(e1, "面板") and "manual" not in lib.get(e1)["learned"] and lib.log[-1]["kind"] == "unmanual", "clear_manual：manual 清掉、记一笔")
check(not lib.clear_manual(e1) and not lib.hand_edited(lib.get(e1)), "再清：没有可清的；不再算人改过")
lib.set_learned(e1, learned("模型的名字", "模型的意思", 90), "model")
check(lib.get(e1)["learned"]["name"] == "模型的名字", "清掉以后重新认：换成看图模型认的")
e3 = mk(lib, 23, learned("旧猫", "旧意思", 80))
lib.set_file(e3, "")
lib.redo(e3)  # 点了重新认、图又没存着：旧的在 prev 里，重新认排着
lib.edit(e3, {"meaning": "人写的意思"})
it3 = lib.get(e3)
check(it3["learned"]["name"] == "旧猫" and it3["learned"]["meaning"] == "人写的意思" and "prev" not in it3 and it3["force"],
      "重新认还排着时改：在旧词条上改、prev 丢掉（以后没认成也不放回改之前的）、重新认照样排着", it3.get("learned"))
row3 = next(r for r in lib.listing()[0] if r["id"] == e3)
check(row3["queued"] and row3["sub"] == "nofile" and row3["manual"] == ["meaning"], "列表里：排着认（queued）、原图没存着、人改过意思", row3)
lib.get(e3)["learned"]["manual"] = "坏了"
check(lib.manual_fields(lib.get(e3)["learned"]) == [] and lib.keep_manual(e3, {"name": "x"}) == {"name": "x"}, "存档里 manual 写坏了：当没有")


# ═════════════════════════════════════════════════════════════════════════
async def part_edit(tmp):
    print("\n[4 面板 op edit / clear_manual：校验、重新认和看图懂梗复用都保留人改的]")
    pl, clock = make(tmp / "e")
    e = stocked(pl, 1, conf=40)
    check(pl.lib.sub_of(pl.lib.get(e)) == "unsure", "（准备：一张把握不够的）")
    bad = [
        ({"op": "edit", "id": e}, "没写要改什么"),
        ({"op": "edit", "id": e, "meaning": "长" * 61}, "最多 60 个字"),
        ({"op": "edit", "id": e, "name": ["x"]}, "要是一段字"),
        ({"op": "edit", "id": e, "name": "", "meaning": ""}, "至少留一个"),
        ({"op": "edit", "id": GONE, "name": "x"}, "库里没有"),
    ]
    for body, word in bad:
        got = await pl.panel.action(body)
        check(got["status"] == "error" and word in got["message"], f"edit 不行的：{word}", got)
    pl.learn.busy.add(e)
    got = await pl.panel.action({"op": "edit", "id": e, "name": "x"})
    check(got["status"] == "error" and "正在认" in got["message"], "正在认的那张：先不让改")
    pl.learn.busy.discard(e)
    got = await pl.panel.action({"op": "edit", "id": e, "meaning": "阴阳怪气", "page": 0})
    it = pl.lib.get(e)
    check(got["status"] == "ok" and it["learned"]["meaning"] == "阴阳怪气" and it["learned"]["manual"] == ["meaning"]
          and it["learned"]["conf"] == 60 and pl.lib.state_of(it) == "ok", "改意思：写进 learned、记进 manual、把握 60、能发了", it["learned"])
    d = got["data"]
    check("改好了：意思" in d["msg"] and "现在能发" in d["msg"] and {"counts", "list"} <= set(d), "回执 + 这一页的状态", d.get("msg"))
    row = next(r for r in d["list"] if r["id"] == e)
    check(row["manual"] == ["meaning"] and row["meaning"] == "阴阳怪气", "列表里这一张带着 manual（面板标「人改过」）")
    check("阴阳怪气" not in stub.LOGGER.text() and "面板改了" in stub.LOGGER.text(), "日志只写编号和改了哪几项，不写改成了什么")
    got = await pl.panel.action({"op": "edit", "id": e, "meaning": "阴阳怪气"})
    check(got["status"] == "ok" and "没有改动" in got["data"]["msg"], "跟原来一样：没有改动")
    n0 = len(pl.context.llm_calls)
    got = await pl.panel.action({"op": "redo", "id": e})
    it = pl.lib.get(e)
    check(len(pl.context.llm_calls) == n0 + 1 and it["learned"]["name"] == "新猫" and it["learned"]["meaning"] == "阴阳怪气"
          and it["learned"]["manual"] == ["meaning"] and it["learned"]["usage"] == "高兴的时候",
          "重新认：调了看图模型，名字、一般用来换成新认的，人改的意思照旧", it["learned"])
    pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=True, star_cls=SimpleNamespace(stickers=SeeDict()))
    n0 = len(pl.context.llm_calls)
    await pl.panel.action({"op": "redo", "id": e})
    it = pl.lib.get(e)
    check(len(pl.context.llm_calls) == n0 and it["learned"]["src"] == "seememe" and it["learned"]["name"] == "狗头"
          and it["learned"]["meaning"] == "阴阳怪气" and it["learned"]["manual"] == ["meaning"],
          "看图懂梗复用（不调模型）：用它的名字，人改的意思照旧", it["learned"])
    pl.context.stars.pop(SEEMEME)
    n0 = len(pl.context.llm_calls)
    got = await pl.panel.action({"op": "clear_manual", "id": e})
    it = pl.lib.get(e)
    # 复查（统一做法一.3 / 一.4）：按钮写的是「清」—— 只清掉「人改过」的标记，字先留着，不顺带调看图模型（要重认另点「重新认」）
    check(got["status"] == "ok" and "清掉了人改的" in got["data"]["msg"] and "manual" not in it["learned"] and it["learned"]["meaning"] == "阴阳怪气"
          and len(pl.context.llm_calls) == n0 and "重新认" in got["data"]["msg"],
          "清掉人改的：只清标记、字先留着，不调模型（回执说要重认另点「重新认」）", (got.get("data", {}).get("msg"), it["learned"]))
    await pl.panel.action({"op": "redo", "id": e})
    it = pl.lib.get(e)
    check(len(pl.context.llm_calls) == n0 + 1 and it["learned"]["meaning"] == "开心得转圈" and not pl.lib.manual_fields(it["learned"]),
          "再点「重新认」：调一次看图模型，意思换成它认的（不再护着）", it["learned"])
    got = await pl.panel.action({"op": "clear_manual", "id": e})
    check(got["status"] == "ok" and "没有人改过的" in got["data"]["msg"], "没有人改过的：说一句，不去认")
    r = stocked(pl, 2)
    pl.lib.reject(r, "像截图", "规则")
    got = await pl.panel.action({"op": "edit", "id": r, "name": "x"})
    check(got["status"] == "error" and "不收" in got["message"], "判了不收的（原图没留）：不让改")
    print("\n[5 人改过的：第二道不收的规矩只看没被人改过的几项；不进待审]")
    k = stocked(pl, 3, conf=40)
    await pl.panel.action({"op": "edit", "id": k, "meaning": "真人博主的经典表情"})
    pl.config["learn"]["review"] = "unsure"
    pl.context.reply = reply(conf=65)
    await pl.panel.action({"op": "redo", "id": k})
    it = pl.lib.get(k)
    check(pl.lib.state_of(it) == "ok" and not it.get("reject") and it["learned"]["meaning"] == "真人博主的经典表情",
          "人写的意思里有「真人」：不算看图模型认出问题（不判不收）；把握 65 也不进待审（管理员看过了）", (pl.lib.state_of(it), it.get("reject")))
    pl.context.reply = reply(meaning="一张真人照片", conf=90)
    k2 = stocked(pl, 4, conf=40)
    await pl.panel.action({"op": "edit", "id": k2, "name": "人改的名字"})
    await pl.panel.action({"op": "redo", "id": k2})
    it2 = pl.lib.get(k2)
    check(pl.lib.state_of(it2) == "reject" and "真人" in it2["reject"], "看图模型自己写了「真人照片」（意思不是人改的）：照样不收", it2.get("reject"))
    await pl.terminate()


async def part_bulk(tmp):
    print("\n[6 ban_many：先预览 + 确认码，带码才执行；码 60 秒过期、用一次作废；做完记打码的审计]")
    pl, clock = make(tmp / "b")
    es = [stocked(pl, 10 + i, name=f"猫{i}") for i in range(4)]
    pl.lib.ban(es[3], True, "面板")
    got = await pl.panel.action({"op": "ban_many", "ids": es[:3] + [es[3], GONE], "on": True})
    bt = (got.get("data") or {}).get("batch") or {}
    check(got["status"] == "ok" and bt.get("n") == 3 and re.fullmatch(r"[a-z]{6}", bt.get("code", "")) and bt.get("ttl") == 60
          and not any(pl.lib.get(x)["ban"] for x in es[:3]), "第一次只回「会动哪些、几张」和确认码，什么都没改", got)
    msg = got["data"]["msg"]
    check("会把选中的 3 张禁用" in msg and "1 张本来就是禁用的" in msg and "1 张库里已经没了" in msg and "确认码" in msg, "预览说清楚：几张会改、几张不用改", msg)
    bad = await pl.panel.action({"op": "ban_many", "ids": es[:3], "on": True, "code": "abcdef"})
    check(bad["status"] == "error" and "不对" in bad["message"], "码不对：不改", bad)
    other = await pl.panel.action({"op": "ban_many", "ids": es[:2], "on": True, "code": bt["code"]})
    check(other["status"] == "error" and not pl.lib.get(es[0])["ban"], "码绑在这几张上：换了一批不认")
    got = await pl.panel.action({"op": "ban_many", "ids": es[:3] + [es[3], GONE], "on": True})
    code = got["data"]["batch"]["code"]
    clock.t += 61
    late = await pl.panel.action({"op": "ban_many", "ids": es[:3] + [es[3], GONE], "on": True, "code": code})
    check(late["status"] == "error" and "过期" in late["message"] and not pl.lib.get(es[0])["ban"], "60 秒过期：不改", late)
    got = await pl.panel.action({"op": "ban_many", "ids": es[:3], "on": True})
    code = got["data"]["batch"]["code"]
    clock.t += 30
    run = await pl.panel.action({"op": "ban_many", "ids": es[:3], "on": True, "code": code})
    check(run["status"] == "ok" and all(pl.lib.get(x)["ban"] for x in es[:3]) and "选中的 3 张禁用了" in run["data"]["msg"]
          and {"counts", "list"} <= set(run["data"]), "带码 30 秒内执行：3 张都禁了，回这一页的状态", run.get("data", {}).get("msg"))
    rec = pl.lib.log[-1]
    check(rec["kind"] == "bansrc" and rec["text"] == "选中的 3 张整批禁用（面板）" and not leaks([rec["text"]]), "审计：动态记录一条汇总，只写「面板」和做了什么", rec)
    again = await pl.panel.action({"op": "ban_many", "ids": es[:3], "on": True, "code": code})
    check(again["status"] == "error", "一个码只能用一次")
    got = await pl.panel.action({"op": "ban_many", "ids": es, "on": False})
    run = await pl.panel.action({"op": "ban_many", "ids": es, "on": False, "code": got["data"]["batch"]["code"]})
    check(run["status"] == "ok" and not any(pl.lib.get(x)["ban"] for x in es), "批量解禁：一样先预览再确认")
    for body, word in (({"op": "ban_many", "ids": "x", "on": True, "code": ""}, "没有要禁用的"), ({"op": "ban_many", "ids": {"a": 1}, "on": True}, "列表"),
                       ({"op": "ban_many", "ids": [f"s{i}" for i in range(PM.BULK_MAX + 1)], "on": True}, "一次最多"),
                       ({"op": "ban_many", "ids": es}, "要写 on"), ({"op": "ban_many", "on": True}, "没选中")):
        got = await pl.panel.action(body)
        check(got["status"] == "error" and word in got["message"], f"参数不对：{word}", got)
    await pl.terminate()

    print("\n[7 redo_weak：把握不够的批量排进重新认 —— 受每日名额限制、记在 learn 用途下；先预览 + 确认码]")
    pl, clock = make(tmp / "w", daily=2)
    weak = [stocked(pl, 30 + i, name=f"糊{i}", conf=30, people=2 + i) for i in range(4)]
    nofile = stocked(pl, 40, name="没图的", conf=30, file=False)
    check(all(pl.lib.sub_of(pl.lib.get(x)) == "unsure" for x in weak + [nofile]), "（准备：5 张把握不够，1 张没存原图）")
    got = await pl.panel.action({"op": "redo_weak"})
    bt = (got.get("data") or {}).get("batch") or {}
    check(got["status"] == "ok" and bt.get("n") == 2 and bt.get("total") == 4 and bt.get("left") == 2 and bt.get("nofile") == 1
          and re.fullmatch(r"[a-z]{6}", bt.get("code", "")), "预览：存着原图的 4 张，今天还能认 2 张 → 这次排 2 张；没原图的 1 张不排", bt)
    check(not any(pl.lib.get(x)["force"] for x in weak) and not pl.context.llm_calls, "预览什么都不动、不调模型")
    check(bt.get("ids") == [weak[3], weak[2]], "预览里写着会动哪几张（用的人多的在前）", bt.get("ids"))
    check("剩下的 2 张明天再点" in got["data"]["msg"] and "扣「每天最多认几张」的名额" in got["data"]["msg"], "预览说清楚名额怎么算", got["data"]["msg"])
    clock.t += 61
    late = await pl.panel.action({"op": "redo_weak", "code": bt["code"]})
    check(late["status"] == "error" and "过期" in late["message"], "码 60 秒过期")
    got = await pl.panel.action({"op": "redo_weak"})
    run = await pl.panel.action({"op": "redo_weak", "code": got["data"]["batch"]["code"]})
    queued = [x for x in weak if pl.lib.get(x)["force"] or pl.lib.get(x)["learned"].get("conf") == 85]
    check(run["status"] == "ok" and run["data"]["batch"]["n"] == 2 and len(queued) == 2, "执行：只排了 2 张（今天的名额）", run.get("data", {}).get("batch"))
    check(set(queued) == set(weak[2:]), "先排用的人多的那几张", (queued, weak))
    rec = [x for x in pl.lib.log if x["kind"] == "redo"][-1]
    check(rec["text"] == "把握不够的 2 张排进重新认（面板）", "审计：一条汇总，只写「面板」和做了什么", rec)
    await drain(pl)
    used = pl.ledger.used(LM.FEATURE, now=clock.t)
    manual = pl.ledger.used(LM.FEATURE_MANUAL, now=clock.t)
    check(used == 2 and manual == 0 and len(pl.context.llm_calls) == 2, "认了 2 次：记在 learn（自动认）用途下，不算面板单张重新认", (used, manual))
    ok_now = [x for x in weak if pl.lib.state_of(pl.lib.get(x)) == "ok"]
    check(set(ok_now) == set(weak[2:]) and not any(pl.lib.get(x)["force"] for x in ok_now), "认好了：能发了、不再排着")
    got = await pl.panel.action({"op": "redo_weak"})
    check(got["status"] == "error" and "名额用完了" in got["message"] and "每天最多认几张" in got["message"], "今天的名额用完了：不给确认码、写明去哪改", got)
    clock.t += 86400
    got = await pl.panel.action({"op": "redo_weak", "ids": [weak[0], nofile, GONE]})
    check(got["status"] == "ok" and got["data"]["batch"]["n"] == 1 and got["data"]["batch"]["nofile"] == 1, "只重认选中的：选中的里把握不够、存着原图的那 1 张", got.get("data", {}).get("batch"))
    got = await pl.panel.action({"op": "redo_weak", "ids": [weak[2]]})
    check(got["status"] == "error" and "没有把握不够" in got["message"], "选中的里没有把握不够的：报错、不给码")
    await pl.terminate()
    pl, clock = make(tmp / "w0", daily=0)
    stocked(pl, 45, name="糊", conf=30)
    got = await pl.panel.action({"op": "redo_weak"})
    check(got["status"] == "error" and "填的 0" in got["message"] and not pl.context.llm_calls, "「每天最多认几张」填 0：不排、不调模型，写明去哪改", got)
    await pl.terminate()


async def part_state(tmp):
    print("\n[8 不认识的 op；reveal 只认 Masker 发出去过的 ref]")
    pl, clock = make(tmp / "s", groups=[G1, G2])
    e = stocked(pl, 50)
    for op in ("nope", "", "export", "__init__"):
        got = await pl.panel.action({"op": op, "id": e})
        check(got["status"] == "error" and "不认识的操作" in got["message"], f"不认识的 op（{op or '空'}）：error、不改")
    snap = pl.panel.snapshot()
    refs = [x["ref"] for x in snap["groups"]["items"]]
    got = await pl.panel.action({"op": "reveal", "refs": refs + ["g:" + "a" * 12, "随便写"]})
    check(got["status"] == "ok" and got["data"]["ids"] == {refs[0]: G1, refs[1]: G2}, "reveal：发出去过的 ref 换回原群号，没发过的、乱写的不认", got)
    check((await pl.panel.action({"op": "reveal", "refs": {"x": 1}}))["status"] == "error", "refs 不是列表：error")

    print("\n[9 state：默认没有原群号和名字；full=1 时同一条里多 raw；打开那一下记一行不带号码的日志]")
    ev = stub.FakeEvent(G1, U1, "上班好累", name="阿木")
    pl.serve.turn(ev, "nomatch")
    with stub.web({}):
        r0 = await pl.panel.web_state()
    d0 = r0["data"]
    check(r0["status"] == "ok" and not leaks(d0) and all("raw" not in x for x in d0["groups"]["items"]) and all("raw" not in x for x in d0["turns"]["rows"]),
          "默认：JSON 的字符串里没有群号、QQ 号、名字，也没有 raw", leaks(d0))
    check(d0["turns"]["rows"] and "ref" not in d0["turns"]["rows"][0] and d0["full"] is False, "默认最近几轮也不带 ref（跟批次 8 一样）")
    check(d0["version"] == main.VERSION and d0["astrbot"] and d0["name"] == "鱼力max · 表情包懂你", "带 version（main.VERSION）和 astrbot 版本（四.7）", (d0["version"], d0["astrbot"]))
    stub.LOGGER.clear()
    with stub.web({"full": "1", "open": "1"}):
        r1 = await pl.panel.web_state()
    d1 = r1["data"]
    items = d1["groups"]["items"]
    check([x.get("raw") for x in items] == [G1, G2] and [x["show"] for x in items] == [x["show"] for x in d0["groups"]["items"]],
          "full=1：「只在这些群里开」的每一项多 raw（原群号），show 照旧", items)
    tr = d1["turns"]["rows"][0]
    check(tr.get("raw") == G1 and tr.get("where") == pl.masker.gid(G1) and d1["turns"]["groups"][0].get("raw") == G1, "最近几轮：同一条里多 raw", tr)
    logs = stub.LOGGER.text()
    check("面板打开了完整号码显示" in logs and G1 not in logs and G2 not in logs, "打开那一下：日志记一行，不带号码", logs[-200:])
    stub.LOGGER.clear()
    with stub.web({"full": "1"}):
        await pl.panel.web_state()
    check("完整号码" not in stub.LOGGER.text(), "开着轮询（不带 open）：5 分钟内不再记")
    with stub.web({"q": "摸鱼", "src": "group", "thumbs": "0"}):
        r2 = await pl.panel.web_state()
    check(r2["data"]["q"] == "摸鱼" and r2["data"]["src"] == "group" and [x["id"] for x in r2["data"]["list"]] == [e]
          and r2["data"]["list"][0]["thumb"] == "" and r2["data"]["thumbs"] is False, "q / src 从查询参数来；thumbs=0 不读缩略图")
    with stub.web({}):
        r3 = await pl.panel.web_state()
    check(r3["data"]["list"][0]["thumb"].startswith("data:image/jpeg;base64,"), "默认照旧带缩略图")
    with stub.web({"sub": "nofile", "state": "乱写", "page": "abc"}):
        r4 = await pl.panel.web_state()
    check(r4["status"] == "ok" and r4["data"]["sub"] == "nofile" and r4["data"]["total"] == 0 and r4["data"]["page"] == 0, "参数写乱了：照常回（页码当 0）")
    with stub.web(body={"op": "ban", "id": e}):
        ra = await pl.panel.web_action()
    check(ra["status"] == "ok" and ra["data"]["msg"].startswith("禁用了") and ra["data"]["counts"]["ban"] == 1, "web_action：body 从 request.json 来")
    with stub.web({"force": "1"}):
        rd = await pl.panel.web_doctor()
    check(rd["status"] == "ok" and {"items", "faq", "turns"} <= set(rd["data"]) and not leaks(rd["data"]), "web_doctor：体检结构 + 哪里不对 + 最近几轮，没有号码")
    check(not has_key(rd["data"], "raw") and not has_key(rd["data"]["turns"], "ref"), "doctor 接口不带原号，最近几轮不带 ref")
    check(not has_key(d0, "raw"), "默认的 state 哪一层都没有 raw")
    await pl.terminate()

    print("\n[10 spend 的结构：用途、模型、今天次数 / 上限、token、7 天、30 天、失败 / 熔断；价格是 0 只显示 token]")
    ctx = stub.FakeContext(reply=reply())
    pl, clock = make(tmp / "p", ctx=ctx)
    for i in range(2):
        w = stocked(pl, 60 + i, conf=30)
        await pl.panel.action({"op": "redo", "id": w})
    sp = await pl.panel.spend()
    check(sp["cols"] == ["用途", "用哪个模型", "今天次数 / 上限", "今天 token（输入 / 命中缓存 / 输出）", "估算花费", "7 天", "30 天", "失败 / 熔断"],
          "表头照统一做法四.5", sp.get("cols"))
    rows = {r["feature"]: r for r in sp["rows"]}
    a, m = rows[LM.FEATURE], rows[LM.FEATURE_MANUAL]
    check(m["today"]["calls"] == 2 and m["today_text"] == "2 / 50 次" and a["today_text"] == "0 / 10 次", "今天次数 / 上限（面板重新认那一路 2 次）", (a["today_text"], m["today_text"]))
    check(m["tokens_text"].count("/") == 2 and m["cost_text"].startswith("—") and m["cost_today"] is None and "没填价格" in sp["headline"],
          "token 三项；价格是 0：估算花费写「—」，只显示 token", (m["tokens_text"], m["cost_text"]))
    check(m["d7_text"].startswith("2 次") and m["d30_text"].startswith("2 次") and a["fail_text"] == "没有" and "不看熔断" in m["fail_text"],
          "7 天 / 30 天、失败 / 熔断", (m["d7_text"], a["fail_text"], m["fail_text"]))
    check(all(r["after_cap"].startswith("到上限以后：") and "照常" in r["after_cap"] for r in sp["rows"]) and a["model"].startswith("vis"),
          "每个用途一行「到上限以后：……照常」；用哪个模型", [r["after_cap"] for r in sp["rows"]])
    check("price_where" in sp and "认" in sp["price_where"] and sp["priced"] is False, "没填价格时写去哪填")
    pl.config["learn"].update(price_miss=2.0, price_hit=0.5, price_out=8.0)
    sp = await pl.panel.spend()
    m = {r["feature"]: r for r in sp["rows"]}[LM.FEATURE_MANUAL]
    check(m["cost_text"].startswith("$") and sp["headline"].startswith("今天额外花了约 $") and sp["priced"], "填了价格：估算花费按美元写")
    check(not fk.find_raw_ids("\n".join(strings(sp))) and not leaks(sp), "花费页的字里没有长数字、号码、名字")
    await pl.terminate()


async def part_legacy(tmp):
    print("\n[11 e2e I 要用的老字段和老行为都还在]")
    pl, clock = make(tmp / "l")
    a = stocked(pl, 70, name="摸鱼猫")
    stocked(pl, 71, name="狗头", meaning="开玩笑")
    r = stocked(pl, 72, name=None)
    pl.lib.reject(r, "像截图", "规则")
    snap = await pl.panel.snapshot_async()
    c = snap["counts"]
    check({"ok", "reject", "ban"} <= set(c) and "sent" in c["today"] and c["ok"] == 2 and c["reject"] == 1, "counts 里 ok、reject、ban、today.sent", c)
    keys = {"id", "no", "name", "people", "uses", "thumb", "meaning", "src", "kind", "state", "reject", "reject_by", "sent"}
    check(snap["list"] and all(keys <= set(x) for x in snap["list"]), "list 里每一张的老字段一个没少", sorted(set(snap["list"][0])))
    check(snap["peers"] and all(set(p) == {"name", "label", "on"} for p in snap["peers"]), "peers 是 {name, label, on}", snap["peers"][:2])
    got = await pl.panel.action({"op": "ban", "id": a})
    check(got["status"] == "ok" and got["data"]["msg"].startswith("禁用了") and got["data"]["counts"]["ban"] == 1, "action 回 data.msg 和 counts（禁用）")
    got = await pl.panel.action({"op": "unban", "id": a})
    check(got["data"]["counts"]["ok"] == 2, "解禁")
    rows, _n = pl.lib.listing("reject")
    check(rows and rows[0]["reject_by"] == "规则" and rows[0]["state"] == "reject", "不收那一页照旧")
    with stub.web({}):
        resp = await pl.panel.web_export()
    with zipfile.ZipFile(resp["file"]) as z:
        man = json.loads(z.read("manifest.json"))
    check(set(man["categories"]) == {"摸鱼猫", "狗头"} and resp["filename"] == PM.EXPORT_NAME + ".zip", "不带参数的 export：还是一张一个分类", man["categories"])
    with stub.web({"mode": "per"}):
        resp2 = await pl.panel.web_export()
    with zipfile.ZipFile(resp2["file"]) as z:
        man2 = json.loads(z.read("manifest.json"))
    check(set(man2["categories"]) == {"摸鱼猫", "狗头"} and resp2["file"] != resp["file"], "mode=per（统一做法写的写法）= 一张一个分类；两次导出不撞文件名")
    st_old = pl.panel.snapshot("weak")
    check(st_old["total"] == 0 and st_old["page"] == 0 and st_old["q"] == "" and st_old["full"] is False, "snapshot(state) 老调法照旧")
    await pl.terminate()

    print("\n[12 候选行：导入的、意思被人改过的 → 照普通词条写「意思：」；没改过的照旧是包里写的]")
    L = {"name": "开心", "meaning": "开心的时候", "src": "import", "conf": 60}
    check(INJ.IMPORT_SAY in INJ.cand_line(1, L, {}), "导入的、没人改过：照旧「导入的包里写的意思「…」」")
    L2 = dict(L, meaning="管理员写的意思", manual=["meaning"])
    line = INJ.cand_line(1, L2, {})
    check(INJ.IMPORT_SAY not in line and "意思：管理员写的意思" in line, "意思被管理员改过：写「意思：…」", line)
    check(INJ.IMPORT_SAY in INJ.cand_line(1, dict(L, manual=["name"]), {}), "只改了名字：意思照旧是包里写的")
    check(INJ.cand_line(1, dict(L2, manual="坏了"), {}) == INJ.cand_line(1, dict(L2, manual=None), {}), "manual 写坏了：当没有")


def part_page():
    print("\n[13 页面静态检查：没有外网资源、不用浏览器存储、内联脚本过 node --check、骨架都在]")
    html = (D / "views" / "panel" / "index.html").read_text(encoding="utf-8")
    check(not re.search(r"<(?:script|link|img|iframe|source|video|audio)\b[^>]*\b(?:src|href)\s*=\s*[\"']?(?:https?:)?//", html, re.I)
          and "@import" not in html and "url(http" not in html, "没有外网的脚本 / 样式 / 图片 / 字体")
    check("localStorage" not in html and "sessionStorage" not in html and "indexedDB" not in html, "不用 localStorage / sessionStorage（插件页在 sandbox iframe 里，用不了）")
    check("AstrBotPluginView" in html and "BRIDGE_WAIT = 50" in html and "sleep(100)" in html, "等桥最多 5 秒（50 × 100 毫秒）")
    m = re.search(r"var POLL = (\d+) \* 1000", html)
    check(m and 10 <= int(m.group(1)) <= 20 and "visibilityState" in html and "editing" in html, "10~20 秒轮询；标签页不在前台、正在改词条时不刷")
    check("FULL_MS = 5 * 60 * 1000" in html and "截图前记得关" in html and "open: 1" in html, "「显示完整号码」5 分钟自动关、黄条、打开那一下带 open=1")
    for s in ("鱼力max · 表情包懂你", 'id="docbar"', 'id="cards"', 'data-tab="o"', 'data-tab="l"', 'data-tab="t"', 'data-tab="d"', 'data-tab="s"',
              'data-tab="f"', "号码默认打码；面板只给 AstrBot 管理员看", "github.com/Vegra85/astrbot_plugin_fatfish_sticker/issues", 'html[data-theme="dark"]',
              "overflow-x:auto", "把握不够", "原图没存着", "清掉人改的", "批量禁用", "把握不够的批量重认", "重新检查", "秒前更新"):
        check(s in html, f"有「{s}」")
    for op in ("edit", "clear_manual", "ban_many", "redo_weak", "approve", "decline", "local", "redo", "import", "ban_source"):
        check(f'"{op}"' in html or f"'{op}'" in html, f"页面会发 op「{op}」")
    node = shutil.which("node")
    scripts = [b for a, b in re.findall(r"<script\b([^>]*)>(.*?)</script>", html, re.S | re.I) if "src=" not in a.lower() and b.strip()]
    check(len(scripts) == 1, "只有一段内联脚本")
    if not node:
        print("  （没测：机器上没有 node，内联脚本的 node --check 跳过）")
        return
    with tempfile.TemporaryDirectory() as td:
        for i, body in enumerate(scripts):
            fp = Path(td) / f"s{i}.js"
            fp.write_text(body, encoding="utf-8")
            r = subprocess.run([node, "--check", str(fp)], capture_output=True, text=True)
            check(r.returncode == 0, f"第 {i + 1} 段脚本过 node --check", r.stderr[:300])


async def part_turns(tmp):
    print("\n[14 doctor 的最近几轮：默认不带 ref（跟批次 8 一样）；refs=True 才带，ref 是 12 个字母]")
    pl, _c = make(tmp / "t")
    ev = stub.FakeEvent(G1, U1, "上班好累")
    pl.serve.turn(ev, "nomatch")
    v0 = pl.doctor.turns_view()
    v1 = pl.doctor.turns_view(refs=True)
    check(all("ref" not in r and "key" not in r for r in v0["rows"]) and all("ref" not in g for g in v0["groups"]), "默认：没有 ref、没有 key")
    check(re.fullmatch(r"g:[a-z]{12}", v1["rows"][0].get("ref", "")) and v1["groups"][0]["ref"] == v1["rows"][0]["ref"]
          and pl.masker.reveal(v1["rows"][0]["ref"]) == G1, "refs=True：每行、每个群带 ref（面板显示完整号码时换原号）", v1["rows"][0].get("ref"))
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    asyncio.run(part_edit(td))
    asyncio.run(part_bulk(td))
    asyncio.run(part_state(td))
    asyncio.run(part_legacy(td))
    part_page()
    asyncio.run(part_turns(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
