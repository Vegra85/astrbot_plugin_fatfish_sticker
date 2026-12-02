#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端（第 4 份）：花钱、存档、体检 —— 真 AstrBot + 假 QQ + 假模型（tests/fakebot.py）。
AstrBot 全局开着「流式输出」（QQ 上按「实时分段回复」）；本插件 serve.scope = all（这份只看花费和存档，不看范围）。
用法：python tests/e2e_cost.py [插件目录 默认上一层] [--alone] [--keep]（要装了 astrbot 的 Python；测过 4.29.4、4.30.0b2）
  K0 体检（sticker-10、三）：开着流式 + 包得上 send_streaming →「流式输出」那一项按能力判成正常（两版都是）
  K1 名额只剩 1、3 张同时够格（learn.daily = 1）：只调 1 次看图模型，另外两张排着（sticker-12：先占名额再调）
  K2 开着流式的那一轮：照常给候选；标记被切在两块之间也一个字不漏；说完最后单独补一张
  K3 serve.streaming 关掉（面板保存 → 热重载）：体检那一项变成错误、面板顶上有醒目提示；流式那一轮不给候选，模型硬写的严格标记照样擦掉
  K4 假看图模型一直回 500（learn.daily = 20）：失败不扣名额、账本照记失败；连续 5 次以后先停一会儿（以前叫「熔断」），再够格的不调、排着；
     体检报「认图连续失败，先停一会儿」（建议）
  K5 重启 AstrBot：今天的次数、失败数、熔断到几点都还在（state.json）
  K6 模型好了：面板上点「重新认」（管理员亲手点的，不看熔断）→ 认成了、熔断解除；名额只扣了认成的那几次（失败的都退了）
  K7 存档（一.5）：library.json 每天在 backups/ 下有一份 .bak；故意写坏 library.json 再重启 → 坏的改名成 .broken 留着、从备份恢复，体检也报出来
  K8 没有能看图的模型（learn.vision_provider_id 留空、对话模型不能看图）：体检报错误、面板顶上有提示
