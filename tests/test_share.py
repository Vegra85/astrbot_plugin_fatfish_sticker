#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""认过的表情包跟「看图懂梗」双向共用（v0.3.0，统一做法十.7）的单测：python tests/test_share.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；看图懂梗是假的；要 Pillow。时间用假钟。号码、名字都是编的。
  A 本插件给别人用的 sticker_entry(key)：签名、返回照看图懂梗的那个写 —— key 是「f:」+ QQ 文件名 / 商城表情 id、「m:」+ md5，
    或者一组（按顺序第一个认好的，最多看 10 个）；返回 {name, text, scene, meme, meaning, usage, you, trap（有的才给，都是字）, conf}；
    没有 / 把握不够 / 判了不收 / 待审 / 「开启」关着 / 出错 → None，不抛异常；给的是拷贝（改了不影响库）；不带号码、群友原话
  B 读看图懂梗：只走它的 sticker_entry（一次给一组凭据），不再读它的表情包词典 stickers；没装、没开、老版没有这个方法、
    返回 None / 不是 dict / 不像样、抛异常 → 都当它没认过（自己调看图模型认）；认到了 → 不调模型、不扣名额，来源记 seememe
"""

import asyncio
import copy
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
LM = stub.load("modules.learn_mod")
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0
G1 = "7001"
UMO1 = "napcat:GroupMessage:7001"
SEEMEME = "astrbot_plugin_fatfish_seememe"
FIELDS = ("name", "text", "scene", "meme", "meaning", "usage", "you", "trap")


def reply(name="摸鱼猫", conf=85):
    return f"名字：{name}\n画面：一只猫趴在桌上\n意思：表示自己在偷懒\n一般用来：上班累的时候\n跟你：无\n收不收：收\n把握：{conf}"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def learned(name, meaning="", conf=80, **kw):
    d = {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": "", "you": "", "trap": "", "ok": True, "why": "", "conf": conf}
    d.update(kw)
    return d


def make(tmp, **learn):
    conf = {"learn": dict({"daily": 10, "vision_provider_id": "vis"}, **learn)}
    pl, _m = stub.plugin(tmp, config=conf, context=stub.FakeContext(reply=reply()))
    pl._closed = True
    pl.lib.clock = Clock()
    pl.learn.last_umo = UMO1
    return pl


def stocked(pl, i, L=None, file=True):
    """一张：两个人在 G1 发过；凭据 f:<文件名> 和 m:<md5>；L 给了 = 认好了"""
    fname, md5 = f"{'S' * 27}{i:05d}.png", f"{i:04d}" * 8
    e = pl.lib.create([f"f:{fname}"], "image", {"md5": md5, "dh": ""})
    pl.lib.add_keys(e, ["m:" + md5])
    for j in range(2):
        pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}-{j}"), ["今天好累"], ""))
    if file:
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
        pl.lib.set_file(e, f"{e}.png")
    if L:
        pl.lib.set_learned(e, L, "model")
    return e, f"f:{fname}", f"m:{md5}"


async def part_give(tmp):
    print("[A 本插件给别人用的 sticker_entry(key)]")
    pl = make(tmp / "a")
    e1, f1, m1 = stocked(pl, 1, learned("摸鱼猫", "表示自己在偷懒", 85, scene="一只猫趴在桌上", meme="摸鱼", usage="上班累的时候", trap="别对领导发"))
    e2, f2, m2 = stocked(pl, 2, learned("狗头", "开玩笑别当真", 30))  # 把握不够
    e3, f3, _m3 = stocked(pl, 3, learned("截图", "一段聊天记录", 90))
    pl.lib.reject(e3, "像截图", "规则")
    e4, f4, _m4 = stocked(pl, 4, learned("待审的猫", "拿不准", 60))
    pl.lib.set_pending(e4, "全部先审")
    e5, f5, _m5 = stocked(pl, 5, learned("禁了的猫", "不想再发", 80))
    pl.lib.ban(e5, True, "面板")
    _e6, f6, _m6 = stocked(pl, 6)  # 还没认

    got = pl.sticker_entry(f1)
    check(got == {"name": "摸鱼猫", "scene": "一只猫趴在桌上", "meme": "摸鱼", "meaning": "表示自己在偷懒", "usage": "上班累的时候", "trap": "别对领导发", "conf": 85},
          "「f:」+ QQ 文件名：认好的那张 → {名字、画面、梗、意思、一般用来、坑（有的才给）, conf}", got)
    check(pl.sticker_entry(m1) == got, "「m:」+ md5 也认得（同一张的另一个凭据）")
    check(set(got) <= set(FIELDS) | {"conf"} and all(isinstance(v, str) for k, v in got.items() if k != "conf") and isinstance(got["conf"], int),
          "返回的键只有那 9 个、都是字（conf 是 0～100 的整数），不带 src / model / manual / 群友原话", sorted(got))
    check(pl.sticker_entry(f2) is None, "把握不够（低于 50）→ None")
    check(pl.sticker_entry(f3) is None and pl.sticker_entry(f4) is None, "判了不收的、还在待审的 → None")
    check((pl.sticker_entry(f5) or {}).get("name") == "禁了的猫", "禁用了的照样给（禁的是「不发」，意思没错）")
    check(pl.sticker_entry(f6) is None and pl.sticker_entry("f:没有这张.png") is None and pl.sticker_entry("") is None, "还没认的、库里没有的、空的 → None")
    check(pl.sticker_entry(["f:没有.png", f2, f1, f5]).get("name") == "摸鱼猫" and pl.sticker_entry((f6, m1))["name"] == "摸鱼猫",
          "给一组（list / tuple）：按顺序第一个认好的（跳过没有的、把握不够的）")
    check(pl.sticker_entry(["f:x%d.png" % i for i in range(10)] + [f1]) is None and pl.sticker_entry(["f:x%d.png" % i for i in range(9)] + [f1])["name"] == "摸鱼猫",
          "一组最多看 10 个（第 11 个不看）")
    weird = [None, 123, {"f": f1}, [None, 5, f1], b"f:x", object()]
    outs = []
    for w in weird:
        try:
            outs.append(pl.sticker_entry(w))
        except Exception as ex:  # noqa: BLE001
            outs.append(f"抛了 {ex!r}")
    check(outs[:3] == [None, None, None] and outs[3] == got and not any(isinstance(x, str) for x in outs),
          "怪参数（None、数字、dict、bytes、对象）不抛异常 → None；一组里混着不是字的跳过", outs)
    got["name"] = "被改了"
    check(pl.lib.get(e1)["learned"]["name"] == "摸鱼猫", "给的是拷贝：拿去改了不影响库")
    pl.lib.edit(e1, {"meaning": "管理员写的意思"}, "面板")
    check(pl.sticker_entry(f1)["meaning"] == "管理员写的意思", "管理员在面板上改过的意思：照样给（给的是现在库里的）")
    pl.config["basic"] = {"enabled": False}
    check(pl.sticker_entry(f1) is None, "本插件的「开启」关着 → None")
    pl.config["basic"] = {"enabled": True}
    pl.lib.items = None  # 库坏了：取的时候抛异常
    try:
        bad = pl.sticker_entry(f1)
    except Exception as ex:  # noqa: BLE001
        bad = f"抛了 {ex!r}"
    check(bad is None, "里面出错：不抛异常，返回 None", bad)
    await pl.terminate()


class SeeMeme:
    """假的看图懂梗（v0.3.0）：sticker_entry(key) → 词条 / None；记下每次给了什么"""

    def __init__(self, entry=None, boom=False):
        self.entry = entry
        self.boom = boom
        self.asked = []

    def sticker_entry(self, key):
        self.asked.append(copy.deepcopy(key))
        if self.boom:
            raise RuntimeError("它坏了")
        return self.entry


class OldSeeMeme:
    """老版看图懂梗：只有表情包词典 stickers（v0.3.0 起不再读它）"""

    class _Dict:
        def get(self, k):
            return {"deep": {"name": "老词典里的", "meaning": "不该被读到", "conf": 90}}

        def usable(self, x):
            return True

    def __init__(self):
        self.stickers = self._Dict()


def due_one(pl, i):
    e, f, m = stocked(pl, i)
    return e, f, m


async def part_take(tmp):
    print("\n[B 读看图懂梗：只走它的 sticker_entry]")
    pl = make(tmp / "b", daily=100)  # 每小时上限 = 每天的四分之一：这一节要认十来张
    ok_entry = {"name": "狗头", "text": "保命", "scene": "一只歪嘴笑的狗头", "meme": "狗头保命", "meaning": "开玩笑别当真", "usage": "说完玩笑话", "conf": 88}
    fake = SeeMeme(ok_entry)
    pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=True, star_cls=fake)
    e, f, m = due_one(pl, 20)
    n0, q0 = len(pl.context.llm_calls), pl.learn.left()
    msg = await pl.learn.learn(e)
    it = pl.lib.get(e)
    check(it["learned"]["src"] == "seememe" and it["learned"]["name"] == "狗头" and it["learned"]["meme"] == "狗头保命" and it["learned"]["conf"] == 88
          and len(pl.context.llm_calls) == n0 and pl.learn.left() == q0 and pl.lib.usable(it),
          "它认过（sticker_entry 给了词条）→ 直接用：不调看图模型、不扣名额，来源记 seememe，能发", (msg, it.get("learned")))
    check(fake.asked and isinstance(fake.asked[0], list) and set(fake.asked[0]) == {f, m} and len(fake.asked[0]) <= 10,
          "一次把这张的凭据都给它（一组，最多 10 个）", fake.asked)

    cases = [
        ("它说没认过（None）", SeeMeme(None)),
        ("它抛异常", SeeMeme(ok_entry, boom=True)),
        ("它回的不是 dict", SeeMeme(["狗头"])),
        ("它回的词条不像样（没名字没意思没画面）", SeeMeme({"conf": 90})),
        ("老版：只有表情包词典 stickers、没有 sticker_entry（不再直接读它的内部结构）", OldSeeMeme()),
    ]
    for i, (what, star) in enumerate(cases):
        pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=True, star_cls=star)
        e, _f, _m = due_one(pl, 30 + i)
        n0 = len(pl.context.llm_calls)
        await pl.learn.learn(e)
        it = pl.lib.get(e)
        check(len(pl.context.llm_calls) == n0 + 1 and (it.get("learned") or {}).get("src") == "model" and it["learned"]["name"] == "摸鱼猫",
              f"{what} → 当它没认过：自己调看图模型认", (it.get("learned") or {}).get("src"))
    pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=False, star_cls=SeeMeme(ok_entry))
    e, _f, _m = due_one(pl, 40)
    n0 = len(pl.context.llm_calls)
    await pl.learn.learn(e)
    check(len(pl.context.llm_calls) == n0 + 1 and pl.lib.get(e)["learned"]["src"] == "model", "装了但停用着：不问它")
    pl.context.stars[SEEMEME] = SimpleNamespace(name=SEEMEME, activated=True, star_cls=SeeMeme(ok_entry))
    pl.config["learn"]["use_seememe"] = False
    e, _f, _m = due_one(pl, 41)
    n0 = len(pl.context.llm_calls)
    await pl.learn.learn(e)
    check(len(pl.context.llm_calls) == n0 + 1 and pl.lib.get(e)["learned"]["src"] == "model", "「装了「看图懂梗」时，先用它词典里认过的」关着：不问它")
    await pl.terminate()

    print("\n[C 两边对着用：本插件认好的，假的看图懂梗拿凭据来问得到；它认过的，本插件拿得到]")
    a = make(tmp / "c")
    e, f, m = stocked(a, 50, learned("摸鱼猫", "表示自己在偷懒", 85))

    class AskingSeeMeme(SeeMeme):
        """假的看图懂梗：认表情包之前先问表情包懂你（duck typing：没有 / 没开 / 出错都当没有）"""

        def __init__(self, ctx):
            super().__init__(None)
            self.ctx = ctx

        def lookup(self, keys):
            md = self.ctx.get_registered_star("astrbot_plugin_fatfish_sticker")
            fn = getattr(getattr(md, "star_cls", None), "sticker_entry", None)
            try:
                return fn(keys) if callable(fn) else None
            except Exception:  # noqa: BLE001
                return None

    a.context.stars["astrbot_plugin_fatfish_sticker"] = SimpleNamespace(name="astrbot_plugin_fatfish_sticker", activated=True, star_cls=a)
    peer = AskingSeeMeme(a.context)
    got = peer.lookup([m])
    check(got and got["name"] == "摸鱼猫" and got["conf"] == 85, "它拿「m:」+ md5 来问：拿到本插件认好的词条（不用自己再看一遍）", got)
    check(peer.lookup(["f:没有.png"]) is None, "本插件没认过的：None（它自己看）")
    await a.terminate()


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    asyncio.run(part_give(td))
    asyncio.run(part_take(td))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
