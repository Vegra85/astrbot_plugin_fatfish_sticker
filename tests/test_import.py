#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冷启动导入 + 「/表情包 收」（sticker-03，批次 7）的单测：python tests/test_import.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；要 Pillow（fakeimg 画图）。看图模型是假的，时间用假钟。
- core/importer：在临时目录里造一个假的表情包管理器的包（manifest.json、memes_data.json、memes/<分类>/，图用 fakeimg 画）；
  包名带 .. 的、指到包外的链接不认；单张超过 6MB、一次超过 300 张的不收；「请添加描述」当空的
- 导入（面板 op import）：不带确认码只预览、不动库；确认码 60 秒过期、用一次就作废、不能拿去导别的包；截图被第一道规则挡下、
  分类名里有 BAD 词的挡下、跟库里重复的跳过；导进来的能发、算通用的图、src = import、候选行把包里写的意思放进「」；
  再导一次接着导剩下的；按来源整批禁用 / 解禁（同样先预览、再带确认码）；清原图时排在后面、清了能从原包补回来
- 「/表情包 收」：只给 AstrBot 管理员、群主、群管理员（名片冒充的不算；私聊只认 AstrBot 管理员）；不用凑人数，但扣 learn 的名额；
  第一道规则照样挡；回复的那条和同一条消息里带的图都认
