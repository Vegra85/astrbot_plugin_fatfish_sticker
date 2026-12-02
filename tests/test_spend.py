#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""认图花钱可控（sticker-12 + 统一做法一.3 / 四.5）的单测：python tests/test_spend.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包），看图模型是假的（FakeContext.llm_generate 计数）；要 Pillow。
- 先占名额再调：名额只剩 1、3 张同时够格 → 只调 1 次、库里只扣 1（asyncio.gather，假模型回之前让出事件循环）
- retry 一次最多 min(3, 今天还能认几张)
- 失败不扣：超时 / 出错 / role=err → 库里的名额和账本的次数都退回，账本照记失败；拆不出词条 → 照扣
- 连续失败 5 次熔断 10 分钟：熔断期间够格的标「排着」、不加失败次数；写进 state.json，重启还在；过了时间再失败就接着熔断
- 看图模型的顺序：配置里的（不存在就往下走）→ 图片转述模型 → 能看图的对话模型（每天最多 5 张）；对话模型不能看图 → 认不了
- learn_manual（面板单张「重新认」）不受 learn.daily 限制，每天 50 次兜底，照样扣库里的名额；daily=0 → 自动认不调
- 花费页的数据（四.5）：今天 / 7 天 / 30 天、上限、失败、熔断、价格三项都 0 → 只给 token
号码只用编的 5 位以内的数，名字用编的；时间用假钟（不 sleep 真时间）。
"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
LM = stub.load("modules.learn_mod")
C = stub.load("modules.collect_mod")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


T0 = 1_762_600_000.0  # 北京时间 2025-11-08 白天
G1, G2 = "7001", "7002"
U1, U2, U3 = "10001", "20002", "30003"
UMO1 = "napcat:GroupMessage:7001"
REPLY = "名字：摸鱼猫\n意思：表示自己在偷懒\n一般用来：上班累的时候\n收不收：收\n把握：80"
SECRETS = (G1, G2, U1, U2, U3, "阿木")


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def make(tmp, conf=None, ctx=None, t=T0):
    """装好的插件（不起后台循环：别让它自己 retry 搅了计数）+ 假钟"""
    pl, _m = stub.plugin(tmp, config=conf if conf is not None else {}, context=ctx)
    pl._closed = True
    clock = Clock(t)
    pl.lib.clock = clock
    pl.learn.last_umo = UMO1
    return pl, clock


def due(pl, i):
    """一张够格（2 个不同的人用过）、存了原图的"""
    e = pl.lib.create([f"f:{'E' * 28}{i:04d}.png"], "image", {"md5": f"{i:04d}" * 8, "dh": ""})
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U1), ["今天好累"], ""))
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U2), ["不想上班"], ""))
    (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(i % 50))
    pl.lib.set_file(e, f"{e}.png")
    return e


def used(pl, feature=LM.FEATURE):
    return pl.ledger.used(feature, now=pl.lib.now())


def fails(pl, feature=LM.FEATURE):
    return int(((pl.ledger.stats(now=pl.lib.now()).get("by") or {}).get(feature) or {}).get("fail", 0))


def strings(o):
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in [str(k)] + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


async def drain(pl):
    """等 spawn 出去的「认」都跑完"""
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