最后：日志里没有本插件的 Traceback；隐私守护。号码都是编的 5 位以内的数，名字是编的。
"""

import asyncio
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakebot as B  # noqa: E402
import fakeimg as FI  # noqa: E402

W = B.W
AMU, XIAOCHENG, LAOWANG, AZHEN = 10001, 20002, 30003, 40004
G1, G2, G3 = 7301, 7302, 7303
NAMES = {AMU: "阿木", XIAOCHENG: "小橙", LAOWANG: "老王", AZHEN: "阿珍"}
GROUP_NAMES = {G1: "加班互助会", G2: "午饭搭子群", G3: "下班跑步群"}
BG = {  # 每张测试图的底色（两两相差 60 以上）
    "c1.png": (200, 230, 255), "c2.png": (255, 236, 200), "c3.png": (230, 200, 255),
    "f1.png": (150, 255, 220), "f2.png": (255, 150, 150), "f3.png": (240, 240, 120), "f4.png": (210, 255, 210),
    "f5.png": (120, 160, 255), "f6.png": (255, 120, 220), "f7.png": (160, 120, 120),
}
VIS = {"c1.png": "摸鱼猫", "c2.png": "摸鱼狗", "c3.png": "摸鱼兔"}
MODE = {"fail": False}  # 假看图模型现在是不是挂了（一直回 500）


def which(bg):
    if bg is None:
        return ""
    name, d = min(((k, sum(abs(a - b) for a, b in zip(bg, v))) for k, v in BG.items()), key=lambda x: x[1])
    return name if d < 40 else ""


def vision(call):
    if MODE["fail"]:
        return B.Reply(status=500)
    name = which(call["bg"])
    n = VIS.get(name) or ("测试图" + name[1:2] if name else "某张图")
    mean = "表示自己在偷懒摸鱼" if name in VIS else "表示在测试"
    return B.Reply(text=f"名字：{n}\n画面：一个圆脸角色\n梗：无\n意思：{mean}\n一般用来：有人说上班好累、不想干活的时候\n"
                        f"跟你：无\n坑：无\n收不收：收\n把握：85", delay=1.0)  # 慢一点：三张同时够格时真的挤在一起


def chat(call):
    user, prompt = call["user"], call["text"]
    if "摸鱼" in user:
        m = re.search(r"(\d+)\. 「摸鱼[猫狗兔]」", prompt)
        n = m.group(1) if m else "1"  # 没给候选也硬写一个（严格写法，要被擦掉）
        return B.Reply(pieces=["我也想摸", "鱼[表情", f"包:{n}]", "，走了"])
    return "收到"


async def flow(run):
    llm = B.FakeLLM(run.img, vision=vision, chat=chat)
    await llm.start()
    for i, name in enumerate(BG):
        (run.img / name).write_bytes(FI.sticker_png(201 + i, bg=BG[name]))

    def tweak(cfg):
        cfg["provider_settings"]["streaming_response"] = True  # 全局开流式（QQ 不支持流式：按「实时分段回复」边生成边发）

    run.setup(llm.port, plugin_conf={"learn": {"vision_provider_id": "fakevision", "daily": 1}, "serve": {"scope": "all"}},
              admins=(AZHEN,), tweak=tweak)
    run.test_nums = (B.SELF, AMU, XIAOCHENG, LAOWANG, AZHEN, G1, G2, G3)
    run.test_names = tuple(NAMES.values()) + (B.BOT_NAME,) + tuple(GROUP_NAMES.values())
    run.start()
    qq = B.FakeQQ(run.ws_port, NAMES, group_names=GROUP_NAMES, llm=llm)
    check = run.check
    V, C = llm.vision_calls, llm.chat_calls
    lib_file = run.pdata / "library.json"
    try:
        await qq.connect()
        await asyncio.sleep(W(4))
        check(f"{B.TAG} v" in run.log_text(), "AstrBot 起来了、插件加载了", run.log_text()[-600:])

        async def doctor():
            d = await run.get("doctor", {"force": "1"})
            return {x.get("id"): x for x in (d.get("items") or [])}

        async def spend_row(feat="learn"):
            sp = await run.get("spend")
            return next((r for r in sp.get("rows") or [] if r.get("feature") == feat), {})

        async def turn(gid, uid, text):
            n, t0 = len(C), time.time()
            await qq.say(gid, uid, text, at_bot=True)
            rows = await qq.wait_reply(t0, gid=gid, timeout=12, settle=3.0)
            await asyncio.sleep(W(1.0))
            rows = qq.rows(t0, gid=gid)
            call = next((c for c in C[n:] if text[:6] in c["user"]), None)
            return rows, (call or {}).get("text", "")

        async def reload_and_reconnect():
            run.stop()
            await qq.close()
            n0 = run.boots()
            run.start()
            await qq.connect()
            return await run.wait_boot(n0, timeout=60)

        # ═════════ K0 体检：流式按能力判 ═════════
        print("\n[K0 体检：AstrBot 开着流式、send_streaming 包得上 →「流式输出」那一项正常（说完再单独补一张）]")
        await qq.say(G1, LAOWANG, "大家好")  # 先来一条群消息（QQ 适配器的事件类加载了，体检看得出包不包得上）
        await asyncio.sleep(W(1.0))
        it = await doctor()
        st_item = it.get("astr.streaming") or {}
        check(st_item.get("status") == "ok" and "开着流式" in str(st_item.get("now")), "「流式输出」开着 + 包得上 → 正常（" + ("4.30" if B.IS430 else "4.29.4") + "）", st_item)
        check((it.get("cap.stream_wrap") or {}).get("status") == "ok", "「send_streaming 包装」：包得上", it.get("cap.stream_wrap"))

        # ═════════ K1 名额只剩 1、三张同时够格 ═════════
        print("\n[K1 每天最多认 1 张、三张同时够格：只调 1 次看图模型]")
        for name in ("c1.png", "c2.png", "c3.png"):
            await qq.say(G1, AMU, sticker=name, q="a" + name[1])
            await asyncio.sleep(0.4)
        await asyncio.sleep(W(2.0))
        await asyncio.gather(*(qq.say(G1, XIAOCHENG, sticker=name, q="b" + name[1]) for name in ("c1.png", "c2.png", "c3.png")))
        await asyncio.sleep(W(7.0))
        st = await run.state()
        row = await spend_row()
        waits = [r for r in (await run.state("wait")).get("list", [])]
        check(len(V) == 1 and (row.get("today") or {}).get("calls") == 1, "三张同时够格、名额只剩 1：只调了 1 次看图模型（先占名额再调，并发不超）",
              (len(V), row.get("today")))
        check((st.get("counts") or {}).get("quota_left") == 0 and len(waits) == 2, "名额用完了：另外两张够格了、排着（明天 / 有名额了接着认）",
              ((st.get("counts") or {}).get("quota_left"), [(w.get("state"), w.get("people")) for w in waits]))
        learned = (VIS.get(which(V[0]["bg"])) if V else "") or ""

        # ═════════ K2 开着流式的那一轮 ═════════
        print("\n[K2 开着流式的那一轮：照常给候选，标记被切在两块之间也一个字不漏，说完最后单独补一张]")
        rows, req = await turn(G2, LAOWANG, "上班好累 想摸鱼")
        check(B.HEAD in req and f"「{learned}」" in req, f"请求里照常有候选（{learned}）", req[-300:])
        txt = B.sent_text(rows)
        img_rows = [r for r in rows if B.img_segs([r])]
        check("我也想摸鱼" in txt and "[表情" not in txt and "包:" not in txt and B.PH_L not in txt, "流出去的字里没有标记（「[表情」「包:1]」分在两块里也擦干净了）", txt)
        check(len(img_rows) == 1 and img_rows[0] is rows[-1] and B.only_image(img_rows[0]), "说完最后单独补了一张", [r["segs"] for r in rows])
        it = await doctor()
        check((it.get("cap.stream_wrap") or {}).get("status") == "ok", "体检：send_streaming 包装真被调用过（正常）", it.get("cap.stream_wrap"))

        # ═════════ K3 serve.streaming 关掉 ═════════
        print("\n[K3「开着流式输出时也发」关掉：体检报错误；流式那一轮不给候选，硬写的标记照样擦]")
        check(await run.set_config({"serve": {"streaming": False}}), "保存了，插件热重载完了")
        it = await doctor()
        st_item = it.get("astr.streaming") or {}
        check(st_item.get("status") == "error" and "关着" in str(st_item.get("now")), "体检：开着流式、「开着流式输出时也发」关着 → 要处理（这一轮不发图）", st_item)
        dd = await run.get("doctor", {"force": "1"})
        check(str(dd.get("headline") or "").startswith("有 ") and "件事要处理" in str(dd.get("headline")),
              "doctor 接口的一句话状态（面板最上面那句）：「有 N 件事要处理：……」", dd.get("headline"))
        alerts = (await run.state()).get("alerts") or []
        check(any(a.get("id") == "stream" for a in alerts), "面板顶上有「开着流式输出，这个插件现在不发图」的醒目提示", alerts)
        rows, req = await turn(G3, LAOWANG, "上班好累 想摸鱼")
        txt = B.sent_text(rows)
        check(req and B.HEAD not in req, "流式那一轮：不给候选", req[-300:])
        check("我也想摸鱼" in txt and "[表情" not in txt and "包:" not in txt and not B.img_segs(rows), "模型硬写的「[表情包:1]」（切在两块之间）照样擦掉了，不发图", [r["segs"] for r in rows])

        # ═════════ K4 看图模型一直报错 → 熔断 ═════════
        print("\n[K4 假看图模型一直回 500：失败不扣名额；连续 5 次以后熔断]")
        MODE["fail"] = True
        check(await run.set_config({"serve": {"streaming": True}, "learn": {"daily": 20}}), "每天最多认改成 20，插件热重载完了（排着的两张会接着认，也会失败）")
        brk = 0
        for k in range(1, 6):
            if brk:
                break
            name = f"f{k}.png"
            await qq.say(G1, AMU, sticker=name, q="c" + str(k))
            await asyncio.sleep(0.5)
            await qq.say(G1, XIAOCHENG, sticker=name, q="d" + str(k))
            end = time.time() + W(25)
            while time.time() < end:
                row = await spend_row()
                if (row.get("breaker") or {}).get("until"):
                    brk = (row.get("breaker") or {}).get("until")
                    break
                if (row.get("today") or {}).get("fail", 0) >= k:
                    break
                await asyncio.sleep(0.5)
        row = await spend_row()
        today = row.get("today") or {}
        check(brk and today.get("fail", 0) >= 5 and "连续失败，先停到" in str(row.get("fail_text")) and row.get("paused"),
              "连续失败 5 次：先停一会儿（花费里写着「连续失败，先停到 hh:mm」，面板外壳读 paused）",
              (today, row.get("breaker"), row.get("fail_text")))
        check(today.get("calls") == 1, "失败的那几次不算调用次数（账本退回了，只剩成功的那 1 次）", today)
        n_http = len(V)
        await qq.say(G1, AMU, sticker="f6.png", q="e1")
        await asyncio.sleep(0.5)
        await qq.say(G1, XIAOCHENG, sticker="f6.png", q="e2")
        await asyncio.sleep(W(3.0))
        waits = {r.get("id") for r in (await run.state("wait")).get("list", [])}
        check(len(V) == n_http and len(waits) >= 1, "熔断中又有一张够格：不调看图模型，排着", (len(V) - n_http, len(waits)))
        it = await doctor()
        check((it.get("cost.learn") or {}).get("status") == "warn" and "连续失败" in str((it.get("cost.learn") or {}).get("title"))
              and ((it.get("cost.learn") or {}).get("faq") or {}).get("q", "").startswith("装了没反应"),
              "体检：认图连续失败，先停一会儿（建议，带常见问题）", it.get("cost.learn"))
        st = await run.state()
        f6 = next((r for r in (await run.state("wait")).get("list", []) if r.get("people") == 2), None)

        # ═════════ K5 重启 ═════════
        print("\n[K5 重启 AstrBot：今天的次数、失败数、熔断都还在]")
        await asyncio.sleep(W(6))  # 状态存档 5 秒合并写（关的时候也马上写一次）
        check(await reload_and_reconnect(), "重启好了")
        await asyncio.sleep(W(2))
        row2 = await spend_row()
        t2 = row2.get("today") or {}
        until2 = (row2.get("breaker") or {}).get("until") or 0
        check(t2.get("calls") == 1 and t2.get("fail", 0) == today.get("fail") and abs(float(until2) - float(brk)) < 2 and until2 > time.time(),
              "重启以后：今天认了几次、失败几次、熔断到几点都还在", (today, t2, brk, until2))
        it = await doctor()
        check((it.get("cost.learn") or {}).get("status") == "warn", "重启以后体检照样报「认图连续失败，先停一会儿」", it.get("cost.learn"))

        # ═════════ K6 面板重新认 → 解除熔断 ═════════
        print("\n[K6 模型好了：面板上点「重新认」（不看熔断）→ 认成了、熔断解除；名额只扣了认成的]")
        MODE["fail"] = False
        n_http = len(V)
        d = await run.action({"op": "redo", "id": (f6 or {}).get("id", "")})
        await asyncio.sleep(W(2.0))
        row = await spend_row()
        man = await spend_row("learn_manual")
        st = await run.state()
        check(d.get("status") == "ok" and len(V) == n_http + 1 and (man.get("today") or {}).get("calls") == 1,
              "面板「重新认」：熔断中也调了（管理员亲手点的），花费页「面板上点「重新认」」那一行 1 次", (d.get("data", {}).get("msg") if isinstance(d.get("data"), dict) else d, man.get("today")))
        check(not (row.get("breaker") or {}).get("until"), "认成了一次：熔断解除（不用干等 10 分钟）", row.get("breaker"))
        check((st.get("counts") or {}).get("quota_left") == 18, "名额：每天 20 张，只扣了认成的 2 次（失败的那几次都退了）→ 还剩 18", st.get("counts"))

        # ═════════ K7 存档：每天一份 .bak；写坏了从备份恢复 ═════════
        print("\n[K7 存档：每天一份 .bak；故意写坏 library.json 再重启 → 坏的改名 .broken 留着、从备份恢复、体检报出来]")
        await asyncio.sleep(W(7))  # 等这几次改动写盘（攒 5 秒写一次）
        baks = sorted((run.pdata / "backups").glob("library.bak-*.json"))
        day = time.strftime("%Y%m%d", time.gmtime(time.time() + 8 * 3600))
        check(any(p.name == f"library.bak-{day}.json" for p in baks), f"backups/ 下有今天那份 library.bak-{day[:4]}-{day[4:6]}-{day[6:]}.json", [p.name for p in baks])
        good = json.loads((run.pdata / "backups" / f"library.bak-{day}.json").read_text(encoding="utf-8")) if baks else {}
        run.stop()
        await qq.close()
        lib_file.write_text('{"schema": 2, "items": {坏了', encoding="utf-8")
        n0 = run.boots()
        run.start()
        await qq.connect()
        check(await run.wait_boot(n0, timeout=60), "写坏了 library.json 再重启：插件照样加载了")
        await asyncio.sleep(W(2))
        broken = list(run.pdata.glob("library.broken.*.json"))
        check(broken, "坏的那份改名成 library.broken.*.json 留着", [p.name for p in run.pdata.iterdir()])
        try:
            now_lib = json.loads(lib_file.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            now_lib = {"err": repr(e)}
        check(set((now_lib.get("items") or {})) == set((good.get("items") or {})) and good.get("items"),
              "从备份恢复了：library.json 又是好的，条目跟备份那份一样", (len(now_lib.get("items") or {}), len(good.get("items") or {})))
        it = await doctor()
        sl = it.get("store.library") or {}
        check(sl.get("status") == "warn" and "备份" in str(sl.get("title")) + str(sl.get("now")), "体检报出来：library.json 用了备份（坏的那份留着）", sl)
        check("已用备份恢复" in run.log_text(), "日志里写了一句「存档坏了，已用备份恢复」", [ln for ln in run.log_text().splitlines() if "存档" in ln][-3:])

        # ═════════ K8 没有能看图的模型 ═════════
        print("\n[K8 没有能看图的模型：体检报错误、面板顶上有提示]")
        check(await run.set_config({"learn": {"vision_provider_id": ""}}), "看图模型留空（对话模型不能看图），插件热重载完了")
        it = await doctor()
        mv = it.get("model.vision") or {}
        check(mv.get("status") == "error" and "没有能看图的模型" in str(mv.get("title")), "体检：没有能看图的模型 → 要处理（列出勾了图像能力的模型）", mv)
        alerts = (await run.state()).get("alerts") or []
        check(any(a.get("id") == "vision" for a in alerts), "面板顶上有「没有能看图的模型」的醒目提示", alerts)
        rows, txt = await run.command(qq, G1, AZHEN, "/表情包 体检")
        check("没有能看图的模型" in txt and not run.leaks(txt), "「/表情包 体检」里也报了（回复里没有号码、名字）", txt[:400])
    finally:
        run.stop()
        await qq.close()
        await llm.stop()


if __name__ == "__main__":
    B.run_main(flow, "e2e_cost")
