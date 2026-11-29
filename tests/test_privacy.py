#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""隐私打码（sticker-08 + 统一做法一.2）的单测：python tests/test_privacy.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；要 Pillow。号码都是编的 5 位以内的数，名字是编的。
- 打码的盐只存本插件自己的数据目录（v0.2.1，插件市场规则：插件只读写自己的 data/plugin_data/<插件名>/）；老的 fatfish_common/
  不读、不删；写不了就只在内存里；代码里不往本插件目录外面算路径；插件跑一遍 plugin_data 下只有本插件的目录；库里数人头的盐不换
- 发图的日志、动态记录、禁用记录、指令回复、面板接口、导出的包里：没有群号、QQ 号、操作者的名字
- 老存档里写进去的「在 7001 发了」「（阿木）」「（10001）」读进来洗掉，再读一次不变
- 插件目录里没有 6 位以上的连续数字（README 只有「反馈」一节能写作者定的公开反馈群号；图片除外）
"""

import asyncio
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import export as X  # noqa: E402
from core.lib import Library, clean_note  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
serve = stub.load("modules.serve_mod")
MK = stub.load("core.marker")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, G2 = "7001", "7002"
U1, U2 = "10001", "20002"
N9 = "8" * 9  # 像 QQ 号的长数字（拼出来的：源码里不写 6 位以上的数字）
SECRETS = (G1, G2, U1, U2, "阿木", N9)


def learned(name, meaning="", usage="", text="", conf=80):
    return {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def strings(o, skip=("id", "version")):
    """JSON 里所有的字符串（键和值）。数字不算（时间戳本来就是长数字）；skip 的键也不算：
    id 是「s + 十位十六进制」的内部编号（碰巧连着几个数字不是号码），version 是导出包按日期写的版本号"""
    if isinstance(o, dict):
        return [s for k, v in o.items() if k not in skip for s in [str(k)] + strings(v, skip)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v, skip)]
    return [o] if isinstance(o, str) else []


def leaks(texts):
    blob = "\n".join(texts)
    return [s for s in SECRETS if s in blob] + fk.find_raw_ids(blob)


# ═════════════════════════════════════════════════════════════════════════
PNAME = "astrbot_plugin_fatfish_sticker"
OLD_SALT = "ab" * 16  # 老版本九个插件共用的那份盐（plugin_data/fatfish_common/ 里；编的）
print("[1 打码的盐：只存本插件自己的数据目录（插件市场规则），老的 fatfish_common/ 不读、不删]")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "plugin_data"
    old_dir = root / "fatfish_common"
    old_dir.mkdir(parents=True)
    (old_dir / "fishkit_mask_salt.txt").write_text(OLD_SALT, encoding="utf-8")
    own_dir = root / PNAME
    a = main.make_masker(own_dir)
    salt = own_dir / "fishkit_mask_salt.txt"
    check(salt.is_file() and not a.ephemeral and salt.read_text(encoding="utf-8").strip() != OLD_SALT,
          "盐写在本插件自己的目录（plugin_data/astrbot_plugin_fatfish_sticker/）里，是新生成的（没读老的那份）", list(root.rglob("*")))
    check((old_dir / "fishkit_mask_salt.txt").read_text(encoding="utf-8") == OLD_SALT and [p.name for p in old_dir.iterdir()] == ["fishkit_mask_salt.txt"],
          "老的 fatfish_common/ 里那份盐：不读、不删、不改", list(old_dir.iterdir()))
    check(sorted(p.name for p in root.iterdir()) == [PNAME, "fatfish_common"] and [p.name for p in own_dir.iterdir()] == ["fishkit_mask_salt.txt"],
          "plugin_data 下只多了本插件自己的目录，里面只有盐（没往别处写）", list(root.rglob("*")))
    check(not hasattr(main, "COMMON_DIR"), "main 里没有共用目录的常量了")
    a2 = main.make_masker(own_dir)
    check(a2.gid(G1) == a.gid(G1) and a2.uid(U1) == a.uid(U1) and a2.key("g", G1) == a.key("g", G1), "再建一次（重启）：读回同一份盐，编号不变")
    b = main.make_masker(root / "astrbot_plugin_fatfish_other")
    check(b.key("g", G1) != a.key("g", G1) and (root / "astrbot_plugin_fatfish_other" / "fishkit_mask_salt.txt").is_file(),
          "别的插件各用各的盐：同一个群在各插件里编号不一样（只影响显示）", (a.gid(G1), b.gid(G1)))
    check(fk.Masker(OLD_SALT).key("g", G1) != a.key("g", G1), "跟老的共用盐算出来的也不一样（升级以后面板、日志里的编号会变一次：CHANGELOG 升级须知写了）")
    check(a.gid(G1).startswith("群#") and G1 not in a.gid(G1) and not fk.find_raw_ids(a.gid(G1) + a.uid(U1)), "「群#xxxx」「人#xxxx」里没有原号码", (a.gid(G1), a.uid(U1)))
    ro = Path(tmp) / "ro" / "plugin_data"
    ro.mkdir(parents=True)
    (ro / PNAME).write_text("这里是个文件，建不了目录", encoding="utf-8")
    c1 = main.make_masker(ro / PNAME)
    check(c1.ephemeral and c1.gid(G1).startswith("群#") and [p.name for p in ro.iterdir()] == [PNAME],
          "本插件目录写不了：只在内存里（重启后编号会变），不往别的目录退", list(ro.rglob("*")))

print("\n[1b 代码里不往本插件目录外面算路径（插件市场规则）]")
SRC = [D / "main.py"] + sorted((D / "core").glob("*.py")) + sorted((D / "modules").glob("*.py"))
OUT_PAT = re.compile(r"data_dir\)?\.parent|shared_dir|[\"']fatfish_common[\"']|[\"']meme_manager[\"']\s*,\s*[\"']packs[\"']|cmd_config.json")
out_hits = [(p.name, i) for p in SRC for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if OUT_PAT.search(ln)]
check(SRC and not out_hits, f"main.py、core/、modules/（{len(SRC)} 个文件）里没有 data_dir.parent、shared_dir、共用目录名、别的插件的数据目录、AstrBot 的 cmd_config.json", out_hits[:5])

print("\n[2 库里数人头的盐不换]")
lib = Library()
check(lib.hid(U1) == hashlib.sha1((lib.salt + U1).encode("utf-8")).hexdigest()[:12], "lib.hid 还是库自己的盐 + sha1 前 12 位（不跟打码用的盐混：换了的话已有的人头会整体换一套编号；v0.2.1 打码的盐挪了地方，人头不受影响）")
d0 = lib.dump()
lib2 = Library()
lib2.load(json.loads(json.dumps(d0)))
check(lib2.salt == lib.salt and lib2.hid(U1) == lib.hid(U1), "存了再读：盐、人头编号都不变")

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 老存档里的群号、操作者名字：读进来洗掉，再读一次不变]")
old = Library().dump()
old["log"] = [
    {"t": 1, "kind": "send", "text": "在 7001 发了 #1「摸鱼猫」", "id": "s1"},
    {"t": 2, "kind": "ban", "text": "#1 禁用（阿木）", "id": "s1"},
    {"t": 3, "kind": "unban", "text": "#1 解禁（10001）", "id": "s1"},
    {"t": 4, "kind": "ban", "text": "#2 禁用（面板）", "id": "s2"},
    {"t": 5, "kind": "learn", "text": f"#3「{N9}」（看图模型认的，把握 80）", "id": "s3"},
    {"t": 6, "kind": "send", "text": "在 群#k3fa 发了 #2「狗头」", "id": "s2"},
    {"t": 7, "kind": "ban", "text": "#4 禁用（阿木（小号）", "id": "s4"},
    {"t": 8, "kind": "unban", "text": "#4 解禁（AstrBot 管理员）", "id": "s4"},
]
lib = Library()
lib.load(json.loads(json.dumps(old, ensure_ascii=False)))
got = [x["text"] for x in lib.log]
want = [
    "发了 #1「摸鱼猫」",
    "#1 禁用（管理员）",
    "#1 解禁（管理员）",
    "#2 禁用（面板）",
    "#3「[号]」（看图模型认的，把握 80）",
    "在 群#k3fa 发了 #2「狗头」",
    "#4 禁用（管理员）",
    "#4 解禁（AstrBot 管理员）",
]
check(got == want, "「在 7001 发了」去掉在哪、禁用记录里的名字 / QQ 号换成「管理员」、别的长数字打掉；身份（面板、AstrBot 管理员）和新写法留着", got)
check(lib.dirty, "洗过的记一笔「脏了」：下次写盘时存回去（盘上的老记录也没了）")
again = Library()
again.load(json.loads(json.dumps(lib.dump(), ensure_ascii=False)))
check([x["text"] for x in again.log] == want and not again.dirty, "再读一次：一个字都不变（幂等），也不用再写盘")
check(all(clean_note(x["kind"], clean_note(x["kind"], x["text"])) == clean_note(x["kind"], x["text"]) for x in old["log"]), "clean_note 洗两遍跟洗一遍一样")
check(not leaks([x["text"] for x in again.log]), "洗完的动态记录里没有群号、QQ 号、名字", leaks([x["text"] for x in again.log]))

print("\n[4 新记的动态记录：note_sent 默认不写在哪个群；ban 只写身份]")
lib = Library()
e = lib.create(["f:" + "A1" * 10 + ".png"], "image", {"md5": "ab" * 16, "dh": ""})
lib.set_file(e, e + ".png")
lib.set_learned(e, learned("摸鱼猫", "偷懒"), "model")
lib.note_sent(e, "napcat:GroupMessage:" + G1)
check(lib.log[-1]["text"] == "发了 #1「摸鱼猫」", "note_sent 不给 where：不写在哪个群（以前写「在 7001 发了」）", lib.log[-1])
lib.note_sent(e, "napcat:GroupMessage:" + G1, where="群#k3fa")
check(lib.log[-1]["text"] == "在 群#k3fa 发了 #1「摸鱼猫」", "给了 where（打好码的）：写「在 群#xxxx 发了」", lib.log[-1])
lib.ban(e, True, "AstrBot 管理员")
lib.ban(e, False, "面板")
check([x["text"] for x in lib.log[-2:]] == ["#1 禁用（AstrBot 管理员）", "#1 解禁（面板）"], "禁用 / 解禁只写身份", lib.log[-2:])
lib.note("learn", f"#2「客服{N9}」")
check(N9 not in lib.log[-1]["text"] and "[号]" in lib.log[-1]["text"], "动态记录里别的长数字也打掉", lib.log[-1])


# ═════════════════════════════════════════════════════════════════════════
def stocked(pl, name="摸鱼猫", meaning="表示自己在偷懒摸鱼", gid=G1, i=0):
    e = pl.lib.create([f"f:{'B' * 19}{i}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
    for j, said in enumerate(("又要开会了", "不想上班")):
        pl.lib.use(e, pl.lib.make_ctx(gid, pl.lib.hid(f"u{i}{j}"), [said], ""))
    (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(50 + i))
    pl.lib.set_file(e, f"{e}.png")
    pl.lib.set_learned(e, learned(name, meaning, "上班好累的时候"), "model")
    return e


async def plugin_part(tmp):
    print("\n[5 插件（假 AstrBot）：日志兜底]")
    pl, _m = stub.plugin(tmp, config={"basic": {"groups": [G1, G2]}})
    await pl.initialize()
    check(any(getattr(f, "name", "") == "fishkit_scrub" for f in stub.LOGGER.filters), "initialize：本插件的 logger 上装了 fishkit 的兜底过滤")
    check(isinstance(pl.caps, dict) and pl.caps.get("temp_part") is True and pl.caps.get("fishkit") == fk.FISHKIT_VERSION, "initialize：开机探了一遍 AstrBot 的能力（self.caps，给体检用）", pl.caps)
    stub.LOGGER.clear()
    stub.LOGGER.info(f"群 {G1} 里 {U1} 说加我 {N9}")
    line = stub.LOGGER.lines[-1][1]
    check(U1 not in line and N9 not in line and "[号]" in line, "漏网的 5 位以上数字被兜底换成 [号]（4 位的群号兜不住：所以每处日志自己打码）", line)

    print("\n[6 发图：日志、动态记录里是「群#xxxx」]")
    eid = stocked(pl)
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼", name="阿木")
    ev.set_extra(serve.CANDS, [{"id": eid, "name": "摸鱼猫"}])
    ev.set_extra(serve.PICKS, [eid])
    ev.set_extra(serve.DONE, True)
    ev.set_result(stub.FakeResult([stub.Plain("我也想摸鱼 " + MK.PH_L + "1" + MK.PH_R)]))
    stub.LOGGER.clear()
    await pl.on_decorate(ev)
    chain = ev.get_result().chain
    check(any(isinstance(c, stub.Image) for c in chain), "图放进去了", [type(c).__name__ for c in chain])
    sent_log = [t for _lv, t in stub.LOGGER.lines if "发表情包" in t]
    tag = pl.masker.gid(G1)
    check(sent_log and tag in sent_log[-1] and not leaks(sent_log), f"发图的日志写「→ {tag}」，没有群号", sent_log)
    rec = pl.lib.log[-1]["text"]
    check(rec == f"在 {tag} 发了 #1「摸鱼猫」" and not leaks([rec]), "动态记录（面板「最近」）里是群#编号", rec)

    print("\n[7 指令：禁用记录只写身份；回复里没有名字、号码]")
    r1 = pl._ban_text("1", True, ev)
    rec1 = pl.lib.log[-1]["text"]
    r2 = pl._ban_text("1", False, ev)
    rec2 = pl.lib.log[-1]["text"]
    check(rec1 == "#1 禁用（AstrBot 管理员）" and rec2 == "#1 解禁（AstrBot 管理员）", "/表情包 禁 / 解禁：动态记录写「AstrBot 管理员」，不写昵称、QQ 号", (rec1, rec2))
    check("禁用了" in r1 and "解禁了" in r2 and not leaks([r1, r2]), "指令回复里没有操作者的名字和号码", (r1, r2))
    st = pl.panel.stats_text()
    check(not leaks([st]), "/表情包 统计：没有群号、号码、名字", st)

    print("\n[8 面板接口：「只在这些群里开」只回个数和群#编号]")
    snap = pl.panel.snapshot()
    g = snap.get("groups") or {}
    items = g.get("items") or []
    check(
        g.get("n") == 2 and [x.get("show") for x in items] == [pl.masker.gid(G1), pl.masker.gid(G2)]
        and all(re.fullmatch(r"g:[a-z]{12}", x.get("ref", "")) for x in items),
        "groups = {n: 2, items: [{ref, show: 群#xxxx}…]}（ref 是纯字母，以后「显示完整号码」拿它换原号）",
        g,
    )
    check(not leaks(strings(snap)), "整个状态 JSON 的字符串里没有群号、QQ 号、名字（时间戳是数字不算）", leaks(strings(snap)))
    check({"peers", "counts", "list"} <= set(snap) and snap["list"] and {"id", "no", "state", "name", "people", "uses", "sent", "thumb"} <= set(snap["list"][0]), "peers、counts、list 的字段一个没改（e2e I 在用）", list(snap))
    check(pl.masker.reveal(items[0]["ref"]) == G1, "ref 在这次运行里换得回原号（只在内存里，给以后的「显示完整号码」）")
    pl.config["basic"] = {"groups": []}
    check(pl.panel.snapshot()["groups"] == {"n": 0, "items": []}, "没填 = 所有群：n = 0")

    print("\n[9 导出的包：分类描述、分类名里的长数字打掉（一张一个分类不改）]")
    e2 = stocked(pl, name=f"客服{N9}", meaning=f"加群 {N9} 一起斗图", i=1)
    path, msg = await pl.panel.export_now()
    with zipfile.ZipFile(path) as z:  # 用完就关（Windows 上开着的文件删不掉临时目录）
        man = json.loads(z.read("manifest.json"))
        md = json.loads(z.read("memes_data.json"))
        names = z.namelist()
    blob = "\n".join(strings(man) + strings(md))
    dirs = "\n".join(n.split("/")[1] for n in names if n.startswith("memes/"))  # 分类目录名（文件名是内部编号，不算）
    check(
        len(man["categories"]) == 2 and not fk.find_raw_ids(blob + "\n" + dirs) and N9 not in blob + dirs,
        "manifest / memes_data / 分类名里都没有长数字；两张两个分类",
        (list(man["categories"]), md),
    )
    check(any("[号]" in v["description"] for v in man["categories"].values()), "描述里的号码换成了 [号]", man["categories"])
    check(e2 in "".join(names), "那张图照样导出去了")
    await pl.terminate()
    check(not any(getattr(f, "name", "") == "fishkit_scrub" for f in stub.LOGGER.filters), "terminate：兜底过滤摘掉（热重载不会越装越多）")
    pd = Path(tmp) / "plugin_data"
    check(sorted(p.name for p in pd.iterdir()) == [PNAME] and (pd / PNAME / "fishkit_mask_salt.txt").is_file(),
          "插件跑了一遍（开机、发图、指令、面板、导出、关）：plugin_data 下只有本插件自己的目录（盐也在里面）", [p.name for p in pd.iterdir()])


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(plugin_part(tmp))
    print("\n[10 core 的 export：不给 scrub 就是老样子]")
    imgs = Path(tmp) / "imgs"
    imgs.mkdir()
    (imgs / "x.png").write_bytes(I.sticker_png(60))
    ent = [{"id": "x", "file": "x.png", "learned": learned("狗头", f"加群 {N9}")}]
    raw = X.build(ent, imgs, Path(tmp) / "raw.zip")
    sc = X.build(ent, imgs, Path(tmp) / "sc.zip", scrub=fk.scrub_digits)
    check(N9 in raw["categories"]["狗头"]["description"], "回退检查：不给 scrub（单测里的老规矩）→ 号码原样导出去", raw)
    check(N9 not in json.dumps(sc, ensure_ascii=False) and sc["n"] == 1, "给 scrub：打掉", sc)

# ═════════════════════════════════════════════════════════════════════════
print("\n[11 插件目录里没有 6 位以上的连续数字（README「反馈」一节的公开反馈群号、图片除外）]")
SKIP_DIRS = {".git", "__pycache__", ".ruff_cache", ".pytest_cache"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pyc"}
files = [
    p for p in sorted(D.rglob("*"))
    if p.is_file() and not (set(p.relative_to(D).parts) & SKIP_DIRS) and p.suffix.lower() not in SKIP_EXT and p.name != "README.md"
]
hits = [
    f"{p.relative_to(D)}:{n}"
    for p in files
    for n, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
    if re.search(r"\d{6,}", ln)
]
check(files and not hits, f"扫了 {len(files)} 个文件（代码、测试、配置、面板、CHANGELOG、i18n、CI、fishkit）：一处都没有", hits[:10])
# README（文档阶段扫进来）：只有「反馈」一节能写作者定的公开反馈群号（统一做法一.2，最多一个）；别处一个都不许有（钩子优先级写成 1_000_000）
rd = D / "README.md"
sec, fb_nums, rd_hits = "", set(), []
for n, ln in enumerate(rd.read_text(encoding="utf-8").splitlines() if rd.is_file() else [], 1):
    if ln.startswith("## "):
        sec = ln[3:]
    for x in re.findall(r"\d{6,}", ln):
        (fb_nums.add(x) if sec.startswith("反馈") else rd_hits.append(f"README.md:{n}（{len(x)} 位）"))
check(rd.is_file() and not rd_hits and len(fb_nums) <= 1, "README：6 位以上的数字只在「反馈」一节（作者定的公开反馈群号，最多一个）", rd_hits[:10])

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