async def part_concurrency(tmp):
    print("[1 先占名额再调：名额只剩 1、3 张同时够格]")
    ctx = stub.FakeContext(reply=REPLY, yields=3)
    pl, clock = make(tmp / "c1", {"learn": {"daily": 2, "vision_provider_id": "vis"}}, ctx)
    ids = [due(pl, i) for i in (1, 2, 3)]
    pl.lib.charge()
    check(pl.lib.quota_left() == 1, "今天每天 2 张、已经认了 1 张：还剩 1")
    reached, orig = [], pl.learn.pick

    async def slow_pick(umo=None):  # 真的选模型要查库（sp.get_async）：在这里让出一次事件循环
        reached.append(1)
        await asyncio.sleep(0)
        return await orig(umo)

    pl.learn.pick = slow_pick
    res = await asyncio.gather(*(pl.learn.learn(e) for e in ids))
    check(len(reached) == 3, "三张都过了锁外面那道粗查（那时名额还剩 1）", len(reached))
    check(len(ctx.llm_calls) == 1, f"3 张同时认：看图模型只调了 {len(ctx.llm_calls)} 次（拿到锁以后「查 + 占」一段同步代码）", res)
    check(pl.lib.quota_left() == 0 and pl.lib.days.get(pl.lib.day_key()) == 2, "库里当天只多扣了 1（一共 2，没超）", pl.lib.days)
    check(used(pl) == 1, "账本里「认图」今天 1 次", pl.ledger.stats(now=clock.t))
    check(res.count("认好了") == 1 and res.count("今天的名额用完了") == 2, "一张认好了，另两张「今天的名额用完了」", res)
    rest = [pl.lib.get(e) for e in ids if not pl.lib.get(e).get("learned")]
    check(len(rest) == 2 and all(e["want"] and not e["fails"] for e in rest), "没认的两张标了「排着」，不算失败（明天接着认）", rest)

    print("  —— 回退检查：照 v0.1.0 那样在拿锁之前查、拿锁之后才扣 ——")
    calls = []
    left = {"n": 1}
    lock = asyncio.Semaphore(1)

    async def old_learn():
        if left["n"] <= 0:  # 拿锁之前查一次
            return "没名额"
        await asyncio.sleep(0)  # 中间还要 await 选模型
        async with lock:
            left["n"] -= 1  # 拿锁以后不再查、直接扣
            calls.append(1)
            await asyncio.sleep(0)
        return "调了"

    await asyncio.gather(old_learn(), old_learn(), old_learn())
    check(len(calls) == 3 and left["n"] == -2, "回退检查：老写法 3 个都过了检查、各扣一次（名额 1 用成了 3）", (len(calls), left))
    await pl.terminate()

    print("\n[2 retry：一次最多 min(3, 今天还能认几张) 张]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "c2", {"learn": {"daily": 10, "vision_provider_id": "vis"}}, ctx)
    ids = [due(pl, 10 + i) for i in range(5)]
    for e in ids:
        pl.lib.get(e)["want"] = True
    for _ in range(8):
        pl.lib.charge()
    n = pl.learn.retry()
    await drain(pl)
    check(n == 2 and len(ctx.llm_calls) == 2, f"今天还能认 2 张：retry 踢了 {n} 张、调了 {len(ctx.llm_calls)} 次", (n, len(ctx.llm_calls)))
    clock.t += 86400
    n2 = pl.learn.retry()
    await drain(pl)
    check(n2 == 3 and len(ctx.llm_calls) == 5, f"第二天名额回来了：一次最多踢 3 张（踢了 {n2}）", (n2, len(ctx.llm_calls)))
    check(pl.learn.retry() == 0, "都认完了：没有可踢的")
    for _ in range(10):
        pl.lib.charge()
    e6 = due(pl, 16)
    pl.lib.get(e6)["want"] = True
    check(pl.learn.retry() == 0 and pl.learn.left() == 0, "名额用完：一张都不踢")
    await pl.terminate()


async def part_failures(tmp):
    print("\n[3 失败不扣：超时 / 出错 / role=err 退回名额（账本照记失败）；拆不出词条照扣]")

    def boom(call):
        raise RuntimeError("连不上")

    def slow(call):
        raise asyncio.TimeoutError()  # 等同 wait_for 超时（不 sleep 真时间）

    err = SimpleNamespace(completion_text="LLM 响应错误: 429 太多了", role="err")
    ctx = stub.FakeContext(reply=boom)
    pl, clock = make(tmp / "f1", {"learn": {"daily": 5, "vision_provider_id": "vis"}}, ctx)
    a, b, c, d = (due(pl, 20 + i) for i in range(4))
    # 批次 3（sticker-13）起：超时、429 这种暂时的不加这张的失败次数（fails），说不清的错（RuntimeError）照旧加一次
    for eid, reply, want, nf in ((a, boom, "调看图模型没成（看日志：WebUI 左侧「数据与日志」→「日志」）", 1), (b, slow, "看图超时", 0), (c, (lambda call: err), "看图模型报错了", 0)):
        ctx.reply = reply
        got = await pl.learn.learn(eid)
        e = pl.lib.get(eid)
        check(
            got == want and pl.lib.quota_left() == 5 and used(pl) == 0 and e["fails"] == nf and e["want"],
            f"「{want}」：库里的名额（还剩 {pl.lib.quota_left()}）、账本的次数（{used(pl)}）都退回；排着"
            + ("，这张记一次失败" if nf else "，暂时的（超时 / 429）不记失败次数"),
            (got, pl.lib.days, pl.ledger.stats(now=clock.t), e["fails"]),
        )
    check(fails(pl) == 3 and len(ctx.llm_calls) == 3, f"账本里失败照记（{fails(pl)} 次）", pl.ledger.stats(now=clock.t))
    check(pl.learn.streak == 3 and not pl.learn.breaker_until(), "连续失败 3 次：还没熔断", pl.learn.streak)
    ctx.reply = "抱歉，我无法查看这张图片。"
    got = await pl.learn.learn(d)
    check(
        got == "看图模型的回复拆不出来" and pl.lib.quota_left() == 4 and used(pl) == 1 and pl.lib.get(d)["fails"] == 1,
        "模型回了、只是拆不出词条：名额照扣（钱已经花了），这张记一次失败",
        (got, pl.lib.quota_left(), used(pl)),
    )
    check(pl.learn.streak == 0, "模型回了话（拆不出也算接通了）：连续失败清零", pl.learn.streak)
    st = pl.ledger.stats(now=clock.t)
    check(st["by"]["learn"]["calls"] == 1 and st["models"]["vis"]["calls"] == 4, "账本：按用途只算真花了的 1 次；按模型记了 4 次调用（3 次失败）", st)

    print("\n[4 熔断：连续失败 5 次，10 分钟内自动认不调；写进 state.json，重启还在]")
    ctx.reply = boom
    ids = [due(pl, 30 + i) for i in range(6)]
    pl.lib.configure(2, 50)
    for eid in ids[:5]:
        await pl.learn.learn(eid)
    until = pl.learn.breaker_until()
    check(pl.learn.streak == 5 and abs(until - (clock.t + LM.BREAK_SEC)) < 1, f"连续失败 5 次：熔断到 {LM.BREAK_SEC // 60} 分钟以后", (pl.learn.streak, until - clock.t))
    n = len(ctx.llm_calls)
    got = await pl.learn.learn(ids[5])
    e6 = pl.lib.get(ids[5])
    check(len(ctx.llm_calls) == n and "先歇一会儿" in got and e6["want"] and e6["fails"] == 0, "熔断期间：不调模型，够格的标「排着」、不加失败次数", (got, e6["want"], e6["fails"]))
    check(pl.learn.left() == 0 and pl.learn.retry() == 0, "熔断期间：还能认 0 张，retry 一张都不踢")
    await pl.terminate()
    sj = json.loads((pl.data_dir / "state.json").read_text(encoding="utf-8"))
    check((sj.get("learn") or {}).get("streak") == 5 and "open" in ((sj.get("learn") or {}).get("breaker") or {}), "关插件时写进了 state.json（熔断到几点、连续失败几次）", sj.get("learn"))
    check(not [s for s in strings(sj) for x in SECRETS if x in s], "state.json 里没有群号、QQ 号、名字", [s for s in strings(sj) if any(x in s for x in SECRETS)])

    pl2, clock2 = make(tmp / "f1", {"learn": {"daily": 50, "vision_provider_id": "vis"}}, stub.FakeContext(reply=boom), t=clock.t + 60)
    check(pl2.learn.breaker_until() == until and pl2.learn.streak == 5, "重启以后熔断还在（同一个到几点）", (pl2.learn.breaker_until(), until))
    got = await pl2.learn.learn(ids[5])
    check(not pl2.context.llm_calls and "先歇一会儿" in got, "重启以后熔断期间照样不调", got)
    check(used(pl2) == 1 and fails(pl2) == 8, "账本也还在（今天花了 1 次、失败 8 次）", pl2.ledger.stats(now=clock2.t))
    clock2.t = until + 1
    got = await pl2.learn.learn(ids[5])
    check(len(pl2.context.llm_calls) == 1 and pl2.learn.breaker_until() > clock2.t, "过了 10 分钟：试一次；又没成 → 马上接着熔断（不用再攒 5 次）", (got, pl2.learn.streak))
    pl2.context.reply = REPLY
    got = await pl2.learn.learn(ids[5], admin=True)
    check(got == "认好了" and len(pl2.context.llm_calls) == 2, "面板上手点「重新认」不看熔断（管理员亲手点的）", got)
    check(pl2.learn.streak == 0 and not pl2.learn.breaker_until(), "点成了：连续失败清零、熔断解除", (pl2.learn.streak, pl2.learn.breaker_until()))
    await pl2.terminate()


async def part_provider(tmp):
    print("\n[5 看图模型的顺序：配置里的（不存在就往下走）→ 图片转述模型 → 能看图的对话模型]")
    provs = {"cap": stub.FakeProvider("cap"), "chat": stub.FakeProvider("chat"), "txt": stub.FakeProvider("txt", ("text",)),
             "vis": stub.FakeProvider("vis")}
    cfg = {"provider_settings": {"default_image_caption_provider_id": "cap"}}
    ctx = stub.FakeContext(config=cfg, reply=REPLY, providers=provs, chat="chat")
    pl, clock = make(tmp / "p1", {"learn": {"daily": 10, "vision_provider_id": "gone"}}, ctx)
    got = await pl.learn.pick()
    check(got["ok"] and got["id"] == "cap" and "图片转述" in got["how"] and got["missing"] == "gone" and not got["chat_model"],
          "配置里选的「gone」不存在：往下走 → AstrBot 的图片转述模型", got)
    a = due(pl, 40)
    await pl.learn.learn(a)
    check(ctx.llm_calls and ctx.llm_calls[-1]["provider"] == "cap", "认图用的就是图片转述模型", ctx.llm_calls[-1:])
    check("图片转述" in LM.LearnMod.label(pl.learn.picked) and LM.LearnMod.label(pl.learn.picked).startswith("cap"), "面板「看图模型」写出是从哪一路选出来的", LM.LearnMod.label(pl.learn.picked))
    pl.config["learn"]["vision_provider_id"] = "vis"
    got = await pl.learn.pick()
    check(got["id"] == "vis" and got["how"] == "插件配置" and not got["missing"], "配置里选的存在：用它（插件配置）", got)
    pl.config["learn"]["vision_provider_id"] = ""
    cfg["provider_settings"]["default_image_caption_provider_id"] = ""
    got = await pl.learn.pick()
    check(got["ok"] and got["id"] == "chat" and got["chat_model"], "没配看图模型、也没配图片转述模型：退到能看图的对话模型（标着 chat_model）", got)
    check("对话模型" in LM.LearnMod.label(got) and "5 张" in LM.LearnMod.label(got), "面板上写明是对话模型、每天最多 5 张", LM.LearnMod.label(got))
    ctx.chat = "txt"
    got = await pl.learn.pick()
    check(not got["ok"] and LM.LearnMod.label(got) == "", "对话模型不能看图（模型能力没勾图像）：认不了", got)
    b = due(pl, 41)
    n = len(ctx.llm_calls)
    r = await pl.learn.learn(b)
    check(r == "没有能看图的模型" and len(ctx.llm_calls) == n and pl.lib.get(b)["want"] and not pl.lib.get(b)["fails"], "认不了：不调、排着、不算失败（配好模型以后接着认）", r)
    check(pl.lib.quota_left() == 9 and used(pl) == 1, "认不了的不扣名额", (pl.lib.quota_left(), used(pl)))
    ctx.chat = None
    got = await pl.learn.pick()
    check(not got["ok"] and "拿不到对话模型" in got["how"], "连对话模型都拿不到：说清楚是什么都没有", got)
    await pl.terminate()

    print("\n[6 退到对话模型：自动认每天最多 5 张（learn.daily 是 10）]")
    ctx = stub.FakeContext(reply=REPLY, providers={"chat": stub.FakeProvider("chat")}, chat="chat")
    pl, clock = make(tmp / "p2", {"learn": {"daily": 10}}, ctx)
    ids = [due(pl, 50 + i) for i in range(7)]
    res = [await pl.learn.learn(e) for e in ids]
    check(len(ctx.llm_calls) == 5 and res[:5] == ["认好了"] * 5, f"对话模型认了 {len(ctx.llm_calls)} 张", res)
    check(res[5:] == ["今天的名额用完了"] * 2 and all(pl.lib.get(e)["want"] and not pl.lib.get(e)["fails"] for e in ids[5:]), "第 6、7 张：今天这一路到上限了，排着（不算失败）", res[5:])
    check(pl.learn.cap(True) == 5 and pl.learn.cap(False) == 10 and pl.learn.left() == 0, "上限：对话模型 5、别的路 10；面板「还能认」按这一路算（0）", (pl.learn.cap(True), pl.learn.left()))
    pl.lib.configure(2, 3)
    check(pl.learn.cap(True) == 3, "learn.daily 比 5 还小：按 learn.daily（3）")
    await pl.terminate()


async def part_manual(tmp):
    print("\n[7 面板单张「重新认」（learn_manual）：不受 learn.daily 限制，每天 50 次兜底，照样扣库里的名额]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "m1", {"learn": {"daily": 1, "vision_provider_id": "vis"}}, ctx)
    e = due(pl, 60)
    pl.lib.charge()
    r = await pl.learn.learn(e)
    check(r == "今天的名额用完了" and not ctx.llm_calls, "自动认：今天 1 张的名额用完了，不调")
    r = await pl.learn.learn(e, admin=True)
    check(r == "认好了" and len(ctx.llm_calls) == 1, "管理员在面板上点「重新认」：照样认（不受每天认几张限制）", r)
    check(used(pl, LM.FEATURE_MANUAL) == 1 and used(pl) == 0 and pl.lib.days.get(pl.lib.day_key()) == 2, "账本记在 learn_manual 上；库里的名额照扣（2）", (pl.ledger.stats(now=clock.t), pl.lib.days))
    for _ in range(LM.MANUAL_DAILY - 1):
        pl.lib.redo(e)
        await pl.learn.learn(e, admin=True)
    check(len(ctx.llm_calls) == LM.MANUAL_DAILY and used(pl, LM.FEATURE_MANUAL) == 50, f"一天点了 {LM.MANUAL_DAILY} 次：都认了（不按小时限）", len(ctx.llm_calls))
    pl.lib.redo(e)
    r = await pl.learn.learn(e, admin=True)
    check("到上限了" in r and len(ctx.llm_calls) == 50, "第 51 次：今天点到上限了（兜底），不调", r)
    clock.t += 86400
    r = await pl.learn.learn(e, admin=True)
    check(r == "认好了" and len(ctx.llm_calls) == 51, "第二天又能点了", r)
    await pl.terminate()

    print("\n[8 每天认几张填 0：自动认不调模型（只用看图懂梗认过的）]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "m2", {"learn": {"daily": 0, "vision_provider_id": "vis"}}, ctx)
    e = due(pl, 61)
    r = await pl.learn.learn(e)
    check(not ctx.llm_calls and pl.lib.get(e)["want"] and not pl.lib.get(e)["fails"] and "0 张" in r, "daily=0：不调、排着、不算失败", r)
    check(pl.learn.retry() == 0 and pl.learn.left() == 0, "retry 也不踢")
    r = await pl.learn.learn(e, admin=True)
    # 复查（铁律 3 / 统一做法一.3）：「填 0 = 不调看图模型」是这一路的开关 —— 面板上单张点的「重新认」也不调（跟批量重认同一句）
    check(r.startswith(LM.MANUAL_OFF) and "「学表情包」→「每天最多认几张（调看图模型的）」" in r and not ctx.llm_calls and pl.ledger.used(LM.FEATURE_MANUAL, now=clock.t) == 0,
          "面板上手点的也不调（填 0 = 不调看图模型；跟批量重认同一句）", r)
    got = await pl.panel.action({"op": "redo", "id": e})
    check(got["status"] == "ok" and "填的 0" in got["data"]["msg"] and not ctx.llm_calls and pl.lib.get(e).get("want"),
          "面板「重新认」按钮：一样不调，回执写明是「填的 0」", got.get("data", {}).get("msg"))
    await pl.terminate()

    print("\n[9 每小时上限：每日上限的四分之一、至少 5 次（fishkit 的默认）]")
    check([LM.hourly_of(x) for x in (0, 1, 10, 20, 40, 100)] == [0, 5, 5, 5, 10, 25], "0 → 0（不调）；10 → 5；40 → 10；100 → 25")
    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "m3", {"learn": {"daily": 40, "vision_provider_id": "vis"}}, ctx)
    ids = [due(pl, 70 + i) for i in range(11)]
    res = []
    for eid in ids:
        res.append(await pl.learn.learn(eid))
        clock.t += 1
    check(len(ctx.llm_calls) == 10 and "这一小时" in res[-1] and pl.lib.get(ids[-1])["want"] and not pl.lib.get(ids[-1])["fails"],
          "每天 40 张：一小时里认到第 11 张先排着（不算失败）", res[-2:])
    clock.t += 3600
    r = await pl.learn.learn(ids[-1])
    check(r == "认好了" and len(ctx.llm_calls) == 11, "过了一小时：接着认", r)
    await pl.terminate()


async def part_spend(tmp):
    print("\n[10 花费页的数据（统一做法四.5）]")
    ctx = stub.FakeContext(reply=REPLY)
    pl, clock = make(tmp / "s1", {"learn": {"daily": 10, "vision_provider_id": "vis"}}, ctx)
    for i in range(3):
        await pl.learn.learn(due(pl, 80 + i))
    clock.t += 86400
    await pl.learn.learn(due(pl, 83))
    ctx.reply = lambda call: (_ for _ in ()).throw(RuntimeError("x"))
    await pl.learn.learn(due(pl, 84))
    sp = await pl.panel.spend()
    rows = {r["feature"]: r for r in sp["rows"]}
    a = rows.get(LM.FEATURE) or {}
    check(set(rows) == {LM.FEATURE, LM.FEATURE_MANUAL}, "两个用途各一行：自动认、面板重新认", list(rows))
    check(a["today"]["calls"] == 1 and a["today"]["cap"] == 10 and a["today"]["fail"] == 1 and a["today"]["tokens"] > 0,
          "今天：调了 1 次（没成的不算）/ 上限 10，失败 1，token 有数（拿不到 usage 按字数估）", a.get("today"))
    check(a["d7"]["calls"] == 4 and a["d30"]["calls"] == 4 and a["d7"]["tokens"] > a["today"]["tokens"], "7 天 / 30 天：昨天的 3 次也算上", (a.get("d7"), a.get("d30")))
    check(a["cost_today"] is None and "没填价格" in sp["headline"] and all(v == 0.0 for v in sp["prices"].values()), "价格三项默认 0：只给 token，不估钱", (sp["headline"], sp["prices"]))
    check(a["model"].startswith("vis（插件配置）") and a["after_cap"].startswith("到上限以后："), "用哪个模型（从哪一路选的）、到上限以后怎样", (a.get("model"), a.get("after_cap")))
    check(a["breaker"].get("streak") == 1 and not a["breaker"].get("until"), "失败 / 熔断：连续失败 1 次、没熔断", a.get("breaker"))
    pl.config["learn"].update(price_miss=2.0, price_hit=0.5, price_out=8.0)
    sp = await pl.panel.spend()
    a = {r["feature"]: r for r in sp["rows"]}[LM.FEATURE]
    t = a["today"]
    want = round((t["in"] * 2.0 + t["hit"] * 0.5 + t["out"] * 8.0) / 1e6, 4)
    check(a["cost_today"] == want and sp["headline"].startswith("今天额外花了约 $"), f"填了价格：按 美元 / 百万 token 折算（{a['cost_today']}）", (a["cost_today"], want, sp["headline"]))
    check(not [s for s in strings(sp) for x in SECRETS if x in s] and not fk.find_raw_ids("\n".join(strings(sp))), "花费页的字里没有群号、QQ 号、名字、长数字（只有数字字段）", strings(sp)[:20])
    snap = await pl.panel.snapshot_async()
    check(snap["vision"].startswith("vis（插件配置）") and snap["spend_today"]["learn"]["calls"] == 1 and snap["counts"]["quota_left"] == 9,
          "面板 state：看图模型写出从哪一路选的；今天调了几次 / 上限；还能认几张按账本和库取小的", (snap.get("vision"), snap.get("spend_today"), snap["counts"].get("quota_left")))
    txt = pl.panel.stats_text()
    check("看图模型：今天：认图 1 次" in txt and "今天还能认 9 张" in txt, "/表情包 统计：多一行看图模型今天调了几次", txt)
    r = await pl.panel.web_spend()
    check(r.get("status") == "ok" and len(r["data"]["rows"]) == 2, "spend 接口返回 {status: ok, data}", r.get("status"))
    await pl.terminate()


async def part_dl(tmp):
    print("\n[11 一天最多下载 600 张新图：计数挪进 state.json，重启不清零；按 AstrBot 的时区分天]")
    pl, clock = make(tmp / "d1")
    for _ in range(3):
        pl.collect._dl_ok()
    check(pl.state.data["dl"]["n"] == 3 and pl.state.dirty, "下载了 3 张：记在 state.json 那份里（记了「脏了」）", pl.state.data.get("dl"))
    await pl.terminate()
    pl2, clock2 = make(tmp / "d1")
    check(pl2.collect.dl["n"] == 3, "重启以后还是 3（以前只在内存里：重启就清零）", pl2.collect.dl)
    old = C.DL_DAILY
    C.DL_DAILY = 4
    try:
        ok1, ok2 = pl2.collect._dl_ok(), pl2.collect._dl_ok()
    finally:
        C.DL_DAILY = old
    check(ok1 and not ok2, "到上限（这里改成 4）：不再下载", (ok1, ok2))
    clock2.t += 86400
    check(pl2.collect.dl["n"] == 0 and pl2.collect._dl_ok(), "第二天从 0 算", pl2.collect.dl)
    await pl2.terminate()


async def main_async(tmp):
    await part_concurrency(tmp)
    await part_failures(tmp)
    await part_provider(tmp)
    await part_manual(tmp)
    await part_spend(tmp)
    await part_dl(tmp)


with tempfile.TemporaryDirectory() as td:
    asyncio.run(main_async(Path(td)))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
