#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新认更稳、失败分类、清原图的先后、索引只在该重建时重建（sticker-13 + sticker-20）的单测：
python tests/test_relearn.py [插件目录 默认上一层]
不用装 AstrBot（插件那几项走 tests/astrbot_stub.py 的假包），看图模型是假的；要 Pillow。时间用假钟（不 sleep 真时间）。
- redo 以后 learned 照旧是 None（单测 [7] 的语义），旧的存进 prev；这一次没认出新结论（超时、出错、拆不出、现在认不了）
  → 放回原来的词条，照旧能发；认成了才替换
- 超时、429、5xx、连不上不加这张的 fails（照旧退名额、记熔断）；拆不出、别的说不清的错才加；fails 隔天清零
- stale_files：等着认的排到最后才清原图；单测 [12] 那三张的顺序不变
- 新建 100 条还没认的图不让索引重建（lib._idx 还是同一个对象）；set_learned、ban 这些才重建
号码只用编的 5 位以内的数，名字用编的。
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.lib import Library  # noqa: E402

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
U1, U2 = "10001", "20002"
UMO1 = "napcat:GroupMessage:7001"
REPLY = "名字：摸鱼猫\n意思：表示自己在偷懒\n一般用来：上班累的时候\n收不收：收\n把握：80"
REPLY2 = "名字：上班的猫\n意思：上班好累\n一般用来：周一早上\n收不收：收\n把握：90"


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


class Err429(Exception):
    status_code = 429


class Err503(Exception):
    def __init__(self, msg=""):
        super().__init__(msg)
        self.response = SimpleNamespace(status_code=503)


class Err400(Exception):
    status_code = 400


class APIConnectionError(Exception):
    pass


class RateLimitError(Exception):
    pass


def make(tmp, conf=None, ctx=None, t=T0):
    pl, _m = stub.plugin(tmp, config=conf if conf is not None else {"learn": {"daily": 10, "vision_provider_id": "vis"}}, context=ctx)
    pl._closed = True
    clock = Clock(t)
    pl.lib.clock = clock
    pl.learn.last_umo = UMO1
    return pl, clock


