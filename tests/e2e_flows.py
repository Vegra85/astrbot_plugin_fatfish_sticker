#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端（第 2 份）：收和发的几条新路 —— 真 AstrBot + 假 QQ + 假模型（tests/fakebot.py），默认不开会话隔离。
用法：python tests/e2e_flows.py [插件目录 默认上一层] [--alone] [--keep]（要装了 astrbot 的 Python；测过 4.29.4、4.30.0b2）
第一段（默认配置，看图模型选 fakevision）：
  P1 下载读完整（sticker-01）：假图床分 3 块、隔 50ms 写出；一张 300KB 以上的动图（没有 Content-Length）→ 两个人发了认一次，
     存下来的原图 md5 跟源文件一样
  P2 范围（sticker-06）：只在 7101 用过的「狗狗」，7102 默认不给（「本群用过的 + 通用的」）
  P3 撤回（sticker-C4）：一句话撤回（通知后到）、一张表情包撤回（通知后到）→ 人数回退；通知先到、消息后到的那条当没发过；
     撤回的那句话不出现在认图提示里
  P4 别记我（sticker-C7）：阿木发「/表情包 别记我」→ 库里他的用法清掉、人数重算；之后他发的表情包、说的话都不记（认图提示里没有）；
     「/表情包 可以记我」撤销
  P5 收（sticker-03）：一个人发的图（不够格）→ 普通群友回复它发「/表情包 收」被拒；QQ 群管理员发 → 不用凑人数，认一次（扣一次名额）
  P6 冷启动导入（sticker-03）：本插件数据目录的 import_packs/<id>/ 里放一个假包（v0.2.1：不再去读 plugin_data/meme_manager/packs/，
     那里另放一个包、面板列不出来）→ 面板先预览（不动库、给确认码）、带码才导；
     截图那张被规则挡下；导入的能发，候选行写「这个群里还没人发过（导入的）」；不调看图模型
  P7 导出（sticker-23 / 18）：默认一张一个分类；mode=group 按意思归类（导入的「开心」几张归成一类），分类数远少于张数；
     两种都过照 meme_manager 5.5 规则自写的校验（tests/mm_rules.py，不执行它的代码）
  P8 按来源整批禁用：先预览（给确认码）、带码才禁；禁了以后不再给
  P9 私聊（sticker-16）：只给通用的（几个群都在用的）图，候选段写「这个私聊里」、没有任何群聊片段；图发在私聊里
第二段（面板保存配置 → AstrBot 热重载插件）：serve.private 关、serve.scope = all、serve.qq_sticker 关、learn.review = all：
  Q1 私聊关着：不给候选
  Q2 scope = all：只在 7101 用过的狗狗，7102 照给；qq_sticker 关着 → 回到老样子，图跟字在同一条里（不是表情包样式）
  Q3 先审后发（sticker-C5）：认好的进待审、不给模型看；「/表情包 待审」群里只说几张；普通群友「通过」被拒；AstrBot 管理员「/表情包 通过 #N」以后才给
