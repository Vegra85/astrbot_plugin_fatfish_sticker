#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""体检（sticker-10，批次 8；v0.3.0 照统一做法十.1 分四级）单测：python tests/test_checkup.py [插件目录 默认上一层]
不用装 AstrBot（core/checkup 是纯函数；插件那部分走 tests/astrbot_stub.py 的假包）。群号、QQ 号、名字都是编的（5 位以内）。
- 每条规则触发、不触发各一例；任何一项抛异常变成 skip，不影响别的项
- 十.1 的分级：AstrBot 的出厂设置、这一版 AstrBot 缺接口但有退路的、没另选看图模型、刚装上库是空的、已经自动让开的同类插件 → 提示（info）；
  用户自己改出来的、会多花钱 / 会重复的 → 建议（warn）；真不能用的 → 要处理（error）；全新安装（出厂设置 + 默认配置 + 能看图的对话模型）没有要处理 / 建议
- 要处理 / 建议的每一项都带 faq（q 在常见问题表里一字不差），提示、正常不带；peers = 认得的同类插件 / 装了的
- 每个 plugin: 引用在 _conf_schema.json 里真有、中文名一字不差；组里的高级项写「（先打开这一组的「显示高级项」）」，
  记哪些表情包那一组写「「还要调别的」选「记哪些表情包」」（常见问题表也一样）
- 流式：包装能装上 → 正常（说完再补一张）；装不上 / 「开着流式输出时也发」关着 → 要处理；有几份配置文件就每份都查
- 没有能看图的模型 → 要处理，列出勾了图像能力的模型；退到对话模型认图 → 提示；能发的 0 张又没导入过 → 提示
- 聊天里的体检（fishkit.check_chat）最多 6 条、要处理在前、不列提示、不用 emoji；输出里没有号码（fk.find_raw_ids 为空）、没有编的 4 位群号和名字
- 插件里：群主、群管理员在本群能看（只看全局项和本群的），普通群友（名片写着「群主」的也一样）收到固定的拒绝；
  同一个群 30 秒内只回一次（拒绝和结果分开算）；结果缓存 60 秒；开机日志只写要处理 / 建议 + 一行汇总；「/表情包 统计」第一行带体检那句话