def stocked(pl, i, name="摸鱼猫", conf=80):
    """一张认好、存了原图、能发的"""
    e = pl.lib.create([f"f:{'F' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U1), ["今天好累"], ""))
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U2), ["不想上班"], ""))
    (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
    pl.lib.set_file(e, f"{e}.png")
    pl.lib.set_learned(e, learned(name, "偷懒", "上班累的时候", conf), "model")
    return e


def raise_(ex):
    def f(call):
        raise ex
    return f


async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


# ═════════════════════════════════════════════════════════════════════════
print("[1 lib：redo 先把旧的存进 prev；restore 放回去；认成了才丢掉]")
lib = Library(min_people=2, clock=Clock())
e = lib.create(["f:" + "A" * 32 + ".png"], "image", {"md5": "a" * 32, "dh": ""})
lib.set_file(e, e + ".png")
lib.set_learned(e, learned("狗头", "开玩笑"), "model")
check(lib.usable(lib.items[e]), "认好、存着图：能发")
lib.redo(e)
it = lib.items[e]
check(it["learned"] is None and lib.due(e) and it["prev"]["learned"]["name"] == "狗头", "redo：learned 照旧清成 None（单测 [7] 的语义）、又该认了；旧词条在 prev 里", it.get("prev"))
lib.redo(e)
check(lib.items[e]["prev"]["learned"]["name"] == "狗头", "连着点两次（上一次还没认完）：prev 留最早那份，不被 None 盖掉")
check(lib.restore(e) and lib.usable(lib.items[e]) and lib.items[e]["learned"]["name"] == "狗头" and "prev" not in lib.items[e],
      "restore：旧词条放回去，照旧能发，prev 没了")
check(lib.items[e]["force"] and lib.items[e]["want"] and lib.due(e), "管理员要的「重新认」还排着（force / want 不动：有名额了接着认）")
check(lib.log[-1]["text"].endswith("重新认没成，还用原来的"), "面板「最近」写一句「重新认没成，还用原来的」", lib.log[-1])
check(not lib.restore(e), "没有 prev（不是在重新认）：restore 什么都不做")
lib.redo(e)
lib.set_learned(e, learned("新狗头", "保命"), "model")
check("prev" not in lib.items[e] and lib.items[e]["learned"]["name"] == "新狗头" and not lib.restore(e), "认成了：换成新的、prev 丢掉（之后 restore 也放不回老的）")
r = lib.create(["f:" + "B" * 32 + ".png"], "image", {"md5": "b" * 32, "dh": ""})
lib.reject(r, "像截图", "规则")
lib.redo(r)
check(lib.items[r]["reject"] == "" and lib.items[r]["prev"]["reject"] == "像截图", "不收的那张点重新认：「不收」也先存进 prev")
lib.restore(r)
check(lib.items[r]["reject"] == "像截图" and not lib.items[r]["want"] and not lib.items[r]["force"] and not lib.due(r), "放回去的是「不收」：跟判不收时一样，不再排着")


# ═════════════════════════════════════════════════════════════════════════
async def part_redo(tmp):
    print("\n[2 插件：重新认没认出新结论 → 还用原来的；认成了才替换]")
    ctx = stub.FakeContext(reply=REPLY2)
    pl, clock = make(tmp / "r1", ctx=ctx)
    cases = [
        ("超时", raise_(asyncio.TimeoutError()), "看图超时"),
        ("出错", raise_(RuntimeError("坏了")), "调看图模型没成"),
        ("拆不出", (lambda call: "抱歉，我无法查看这张图片。"), "拆不出来"),
        ("模型报错", (lambda call: SimpleNamespace(completion_text="LLM 响应错误: 503", role="err")), "报错了"),
    ]
    for i, (name, reply, part) in enumerate(cases):
        e = stocked(pl, 100 + i)
        ctx.reply = reply
        pl.lib.redo(e)
        check(pl.lib.items[e]["learned"] is None, f"（{name}）点了重新认：learned 先清成 None")
        msg = await pl.learn.learn(e, admin=True)
        it = pl.lib.items[e]
        check(
            msg.startswith("重新认没成（") and part in msg and msg.endswith("还用原来的") and it["learned"]["name"] == "摸鱼猫"
            and pl.lib.usable(it) and "prev" not in it,
            f"（{name}）这次没认出来：面板回「{msg}」，原来的词条放回去，照旧能发",
            (msg, it.get("learned")),
        )
    got, _why = pl.lib.candidates(UMO1, "上班好累 想摸鱼", t=clock.t)
    check(len(got) >= 3, "放回去的那几张：照样能当候选（没有因为点了一下重新认就下线）", got)

    print("  —— 现在认不了（不调模型）：没名额、熔断、没模型、图没了 ——")
    e = stocked(pl, 120)
    for _ in range(10):
        pl.lib.charge()
    pl.lib.redo(e)
    msg = await pl.learn.learn(e)
    check("名额用完" in msg and msg.endswith("还用原来的") and pl.lib.usable(pl.lib.items[e]), "自动认那一路今天没名额：放回原来的", msg)
    clock.t += 86400
    pl.learn.brk.put("open", "测", ttl=600, now=clock.t)
    pl.lib.redo(e)
    msg = await pl.learn.learn(e)
    check("先歇一会儿" in msg and msg.endswith("还用原来的") and pl.lib.usable(pl.lib.items[e]), "熔断中：放回原来的", msg)
    pl.learn.brk.drop("open")
    e2 = stocked(pl, 121)
    (pl.img_dir / f"{e2}.png").unlink()
    pl.lib.redo(e2)
    msg = await pl.learn.learn(e2, admin=True)
    it2 = pl.lib.items[e2]
    check("图没了" in msg and it2["learned"]["name"] == "摸鱼猫" and not it2["file"] and pl.lib.needs_file(e2),
          "原图被删了：放回原来的词条（下次有人发时把图存回来，不用再认）", (msg, it2.get("file")))
    await pl.terminate()

    ctx = stub.FakeContext(reply=REPLY, providers={}, chat=None)
    pl, clock = make(tmp / "r2", conf={"learn": {"daily": 10}}, ctx=ctx)
    e = stocked(pl, 130)
    pl.lib.redo(e)
    msg = await pl.learn.learn(e, admin=True)
    check("没有能看图的模型" in msg and pl.lib.usable(pl.lib.items[e]) and not ctx.llm_calls, "没有能看图的模型：不调、放回原来的", msg)
    await pl.terminate()

    print("  —— 认成了才替换 ——")
    ctx = stub.FakeContext(reply=REPLY2)
    pl, clock = make(tmp / "r3", ctx=ctx)
    e = stocked(pl, 140)
    pl.lib.redo(e)
    msg = await pl.learn.learn(e, admin=True)
    it = pl.lib.items[e]
    check(msg == "认好了" and it["learned"]["name"] == "上班的猫" and "prev" not in it and not it["force"], "认成了：换成新的词条（prev 丢掉、不再排着）", (msg, it.get("learned")))
    ctx.reply = "名字：聊天截图\n收不收：不收：是聊天记录\n把握：90"
    pl.lib.redo(e)
    msg = await pl.learn.learn(e, admin=True)
    check(msg.startswith("不收") and pl.lib.items[e]["reject"] and not (pl.img_dir / f"{e}.png").exists(),
          "认成了、结论是「不收」：照新的来（原图删掉，跟以前一样）", msg)
    print("  —— 不收的那张重新认没成：「不收」放回去，原图不留 ——")
    r = stocked(pl, 141)
    pl.lib.reject(r, "像截图", "规则")
    pl.lib.redo(r)
    ctx.reply = raise_(asyncio.TimeoutError())
    msg = await pl.learn.learn(r, admin=True)
    check(msg.endswith("还用原来的") and pl.lib.items[r]["reject"] == "像截图" and not (pl.img_dir / f"{r}.png").exists() and not pl.lib.items[r]["file"],
          "放回去的是「不收」：原图删掉（跟判不收时一样）", (msg, pl.lib.items[r].get("file")))
    print("  —— 第二天还能接着重新认（force 还在）——")
    ctx.reply = REPLY2
    e3 = stocked(pl, 142)
    pl.lib.redo(e3)
    ctx.reply = raise_(RuntimeError("x"))
    await pl.learn.learn(e3, admin=True)
    ctx.reply = REPLY2
    msg = await pl.learn.learn(e3, admin=True)
    check(msg == "认好了" and pl.lib.items[e3]["learned"]["name"] == "上班的猫", "上一次没成、照旧排着：再点一次（不用再 redo）就认成了", msg)
    await pl.terminate()

    print("\n[3 重启时有一张重新认到一半（存档里 learned 空着、旧的在 prev 里）]")
    lib = Library(clock=Clock())
    a = lib.create(["f:" + "C" * 32 + ".png"], "image", {"md5": "c" * 32, "dh": ""})
    lib.set_file(a, a + ".png")
    lib.set_learned(a, learned("摸鱼猫", "偷懒"), "model")
    b = lib.create(["f:" + "E" * 32 + ".png"], "image", {"md5": "e" * 32, "dh": ""})
    lib.reject(b, "像截图", "规则")
    lib.redo(a)
    lib.redo(b)  # 没存图：等下次有人发、存了图再认（不放回去）
    d = json.loads(json.dumps(lib.dump(), ensure_ascii=False))
    lib2 = Library(clock=Clock())
    lib2.load(d)
    check(lib2.usable(lib2.items[a]) and lib2.items[a]["learned"]["name"] == "摸鱼猫" and lib2.items[a]["force"] and lib2.restored_on_load == [a] and lib2.dirty,
          "存着图的那张：读档时旧的放回去（照旧能发），重新认照样排着；记「脏了」写回去", (lib2.items[a].get("learned"), lib2.restored_on_load))
    check(lib2.items[b]["learned"] is None and lib2.items[b]["prev"]["reject"] == "像截图" and lib2.due(b),
          "没存图的那张（不收的点了重新认）：照旧等下次有人发时再认", lib2.items[b])


async def part_fails(tmp):
    print("\n[4 失败分两种：暂时的不加 fails，拆不出 / 说不清的错才加；fails 隔天清零]")
    k = LM.fail_kind
    check(
        [k(asyncio.TimeoutError()), k(TimeoutError()), k(Err429("x")), k(Err503("x")), k(ConnectionError("x")),
         k(APIConnectionError("x")), k(RateLimitError("x"))] == ["temp"] * 7,
        "超时、429、5xx、连不上（按类型 / 状态码认）→ 暂时的",
    )
    check(k(Err400("bad image")) == "hard" and k(RuntimeError("坏了")) == "hard" and k(ValueError("x")) == "hard", "400 这种、说不清的错 → 算这张的失败")
    check(
        k(Exception("Error code: 429 - rate limit")) == "temp" and k(Exception("Error code: 502 Bad Gateway")) == "temp"
        and k(None, "LLM 响应错误: 503") == "temp" and k(None, "Request timed out.") == "temp",
        "报错文字里写着 429、502、timed out（AstrBot 自己也是看「429」in str(e)）→ 暂时的",
    )
    check(k(Exception("图片超过 512 像素")) == "hard" and k(None, "invalid image format") == "hard", "「512」不当成 5xx；「图片格式不对」算这张的失败")

    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "f1", conf={"learn": {"daily": 50, "vision_provider_id": "vis"}}, ctx=ctx)

    def due_one(i):
        e = pl.lib.create([f"f:{'G' * 27}{i:05d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
        pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U1), [], ""))
        pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U2), [], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
        pl.lib.set_file(e, f"{e}.png")
        return e

    temp = [
        ("超时", raise_(asyncio.TimeoutError())),
        ("429", raise_(Err429("Too Many Requests"))),
        ("5xx", raise_(Err503("Service Unavailable"))),
        ("连不上", raise_(APIConnectionError("Connection error."))),
        ("回了 role=err 的 429", (lambda call: SimpleNamespace(completion_text="LLM 响应错误: Error code: 429", role="err"))),
    ]
    for i, (name, reply) in enumerate(temp):
        e = due_one(200 + i)
        ctx.reply = reply
        q0 = pl.lib.quota_left()
        await pl.learn.learn(e)
        it = pl.lib.get(e)
        check(it["fails"] == 0 and it["want"] and pl.lib.quota_left() == q0, f"{name}：不加 fails（{it['fails']}）、排着、名额退回", it)
    check(pl.learn.streak == 5 and pl.learn.breaker_until(), "暂时的失败照样记熔断（连续 5 次：先歇 10 分钟）", pl.learn.streak)
    pl.learn.brk.drop("open")
    pl.learn.streak = 0
    e = due_one(210)
    ctx.reply = "抱歉，我无法查看这张图片。"
    await pl.learn.learn(e)
    check(pl.lib.get(e)["fails"] == 1 and pl.lib.get(e)["fails_day"] == pl.lib.day_key(), "拆不出词条：fails +1（记着是哪天的）", pl.lib.get(e))
    e4 = due_one(211)
    ctx.reply = raise_(Err400("bad image"))
    await pl.learn.learn(e4)
    check(pl.lib.get(e4)["fails"] == 1, "400（多半跟这张图有关）：fails +1")

    print("  —— 失败够 5 次：今天后台不再挑它；隔天清零 ——")
    ctx.reply = "抱歉，我无法查看这张图片。"
    for _ in range(4):
        pl.lib.get(e)["want"] = True
        await pl.learn.learn(e)
    check(pl.lib.fails_today(pl.lib.get(e)) == LM.FAIL_MAX and pl.lib.get(e)["want"], f"今天拆不出 {LM.FAIL_MAX} 次了")
    others = [x for x in pl.lib.items if x != e]
    for x in others:
        pl.lib.get(x)["want"] = False
    check(pl.learn.retry() == 0, "retry 不挑它（今天够 5 次了）")
    clock.t += 86400
    check(pl.lib.fails_today(pl.lib.get(e)) == 0 and pl.learn.retry() == 1, "第二天：fails 算 0，retry 又挑它了", pl.lib.get(e))
    await drain(pl)
    old = due_one(212)
    pl.lib.get(old).update(fails=9, fails_day="", want=True)  # 批次 3 以前的老条目：fails 攒到 9、没有 fails_day
    for x in pl.lib.items:
        if x != old:
            pl.lib.get(x)["want"] = False
    check(pl.lib.fails_today(pl.lib.get(old)) == 0 and pl.learn.retry() == 1, "老条目（没有 fails_day）：当 0 算，以前卡死的又能接着认了")
    await drain(pl)
    rows, _n = pl.lib.listing("", limit=200)
    check(all(r["fails"] == pl.lib.fails_today(pl.lib.get(r["id"])) for r in rows), "面板「认失败 N 次」是今天的次数")
    await pl.terminate()