号码只用编的 5 位以内的数，名字用编的。
"""

import asyncio
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import importer as IM  # noqa: E402
from core import inject as INJ  # noqa: E402
from core.confirm import Confirm  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0
G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
REPLY = "名字：摸鱼猫\n意思：表示自己在偷懒\n一般用来：上班累的时候\n收不收：收\n把握：80"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def strings(o):
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in [str(k)] + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


def make_pack(root, pid, cats, descs=None, memes_data=None, name="测试包"):
    """造一个表情包管理器的包：cats = {分类: [图的字节…]}；descs：manifest 里的分类描述；memes_data：memes_data.json 的内容"""
    p = Path(root) / pid
    (p / "memes").mkdir(parents=True, exist_ok=True)
    man = {"schema_version": 1, "id": pid, "name": name, "version": "1.0.0",
           "categories": {c: {"description": (descs or {}).get(c, "请添加描述")} for c in cats}}
    (p / "manifest.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    if memes_data is not None:
        (p / "memes_data.json").write_text(json.dumps(memes_data, ensure_ascii=False), encoding="utf-8")
    for c, imgs in cats.items():
        (p / "memes" / c).mkdir(parents=True, exist_ok=True)
        for i, data in enumerate(imgs):
            (p / "memes" / c / f"{i}.png").write_bytes(data)
    return p


def try_link(src, dst, is_dir=False):
    try:
        os.symlink(src, dst, target_is_directory=is_dir)
        return True
    except (OSError, NotImplementedError):  # Windows 没开开发者模式建不了符号链接：这一项跳过
        return False


# ═════════════════════════════════════════════════════════════════════════
print("[1 core/importer：读包、路径防穿越、上限]")
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    root = td / "plugin_data" / "astrbot_plugin_fatfish_sticker" / "import_packs"
    check(IM.packs_root(td / "plugin_data" / "astrbot_plugin_fatfish_sticker") == root and IM.IMPORT_DIR == "import_packs",
          "本插件的数据目录 → 它里面的 import_packs（v0.2.1：不再去读 data/plugin_data/meme_manager/packs，插件只读写自己的目录）")
    make_pack(root, "p1", {"开心": [I.sticker_png(1), I.sticker_png(2)], "无语": [I.sticker_png(3)], "空的": []},
              descs={"开心": "开心的时候发", "无语": "请添加描述"}, memes_data={"开心": "请添加描述", "无语": "无语、服了", "多出来的": "x"})
    ds = IM.descriptions(root / "p1")
    check(ds["开心"] == "开心的时候发" and ds["无语"] == "无语、服了" and ds["空的"] == "",
          "分类描述：manifest 的，再用 memes_data.json 盖上；它写的「请添加描述」当空的（不盖掉 manifest 里有的）", ds)
    sc = IM.scan(root, "p1")
    check(sc["ok"] and sc["found"] == 3 and [f["rel"] for f in sc["files"]] == ["memes/开心/0.png", "memes/开心/1.png", "memes/无语/0.png"]
          and sc["name"] == "测试包", "scan：三张、带着分类和包里的相对路径（只看目录和大小，不读图）", sc)
    for bad in ("..", "../p1", "a/b", "a\\b", "", ".", "c:x", ".hidden"):
        check(IM.safe_id(bad) == "" and not IM.scan(root, bad)["ok"], f"包名「{bad}」不认（只能是 packs 下面一层目录的名字）")
    check(IM.pack_dir(root, "没有这个包") is None and "没找到" in IM.scan(root, "没有这个包")["why"], "没有这个包：说清楚在哪找")
    outside = td / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(I.sticker_png(9))
    (outside / "cat").mkdir()
    (outside / "cat" / "x.png").write_bytes(I.sticker_png(10))
    l1 = try_link(outside / "secret.png", root / "p1" / "memes" / "开心" / "link.png")
    l2 = try_link(outside / "cat", root / "p1" / "memes" / "外面的分类", is_dir=True)
    l3 = try_link(outside, root / "linked-pack", is_dir=True)
    if l1 and l2 and l3:
        sc2 = IM.scan(root, "p1")
        rels = [f["rel"] for f in sc2["files"]]
        check(len(rels) == 3 and not any("link" in r or "外面" in r for r in rels) and sc2["skipped"]["outside"] == 1,
              "指到包外面的图（链接）不认、算在 outside 里；指到外面的分类目录整个不看", sc2["skipped"])
        check(IM.pack_dir(root, "linked-pack") is None and "linked-pack" not in [p["id"] for p in IM.list_packs(root)],
              "整个包目录是指到外面的链接：不认、不列")
    else:
        check(True, "（这台机器建不了符号链接：链接那两项跳过）")
    check(IM.read_pack_file(root, "p1", "../../outside/secret.png") is None and IM.read_pack_file(root, "p1", "/etc/x.png") is None
          and IM.read_pack_file(root, "..", "memes/开心/0.png") is None and IM.read_pack_file(root, "p1", "memes/开心/0.png"),
          "补回原图时：相对路径带 ..、绝对路径、包名不对的都不读；正常的读得到")
    big = root / "p2" / "memes" / "大图"
    big.mkdir(parents=True)
    (big / "huge.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * IM.MAX_BYTES)
    (big / "ok.png").write_bytes(I.sticker_png(4))
    (big / "readme.txt").write_text("不是图", encoding="utf-8")
    sc3 = IM.scan(root, "p2")
    check([f["rel"] for f in sc3["files"]] == ["memes/大图/ok.png"] and sc3["skipped"]["big"] == 1, "单张超过 6MB 的不收；扩展名不是图片的不看", sc3)
    many = root / "p3" / "memes" / "很多"
    many.mkdir(parents=True)
    tiny = I.sticker_png(5, size=64)
    for i in range(IM.LIMIT + 5):
        (many / f"{i:03d}.png").write_bytes(tiny)
    sc4 = IM.scan(root, "p3")
    check(len(sc4["files"]) == IM.LIMIT == 300 and sc4["skipped"]["over"] == 5, "一次最多 300 张：多的 5 张这次不收（算在 over 里）", sc4["skipped"])
    sc5 = IM.scan(root, "p3", skip_rels={f["rel"] for f in sc4["files"]})
    check(len(sc5["files"]) == 5 and sc5["skipped"]["done"] == 300, "以前从这个包导过的不算数：再导一次接着导剩下的 5 张", sc5["skipped"])
    lp = {p["id"]: p for p in IM.list_packs(root)}
    check(set(lp) >= {"p1", "p2", "p3"} and lp["p1"]["categories"] == 3 and lp["p3"]["images"] == 305, "list_packs：每个包几个分类、几张图", lp.get("p1"))
    ent = IM.entry_of("[表情包:1] 开心", "请看 12345 号")
    check(ent["name"] == "开心" and "#" in ent["meaning"] and "12345" not in ent["meaning"] and ent["conf"] == 60 and ent["ok"] is None,
          "分类名当名字、描述当意思（过 clean_quote：标记、方括号去掉，长数字换 #），把握 60", ent)
    from core import imgfeat

    shot = imgfeat.analyze(I.screenshot(5))
    why, how = IM.verdict(shot, IM.entry_of("开心", ""))
    check(how == "规则" and "截图" in why, "截图被第一道规则挡下", (why, how))
    why, how = IM.verdict(imgfeat.analyze(I.sticker_png(6)), IM.entry_of("引流广告", ""))
    check(how == "词" and "引流" in why and "分类名" in why, "分类名里有 BAD 词（引流）的被挡（第二道）", (why, how))
    check(IM.verdict(None, IM.entry_of("开心", "")) == ("认不出是图片", "图"), "认不出是图片的不收")
    check(IM.verdict(imgfeat.analyze(I.sticker_png(6)), IM.entry_of("开心", "开心的时候")) == ("", ""), "正常的表情包：收")

print("\n[1b 商城表情的人数门槛（collect.min_people_mface：0 = 跟 min_people 一样）]")
from core.lib import Library  # noqa: E402

ml = Library(min_people=2)
mf = ml.create(["f:" + "e" * 32], "mface", {"md5": "e" * 32, "dh": ""}, mface="狗头")
im_ = ml.create(["f:" + "F" * 32 + ".png"], "image", {"md5": "f" * 32, "dh": ""})
for x in (mf, im_):
    ml.use(x, ml.make_ctx(G1, ml.hid(U1), [], ""))
check(not ml.due(mf) and not ml.due(im_) and ml.min_mface == 0, "默认 0：商城表情跟别的图一样要 2 个人（复核：别默认 1，随手发一次的商城表情会吃光名额）")
ml.configure(2, 10, min_people_mface=1)
check(ml.due(mf) and not ml.due(im_) and ml.need(ml.get(mf)) == 1 and ml.need(ml.get(im_)) == 2, "填 1：商城表情一个人发过就该认；普通的图照旧要 2 个人")
ml.configure(2, 10)
check(not ml.due(mf) and ml.min_mface == 0, "改回 0：又跟 min_people 一样（老的 configure(min, daily) 调用照旧）")

print("\n[2 确认码（core/confirm）]")
ck = Clock()
cf = Confirm(clock=ck)
c = cf.issue("import", "p1", {"x": 1})
check(re.fullmatch(r"[a-z]{6}", c) and cf.left(c) == 60, "确认码是 6 个小写字母（没有数字），60 秒有效", c)
check(cf.take("import", "p2", c)[0] is False and cf.take("ban_source", "p1", c)[0] is False, "拿去导别的包、做别的事：不认")
check(cf.take("import", "p1", c) == (True, {"x": 1}), "对上了：拿回预览时放的东西")
check(cf.take("import", "p1", c)[0] is False, "用过一次就作废")
c2 = cf.issue("import", "p1")
ck.t += 61
ok, why = cf.take("import", "p1", c2)
check(not ok and "过期" in why, "60 秒以后过期", why)
check(cf.take("import", "p1", "")[0] is False and "没带确认码" in cf.take("import", "p1", "")[1], "不带确认码：不执行")
c3 = cf.issue("import", "p1")
c4 = cf.issue("import", "p1")
check(cf.take("import", "p1", c3)[0] is False and cf.take("import", "p1", c4)[0] is True, "同一件事又预览了一次：只认最新的那个码")


# ═════════════════════════════════════════════════════════════════════════
async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


async def part_plugin(tmp):
    print("\n[3 面板导入：先预览（不动库），带确认码才真导]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, _m = stub.plugin(tmp, config={"learn": {"daily": 10, "vision_provider_id": "vis"}}, context=ctx)
    pl._closed = True
    clock = Clock()
    pl.lib.clock = clock
    lib = pl.lib
    root = pl.intake.root()
    pd = Path(tmp) / "plugin_data"
    check(root == pd / "astrbot_plugin_fatfish_sticker" / "import_packs" and root.is_dir() and pl.data_dir in root.parents,
          "插件里找包的地方：本插件数据目录里的 import_packs（开机就建好、空的；在本插件目录里面）", root)
    mm = pd / "meme_manager" / "packs"
    make_pack(mm, "outside", {"开心": [I.sticker_png(31)]}, descs={"开心": "开心的时候"})
    none = await pl.panel.action({"op": "packs"})
    check(none["status"] == "ok" and none["data"]["packs"] == [] and "import_packs/" in none["data"]["msg"]
          and "复制" in none["data"]["msg"] and "meme_manager/packs" in none["data"]["msg"],
          "表情包管理器自己目录里的包：不去读（列不出来）；回执说清楚把包文件夹复制到 import_packs/", none["data"])
    nope = await pl.panel.action({"op": "import", "pack": "outside"})
    check(nope["status"] == "error" and "import_packs/" in nope["message"] and not lib.source_ids("import"),
          "拿它目录里的包名来导：没找到（不出本插件目录），一张都没导", nope)
    shutil.rmtree(pd / "meme_manager")
    imgs = {"摸鱼": [I.sticker_png(11), I.sticker_png(12)], "开心": [I.sticker_png(13)], "截图合集": [I.screenshot(7)],
            "引流广告": [I.sticker_png(14)], "其他": [I.sticker_png(15), I.screenshot(8)]}
    make_pack(root, "fun", imgs, descs={"摸鱼": "上班摸鱼、不想干活", "开心": "开心的时候", "截图合集": "截图",
                                        "引流广告": "加群领福利", "其他": "请添加描述"}, name="群 12345 专用包")
    dup = I.sticker_png(15)
    d0 = lib.create(["f:" + "D" * 32 + ".png"], "image", {"md5": hashlib.md5(dup).hexdigest(), "dh": ""})
    got = await pl.panel.action({"op": "packs"})
    rows = got["data"]["packs"]
    check(got["status"] == "ok" and [r["id"] for r in rows] == ["fun"] and rows[0]["images"] == 7 and "12345" not in rows[0]["name"]
          and "[号]" in rows[0]["name"], "op packs：列出装了哪些包（几个分类、几张图；包名里的长数字打掉）", rows)
    pv = await pl.panel.action({"op": "import", "pack": "fun"})
    im = (pv.get("data") or {}).get("import") or {}
    check(pv["status"] == "ok" and im.get("will") == 3 and im.get("blocked") == 3 and im.get("dup") == 1 and re.fullmatch(r"[a-z]{6}", im.get("code") or ""),
          "预览：能导 3 张、挡下 3 张（两张截图 + 分类名写着引流的）、库里已有 1 张，回一个确认码", im)
    check(not lib.source_ids("import") and "确认码" in pv["data"]["msg"] and "60 秒" in pv["data"]["msg"], "预览不动库（一张都没导），回执写明确认码 60 秒内有效", pv["data"]["msg"])
    check(any("截图" in w for w in im.get("why") or []) and any("引流" in w for w in im.get("why") or []), "预览里写明挡下的原因（最常见的几个）", im.get("why"))
    bad = await pl.panel.action({"op": "import", "pack": "fun", "code": "abcdef"})
    check(bad["status"] == "error" and not lib.source_ids("import"), "确认码不对：不执行", bad)
    other = await pl.panel.action({"op": "import", "pack": "fun2", "code": im["code"]})
    check(other["status"] == "error" and not lib.source_ids("import"), "拿这个码去导别的包：不执行", other)
    clock.t += 61
    late = await pl.panel.action({"op": "import", "pack": "fun", "code": im["code"]})
    check(late["status"] == "error" and "过期" in late["message"] and not lib.source_ids("import"), "60 秒以后再点：过期了、不执行", late)
    pv = await pl.panel.action({"op": "import", "pack": "fun"})
    code = pv["data"]["import"]["code"]
    run = await pl.panel.action({"op": "import", "pack": "fun", "code": code})
    ids = lib.source_ids("import")
    check(run["status"] == "ok" and run["data"]["import"]["imported"] == 3 and len(ids) == 3, "带确认码：导进来 3 张", run.get("data", {}).get("import"))
    again = await pl.panel.action({"op": "import", "pack": "fun", "code": code})
    check(again["status"] == "error" and len(lib.source_ids("import")) == 3, "同一个码再点一次：作废了，不会导两遍")

    print("\n[4 导进来的：能发、算通用的图、src = import、过了两道过滤]")
    es = [lib.get(i) for i in ids]
    check(all(lib.usable(e) and lib.is_common(e) and e["learned"]["src"] == "import" and e["learned"]["conf"] == 60 for e in es),
          "都能发、都算通用的图（哪个群都能发）、词条 src = import、把握 60", [(e["learned"].get("name"), lib.state_of(e)) for e in es])
    check(all(isinstance(e.get("imported"), dict) and e["imported"].get("pack") == "fun" and e["imported"].get("rel", "").startswith("memes/")
              and pl.has_file(e) and pl.thumb_path(e).is_file() for e in es),
          "记着从哪个包、包里哪个路径来的；原图复制进了 stickers/，缩略图也有", [e.get("imported") for e in es])
    names = sorted(e["learned"]["name"] for e in es)
    check(names == ["开心", "摸鱼", "摸鱼"], "分类名当名字（截图、引流的挡掉了；跟库里重复的那张跳过）", names)
    check(lib.state_of(lib.get(d0)) == "track" and not lib.get(d0).get("imported"), "库里本来就有的那张：不动它", lib.get(d0))
    check(lib.today()["learned"] == 0 and lib.today()["new"] == 1, "不算「今天认了 / 新见到」（只有导入前手建的那一条算新见到）", lib.today())
    notes = [x for x in lib.log if x["kind"] == "import"]
    check(len(notes) == 1 and "导入了 3 张（面板）" in notes[0]["text"] and not fk.find_raw_ids(notes[0]["text"]),
          "动态记录只写一条汇总（谁：面板），包名里的长数字打掉", notes)
    leak = [s for s in strings(run["data"]) + strings(pv["data"]) if "12345" in s]
    check(not leak, "面板回的 JSON 里没有包名里的长数字", leak[:3])
    moyu = next(e for e in es if e["learned"]["name"] == "摸鱼")
    line = INJ.cand_line(1, moyu["learned"], lib.local(moyu["id"], G1), where=lib.where_info(moyu["id"], G1, "group_plus_common"))
    check("导入的包里写的意思「上班摸鱼、不想干活」" in line and "这个群里还没人发过（导入的）" in line and "意思：" not in line,
          "候选行：包里写的意思当数据放进「」、写明是导入的、群里还没人发过", line)
    got, _ = lib.candidates("napcat:GroupMessage:" + G2, "上班好想摸鱼", gid=G2, scope="group_plus_common", k=8, rate_max=0, t=clock.t)
    check(moyu["id"] in got, "没用过它的新群里也给（导入的算通用的）", got)
    sec = [lib.fresh(e) for e in es]
    check(all(s > 0.99 for s in sec), "新鲜度按导入时间算（刚导的 ≈ 1）", sec)

    print("\n[5 再导一次：接着导剩下的（导过的不算数）]")
    make_pack(root, "fun", {"开心": [I.sticker_png(13), I.sticker_png(16)]}, descs={"开心": "开心的时候"})
    pv2 = await pl.panel.action({"op": "import", "pack": "fun"})
    im2 = pv2["data"]["import"]
    check(pv2["status"] == "ok" and im2["will"] == 1 and im2["done"] >= 3, "导过的 3 张不算数，新加的那张能导", im2)
    await pl.panel.action({"op": "import", "pack": "fun", "code": im2["code"]})
    check(len(lib.source_ids("import")) == 4, "又导进来 1 张（一共 4 张）")
    nothing = await pl.panel.action({"op": "import", "pack": "fun"})
    check(nothing["status"] == "error" and "没有能导入的" in nothing["message"], "都导过了：说没有能导入的，不发确认码", nothing)

    print("\n[6 按来源整批禁用 / 解禁（也要确认码）]")
    pb = await pl.panel.action({"op": "ban_source", "src": "import", "on": True})
    b = pb["data"]["batch"]
    check(pb["status"] == "ok" and b["n"] == 4 and b["code"] and not any(lib.get(i)["ban"] for i in lib.source_ids("import")),
          "预览：会禁 4 张、回确认码，还没禁", b)
    rb = await pl.panel.action({"op": "ban_source", "src": "import", "on": True, "code": "zzzzzz"})
    check(rb["status"] == "error" and not any(lib.get(i)["ban"] for i in lib.source_ids("import")), "确认码不对：不禁")
    rb = await pl.panel.action({"op": "ban_source", "src": "import", "on": True, "code": b["code"]})
    check(rb["status"] == "ok" and all(lib.get(i)["ban"] for i in lib.source_ids("import")) and not lib.get(d0)["ban"],
          "带确认码：导入的 4 张都禁了，别的不动")
    check(lib.log[-1]["kind"] == "bansrc" and "导入的 4 张整批禁用（面板）" in lib.log[-1]["text"], "动态记录一条汇总", lib.log[-1])
    pu = await pl.panel.action({"op": "ban_source", "src": "import", "on": False, "pack": "fun"})
    await pl.panel.action({"op": "ban_source", "src": "import", "on": False, "pack": "fun", "code": pu["data"]["batch"]["code"]})
    check(not any(lib.get(i)["ban"] for i in lib.source_ids("import")), "按包整批解禁（pack = fun）")
    check((await pl.panel.action({"op": "ban_source", "src": "group", "on": True}))["status"] == "error", "来源只认 import / take（群里学的不给整批禁）")
    check((await pl.panel.action({"op": "nope", "id": d0}))["status"] == "error", "op 白名单：不认识的操作报错、不乱改")

    print("\n[7 清原图时导入的排在后面；清了能从原包补回来]")
    g = lib.create(["f:" + "G" * 32 + ".png"], "image", {"md5": "9" * 4 + "a" * 28, "dh": ""})
    (pl.img_dir / f"{g}.png").write_bytes(I.sticker_png(20))
    lib.set_file(g, f"{g}.png")
    lib.set_learned(g, {"name": "群里学的", "meaning": "开心", "conf": 80}, "model")
    stale = lib.stale_files(len(lib.source_ids("import")))
    check(stale == [g], "存的原图超了：先清群里学的、没人用过的那张；导入的排在后面（不然刚导进来就先被清）", stale)
    victim = lib.source_ids("import")[0]
    pl.drop_files(victim)
    check(lib.needs_file(victim) and lib.refill_todo(5) == [victim], "导入的原图被清掉了：等着从原包补回来")
    check(await pl.intake.refill(0) == 0 and not pl.has_file(lib.get(victim)), "没空位（room = 0）：不补")
    n = await pl.intake.refill(5)
    check(n == 1 and pl.has_file(lib.get(victim)) and lib.usable(lib.get(victim)), "有空位：从原包读回来（核了 md5），又能发了")
    other_v = lib.source_ids("import")[1]
    rel = lib.get(other_v)["imported"]["rel"]
    pl.drop_files(other_v)
    (root / "fun" / rel).write_bytes(I.sticker_png(40))  # 包里那张被换了
    check(await pl.intake.refill(5) == 0 and not pl.has_file(lib.get(other_v)) and other_v in pl.intake._refill_skip,
          "包里那张被换成别的图了（md5 对不上）：不补，这次运行不再试")
    await pl.terminate()
    return pl


async def part_take(tmp):
    print("\n[8 「/表情包 收」：谁能用]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, _m = stub.plugin(tmp, config={"learn": {"daily": 2, "vision_provider_id": "vis"}}, context=ctx)
    pl._closed = True
    clock = Clock()
    pl.lib.clock = clock
    lib = pl.lib
    pics = {"http://127.0.0.1:9/a.png": I.sticker_png(31), "http://127.0.0.1:9/b.png": I.sticker_png(32),
            "http://127.0.0.1:9/shot.png": I.screenshot(9), "http://127.0.0.1:9/c.png": I.sticker_png(33)}

    async def fake_fetch(ref):
        await asyncio.sleep(0)
        return pics.get(ref)

    pl.collect.fetch = fake_fetch

    def reply_event(role, uid=U1, mid=777, url="http://127.0.0.1:9/a.png", name="阿木", gid=G1, admin=False):
        segs = [{"type": "reply", "data": {"id": str(mid)}}, {"type": "text", "data": {"text": "/表情包 收"}}]
        ev = stub.QQEvent(gid, uid, "/表情包 收", segs=segs, role=role, name=name, admin=admin)
        ev.bot = stub.FakeBot(msgs={mid: {"time": 1, "sender": {"user_id": int(U3)},
                                         "message": [{"type": "image", "data": {"file": url.rsplit("/", 1)[-1], "url": url, "sub_type": 0}}]}})
        return ev

    r = await pl.intake.take(reply_event("member", name="群主"))
    check("只有群主、群管理员或 AstrBot 管理员" in r and not lib.items, "群名片改成「群主」的普通群友：收不了（只认 QQ 给的群身份）", r)
    pv = stub.FakeEvent("", U2, "/表情包 收", segs=[{"type": "image", "data": {"url": "http://127.0.0.1:9/a.png", "file": "a.png"}}])
    r = await pl.intake.take(pv)
    check("私聊里只有 AstrBot 管理员" in r and not lib.items, "私聊里的普通人：收不了", r)

    print("\n[9 群管理员回复一张图收：不用凑人数，扣 learn 的名额，过两道过滤]")
    r = await pl.intake.take(reply_event("admin"))
    eid = next(iter(lib.items))
    e = lib.get(eid)
    check(r.startswith("（系统提示）收好了：#") and "摸鱼猫" in r and lib.usable(e), "收好了：认完就能发", r)
    check(lib.people(eid) == 0 and e.get("taken", {}).get("by") == "群管理员", "群里一个人都没发过也收（不用凑人数）；记着是谁收的（只记身份）", e.get("taken"))
    check(pl.ledger.used("learn", now=lib.now()) == 1 and lib.quota_left() == 1 and len(ctx.llm_calls) == 1,
          "调了一次看图模型：扣了 learn 的名额（账本 1 次、库里今天的名额 -1）", (pl.ledger.used("learn", now=lib.now()), lib.quota_left()))
    check(ctx.llm_calls[0]["prompt"].startswith("这是群管理员挑出来、要收进表情包库的一张图"), "认图提示照实写：管理员挑的（不说「好几个人都发过」）",
          ctx.llm_calls[0]["prompt"][:40])
    check(not fk.find_raw_ids(r) and "阿木" not in r and U1 not in r, "回执里没有名字和号码", r)
    tk = [x for x in lib.log if x["kind"] == "take"]
    check(len(tk) == 1 and "群管理员收进来的" in tk[0]["text"] and pl.masker.gid(G1) in tk[0]["text"] and G1 not in tk[0]["text"]
          and "阿木" not in tk[0]["text"], "动态记录（审计）：谁（只写身份）、在哪（群#编号）收的", tk)
    r = await pl.intake.take(reply_event("owner"))
    check("库里已经有了" in r and len(ctx.llm_calls) == 1, "同一张再收：库里已经有了，不再认", r)
    r = await pl.intake.take(reply_event("owner", url="http://127.0.0.1:9/shot.png", mid=778))
    sid = [k for k, x in lib.items.items() if x.get("reject")]
    check("不收：像截图" in r and sid and len(ctx.llm_calls) == 1, "截图：第一道规则挡下（不调模型）", r)
    same = stub.QQEvent(G1, U2, "/表情包 收", segs=[{"type": "image", "data": {"file": "b.png", "url": "http://127.0.0.1:9/b.png", "sub_type": 0}},
                                                   {"type": "text", "data": {"text": "/表情包 收"}}], role="owner", name="小橙")
    r = await pl.intake.take(same)
    check("收好了" in r and len(ctx.llm_calls) == 2 and lib.quota_left() == 0, "群主把图跟指令一起发（普通图、sub_type=0 也行）：收好了", r)
    r = await pl.intake.take(reply_event("admin", url="http://127.0.0.1:9/c.png", mid=779))
    e3 = [x for x in lib.items.values() if x.get("taken") and not x.get("learned") and not x.get("reject")]
    check("还没认好" in r and "名额" in r and len(ctx.llm_calls) == 2 and e3 and e3[0].get("force") and e3[0].get("want"),
          "今天认图的名额用完了：收下、排着（force + want），不调模型", r)
    adm = stub.FakeEvent("", U2, "/表情包 收", segs=[{"type": "image", "data": {"url": "http://127.0.0.1:9/a.png", "file": "a.png"}}], admin=True)
    r = await pl.intake.take(adm)
    check("库里已经有了" in r, "私聊里 AstrBot 管理员直接把图跟指令一起发：认得出（这张已经有了）", r)
    none = stub.QQEvent(G1, U1, "/表情包 收", segs=[{"type": "text", "data": {"text": "/表情包 收"}}], role="admin")
    check("没找到要收的图" in await pl.intake.take(none), "没带图、也没回复：告诉他怎么用")
    nomsg = reply_event("admin", mid=990)
    nomsg.bot = stub.FakeBot(msgs={})
    check("没找到要收的图" in await pl.intake.take(nomsg), "回复的那条取不回来、AstrBot 也没留：没找到")
    pl.config["basic"] = {"groups": [G2]}
    check("不在「只在这些群里开」" in await pl.intake.take(reply_event("admin", mid=780)), "群不在总开关的名单里：不收")
    pl.config["basic"] = {"enabled": False}
    check("「开启 鱼力max · 表情包懂你」关着" in await pl.intake.take(reply_event("admin", mid=781)), "「开启」关着：不收（写配置页上真有的项名）")
    pl.config["basic"] = {}
    st = pl.panel.snapshot()
    check(st["counts"]["src"]["take"] == 3 and not fk.find_raw_ids("\n".join(strings(st["counts"]))), "面板：管理员收的有几张（只有数）", st["counts"]["src"])
    pl.config["collect"] = {"min_people_mface": 1}
    pl._configure_lib()
    check(pl.lib.min_mface == 1 and st["config"]["min_people_mface"] == 0 and pl.panel.snapshot()["config"]["min_people_mface"] == 1,
          "配置 collect.min_people_mface 读进库（面板 config 里看得到）")
    pl.config["collect"] = {"min_people_mface": 999}
    pl._configure_lib()
    check(pl.lib.min_mface == 50, "填太大：夹到 50（跟 min_people 一样的上限）", pl.lib.min_mface)
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_plugin(td))
with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_take(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