最后：日志里没有本插件的 Traceback；隐私守护（本插件日志行、面板 JSON、导出的 zip、指令回复里没有测试用的号码、名字、群名）。
号码都是编的 5 位以内的数，名字是编的。
"""

import asyncio
import io
import json
import random
import re
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakebot as B  # noqa: E402
import fakeimg as FI  # noqa: E402
import mm_rules as MM  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

W = B.W
AMU, XIAOCHENG, LAOWANG, AZHEN, PUTAO = 10001, 20002, 30003, 40004, 50006  # 阿珍是 AstrBot 管理员；葡萄是 7102 的 QQ 群管理员
G1, G2, G3 = 7101, 7102, 7103
NAMES = {AMU: "阿木", XIAOCHENG: "小橙", LAOWANG: "老王", AZHEN: "阿珍", PUTAO: "葡萄"}
GROUP_NAMES = {G1: "八楼读书会", G2: "楼下篮球群", G3: "周五火锅群"}
ROLES = {(G2, PUTAO): "admin"}
PACK = "e2epack"

BG = {  # 每张测试图的底色（两两相差都在 60 以上：假看图模型按离得最近的那个认）
    "moyu.png": (200, 230, 255),
    "dog.png": (255, 236, 200),
    "recall.png": (230, 200, 255),
    "quiet.png": (150, 255, 220),
    "take.png": (255, 150, 150),
    "review.png": (240, 240, 120),
    "big.gif": (210, 255, 210),
}
VIS = {  # 底色 → 假看图模型认出来的词条
    "moyu.png": ("摸鱼猫", "表示自己在偷懒摸鱼", "有人说上班好累、不想干活的时候"),
    "dog.png": ("狗狗", "开心得摇尾巴", "有好事、很开心的时候"),
    "recall.png": ("撤回猫", "表示后悔说了刚才那句", "说错话想收回的时候"),
    "quiet.png": ("安静猫", "表示安安静静待着", "不想说话的时候"),
    "take.png": ("收来的", "表示收到了", "别人交代事情的时候"),
    "review.png": ("待审图", "审核一下这个", "要审核的时候"),
    "big.gif": ("大动图", "表示特别惊讶", "看到离谱的事的时候"),
}


def which(bg):
    """看图模型收到的图 → 是哪一张（底色离得最近、而且足够近的那个）；认不出 → ''"""
    if bg is None:
        return ""
    name, d = min(((k, sum(abs(a - b) for a, b in zip(bg, v))) for k, v in BG.items()), key=lambda x: x[1])
    return name if d < 40 else ""


def vision(call):
    name = which(call["bg"])
    if not name:
        return "名字：某张图\n画面：看不清\n意思：不确定\n收不收：收\n把握：60"
    n, mean, use = VIS[name]
    return f"名字：{n}\n画面：一个圆脸角色\n梗：无\n意思：{mean}\n一般用来：{use}\n跟你：无\n坑：无\n收不收：收\n把握：85"


def num(prompt, name):
    m = re.search(r"(\d+)\. 「" + re.escape(name) + "」", prompt)
    return m.group(1) if m else None


def chat(call):
    user, prompt = call["user"], call["text"]
    if "摸鱼" in user:
        n = num(prompt, "摸鱼猫")
        return f"我也想摸鱼[表情包:{n}]" if n else "我也想摸鱼"
    if "开心" in user:
        n = num(prompt, "开心")
        if n:
            return f"真好[表情包:{n}]"
        n = num(prompt, "狗狗")
        return f"好开心[表情包:{n}]" if n else "真好"
    if "审核" in user:
        n = num(prompt, "待审图")
        return f"好的[表情包:{n}]" if n else "好的"
    return "收到"


def big_gif(seed=81, size=420, n=28, bg=BG["big.gif"]):
    """300KB 以上的动图（每帧四边撒一圈彩点，压不小；左上角取底色那几个像素不碰）"""
    rnd = random.Random(seed)
    frames = []
    for i in range(n):
        im = FI.sticker(seed, size=size, caption=1, bg=bg, face=(250, 200 - (i * 9) % 120, 60 + (i * 13) % 180))
        d = ImageDraw.Draw(im)
        for _ in range(900):
            x, y = rnd.randint(0, size - 3), rnd.randint(size // 2, size - 3)
            if x < 12 and y < 12:
                continue
            d.rectangle([x, y, x + 2, y + 2], fill=(rnd.randint(0, 255), rnd.randint(0, 255), rnd.randint(0, 255)))
        frames.append(im.convert("P", palette=Image.ADAPTIVE))
    buf = io.BytesIO()
    frames[0].save(buf, "GIF", save_all=True, append_images=frames[1:], duration=90, loop=0)
    return buf.getvalue()


def make_images(img):
    seeds = {"moyu.png": 21, "dog.png": 31, "recall.png": 41, "quiet.png": 61, "take.png": 51, "review.png": 91}
    for name, seed in seeds.items():
        (img / name).write_bytes(FI.sticker_png(seed, bg=BG[name]))
    (img / "big.gif").write_bytes(big_gif())


MM_ONLY = "mmonly"  # 只放在表情包管理器自己目录里的包（本插件不该去读）


def make_pack(root):
    """表情包管理器格式的包（照它的 packs/<id>/manifest.json + memes/<分类>/<图>），用户复制进本插件数据目录的 import_packs/：
    开心 6 张、生气 4 张，开心里混一张聊天截图。另在表情包管理器自己的目录（plugin_data/meme_manager/packs/）放一个 MM_ONLY 包：
    本插件只读写自己的目录（插件市场规则），面板列不出它"""
    d = root / "data" / "plugin_data" / B.PNAME / "import_packs" / PACK
    mm = root / "data" / "plugin_data" / "meme_manager" / "packs" / MM_ONLY / "memes" / "开心"
    mm.mkdir(parents=True, exist_ok=True)
    (mm / "q1.png").write_bytes(FI.sticker_png(99, bg=(90, 90, 200)))
    files = {}
    for cat, seeds in (("开心", range(101, 107)), ("生气", range(111, 115))):
        (d / "memes" / cat).mkdir(parents=True, exist_ok=True)
        for s in seeds:
            data = FI.sticker_png(s, bg=(120 + s % 7 * 15, 150, 120 + s % 5 * 20))
            (d / "memes" / cat / f"p{s}.png").write_bytes(data)
            files[B.md5(data)] = cat
    (d / "memes" / "开心" / "shot.png").write_bytes(FI.screenshot(seed=24))
    man = {"id": PACK, "name": "测试包", "version": "1.0.0",
           "categories": {"开心": {"description": "表示很开心"}, "生气": {"description": "表示很生气"}}}
    (d / "manifest.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    return files


async def flow(run):
    llm = B.FakeLLM(run.img, vision=vision, chat=chat)
    await llm.start()
    make_images(run.img)
    # 每天最多认 40 张：每小时上限 = 每日的四分之一（10 次）。默认的 10 张 / 每小时 5 次，这份脚本一小时里要认 7 张，会被每小时上限挡住
    run.setup(llm.port, plugin_conf={"learn": {"vision_provider_id": "fakevision", "daily": 40}}, admins=(AZHEN,))
    pack_files = make_pack(run.root)
    run.test_nums = (B.SELF, AMU, XIAOCHENG, LAOWANG, AZHEN, PUTAO, G1, G2, G3)
    run.test_names = tuple(NAMES.values()) + (B.BOT_NAME,) + tuple(GROUP_NAMES.values())
    run.start()
    qq = B.FakeQQ(run.ws_port, NAMES, roles=ROLES, group_names=GROUP_NAMES, llm=llm)
    check = run.check
    V, C = llm.vision_calls, llm.chat_calls
    try:
        await qq.connect()
        await asyncio.sleep(W(4))
        ver = re.search(r"^version:\s*v?(\S+)", (B.PLUGIN_SRC / "metadata.yaml").read_text(encoding="utf-8"), re.M)
        check(ver and f"{B.TAG} v{ver.group(1)} 已启用" in run.log_text(), "AstrBot 起来了、插件加载了（启动日志的版本号跟 metadata.yaml 一样）", run.log_text()[-800:])

        async def wait_vision(n0, timeout=20):
            end = time.time() + W(timeout)
            while time.time() < end and len(V) <= n0:
                await asyncio.sleep(0.3)
            await asyncio.sleep(W(1.0))
            return len(V) > n0

        async def turn(gid, uid, text, private=False):
            n, t0 = len(C), time.time()
            if private:
                await qq.say_private(uid, text)
                rows = await qq.wait_reply(t0, uid=uid)
            else:
                await qq.say(gid, uid, text, at_bot=True)
                rows = await qq.wait_reply(t0, gid=gid)
            await asyncio.sleep(0.3)
            call = next((c for c in C[n:] if text[:6] in c["user"]), None)
            return rows, (call or {}).get("text", "")

        async def track_ids():
            return {r["id"]: r for r in (await run.state("track")).get("list", [])}

        # ═════════ P1 下载读完整 ═════════
        print("\n[P1 下载读完整（sticker-01）：假图床分 3 块写出；300KB 以上的动图也收得完整]")
        await qq.say(G1, AMU, "今天好累啊")
        await asyncio.sleep(0.3)
        await qq.say(G1, AMU, sticker="moyu.png", q="a1")
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, sticker="moyu.png", q="a2")
        check(await wait_vision(0), "两个真人发了同一张 → 认了一次", len(V))
        await qq.say(G3, LAOWANG, sticker="moyu.png", q="a3")  # 两个群都有人发过：通用的（私聊里能给）
        await asyncio.sleep(W(1.5))
        big = (run.img / "big.gif").read_bytes()
        check(len(big) > 300 * 1024, f"测试用的动图有 {len(big) // 1024}KB（300KB 以上；假图床不给 Content-Length，分 3 块、隔 50ms 写出）")
        n_v = len(V)
        await qq.say(G1, AMU, sticker="big.gif", q="b1")
        await asyncio.sleep(W(1.0))
        await qq.say(G1, XIAOCHENG, sticker="big.gif", q="b2")
        check(await wait_vision(n_v) and which(V[-1]["bg"]) == "big.gif", "大动图：两个人发了 → 调看图模型认了一次（收到的是完整的图，认得出第一帧）", [c["bg"] for c in V])
        e = await run.find("大动图", "ok")
        stored = [p for p in (run.pdata / "stickers").glob("*") if B.md5(p.read_bytes()) == B.md5(big)]
        check(e and stored, "存下来的原图跟源文件 md5 一样（读完整了，不是半张）", (e, [p.name for p in (run.pdata / "stickers").glob("*")]))

        # ═════════ P2 范围（默认）═════════
        print("\n[P2 范围（sticker-06）：只在 7101 用过的图，7102 默认不给]")
        n_v = len(V)
        await qq.say(G1, AMU, sticker="dog.png", q="c1")
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, sticker="dog.png", q="c2")
        check(await wait_vision(n_v) and await run.find("狗狗", "ok"), "狗狗认好了（只有 7101 的人发过）")
        rows, req = await turn(G2, LAOWANG, "今天好开心 摇尾巴")
        check(req and "「狗狗」" not in req and not B.img_segs(rows), "7102 说「好开心」：狗狗只在 7101 用过（不是通用的）→ 不给", req[-400:])

        # ═════════ P3 撤回 ═════════
        print("\n[P3 撤回（sticker-C4）：撤回的那次用法不算、人数回退；通知先到、消息后到也认得出；撤回的话不进认图提示]")
        m1 = await qq.say(G1, XIAOCHENG, "这句马上撤回")
        await asyncio.sleep(0.4)
        await qq.recall(G1, XIAOCHENG, m1)
        await asyncio.sleep(0.4)
        before = await track_ids()
        m2 = await qq.say(G1, AMU, sticker="recall.png", q="d1")
        await asyncio.sleep(W(1.5))
        now = await track_ids()
        new = [k for k in now if k not in before]
        rid = new[0] if new else ""
        check(rid and now[rid]["people"] == 1, "阿木发了一张新的：在跟踪（1 个人）", [now[k] for k in new])
        await qq.recall(G1, AMU, m2)
        await asyncio.sleep(W(1.2))
        r = (await track_ids()).get(rid) or {}
        check(r.get("people", 1) == 0 and r.get("uses", 1) == 0, "他马上撤回了：这次用法不算，人数回到 0", r)
        m3 = qq.next_mid()
        await qq.recall(G1, LAOWANG, m3)  # 通知先到
        await asyncio.sleep(0.4)
        n_v = len(V)
        await qq.say(G1, LAOWANG, sticker="recall.png", q="d2", mid=m3)
        await asyncio.sleep(W(1.5))
        r = (await track_ids()).get(rid) or {}
        check(len(V) == n_v and r.get("people", 1) == 0, "撤回通知先到、消息后到：那条当没发过（没算人头，也没去认）", r)
        await qq.say(G1, AZHEN, sticker="recall.png", q="d3")
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, sticker="recall.png", q="d4")
        got = await wait_vision(n_v)
        e = await run.find("撤回猫", "ok")
        check(got and e and e["people"] == 2, "又有两个人正常发了 → 认了（2 个人：撤回的那两次都没算）", e)
        vp = V[-1]["prompt"] if got else ""
        check(got and "这句马上撤回" not in vp, "撤回的那句话没进认图提示（「之前在聊」里没有它）", vp[-600:])

        # ═════════ P4 别记我 ═════════
        print("\n[P4 别记我（sticker-C7）：他以前的用法清掉、人数重算；之后他发的表情包、说的话都不记]")
        m = await run.find("摸鱼猫", "ok")
        check(m and m["people"] == 3, "摸鱼猫：3 个人用过（阿木、小橙、老王）", m)
        rows, txt = await run.command(qq, G1, AMU, "/表情包 别记我")
        check("以后不记你发的表情包和说的话" in txt and "清掉了" in txt and not run.leaks(txt), "阿木发「/表情包 别记我」：回执照实说清掉了什么（不带名字、号码）", txt)
        m = await run.find("摸鱼猫", "ok")
        check(m and m["people"] == 2 and m["groups"] == 2, "库里他的用法清掉了：摸鱼猫人数重算成 2（已经认好的照旧能发）", m)
        before = await track_ids()
        await qq.say(G1, AMU, sticker="take.png", q="e1")
        await asyncio.sleep(W(1.5))
        check(not [k for k in await track_ids() if k not in before], "之后他发的表情包：不记（没有新的在跟踪）")
        n_v = len(V)
        await qq.say(G1, XIAOCHENG, "周五吃火锅吗")
        await asyncio.sleep(0.4)
        await qq.say(G1, AMU, "悄悄话一号")
        await asyncio.sleep(0.4)
        await qq.say(G1, XIAOCHENG, sticker="quiet.png", q="f1")
        await asyncio.sleep(0.6)
        await qq.say(G1, LAOWANG, sticker="quiet.png", q="f2")
        got = await wait_vision(n_v)
        vp = V[-1]["prompt"] if got else ""
        check(got and "周五吃火锅吗" in vp and "悄悄话一号" not in vp, "他说的话也不记：认图提示的「之前在聊」里有别人的话、没有他的", vp[-600:])
        rows, txt = await run.command(qq, G1, AMU, "/表情包 可以记我")
        check("以后照常记你发的表情包" in txt, "「/表情包 可以记我」：撤销了", txt)

        # ═════════ P5 收 ═════════
        print("\n[P5「/表情包 收」（sticker-03）：普通群友被拒；QQ 群管理员回复一张图收 → 不用凑人数，认一次]")
        mt = await qq.say(G2, AMU, sticker="take.png", q="g1")
        await asyncio.sleep(W(1.2))
        rows, txt = await run.command(qq, G2, XIAOCHENG, "/表情包 收", reply_to=mt, timeout=6)
        check("只有群主、群管理员或 AstrBot 管理员能收表情包" in txt and "收好了" not in txt, "普通群友回复那张发「/表情包 收」：被拒", txt)
        n_v = len(V)
        sp0 = await run.get("spend")
        c0 = next((r["today"]["calls"] for r in sp0.get("rows") or [] if r.get("feature") == "learn"), None)
        rows, txt = await run.command(qq, G2, PUTAO, "/表情包 收", reply_to=mt, timeout=25)
        e = await run.find("收来的", "ok")
        check("收好了" in txt and "收来的" in txt and e and e["people"] == 1, "QQ 群管理员回复那张发「/表情包 收」：只有 1 个人发过也收了、认好了", (txt, e))
        sp1 = await run.get("spend")
        c1 = next((r["today"]["calls"] for r in sp1.get("rows") or [] if r.get("feature") == "learn"), None)
        check(len(V) == n_v + 1 and c0 is not None and c1 == c0 + 1, "调了一次看图模型、扣了一次认图名额（花费页 +1）", (len(V) - n_v, c0, c1))

        # ═════════ P6 冷启动导入 ═════════
        print("\n[P6 冷启动导入（sticker-03）：面板先预览、带确认码才导；截图被挡；导入的能发、候选行照实写]")
        d = await run.action({"op": "packs"})
        packs = ((d.get("data") or {}).get("packs") or [])
        check(any(p.get("id") == PACK for p in packs), "面板「导入」能列出 import_packs/ 里的包（表情包管理器的包格式）", d)
        check(not any(p.get("id") == MM_ONLY for p in packs), "表情包管理器自己目录里的包：不去读（列不出来）", packs)
        d = await run.action({"op": "import", "pack": MM_ONLY})
        check(d.get("status") == "error" and "import_packs/" in str(d.get("message") or ""), "拿它目录里的包名来导：没找到、说清楚往 import_packs/ 放", d)
        ok0 = ((await run.state()).get("counts") or {}).get("ok")
        n_v = len(V)
        d = await run.action({"op": "import", "pack": PACK})
        pre = (d.get("data") or {}).get("import") or {}
        ok1 = ((await run.state()).get("counts") or {}).get("ok")
        check(d.get("status") == "ok" and pre.get("will") == 10 and pre.get("blocked") == 1 and pre.get("code") and ok1 == ok0,
              "第一次点 = 预览：能导 10 张、1 张会被挡，给了确认码，库一张没动", (pre, ok0, ok1))
        d = await run.action({"op": "import", "pack": PACK, "code": "wrongcode"})
        check(d.get("status") == "error", "确认码不对：不导", d)
        d = await run.action({"op": "import", "pack": PACK, "code": pre.get("code")})
        got = (d.get("data") or {}).get("import") or {}
        check(d.get("status") == "ok" and got.get("imported") == 10, "带确认码再点：导入了 10 张", d.get("data", {}).get("msg") if isinstance(d.get("data"), dict) else d)
        st = await run.state(src="import")
        imp = [r for r in st.get("list", []) if r.get("origin") == "import"]
        check(len(imp) == 10 and all(r["state"] == "ok" for r in imp) and len(V) == n_v, "导入的 10 张都能发（没调看图模型）", [(r["name"], r["state"]) for r in imp])
        check("截图" in "".join(pre.get("why") or []), "截图那张被规则挡下（像截图）", pre.get("why"))
        mm_files = sorted(str(p.relative_to(run.root)) for p in (run.root / "data" / "plugin_data" / "meme_manager").rglob("*") if p.is_file())
        check(len(mm_files) == 1 and mm_files[0].endswith("q1.png"), "表情包管理器的目录一个文件都没多（本插件不往它那里写）", mm_files)
        rows, req = await turn(G3, AZHEN, "今天好开心")
        check("「开心」" in req and "这个群里还没人发过（导入的）" in req and "导入的包里写的意思「表示很开心」" in req,
              "导入的能给：候选行写「这个群里还没人发过（导入的）」，意思写成「导入的包里写的意思「…」」（当数据）", req[-500:])
        imgs = B.sent_images(rows)
        check(len(imgs) == 1 and pack_files.get(B.md5(imgs[0])) == "开心", "发出去的是导入的那张「开心」", [r["segs"] for r in rows])

        # ═════════ P7 导出 ═════════
        print("\n[P7 导出（sticker-23 / 18）：一张一个分类 / 按意思归类，两种都过 meme_manager 5.5 规则的校验]")
        okn = ((await run.state()).get("counts") or {}).get("ok")
        st_e, raw = await run.export()
        good, err, gz = MM.check_zip(raw) if st_e == 200 else (False, f"HTTP {st_e}", None)
        check(good and len(gz[1]) == okn and all(len(v) == 1 for v in gz[2].values()), f"默认导出：一张一个分类（{okn} 张 → {len(gz[1]) if gz else '?'} 类），过校验", err or (gz[1] if gz else ""))
        st_g, raw_g = await run.export("group")
        good, err, gg = MM.check_zip(raw_g) if st_g == 200 else (False, f"HTTP {st_g}", None)
        n_files = sum(len(v) for v in gg[2].values()) if gg else 0
        check(good and n_files == okn and len(gg[1]) * 2 <= okn and len((gg[2] or {}).get("开心") or []) >= 6,
              "按意思归类导出（mode=group）：过校验；分类数远少于张数，导入的「开心」几张归成了一类", err or ({k: len(v) for k, v in gg[2].items()} if gg else ""))

        # ═════════ P8 按来源整批禁用 ═════════
        print("\n[P8 按来源整批禁用：先预览、带确认码才禁]")
        d = await run.action({"op": "ban_source", "src": "import", "on": True})
        bt = (d.get("data") or {}).get("batch") or {}
        bans0 = ((await run.state()).get("counts") or {}).get("ban") or 0
        check(d.get("status") == "ok" and bt.get("n") == 10 and bt.get("code") and bans0 == 0, "预览：会把导入的 10 张整批禁用，给了确认码，还没禁", (bt, bans0))
        d = await run.action({"op": "ban_source", "src": "import", "on": True, "code": bt.get("code")})
        bans = ((await run.state()).get("counts") or {}).get("ban") or 0
        check(d.get("status") == "ok" and bans == 10, "带确认码：导入的 10 张整批禁用了", (d.get("data", {}).get("msg") if isinstance(d.get("data"), dict) else d, bans))
        rows, req = await turn(G3, LAOWANG, "今天好开心 哈哈")
        check(req and "「开心」" not in req and not B.img_segs(rows), "禁了以后：导入的不再给", req[-300:])

        # ═════════ P9 私聊 ═════════
        print("\n[P9 私聊（sticker-16）：只给通用的图，候选段里没有任何群聊片段]")
        rows, req = await turn(0, XIAOCHENG, "上班好累 想摸鱼", private=True)
        blk = req[req.find(B.HEAD):] if B.HEAD in req else ""
        check("「摸鱼猫」" in blk and "这个私聊里" in blk and "群里大家常用" in blk, "私聊：给了通用的摸鱼猫（写着「这个私聊里」「群里大家常用」）", blk[:600])
        check(blk and "发之前在聊" not in blk and "今天好累啊" not in blk and "这个群" not in blk, "候选段里没有任何群聊片段（不写哪个群里谁在聊什么）", blk[:600])
        imgs = B.sent_images(rows)
        check(len(imgs) == 1 and B.md5(imgs[0]) == B.md5((run.img / "moyu.png").read_bytes()) and all(not r["gid"] for r in rows),
              "图发在私聊里（就是摸鱼猫）", [(r["gid"], r["uid"]) for r in rows])

        # ═════════ 第二段：改配置（AstrBot 热重载插件）═════════
        print("\n[改配置：私聊里不发、所有群共用、不发成表情包样式、全部先审（面板保存 → AstrBot 热重载插件）]")
        c_before = (await run.state()).get("counts") or {}
        ok = await run.set_config({"serve": {"private": False, "scope": "all", "qq_sticker": False}, "learn": {"review": "all"}})
        check(ok, "保存了，插件热重载完了（日志里又一行「已启用」）")
        st = await run.state()
        cf, c_after = st.get("config") or {}, st.get("counts") or {}
        check(cf.get("private") is False and cf.get("scope") == "all" and cf.get("review") == "all"
              and c_after.get("ok") == c_before.get("ok") and c_after.get("ban") == c_before.get("ban") and c_after.get("ok"),
              "热重载以后：新配置生效、库还在（能发的、禁了的张数都没变）",
              (cf.get("private"), cf.get("scope"), cf.get("review"), c_before.get("ok"), c_after.get("ok"), c_before.get("ban"), c_after.get("ban")))

        print("\n[Q1 私聊里不发：不给候选]")
        rows, req = await turn(0, LAOWANG, "上班好累 想摸鱼", private=True)
        check(req and B.HEAD not in req and not B.img_segs(rows), "serve.private 关着：私聊不给候选、不发图", req[-300:])

        print("\n[Q2 所有群共用 + 不发成表情包样式]")
        rows, req = await turn(G2, LAOWANG, "今天好开心 摇尾巴")
        check("「狗狗」" in req, "scope = all：只在 7101 用过的狗狗，7102 照给", req[-400:])
        img_rows = [r for r in rows if B.img_segs([r])]
        check(len(rows) == 1 and img_rows and "好开心" in B.sent_text(img_rows) and not B.qq_face(B.img_segs(img_rows)[0]),
              "serve.qq_sticker 关着：回到老样子，图跟字在同一条里（普通图，不是表情包样式）", [r["segs"] for r in rows])

        print("\n[Q3 先审后发（sticker-C5）：认好的先进待审，「/表情包 通过」以后才给]")
        n_v = len(V)
        await qq.say(G1, AMU, sticker="review.png", q="h1")
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, sticker="review.png", q="h2")
        got = await wait_vision(n_v)
        pend = [r for r in (await run.state("pending")).get("list", []) if r.get("name") == "待审图"]
        check(got and pend and not await run.find("待审图", "ok"), "learn.review = all：认好了，先进待审（不算能发的）", pend)
        rows, req = await turn(G1, LAOWANG, "审核一下这个")
        check(req and "「待审图」" not in req, "待审的不给模型看", req[-300:])
        rows, txt = await run.command(qq, G1, AZHEN, "/表情包 待审")
        check("待审的有 1 张" in txt and "明细不在群里列" in txt, "「/表情包 待审」在群里：只说几张，明细去私聊或面板看", txt)
        no = pend[0]["no"] if pend else 0
        rows, txt = await run.command(qq, G1, LAOWANG, f"/表情包 通过 #{no}")
        check("只给 AstrBot 管理员" in txt and "审过了" not in txt, "普通群友「/表情包 通过」：被拒", txt)
        rows, txt = await run.command(qq, G1, AZHEN, f"/表情包 通过 #{no}")
        check("审过了：能发了" in txt and await run.find("待审图", "ok"), f"AstrBot 管理员「/表情包 通过 #{no}」：能发了", txt)
        rows, req = await turn(G1, AMU, "审核一下这个吧")
        check("「待审图」" in req and len(B.sent_images(rows)) == 1, "通过以后：给模型看、发出去了", req[-300:])
    finally:
        run.stop()
        await qq.close()
        await llm.stop()


if __name__ == "__main__":
    B.run_main(flow, "e2e_flows")