# ═════════════════════════════════════════════════════════════════════════
print("\n[5 stale_files：等着认的排到最后才清原图]")
lib = Library(min_people=2, clock=Clock())
ids = []
for i, (nm, said) in enumerate((("常用的", ["a", "b"]), ("没人用", []), ("禁了的", ["c"]))):
    x = lib.create([f"f:{'H' * 27}{i:05d}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
    for j, s in enumerate(said):
        lib.use(x, lib.make_ctx(G1, lib.hid(f"u{j}"), [], s))
    lib.set_file(x, x + ".png")
    lib.set_learned(x, learned(nm, "开心"), "model")
    ids.append(x)
lib.items[ids[0]]["sent"] = 5
lib.ban(ids[2], True)
check(lib.stale_files(1) == [ids[2], ids[1]], "单测 [12] 那三张（都不是等着认的）：顺序不变", lib.stale_files(1))
w = lib.create(["f:" + "J" * 32 + ".png"], "image", {"md5": "j" * 32, "dh": ""})
for j in range(2):
    lib.use(w, lib.make_ctx(G1, lib.hid(f"w{j}"), [], ""))
lib.set_file(w, w + ".png")
q = lib.create(["f:" + "K" * 32 + ".png"], "image", {"md5": "k" * 32, "dh": ""})
lib.set_file(q, q + ".png")
lib.items[q]["want"] = True
check(lib.due(w) and lib.stale_files(2)[-1:] != [w] and w not in lib.stale_files(3) and q not in lib.stale_files(3),
      "够格了等着认的、排着的（want）：排到最后（原图清掉了就认不了）", lib.stale_files(3))
check(lib.stale_files(0)[-2:] in ([w, q], [q, w]), "实在要清到它们：也是最后清", lib.stale_files(0))
check(lib.stale_files(1)[0] == ids[2], "禁用了的照旧最先清", lib.stale_files(1))

# ═════════════════════════════════════════════════════════════════════════
print("\n[6 索引：只有能发的那些（或者它们的词条）变了才重建]")
clock = Clock()
lib = Library(min_people=2, clock=clock)
ok = []
for i in range(3):
    x = lib.create([f"f:{'L' * 27}{i:05d}.png"], "image", {"md5": f"{i}" * 32, "dh": ""})
    lib.set_file(x, x + ".png")
    lib.set_learned(x, learned(("摸鱼猫", "狗头", "翻白眼")[i], ("偷懒摸鱼", "开玩笑", "无语")[i]), "model")
    ok.append(x)
idx = lib.index()
check(idx.n == 3, "能发的 3 张进了索引")
rev0 = lib.rev
new = [lib.create([f"f:{'N' * 27}{i:05d}.png"], "image", {"md5": f"{i:032x}", "dh": ""}) for i in range(100)]
check(lib.index() is idx and lib.rev == rev0, "新建 100 条还没认的图：不重建（lib._idx 还是同一个对象）", (lib.rev, rev0))
lib.reject(new[0], "像截图", "规则")
lib.add_keys(new[1], ["f:" + "Q" * 32 + ".png"])
lib.use(new[2], lib.make_ctx(G1, lib.hid(U1), [], "好累"))
lib.set_file(new[3], new[3] + ".png")
lib.fail(new[4])
check(lib.index() is idx, "第一道规则挡掉一张新的、多记一个凭据、多一次用法、给没认的存图、记一次失败：都不重建")
lib.set_learned(new[3], learned("上班猫", "上班好累"), "model")
idx2 = lib.index()
check(idx2 is not idx and idx2.n == 4, "set_learned（存着图的认好了 → 能发了）：马上重建", idx2.n)
lib.ban(ok[0], True)
idx3 = lib.index()
check(idx3 is not idx2 and idx3.n == 3, "ban：马上重建（禁了的不再给）", idx3.n)
lib.reject(ok[1], "看图模型说不收", "认图结果")
idx4 = lib.index()
check(idx4 is not idx3 and idx4.n == 2, "能发的那张被判不收：马上重建", idx4.n)
lib.set_file(ok[2], "")
idx5 = lib.index()
check(idx5 is not idx4 and idx5.n == 1, "能发的那张原图清掉了（不能发了）：马上重建", idx5.n)
lib.set_file(ok[2], ok[2] + ".png")
idx6 = lib.index()
check(idx6 is not idx5 and idx6.n == 2, "存回来了（又能发了）：马上重建", idx6.n)
lib.set_file(ok[2], ok[2] + ".jpg")
check(lib.index() is idx6, "能发的只是换了个文件名：不重建")
lib.redo(new[3])
idx7 = lib.index()
check(idx7 is not idx6 and idx7.n == 1, "redo：马上重建（重新认的那张先不给）", idx7.n)
lib.configure(2, 10, keep=50)
before = len(lib.items)
lib.create(["f:" + "R" * 32 + ".png"], "image", {"md5": "r" * 32, "dh": ""})
check(len(lib.items) < before and lib.index() is idx7, "库太大了 prune 扔掉一批（没存图、没认的）：不重建", (before, len(lib.items)))
lib.use(ok[2], lib.make_ctx(G1, lib.hid(U2), [], "无语死了"))
clock.t += 121
check(lib.index() is not idx7, "只是多了几次真人用法：照旧最多 2 分钟重建一次（兜底不动）")
got, _why = lib.candidates(UMO1, "无语", t=clock.t)
check(got == [ok[2]], "重建完照样找得到", got)


async def main_async(tmp):
    await part_redo(tmp)
    await part_fails(tmp)


with tempfile.TemporaryDirectory() as td:
    asyncio.run(main_async(Path(td)))

ok_n = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok_n} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