"""

import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import checkup as C  # noqa: E402
from core import turnlog as T  # noqa: E402
from core.conf import ADVANCED, tier_of  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
fk = stub.load("fishkit")
PNAME = "astrbot_plugin_fatfish_sticker"
# 跟 main.py 导入时挂的一样（core/checkup 不 import fishkit：去哪改交给 fishkit 1.3.0 的位置表）
C.WHERE = lambda ref, schema=None, astrbot="": fk.where_text(ref, schema=schema, plugin=PNAME, name=C.NAME, astrbot=astrbot)
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:700]}"))


G1, G2 = "7001", "7002"
U1, U2, U3, U4 = "10001", "20002", "30003", "40004"
BOT = "99999"
NAMES = ("阿木", "小橙", "老王", "小李")
SCHEMA = json.loads((D / "_conf_schema.json").read_text(encoding="utf-8-sig"))
# 插件版本读 metadata.yaml（统一做法六.5：单测里不写死版本号）；「v0.2.0」→「0.2.0」（跟 main.VERSION 一样不带 v）
VER = re.search(r"^version:\s*v?(\S+)", (D / "metadata.yaml").read_text(encoding="utf-8"), re.M).group(1)
_EMOJI = re.compile("[" + chr(0x2600) + "-" + chr(0x27BF) + chr(0x1F000) + "-" + chr(0x1FAFF) + "]")


def astr_cfg(**kw):
    """一份 AstrBot 配置（照两版默认值写；kw 里「a__b」= a.b）"""
    c = {
        "provider_settings": {"streaming_response": False, "unsupported_streaming_strategy": "realtime_segmenting"},
        "provider_tts_settings": {"enable": False},
        "t2i": False,
        "platform_settings": {"forward_threshold": 1500, "unique_session": False},
        "admins_id": ["astrbot", U1],
        "timezone": "Asia/Shanghai",
    }
    for k, v in kw.items():
        cur = c
        parts = k.split("__")
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = v
    return c


def base(**kw):
    """一切正常的事实（全局查）：kw 盖上去（同名的整个换掉）"""
    f = {
        "plugin": "astrbot_plugin_fatfish_sticker", "name": C.NAME, "version": VER, "astrbot": "4.29.4", "at": 1000,
        "booting": False, "conf": stub.schema_config(), "schema": SCHEMA,
        "profiles": [("默认", astr_cfg())],
        "group": None,
        "platforms": {"qq": [{"connected": True, "n": 1}], "n": 1}, "heard": 30,
        "caps": caps(),
        "vision": {"ok": True, "id": "vis", "how": "插件配置", "chat_model": False, "missing": "", "image_ok": True, "image_models": ["vis"]},
        "spend": {"learn": {"calls": 3, "cap": 10, "fail": 0}, "learn_manual": {"calls": 0, "cap": 50, "fail": 0},
                  "breaker_until": 0, "breaker_hm": "", "streak": 0},
        "store": {"library": {"from": "ok", "health": "", "readonly": False, "ago": 30, "error": "", "files": 12, "files_max": 1000},
                  "state": {"from": "ok", "health": "", "readonly": False, "ago": 30, "error": ""}},
        "tz": {"label": "Asia/Shanghai", "doctor": ""},
        "yields": [], "family": {"seememe": True, "aiguard": True},
        "counts": {"ok": 5, "wait": 1, "weak": 0, "ban": 0, "pending": 0, "total": 9, "src": {"import": 0, "take": 0}},
        "pending_max": 50,
        "turns": {"turns": 0},
    }
    f.update(kw)
    return f


def caps(**kw):
    c = {"temp_part": True, "after_message_sent": True, "on_agent_done": True, "on_waiting_llm_request": True, "run_end_reason": False,
         "web": True, "qq_sticker": {"sticker": True, "why": ""}, "send_wrap": {"ok": True, "why": ""}, "stream_wrap": {"ok": True, "why": ""},
         "api": {"get_msg": {"ok": 1, "fail": 0}, "delete_msg": {"ok": 1, "fail": 0}}}
    c.update(kw)
    return c


def conf(**groups):
    """schema 默认值上改几项：conf(serve={"streaming": False})"""
    return stub.schema_config(groups)


def group(**kw):
    g = {"show": "群#abcd", "key": "g:abcdefghijkl", "serve_on": True, "collect_on": True, "cfg": astr_cfg(), "session": {"ok": True, "why": "", "how": "config"}}
    g.update(kw)
    return g


def run(f):
    return C.run_all(f)


def it(rep, iid):
    return next((x for x in rep["items"] if x["id"] == iid), None)


def st(rep, iid):
    x = it(rep, iid)
    return x["status"] if x else None


ALL = []  # 跑过的每一份报告（最后统一对 plugin: 引用、打码）


def R(f):
    rep = run(f)
    ALL.append(rep)
    return rep


# ═════════════════════════════════════════════════════════════════════════
print("[1 一切正常：没有要处理、建议、提示；查不了的只有不在群里查的会话设置]")
ok = R(base())
bad = [(x["id"], x["status"]) for x in ok["items"] if x["status"] in ("error", "warn", "info")]
check(not bad, "全过：没有要处理 / 建议 / 提示", bad)
skips = sorted(x["id"] for x in ok["items"] if x["status"] == "skip")
check(skips == ["core.session"], "查不了的只有会话设置（不在群里查）", skips)
check(not [x for x in ok["items"] if x["id"] in ("cap.steering", "cap.web_search", "cap.decision")],
      "v0.3.0：去掉了「追加输入」「网页搜索」「决策模型」三行（本插件根本不用，只写着「不用」占行）")
check("只用来不在报错的那条后面补图" in it(ok, "cap.errors")["why"] and "4.29.4" in it(ok, "cap.errors")["now"], "报错识别：写「只用来不在报错的那条后面补图」、这一版走哪一路", it(ok, "cap.errors"))
check("4.30" in it(R(base(caps=caps(run_end_reason=True))), "cap.errors")["now"], "4.30（有 run_end_reason）：写看 run_end_reason 那一路")
check(set(ok) >= {"plugin", "name", "version", "astrbot", "at", "summary", "items", "peers"} and set(ok["summary"]) == {"error", "warn", "info", "ok", "skip"},
      "结构照三.2：plugin / name / version / astrbot / at / summary / items", list(ok))
x0 = ok["items"][0]
check(set(x0) >= {"id", "group", "status", "title", "now", "why", "fix", "where", "ref", "scope"} and all(x["scope"] == "global" for x in ok["items"]),
      "每一项：id / group / status / title / now / why / fix / where / ref / scope（全局查的都是 global）", x0)
check(C.STATUS == ("error", "warn", "info", "ok", "skip") == fk.CHECK_LEVELS and all(x["status"] in C.STATUS for x in ok["items"])
      and C.STATUS_NAME == fk.CHECK_NAMES, "status 只有五种（要处理 / 建议 / 提示 / 正常 / 查不了），跟 fishkit 1.2.0 一样")
check(ok["peers"]["known"] == [e["label"] for e in __import__("core.yields", fromlist=["x"]).PLUGINS] and ok["peers"]["installed"] == [],
      "peers：认得的同类插件（core/yields 的表）、现在装了的（一个没装）", ok["peers"])

print("\n[2 每条规则：触发 / 不触发]")
# 版本
check(st(ok, "core.version") == "ok" and "测过" in it(ok, "core.version")["now"], "版本 4.29.4：正常（测过）")
check(st(R(base(astrbot="4.30.0-beta.2")), "core.version") == "ok", "4.30.0-beta.2（规整成 4.30.0b2）：正常")
r = R(base(astrbot="4.29.2"))
check(st(r, "core.version") == "info" and "没有决策模型" in it(r, "core.version")["now"], "4.29.2：提示「没测过」（不是用户配错的），另写这一版没有决策模型", it(r, "core.version"))
check(st(R(base(astrbot="4.31.0")), "core.version") == "info" and st(R(base(astrbot="")), "core.version") == "skip", "没测过的新版本：提示；读不到版本：查不了")
# 平台
check(st(ok, "core.platform") == "ok", "QQ 连着：正常")
r = R(base(platforms={"qq": [], "n": 1}))
check(st(r, "core.platform") == "error" and "aiocqhttp" in it(r, "core.platform")["title"], "没有 aiocqhttp：错误", it(r, "core.platform"))
check(st(R(base(platforms={"qq": [{"connected": False, "n": 0}], "n": 1}, heard=None)), "core.platform") == "warn", "接了 QQ、没连上（也没收到过群消息）：警告")
check(st(R(base(platforms={"qq": [{"connected": False, "n": 0}], "n": 1}, heard=60)), "core.platform") == "ok", "连接表是空的、但刚收到过群消息：正常")
check(st(R(base(platforms={"qq": [{"connected": None, "n": 0}], "n": 1}, heard=None)), "core.platform") == "skip", "看不出连没连上：查不了")
check(st(R(base(booting=True)), "core.platform") == "skip" and st(R(base(booting=True)), "model.vision") == "skip",
      "开机中（平台、模型还没加载）：平台、看图模型先查不了（不报假的错误）")
# 总开关、群名单、会话设置
r = R(base(conf=conf(basic={"enabled": False})))
check(st(ok, "core.enabled") == "ok" and st(r, "core.enabled") == "warn", "「开启」：开着正常，关着建议（用户自己关的）")
r = R(base(group=group(serve_on=False)))
x = it(r, "core.groups.here")
check(x and x["status"] == "warn" and x["scope"] == "group:群#abcd", "这个群不在发的名单里：建议（本群那一项）", x)
check(st(R(base(group=group(collect_on=False))), "core.groups.here") == "info", "这个群只发不收：提示")
check(st(R(base(group=group())), "core.groups.here") == "ok", "这个群收、发都开着：正常")
r = R(base(group=group(session={"ok": False, "why": "这个会话关了 AI", "how": "provider_settings.enable"})))
check(st(r, "core.session") == "info" and it(r, "core.session")["title"] == "这个群的会话设置关了东西" and "关了 AI" in it(r, "core.session")["now"],
      "4.30 会话覆盖关了 AI / 插件：提示（在群里发时按本群查）", it(r, "core.session"))
check(st(R(base(group=group())), "core.session") == "ok", "会话设置没关东西：正常")
# 能力
r = R(base(caps=caps(temp_part=False)))
check(st(ok, "cap.temp_part") == "ok" and st(r, "cap.temp_part") == "error", "本轮临时段：有 → 正常；没有 → 要处理（一轮都不挑图：真不能用）")
check(st(R(base(caps=caps(qq_sticker={"sticker": False, "why": "x"}))), "cap.send_wrap") == "info", "表情包组件建不出来：提示（这一版 AstrBot 的事，有退路：发普通大图）")
check(st(R(base(caps=caps(send_wrap={"ok": False, "why": "QQ 适配器不是核对过的那种"}))), "cap.send_wrap") == "info", "send 包不上：提示")
r = R(base(conf=conf(serve={"qq_sticker": False})))
check(st(ok, "cap.send_wrap") == "ok" and st(r, "cap.send_wrap") == "ok" and "关着" in it(r, "cap.send_wrap")["now"], "表情包样式：能 → 正常；自己关了 → 正常（写「关着」）")
check(st(ok, "cap.stream_wrap") == "ok" and st(R(base(caps=caps(stream_wrap={"ok": False, "why": "x"}))), "cap.stream_wrap") == "info"
      and st(R(base(caps=caps(stream_wrap={"ok": None, "why": ""}))), "cap.stream_wrap") == "skip",
      "send_streaming 包装：包得上正常 / 包不上提示（开着流式时那一项另报要处理）/ 看不出查不了")
check(st(ok, "cap.after_sent") == "ok" and st(R(base(caps=caps(after_message_sent=False))), "cap.after_sent") == "info", "after_message_sent：有正常，没有提示")
check(st(ok, "cap.agent_done") == "ok" and st(R(base(caps=caps(on_agent_done=False))), "cap.agent_done") == "info", "on_agent_done：有正常，没有提示")
check(st(ok, "cap.waiting") == "ok" and st(R(base(caps=caps(on_waiting_llm_request=False))), "cap.waiting") == "info", "认插件请求：有正常，没有提示")
for nm in ("get_msg", "delete_msg"):
    a = caps(api={nm: {"ok": 0, "fail": 3}})
    check(st(ok, f"cap.{nm}") == "ok" and st(R(base(caps=a)), f"cap.{nm}") == "info" and st(R(base(caps=caps(api={}))), f"cap.{nm}") == "skip",
          f"{nm}：调通过 → 正常；调了都没成 → 提示（有退路 / QQ 本来就常不让撤）；还没用过 → 查不了")
check(st(ok, "cap.web") == "ok" and st(R(base(caps=caps(web=False))), "cap.web") == "info", "面板接口：有正常，没有提示")
# 看图模型
r = R(base(vision={"ok": False, "id": "", "how": "没配看图模型和图片转述模型，也拿不到对话模型", "chat_model": False, "missing": "",
                   "image_ok": None, "image_models": ["qwen-vl", "glm-4v"]}))
x = it(r, "model.vision")
check(x["status"] == "error" and "qwen-vl" in x["now"] and "glm-4v" in x["now"], "没有能看图的模型：要处理，并列出勾了图像能力的模型", x)
r2 = R(base(vision={"ok": False, "id": "", "how": "认不了", "image_models": []}))
check(st(r2, "model.vision") == "error" and "一个都没有" in it(r2, "model.vision")["now"], "一个能看图的都没有：照样说「一个都没有」")
r = R(base(vision={"ok": True, "id": "chat1", "how": "对话模型（建议另选便宜、不开思考的）", "chat_model": True, "missing": "", "image_ok": None, "image_models": ["chat1"]}))
x = it(r, "model.vision")
check(x["status"] == "info" and "在用对话模型认图，每天最多 5 张" in x["why"] and "便宜" in x["why"],
      "退到对话模型认图（没另选看图模型）：提示「在用对话模型认图，每天最多 5 张」（十.1：全新安装不亮状态条）", x)
r = R(base(vision={"ok": True, "id": "chat1", "how": "对话模型", "chat_model": True, "missing": "old-vis", "image_ok": None, "image_models": ["chat1"]}))
check(st(r, "model.vision") == "warn" and "old-vis" in it(r, "model.vision")["why"] and it(r, "model.vision")["title"] == "配置里选的看图模型找不到了",
      "配置里选的找不到了、退到对话模型：建议（用户选的没了，算最重的那条）", it(r, "model.vision"))
check(C.CHAT_DAILY == stub.load("modules.learn_mod").CHAT_DAILY, "（「每天最多 5 张」跟 learn_mod 的 CHAT_DAILY 是同一个数）")
# 「这一阵」（十一.4）：有临时设置时出一条提示（只写个数）；没有不出这一项（全新安装的体检不变）
r = R(base(holds={"n": 2}))
check(st(r, "own.holds") == "info" and "临时 2 条" in it(r, "own.holds")["now"] and it(r, "own.holds")["ref"] == "panel:"
      and it(ok, "own.holds") is None and it(R(base(holds={"n": 0})), "own.holds") is None,
      "这一阵有临时设置：提示（到点自己恢复；面板「这一阵」里能撤销）；没有：不出这一项", it(r, "own.holds"))
r = R(base(vision={"ok": True, "id": "cap1", "how": "AstrBot 图片转述模型", "chat_model": False, "missing": "old-vis", "image_ok": True, "image_models": ["cap1"]}))
check(st(r, "model.vision") == "warn" and "old-vis" in it(r, "model.vision")["why"], "配置里选的 ID 不存在了（退到了下一路）：建议", it(r, "model.vision"))
check(st(R(base(vision=dict(base()["vision"], image_ok=False))), "model.vision") == "warn", "选的模型能力里没勾图像：建议")
check(st(ok, "model.vision") == "ok" and "插件配置" in it(ok, "model.vision")["now"], "看图模型正常：写走的哪一路")
# 花费
r = R(base(spend=dict(base()["spend"], breaker_until=5000, breaker_hm="13:40", streak=5)))
check(st(ok, "cost.learn") == "ok" and st(r, "cost.learn") == "warn" and "13:40" in it(r, "cost.learn")["now"]
      and it(r, "cost.learn")["title"] == "认图连续失败，先停一会儿" and it(r, "cost.learn")["short"] == "看日志里认图为什么没成",
      "今天认图 次数 / 上限：正常；连续失败先停着：建议（写到几点；不写「熔断」）", it(r, "cost.learn"))
check("今天认图 3 / 10 次" in it(ok, "cost.learn")["now"] and "面板重新认 0 / 50 次" in it(ok, "cost.learn")["now"], "learn 和 learn_manual 都写出次数 / 上限", it(ok, "cost.learn")["now"])
check(st(R(base(conf=conf(learn={"daily": 0}), family={"seememe": False, "aiguard": True})), "cost.learn") == "warn"
      and st(R(base(conf=conf(learn={"daily": 0}))), "cost.learn") == "ok", "每天认 0 张、没装看图懂梗：建议；装了看图懂梗：正常")
# 存档
lib0 = base()["store"]["library"]
for frm, ro, err, want in (("unreadable", True, "", "error"), ("ok", False, "写盘出错：OSError", "error"), ("broken", False, "", "warn"),
                           ("backup:library.bak-2026-11-26.json", False, "", "warn")):
    r = R(base(store={"library": dict(lib0, **{"from": frm, "readonly": ro, "error": err}), "state": base()["store"]["state"]}))
    check(st(r, "store.library") == want, f"library.json：{frm}{'（只读）' if ro else ''}{'（' + err + '）' if err else ''} → {want}", it(r, "store.library"))
check(st(ok, "store.library") == "ok" and "原图 12 / 1000 张" in it(ok, "store.library")["now"] and "最近一次写盘" in it(ok, "store.library")["now"],
      "library.json 正常：写最近一次写盘的时间、原图几张 / 1000", it(ok, "store.library")["now"])
r = R(base(store={"library": lib0, "state": {"from": "unreadable", "health": "存档读不了", "readonly": True, "ago": None, "error": ""}}))
check(st(ok, "store.state") == "ok" and st(r, "store.state") == "error", "state.json：正常 / 读不了（只读）→ 错误")
# 时区
check(st(ok, "core.tz") == "ok" and st(R(base(tz={"label": "北京时间", "doctor": "时区「Mars/Base」认不出", "name": "Mars/Base"})), "core.tz") == "warn",
      "时区：Clock.doctor 没话说正常，有话说建议")
r = R(base(tz={"label": "北京时间", "doctor": "时区「Asia/Shanghai」本插件按北京时间算；AstrBot 自己读不了它（没装 tzdata）", "name": "Asia/Shanghai"}))
check(st(r, "core.tz") == "info" and "按北京时间算" in it(r, "core.tz")["title"],
      "时区是北京时间那几个、只是机器上没装时区数据：提示（按北京时间算，结果一样；Windows 上新装就是这样）", it(r, "core.tz"))
# AstrBot 设置：流式
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))]))
x = it(r, "astr.streaming")
check(x["status"] == "ok" and "开着流式：说完再单独补一张" in x["now"], "流式开着、包装能装上：正常「开着流式：说完再单独补一张」", x)
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))], caps=caps(stream_wrap={"ok": False, "why": "设不上"})))
x = it(r, "astr.streaming")
check(x["status"] == "error" and "这一轮不发图" in x["now"], "流式开着、包装装不上：要处理「这一轮不发图」", x)
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))], conf=conf(serve={"streaming": False})))
check(st(r, "astr.streaming") == "error" and "开着流式输出时也发" in it(r, "astr.streaming")["now"], "流式开着、「开着流式输出时也发」关着：要处理")
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True, provider_settings__unsupported_streaming_strategy="turn_off"))]))
check(st(ok, "astr.streaming") == "ok" and st(r, "astr.streaming") == "ok" and it(r, "astr.streaming")["now"] == "关着",
      "流式关着 / 「不支持流式的平台」选了关闭流式：正常（关着）")
r = R(base(profiles=[("默认", astr_cfg()), ("测试群专用", astr_cfg(provider_settings__streaming_response=True))], caps=caps(stream_wrap={"ok": False, "why": ""})))
xs = sorted((x for x in r["items"] if x["id"].startswith("astr.streaming")), key=lambda x: x["id"])
check([x["status"] for x in xs] == ["ok", "error"] and "配置文件「测试群专用」" in xs[1]["title"],
      "有几份配置文件就每份都查：第二份开着流式 → 那一份要处理（报告按级别排好：要处理在前）", [(x["id"], x["title"]) for x in xs])
# 群里：这个群会不会走流式
r = R(base(group=group(cfg=astr_cfg(provider_settings__streaming_response=True)), caps=caps(stream_wrap={"ok": False, "why": ""})))
x = it(r, "own.stream_here")
check(x and x["status"] == "error" and x["scope"] == "group:群#abcd" and x["title"] == "这个群会走流式", "群里查：这个群会走流式、包装装不上 → 本群那一项错误", x)
check(st(R(base(group=group())), "own.stream_here") == "ok" and it(ok, "own.stream_here") is None, "这个群不走流式：正常；全局查的时候没有这一项")
# TTS / 文转图 / 合并转发
for key, kw, iid in (("TTS", {"provider_tts_settings__enable": True}, "astr.tts"), ("文转图", {"t2i": True}, "astr.t2i"),
                     ("合并转发", {"platform_settings__forward_threshold": 800}, "astr.forward")):
    on = base(profiles=[("默认", astr_cfg(**kw))])
    r_sep = R(on)
    r_mix = R(dict(on, conf=conf(serve={"qq_sticker": False})))
    check(st(r_sep, iid) == "ok" and "不受影响" in it(r_sep, iid)["now"] and st(r_mix, iid) == "warn",
          f"{key}开着：表情包单独发（表情包样式那一路）→ 正常「不受影响」；表情包夹在字里 → 警告", (it(r_sep, iid), it(r_mix, iid)))
check(st(R(base(profiles=[("默认", astr_cfg(platform_settings__forward_threshold=0))])), "astr.forward") == "ok", "合并转发阈值 0（关着）：正常")
check(st(R(base(caps=caps(after_message_sent=False), profiles=[("默认", astr_cfg(t2i=True))])), "astr.t2i") == "warn", "没有 after_message_sent（图夹在字里）+ 文转图：警告")
# 隔离会话、管理员 ID
r = R(base(profiles=[("默认", astr_cfg(platform_settings__unique_session=True))]))
x = it(r, "astr.unique_session")
check(x["status"] == "info" and x["title"] == "「隔离对话」开着" and st(ok, "astr.unique_session") == "ok",
      "隔离对话开着：提示（info，标题不再带「提示：」）；关着：正常", x)
r = R(base(profiles=[("默认", astr_cfg(admins_id=["astrbot"]))]))
x = it(r, "astr.admins")
check(x["status"] == "info" and "禁" in x["why"] and "待审" in x["why"] and U1 not in json.dumps(it(ok, "astr.admins"), ensure_ascii=False),
      "admins_id 里没有数字 QQ（AstrBot 的出厂设置）：提示（禁、收、待审要用到它）；有的时候只写几个，不写号码", x)
# 让路、兄弟插件
r = R(base(yields=["meme_manager", "sticker_sense"]))
check(st(r, "peer.meme_manager") == "info" and "表情包管理器" in it(r, "peer.meme_manager")["title"] and it(r, "peer.meme_manager")["where"],
      "同装表情包管理器、「别的插件这一条也发图时」是默认的「只发别的插件那张」：提示（已经自动让开了；写去哪关）", it(r, "peer.meme_manager"))
check(r["peers"]["installed"] == ["表情包管理器（meme_manager）", "表情感知（sticker_sense）"] and len(r["peers"]["known"]) == 11,
      "peers：认得 11 个，装了的两个按表里的顺序列", r["peers"])
rb = R(base(yields=["meme_manager"], conf=conf(serve={"yield_images": "both"})))
check(st(rb, "peer.meme_manager") == "warn" and "只发别的插件那张" in it(rb, "peer.meme_manager")["fix"] and "别的插件这一条也发图时" in it(rb, "peer.meme_manager")["where"],
      "选了「两张都发」：建议（一条回复可能跟两张；写去哪改回来）", it(rb, "peer.meme_manager"))
check(st(R(base(yields=["stealer"])), "peer.stealer") == "warn", "表情包小偷（它自己补发，我们看不到、让不开）：建议")
check(st(R(base(yields=["group_chat_plus"])), "peer.group_chat_plus") == "warn"
      and st(R(base(yields=["group_chat_plus"], conf=conf(serve={"plugin_turns": True}))), "peer.group_chat_plus") == "info",
      "群聊增强（接管了回话）：「别的插件让模型回话时也挑图」关着 → 建议（它接管的回复一张都不配）；开着 → 提示")
check(st(r, "peer.sticker_sense") == "info" and not [x for x in ok["items"] if x["id"].startswith("peer.") and x["id"] not in ("peer.seememe", "peer.aiguard")],
      "不用让的（表情感知）：提示；什么都没装：不列（十.1：只列检测到装了的）")
r = R(base(family={"seememe": False, "aiguard": False}))
check(st(ok, "peer.seememe") == "ok" and it(r, "peer.seememe") is None and st(ok, "peer.aiguard") == "ok" and it(r, "peer.aiguard") is None,
      "看图懂梗、认 AI：装了正常，没装不列")
check(st(R(base(conf=conf(learn={"use_seememe": False}))), "peer.seememe") == "warn", "装了看图懂梗、自己关了「先用它认过的」：建议（会多花钱，是用户改的）")
check(st(R(base(conf=conf(collect={"skip_ai": False}))), "peer.aiguard") == "info", "装了认 AI、没用它：提示")
# 本插件
r = R(base(counts=dict(base()["counts"], ok=0, wait=3, total=3)))
x = it(r, "own.library")
check(x["status"] == "info" and "没导入过" in x["now"] and "导入" in x["fix"], "能发的 0 张、又没导入过：提示（刚装上本来就是空的），引导去导入", x)
r = R(base(counts=dict(base()["counts"], ok=0, src={"import": 4, "take": 0})))
check(st(r, "own.library") == "warn" and "导入过 4 张" in it(r, "own.library")["now"] and st(ok, "own.library") == "ok", "导入过但一张都不能发：建议（写导入过几张）；有能发的：正常")
r = R(base(counts=dict(base()["counts"], pending=50)))
check(st(r, "own.pending") == "warn" and st(R(base(counts=dict(base()["counts"], pending=49))), "own.pending") == "ok", "待审满 50 张：建议；49 张：正常")
tl = T.TurnLog(clock=lambda: 1000.0)
for code in ("nomatch", "nomatch", "rate", "sent"):
    tl.note("g:abcdefghijkl", "群#abcd", code)
r = R(base(group=group(), turns=tl.summary("g:abcdefghijkl")))
x = it(r, "own.turns")
check(x["status"] == "ok" and x["scope"] == "group:群#abcd" and "最近 4 轮" in x["now"] and "对不上 2 轮" in x["now"], "最近 20 轮「为什么没发」的汇总（本群）", x)
check(st(ok, "own.turns") == "ok" and "还没有记录" in it(ok, "own.turns")["now"], "还没有记录：正常（重启清空）")

print("\n[3 任何一项抛异常：变成 skip「这一项查不了：原因」，不影响别的项]")


def chk_boom(f):
    raise ValueError("坏了")


r = C.run_all(base(), checks=(chk_boom, C.chk_enabled))
check(st(r, "x.boom") == "skip" and "这一项查不了" in it(r, "x.boom")["now"] and st(r, "core.enabled") == "ok" and r["items"][-1]["id"] == "x.boom",
      "一项抛异常 → skip（排在最后：查不了），后面那项照跑", r["items"])
r = R(base(vision=C.Err("选模型出错（RuntimeError）"), counts=C.Err("读库出错"), profiles=C.Err("读不到 AstrBot 的配置")))
check(st(r, "x.vision") == "skip" and "选模型出错" in it(r, "x.vision")["now"] and st(r, "x.library") == "skip" and st(r, "x.streaming") == "skip",
      "事实读不出来（Err）：用到它的那几项 skip，原因写进「现在」", [(x["id"], x["now"]) for x in r["items"] if x["status"] == "skip"][:8])
check(st(r, "core.enabled") == "ok" and st(r, "cap.temp_part") == "ok", "别的项照常")
r = C.run_all({"conf": "坏了", "profiles": [("默认", "也坏了")], "caps": "x"})
check(isinstance(r["items"], list) and len(r["items"]) >= 28 and all(x["status"] in C.STATUS for x in r["items"]) and "peers" not in r,
      "事实全是坏的：照样出一份报告，不抛异常（同类插件表读不出就不写 peers）", len(r["items"]))

print("\n[4 去哪改（统一做法十一.1）：ref 都认得出、where 就是 fishkit 位置表拼的那句；plugin: 在 schema 里真有、中文名一字不差；没有老叫法]")
seen = {}
for rep in ALL:
    for x in rep["items"]:
        for ref in x.get("refs") or ([x["ref"]] if x.get("ref") else []):
            seen.setdefault(ref, x)
for row in C.faq_rows(SCHEMA):
    for fx in row["fix"]:
        seen.setdefault(fx["ref"], {"where": fx["where"], "id": "faq." + row["id"], "name": fx["name"]})
prefs = sorted(r for r in seen if r.startswith("plugin:"))
check(len(prefs) >= 20, f"体检项和常见问题表里一共指了 {len(prefs)} 个本插件的配置项", prefs)
bad = []
for ref in prefs:
    key = ref[7:]
    g, _, k = key.partition(".")
    desc = (SCHEMA.get(g) or {}).get("items", {}).get(k, {}).get("description") if k else (SCHEMA.get(g) or {}).get("description")
    w = fk.where_text(ref, schema=SCHEMA, plugin=PNAME, name=C.NAME)
    if not desc:
        bad.append((ref, "schema 里没有"))
    elif f"「{desc}」" not in w or not w.startswith("插件卡片上的齿轮 →"):
        bad.append((ref, "中文名对不上 / 不是「插件卡片上的齿轮 →」开头", w))
    elif key.startswith("collect.") and not w.startswith("插件卡片上的齿轮 →「还要调别的」选「记哪些表情包」→「"):
        bad.append((ref, "记哪些表情包那一组要写「还要调别的」选「记哪些表情包」", w))
    elif not key.startswith("collect.") and (tier_of(key) == ADVANCED) != w.endswith(C.ADV):
        bad.append((ref, "组里的高级项要写「（先打开这一组的「显示高级项」）」（常用项不写）", w))
check(not bad, "每个 plugin: 引用都在 schema 里、中文名一字不差；高级项都写了怎么打开（组里的开关 / 「还要调别的」下拉框）", bad)
kinds = {r.split(":", 1)[0] for r in seen}
check(kinds <= {"plugin", "astrbot", "card", "panel", "peer", "outside"}, "ref 只用 fishkit 认得的那几种（plugin / astrbot / card / panel / peer / outside）", kinds)
arefs = sorted(r for r in seen if r.startswith("astrbot:"))
unknown = [r for r in arefs if r[8:] not in fk.ASTR_WHERE and r[8:] not in fk.ASTR_ALIAS]
check(arefs and not unknown, f"astrbot: 引用（{len(arefs)} 个）都在 fishkit 的 AstrBot 位置表里（两版 WebUI 上真有的叫法）", unknown)
mism = []
for rep in ALL:
    for x in rep["items"]:
        rs = x.get("refs") or ([x["ref"]] if x.get("ref") else [])
        want = fk.where_text(x["ref"], schema=SCHEMA, plugin=PNAME, name=C.NAME, astrbot=rep["astrbot"]) if x.get("ref") else ""
        if rs and x.get("where") and not x["where"].startswith(want) and x["where"] != C.STORE_WHERE and not x["id"].startswith("peer."):
            mism.append((x["id"], x["where"], want))
check(not mism, "体检项写的「去哪改」就是 fishkit 位置表按这一版 AstrBot 拼出来的那句（存档那几项写数据目录、同类插件那几项另带它那边的项名）", mism[:4])
OLD = ("本插件配置", "AstrBot 配置 →", "其他配置", "系统配置", "会话管理", "AstrBot 面板", "重启插件", "点「停用」", "打开页面", "AI → 模型 →")
oldw = sorted({(x["id"], o) for rep in ALL for x in rep["items"] for o in OLD for f_ in ("where", "fix", "now", "why") if o in str(x.get(f_) or "")})
check(not oldw, "体检的 where / fix / now / why 里没有 WebUI 上没有的老叫法", oldw[:6])
check(fk.where_text("plugin:basic.enabled", schema=SCHEMA, plugin=PNAME, name=C.NAME)
      == "插件卡片上的齿轮 →「总开关」→「开启 鱼力max · 表情包懂你」（先打开这一组的「显示高级项」）"
      and fk.where_text("plugin:learn.daily", schema=SCHEMA, plugin=PNAME, name=C.NAME) == "插件卡片上的齿轮 →「学表情包」→「每天最多认几张（调看图模型的）」"
      and fk.where_text("plugin:collect.min_people", schema=SCHEMA, plugin=PNAME, name=C.NAME)
      == "插件卡片上的齿轮 →「还要调别的」选「记哪些表情包」→「几个不同的真人用过才认」",
      "写法（十一.1）：「插件卡片上的齿轮 →「学表情包」→「中文名」」，组里的高级项后面加「（先打开这一组的「显示高级项」）」；"
      "记哪些表情包那一组写「「还要调别的」选「记哪些表情包」」（分组名照 schema 的 description：v0.3.0 起分组名后面不再带一串括号）")
x = it(R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))], conf=conf(serve={"streaming": False}))), "astr.streaming")
check(x["where"].startswith("插件卡片上的齿轮 →「发表情包」→「开着流式输出时也发") and x["where"].endswith("；配置文件 → AI → 通用设置 → 消息处理 →「流式输出」")
      and x["ref"] == "plugin:serve.streaming" and x["fix"].startswith("打开「开着流式输出时也发」"),
      "流式那一条：ref 指要改的那一项（我们这边，面板就地打开）；去哪改先写我们这边、再写 AstrBot 那边，跟「改：」的顺序一样（排查表 14）", x)
x = it(R(base(tz={"label": "北京时间", "doctor": "时区「Mars/Base」认不出", "name": "Mars/Base"})), "core.tz")
check(x["where"] == "系统设置（左侧栏最底下）→ 常规 → 基础运行 →「时区」" and "安装 Pip 库" in x["fix"],
      "时区：指 AstrBot 的「系统设置」（不在「配置文件」里）；装 tzdata 写在哪装（数据与日志 → 日志 → 安装 Pip 库）", x)
x = it(R(base(caps=caps(temp_part=False))), "cap.temp_part")
check(x["ref"] == "astrbot:update" and x["where"] == "右上角「⋮ 选项」→「更新 AstrBot」", "要换 AstrBot 版本的：去哪改写「更新 AstrBot」在哪（以前写「AstrBot 本体」）", x)
for frm, ref in (("unreadable", "card:reload"), ("broken", C.DATA_REF)):
    x = it(R(base(store={"library": dict(base()["store"]["library"], **{"from": frm, "readonly": frm == "unreadable"}), "state": base()["store"]["state"]})),
           "store.library")
    check(x["ref"] == ref and x["where"] == C.STORE_WHERE and "data/plugin_data/astrbot_plugin_fatfish_sticker/" in x["where"]
          and ("卡片底部的刷新图标（重载插件）" in x["fix"] if frm == "unreadable" else ".broken" in x["fix"]),
          f"存档 {frm}：去哪改写数据目录的路径（桌面版、Docker 各在哪）；读不了的写「重载插件」在卡片上哪儿（以前写「重启插件」、没路径）", x)
x = it(R(base(caps=caps(api={"get_msg": {"ok": 0, "fail": 2}}))), "cap.get_msg")
check(x["ref"].startswith("outside:") and x["where"].startswith("在 WebUI 外面："), "协议端调不通：去哪改写「在 WebUI 外面：协议端」（以前指 AstrBot 的「机器人」页，指错了）", x)
r = R(base(group=group(session={"ok": False, "why": "这个会话关了 AI", "how": "session_service_config"})))
check(it(r, "core.session")["ref"] == "astrbot:session.llm" and "4.29：" not in it(r, "core.session")["where"],
      "会话设置关了 AI：ref 指那个会话的 AI 开关（体检只写这一版 AstrBot 的点法）", it(r, "core.session"))
r = R(base(group=group(session={"ok": False, "why": "这个会话不在 AstrBot 的白名单里", "how": "whitelist"})))
check(it(r, "core.session")["ref"] == "astrbot:platform_settings.id_whitelist", "白名单挡住的：指「白名单」，不指会话设置（排查表 27）", it(r, "core.session"))
rb2 = R(base(yields=["meme_manager"], conf=conf(serve={"yield_images": "both"})))
check(it(rb2, "peer.meme_manager")["ref"] == "plugin:serve.yield_images" and st(R(base(yields=["meme_manager"])), "peer.meme_manager") == "info"
      and it(R(base(yields=["meme_manager"])), "peer.meme_manager")["ref"] == "peer:astrbot_plugin_meme_manager",
      "同类插件：要改我们这边的 → ref 指我们那一项（面板就地改）；自动让开了的 → ref 指它的配置弹窗（peer:目录名）", it(rb2, "peer.meme_manager"))
faq = C.faq_rows(SCHEMA)
check(4 <= len(faq) <= 8 and faq[0]["symptom"].startswith("装了没反应") and faq[-1]["id"] == "other" and "/表情包 体检" in faq[-1]["look"]
      and all(set(r) == {"id", "symptom", "look", "a", "fix"} and r["a"] for r in faq),
      "「哪里不对」表：症状 → 先看什么 → 改哪项（4～8 行，第一行「装了没反应」，最后一行指向体检；README「常见问题」也是这张）", [r["symptom"] for r in faq])
check(any("/表情包 试" in r["look"] for r in faq) and any("/表情包 体检" in r["look"] for r in faq), "「哪里不对」表里指了「/表情包 试」和「/表情包 体检」")

print("\n[5 聊天里的体检（fishkit.check_chat）：只列要处理 / 建议、最多 6 条、要处理在前、不用 emoji；开机日志只写问题行 + 一行汇总；常见问题]")
many = base(caps=caps(temp_part=False, after_message_sent=False, on_agent_done=False, web=False),
            vision={"ok": False, "id": "", "how": "认不了", "image_models": ["qwen-vl"]},
            counts=dict(base()["counts"], ok=0, src={"import": 2, "take": 0}), conf=conf(basic={"enabled": False}, serve={"yield_images": "both"}),
            yields=["meme_manager", "stealer", "group_chat_plus"], store={"library": dict(base()["store"]["library"], **{"from": "broken"}),
                                                                         "state": base()["store"]["state"]},
            profiles=[("默认", astr_cfg(admins_id=["astrbot"], platform_settings__unique_session=True))])
r = R(many)


def chat(rep, items=None, **kw):
    return fk.check_chat(dict(rep, items=C.dedupe(rep["items"] if items is None else items)), **kw)


txt = chat(r)
heads = [ln for ln in txt.split("\n") if ln.startswith("【")]
check(len(heads) == C.CHAT_MAX == fk.CHECK_CHAT_MAX == 6 and heads[0].startswith("【要处理】") and heads[1].startswith("【要处理】"), "最多列 6 条，要处理排在前面", heads)
rank = {"要处理": 0, "建议": 1}
tags = [rank[h[1:h.index("】")]] for h in heads]
check(tags == sorted(tags) and not [h for h in heads if h.startswith("【提示】")], "（要处理都在建议前面；提示不列）", heads)
info_n = r["summary"]["info"]
check(info_n >= 2 and f"另有 {info_n} 条提示" in txt and "面板「体检明细」" in txt, "提示、正常只数个数：「另有 N 条提示、N 项正常（面板「体检明细」里看）」", txt[-160:])
check("还有 " in txt and txt.rstrip().endswith("只读，没改任何设置。"), "多的写「还有 N 条」；末行「只读，没改任何设置。」", txt[-200:])
check(not _EMOJI.search(txt), "不用 emoji", _EMOJI.findall(txt))
check(txt.split("\n")[0].startswith(f"{C.NAME} v{VER} 体检（AstrBot 4.29.4）：有 ") and "件事要处理" in txt.split("\n")[0],
      "第一行：名字 版本 体检（AstrBot 版本）：有 N 件事要处理、N 条建议", txt.split("\n")[0])
rg = R(base(group=group(cfg=astr_cfg(provider_settings__streaming_response=True)), profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))],
            caps=caps(stream_wrap={"ok": False, "why": ""})))
tg = chat(rg)
check(st(rg, "astr.streaming") == "error" and st(rg, "own.stream_here") == "error" and tg.count("这个群会走流式") == 1 and tg.count("「流式输出」开着") == 0,
      "全局那项和本群那项一字不差：聊天里只列一次（列本群那项，checkup.dedupe）", tg)
check(len([ln for ln in chat(r, limit=C.PRIVATE_MAX).split("\n") if ln.startswith("【")]) > C.CHAT_MAX,
      "私聊（AstrBot 管理员）：多列几条（最多 20 条）")
txt2 = chat(r, panel=False)
check("体检明细" not in txt2, "没有面板时：不叫人去面板看", txt2[-120:])
ok_txt = chat(ok)
check(ok_txt.split("\n")[0].endswith("：正常") and "【" not in ok_txt and "项正常" in ok_txt, "全过：第一行「……：正常」，只数「另有 N 项正常」", ok_txt)
lines = fk.check_log(r, cmd=C.CMD, why="开机")
probs = [x for x in r["items"] if x["status"] in ("error", "warn")]
check(len(lines) == len(probs) + 1 and lines[-1].startswith("体检（开机）：有 ") and all(ln.startswith("体检【") for ln in lines[:-1])
      and not [ln for ln in lines if "【提示】" in ln], "开机日志（fishkit.check_log）：要处理、建议一条一行（提示不写成警告）+ 最后一行汇总", lines[-1])
check(lines[0].startswith("体检【要处理】"), "日志里要处理在前", lines[:2])
check(fk.check_status_line(fk.check_counts(r["items"]), C.CMD).startswith("体检：有 ") and "（发 /表情包 体检 看）" in fk.check_status_line(fk.check_counts(r["items"]), C.CMD)
      and fk.check_status_line(fk.check_counts(ok["items"]), C.CMD) == "体检：正常",
      "「/表情包 统计」那句（fishkit.check_status_line）：「体检：有 N 件事要处理、N 条建议（发 /表情包 体检 看）」/「体检：正常」")
check(fk.check_headline(r["summary"], r["items"]).startswith("有 ") and fk.check_headline(ok["summary"], ok["items"]) == "正常", "一句话状态（fishkit.check_headline）")
vis = C.visible(R(base(group=group(serve_on=False)))["items"], "group:群#zzzz")
check(not any(x["scope"] != "global" for x in vis), "visible：别的群的那几项不给（只给全局的和本群的）")
print("  —— 常见问题（十.1）：要处理 / 建议的每一项都带 faq，q 在常见问题表里一字不差；提示、正常不带 ——")
qs = {e["symptom"] for e in C.FAQ}
nofaq, badq, extra = [], [], []
for rep in ALL:
    for x in rep["items"]:
        if x["status"] in ("error", "warn"):
            if not x.get("faq") or not x["faq"].get("a"):
                nofaq.append(x["id"])
            elif x["faq"]["q"] not in qs:
                badq.append((x["id"], x["faq"]["q"]))
        elif x.get("faq"):
            extra.append(x["id"])
check(not nofaq and not badq, "每一项要处理 / 建议都带 faq（q = 常见问题表里的症状）", (nofaq[:5], badq[:5]))
check(not extra, "提示、正常、查不了的不带 faq", extra[:5])
check(C.faq_for({"id": "model.vision", "status": "error"})["q"].startswith("装了没反应") and C.faq_for({"id": "peer.meme_manager", "status": "warn"})["q"].startswith("发得太多")
      and C.faq_for({"id": "peer.seememe", "status": "warn"})["q"] == "认图花钱太快" and C.faq_for({"id": "astr.t2i.2", "status": "warn"})["q"].startswith("「[表情包:1]」")
      and C.faq_for({"id": "x.whatever", "status": "warn"})["q"].startswith("上面都不是") and C.faq_for({"id": "model.vision", "status": "info"}) is None,
      "faq 对得上：没有看图模型 → 装了没反应；同类插件 → 发得太多；关了看图懂梗 → 花钱太快；第二份配置文件的文转图 → 标记 / 大图；对不上的 → 上面都不是；提示 → 没有")

print("\n[6 打码：输出里没有号码、编的 4 位群号、名字]")
leaky = base(vision={"ok": True, "id": f"vision-{U2}{U3}", "how": "插件配置", "chat_model": False, "missing": "", "image_ok": False,
                     "image_models": [f"m{U4}x"]},
             profiles=[("默认", astr_cfg()), (f"群{G1}专用", astr_cfg(provider_settings__streaming_response=True))],
             caps=caps(stream_wrap={"ok": False, "why": f"出错 {U3}{U3}"}))
r = R(leaky)
ct, lg = chat(r, limit=C.PRIVATE_MAX), "\n".join(fk.check_log(r, cmd=C.CMD))
blob = ct + "\n" + lg + json.dumps(C.public(r), ensure_ascii=False)
check(not fk.find_raw_ids(ct) and not fk.find_raw_ids(lg), "回复、日志里 fk.find_raw_ids 为空（模型 ID、报错里的长数字打掉）", fk.find_raw_ids(blob))
check(G1 not in blob, "配置文件名里拿群号起的名：4 位以上的数字也打掉", [ln for ln in ct.split("\n") if "配置文件" in ln])


# ═════════════════════════════════════════════════════════════════════════
def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stocked(pl, names=("摸鱼猫", "狗头")):
    ids = []
    for i, nm in enumerate(names):
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": "abcdef"[i] * 32, "dh": ""})
        for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
            pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(f"u{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(70 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, "上班好累 摸鱼", "上班累的时候"), "model")
        ids.append(e)
    return ids


def ev_of(gid=G1, uid=U2, role=None, admin=False, name="小橙", text="/表情包 体检"):
    ev = stub.QQEvent(gid, uid, text, role=role, admin=admin, name=name, self_id=BOT)
    ev.message_obj.message = []
    return ev


def leaks(s):
    return [x for x in (G1, G2, U1, U2, U3, U4, BOT) + NAMES if x in str(s)] + fk.find_raw_ids(str(s))


def strings(obj):
    """JSON 里所有的字符串（键和值；时间戳这种数字不算号码）"""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


_HASHY = re.compile(r"s[0-9a-f]{10}|[0-9a-f]{12}|[0-9a-f]{16}|[0-9a-f]{32}|c[a-z2-7]{20,}|data:image/\S+")  # 条目 id、哈希、指纹、缩略图


def leaks_json(obj):
    return leaks("\n".join(s for s in strings(obj) if not _HASHY.fullmatch(s)))


class Plat:
    """假的 aiocqhttp 平台实例：meta().name、get_client()（连接表 _wsr_api_clients）"""

    def __init__(self, connected=True, name="aiocqhttp"):
        self._name = name
        self.bot = SimpleNamespace(_wsr_api_clients={BOT: object()} if connected else {})

    def meta(self):
        return SimpleNamespace(name=self._name, id="qq")

    def get_client(self):
        return self.bot


async def plugin_part(tmp):
    print("\n[7 插件里：权限（群主、群管理员本群能看；普通群友固定拒绝；防冒充；私聊只认 AstrBot 管理员）]")
    ctx = stub.FakeContext(providers={"vis": stub.FakeProvider("vis")})
    ctx.platform_manager = SimpleNamespace(platform_insts=[Plat()])
    ctx.config = astr_cfg()
    pl, _m = stub.plugin(Path(tmp) / "a", config=stub.schema_config({"learn": {"vision_provider_id": "vis"}}), context=ctx)
    stocked(pl)
    owner = await pl.doctor.cmd(ev_of(G1, U2, role="owner"))
    check(owner.startswith(C.NAME) and "体检（AstrBot" in owner and "只读，没改任何设置" in owner, "群主在本群：能看", owner[:200])
    adm = await pl.doctor.cmd(ev_of(G2, U3, role="admin", name="老王"))
    check(adm.startswith(C.NAME), "群管理员在本群：能看", adm[:80])
    cases = [
        ("普通群友（role = member）", ev_of(G1, U4, role="member", name="小李")),
        ("名片写着「群主」、role 是 member", ev_of(G1, U4, role="member", name="群主")),
        ("私聊里的普通人", ev_of("", U4, name="小李")),
    ]
    for i, (what, ev) in enumerate(cases):
        pl.doctor.gate.clear()
        got = await pl.doctor.cmd(ev)
        if "私聊" in what:  # 私聊里被拒：再说一句怎么成为 AstrBot 管理员（出厂的「管理员 ID」里没有 QQ 号，排查表 23）
            check(got.startswith(C.DENY) and "「管理员 ID」（配置文件 → 访问控制 → 管理员 →「管理员 ID」" in got and "/sid" in got,
                  f"{what}：固定的拒绝 + 怎么把自己加进「管理员 ID」", got)
        else:
            check(got == C.DENY == "（系统提示）体检只给群主、群管理员和 AstrBot 管理员看。", f"{what}：固定的拒绝", got)
    pl.doctor.gate.clear()
    priv = await pl.doctor.cmd(ev_of("", U1, admin=True, name="阿木"))
    check(priv.startswith(C.NAME), "私聊里的 AstrBot 管理员：能看（全局的）", priv[:80])
    check(not leaks(owner) and not leaks(adm) and not leaks(priv), "回复里没有群号、QQ 号、名字（只有群#编号和身份）", (leaks(owner), leaks(adm), leaks(priv)))

    print("\n[8 同一个群 30 秒内只回一次（拒绝和结果分开算）；结果缓存 60 秒]")
    pl.doctor.gate.clear()
    first = await pl.doctor.cmd(ev_of(G1, U2, role="owner"))
    second = await pl.doctor.cmd(ev_of(G1, U3, role="admin", name="老王"))
    check(first and second == "", "30 秒内同一个群第二次：不回", second)
    other = await pl.doctor.cmd(ev_of(G2, U3, role="admin", name="老王"))
    check(other.startswith(C.NAME), "别的群不受影响")
    for k in list(pl.doctor.gate):
        pl.doctor.gate[k] -= 31
    check((await pl.doctor.cmd(ev_of(G1, U2, role="owner"))).startswith(C.NAME), "过了 30 秒：又回了")
    pl.doctor.gate.clear()
    d1 = await pl.doctor.cmd(ev_of(G1, U4, role="member", name="小李"))
    d2 = await pl.doctor.cmd(ev_of(G1, U4, role="member", name="小李"))
    o1 = await pl.doctor.cmd(ev_of(G1, U2, role="owner"))
    check(d1 == C.DENY and d2 == "" and o1.startswith(C.NAME), "有人刷拒绝：30 秒内只拒一次，也不挡群主那次", (d1, d2, o1[:30]))
    r1 = await pl.doctor.report(ev_of(G1, U2, role="owner"))
    r2 = await pl.doctor.report(ev_of(G1, U2, role="owner"))
    r3 = await pl.doctor.report(ev_of(G1, U2, role="owner"), force=True)
    check(r1 is r2 and r3 is not r1, "结果缓存 60 秒（同一份）；force（面板「重新检查」）重新查")
    g1 = {x["scope"] for x in r1["items"]}
    r_g2 = await pl.doctor.report(ev_of(G2, U3, role="admin"))
    check(g1 == {"global", f"group:{pl.masker.gid(G1)}"} and f"group:{pl.masker.gid(G1)}" not in {x["scope"] for x in r_g2["items"]},
          "群里查：只有全局的和本群的（scope 写群#编号）", g1)
    check(st(r1, "core.platform") == "ok" and st(r1, "model.vision") == "ok" and "vis" in it(r1, "model.vision")["now"], "平台连着、看图模型选到了插件配置里的那个", (it(r1, "core.platform"), it(r1, "model.vision")))

    print("\n[9 开机日志：只写问题行 + 一行汇总；同一条不重复写]")
    stub.LOGGER.clear()
    lines = await pl.doctor.boot("开机")
    logged = [(lv, t) for lv, t in stub.LOGGER.lines if "体检" in t]
    probs = [x for x in (pl.doctor.last or {}).get("items", []) if x["status"] in ("error", "warn")]
    check(len(logged) == len(probs) + 1 and logged[-1][0] == "INFO" and all(lv == "WARNING" for lv, _t in logged[:-1]),
          "要处理、建议各一行（WARNING）+ 一行汇总（INFO）；提示不写成警告", logged)
    check([t.removeprefix("[表情包懂你] ") for _lv, t in logged] == lines and lines[-1].startswith("体检（开机）："), "boot 返回的就是写进日志的那几行", (lines, logged))
    check(not leaks("\n".join(t for _lv, t in logged)), "日志里没有号码、名字", leaks("\n".join(t for _lv, t in logged)))
    stub.LOGGER.clear()
    await pl.doctor.boot("平台加载完")
    check(len([t for _lv, t in stub.LOGGER.lines if "体检" in t]) == 1, "再跑一次：写过的问题不再写，只有汇总那一行", stub.LOGGER.lines)
    st_txt = pl.panel.stats_text(doctor=await pl.doctor.summary_line(ev_of(G1, U4, role="member")))
    first_line = st_txt.split("\n")[0]
    rep_g1 = await pl.doctor.report(ev_of(G1, U4, role="member"))
    want = fk.check_status_line(fk.check_counts(C.visible(rep_g1["items"], f"group:{pl.masker.gid(G1)}")), C.CMD)
    check(first_line.startswith("（系统提示）鱼力max · 表情包懂你") and first_line.endswith(" · " + want) and want.startswith("体检："),
          "「/表情包 统计」第一行加体检那句（fishkit.check_status_line：「体检：正常」/「体检：有 N 件事要处理（发 /表情包 体检 看）」）", first_line)
    check("体检" not in pl.panel.stats_text().split("\n")[0], "（不给 doctor = 跟以前一样）")
    check(not ctx.llm_calls, "体检从头到尾没调过模型（只读）", ctx.llm_calls)
    await pl.terminate()

    print("\n[10 插件里的几条：流式包装、没有看图模型、退到对话模型、库是空的；面板 doctor 接口、醒目提示]")
    ctx2 = stub.FakeContext(providers={"glm-4v": stub.FakeProvider("glm-4v"), "txt": stub.FakeProvider("txt", ("text",))})
    ctx2.platform_manager = SimpleNamespace(platform_insts=[Plat()])
    ctx2.config = astr_cfg(provider_settings__streaming_response=True)
    p2, _m2 = stub.plugin(Path(tmp) / "b", config=stub.schema_config(), context=ctx2)
    rep = await p2.doctor.report(None, force=True)
    x = it(rep, "model.vision")
    check(x["status"] == "error" and "glm-4v" in x["now"] and "txt" not in x["now"], "没有能看图的模型（没配、没有图片转述模型、拿不到对话模型）：要处理，列出勾了图像能力的", x)
    check(st(rep, "own.library") == "info", "库是空的、没导入过：提示")
    check(st(rep, "astr.streaming") == "ok" and "看得出" in it(rep, "astr.streaming")["now"], "流式开着、还没见过 QQ 适配器：先按正常报（写明加载以后才看得出）", it(rep, "astr.streaming"))
    ev = stub.FakeEvent(G1, U1, "上班好累")
    check(p2.serve.wrap_stream(ev) is not None, "（真包了一次 send_streaming：包上了）")
    rep = await p2.doctor.report(None, force=True)
    check(st(rep, "astr.streaming") == "ok" and "说完再单独补一张" in it(rep, "astr.streaming")["now"] and st(rep, "cap.stream_wrap") == "ok",
          "包装能装上：流式那一项正常（说完再单独补一张）", it(rep, "astr.streaming"))
    bad_ev = stub.FakeEvent(G2, U1, "上班好累")
    bad_ev.send_streaming = None
    check(p2.serve.wrap_stream(bad_ev) is None, "（这个事件没有 send_streaming：包不上）")
    rep = await p2.doctor.report(None, force=True)
    check(st(rep, "astr.streaming") == "error" and "这一轮不发图" in it(rep, "astr.streaming")["now"] and st(rep, "cap.stream_wrap") == "info",
          "包装装不上：流式那一项要处理（这一轮不发图），包装那一项只是提示", it(rep, "astr.streaming"))
    snap = await p2.panel.snapshot_async()
    ids = [a["id"] for a in snap.get("alerts") or []]
    check(ids == ["stream", "vision", "empty"] and all(not leaks(a["text"]) for a in snap["alerts"]),
          "面板 state 的醒目提示：会走流式但包装不可用 / 没有看图模型 / 能发的 0 张又没导入过", snap.get("alerts"))
    check(isinstance(snap.get("doctor"), dict) and snap["doctor"]["summary"]["error"] >= 2 and snap["doctor"]["line"].startswith("体检：有 ")
          and snap["doctor"]["headline"].startswith("有 ") and set(snap["doctor"]["summary"]) == set(C.STATUS),
          "state 里带体检汇总（五级个数、一句话状态、头几条问题、「/表情包 统计」那句）", snap.get("doctor"))
    d = await p2.panel.doctor()
    check(set(d) >= {"items", "summary", "headline", "peers", "turns", "version", "astrbot"} and "faq" not in d
          and d["headline"] == fk.check_headline(d["summary"], d["items"]) and d["headline"].startswith("有 ")
          and all(x.get("faq") for x in d["items"] if x["status"] in ("error", "warn")),
          "面板 doctor 接口（十.2）：三.2 的结构 + headline（一句话状态）+ peers + 最近几轮；不再带「哪里不对」那张表，要处理 / 建议的项自己带 faq")
    check(not leaks_json(d) and not leaks_json(snap), "doctor 接口、state 的 JSON 里没有号码、名字（时间戳不算）", (leaks_json(d), leaks_json(snap)))
    wd = await p2.panel.web_doctor()
    check(wd["status"] == "ok" and "items" in wd["data"], "web_doctor：{status: ok, data}")
    await p2.terminate()

    ctx3 = stub.FakeContext(providers={"chat1": stub.FakeProvider("chat1")}, chat="chat1")
    ctx3.platform_manager = SimpleNamespace(platform_insts=[Plat(connected=False)])
    p3, _m3 = stub.plugin(Path(tmp) / "c", config=stub.schema_config(), context=ctx3)
    rep = await p3.doctor.report(None, force=True)
    x = it(rep, "model.vision")
    check(x["status"] == "info" and "在用对话模型认图，每天最多 5 张" in x["why"], "退到对话模型认图：提示", x)
    check(st(rep, "core.platform") == "warn", "QQ 接了、没连上：建议", it(rep, "core.platform"))
    p3.heard_t = __import__("time").time() - 5
    check(st(await p3.doctor.report(None, force=True), "core.platform") == "ok", "刚收到过群消息：当连着")
    await p3.terminate()

    ctx4 = stub.FakeContext()
    ctx4.platform_manager = SimpleNamespace(platform_insts=[])
    p4, _m4 = stub.plugin(Path(tmp) / "d", config=stub.schema_config(), context=ctx4)
    rep = await p4.doctor.report(None, force=True)
    check(st(rep, "core.platform") == "skip" and st(rep, "model.vision") == "skip" and not ctx4.llm_calls,
          "AstrBot 开机中（平台一个都没加载）：平台、看图模型先不查（不报假的错误、不选模型）", (it(rep, "core.platform"), it(rep, "model.vision")))
    p4.t0 -= 1000
    check(st(await p4.doctor.report(None, force=True), "core.platform") == "error", "过了开机那一会儿还是一个平台都没有：要处理")
    await p4.terminate()

    print("\n[11 全新安装（十.1）：AstrBot 出厂设置 + 插件默认配置 + 一个能看图的对话模型 → 没有要处理、建议]")
    ctx5 = stub.FakeContext(providers={"chat-vl": stub.FakeProvider("chat-vl")}, chat="chat-vl")
    ctx5.platform_manager = SimpleNamespace(platform_insts=[Plat()])
    ctx5.config = astr_cfg(admins_id=["astrbot"])  # 出厂的「管理员 ID」只有 astrbot
    p5, _m5 = stub.plugin(Path(tmp) / "e", config=stub.schema_config(), context=ctx5)
    rep = await p5.doctor.report(None, force=True)
    lit = [(x["id"], x["status"]) for x in rep["items"] if x["status"] in ("error", "warn")]
    infos = sorted(x["id"] for x in rep["items"] if x["status"] == "info")
    check(not lit and fk.check_headline(rep["summary"], rep["items"]) == "正常", "全新安装：状态条是绿的（「正常」）", lit)
    check({"model.vision", "own.library", "astr.admins"} <= set(infos), "提示里有：在用对话模型认图、库里还没有能发的、管理员 ID 里没有 QQ 号", infos)
    firsts = sorted(x["id"] for x in rep["items"] if x.get("first"))
    check(firsts == ["model.vision", "own.library"], "「新手先做」（first，十一.2）：在用对话模型认图（选个便宜的看图模型）、库里还没有能发的（导入 / 收）", firsts)
    lib_x = it(rep, "own.library")
    check(lib_x["refs"][0].startswith("outside:") and lib_x["where"].startswith("在 WebUI 外面：") and "import_packs/" in lib_x["where"]
          and lib_x["fix"].startswith("复制好以后，在面板「表情包库」页签最下面「导入」")
          and "「几个不同的真人用过才认」调成 1（插件卡片上的齿轮 →「还要调别的」选「记哪些表情包」→「几个不同的真人用过才认」）" in lib_x["fix"],
          "库是空的那条：去哪改拆开写（先在 WebUI 外面把包复制到 import_packs/，再去面板导入；另一条路是调小人数），不再像「去这一项里导入」（排查表 9、10）", lib_x)
    p5.doctor.gate.clear()
    p5.web_ok = True  # 真 AstrBot 上面板接口注册上了（单测底座没有 astrbot.api.web）
    ctxt = await p5.doctor.cmd(ev_of(G1, U2, role="owner"))
    tl_ = ctxt.split("\n")
    tips = [ln for ln in tl_ if ln.startswith("【提示】")]
    check(len(tips) == 2 and all(ln.endswith("（新手先做）") for ln in tips) and "看图模型" in tips[0] + tips[1]
          and tl_[-2] == "只读，没改任何设置；要改的请 AstrBot 管理员在 WebUI 里改。"
          and tl_[-1] == "面板：WebUI 左侧「扩展功能」→「表情包懂你面板」（最上面点开「体检明细」）" and not leaks(ctxt),
          "群里的 /表情包 体检（十一.2）：全新安装没有要处理 / 建议，照样列最要紧的 2 条提示（新手先做在前）；倒数第二行谁去改、最后一行面板在哪", ctxt)
    d5 = await p5.panel.doctor()
    nogo = [x["id"] for x in d5["items"] if x.get("ref") and not x.get("go")]
    check(not nogo and sum(1 for x in d5["items"] if x.get("go")) >= 15, f"体检每一条有 ref 的都带「去改」（go：{sum(1 for x in d5['items'] if x.get('go'))} 条）", nogo)
    gv = next(x for x in d5["items"] if x["id"] == "model.vision")["go"]
    check(gv["kind"] == "conf" and gv["special"] == "select_provider" and gv["key"] == "learn.vision_provider_id" and gv["value"] == ""
          and any(m["id"] == "chat-vl" and m["chat"] for m in d5.get("models") or []),
          "看图模型那条的「去改」：面板就地选模型（下拉里标着哪个是对话模型；带 models）", (gv, d5.get("models")))
    gl = next(x for x in d5["items"] if x["id"] == "cost.learn")["go"]
    check(gl["kind"] == "conf" and gl["key"] == "learn.daily" and gl["min"] == 0 and gl["max"] == 500 and gl["value"] == 10,
          "每天最多认几张：面板就地改（带范围 0～500，跟代码里夹的一样）", gl)
    ga = next(x for x in d5["items"] if x["id"] == "astr.admins")["go"]
    check(ga["kind"] == "link" and ga["hash"] == "/config" and any("管理员 ID" in s_ for s_ in ga["steps"] + [ga["where"]]),
          "AstrBot 的设置（管理员 ID）：给复制直达地址（/config）+ 落地以后点哪几下（面板不改 AstrBot 自己的设置）", ga)
    lk = next(x for x in d5["items"] if x["id"] == "own.library")["go"]
    check(lk["kind"] == "link" and lk["hash"] == "" and "import_packs/" in lk["nav"], "库是空的那条：WebUI 外面的事（复制包文件夹）没有直达地址，只写在哪", lk)
    check(not leaks_json(d5), "带「去改」的 doctor 接口里也没有号码、名字", leaks_json(d5))
    await p5.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(td))

ok_n = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok_n} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
