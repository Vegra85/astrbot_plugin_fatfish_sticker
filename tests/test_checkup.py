#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""体检（sticker-10，批次 8）单测：python tests/test_checkup.py [插件目录 默认上一层]
不用装 AstrBot（core/checkup 是纯函数；插件那部分走 tests/astrbot_stub.py 的假包）。群号、QQ 号、名字都是编的（5 位以内）。
- 每条规则触发、不触发各一例；任何一项抛异常变成 skip，不影响别的项
- 每个 plugin: 引用在 _conf_schema.json 里真有、中文名一字不差，指向高级项的写了「先打开「显示高级项」」（「哪里不对」表也一样）
- 流式：包装能装上 → 正常（说完再补一张）；装不上 / 「开着流式输出时也发」关着 → 错误；有几份配置文件就每份都查
- 没有能看图的模型 → 错误，列出勾了图像能力的模型；退到对话模型认图 → 警告；能发的 0 张又没导入过 → 警告
- to_chat 最多 6 条、错误在前、不用 emoji；输出里没有号码（fk.find_raw_ids 为空）、没有编的 4 位群号和名字
- 插件里：群主、群管理员在本群能看（只看全局项和本群的），普通群友（名片写着「群主」的也一样）收到固定的拒绝；
  同一个群 30 秒内只回一次（拒绝和结果分开算）；结果缓存 60 秒；开机日志只写问题行 + 一行汇总；「/表情包 统计」第一行带体检汇总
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
    return x["status"] + ("+tip" if x.get("tip") else "") if x else None


ALL = []  # 跑过的每一份报告（最后统一对 plugin: 引用、打码）


def R(f):
    rep = run(f)
    ALL.append(rep)
    return rep


# ═════════════════════════════════════════════════════════════════════════
print("[1 一切正常：没有错误、警告、提示；查不了的只有「不用」的那几项和不在群里查的]")
ok = R(base())
bad = [(x["id"], x["status"]) for x in ok["items"] if x["status"] in ("error", "warn") or x.get("tip")]
check(not bad, "全过：没有错误 / 警告 / 提示", bad)
skips = sorted(x["id"] for x in ok["items"] if x["status"] == "skip")
check(skips == sorted(["cap.steering", "cap.web_search", "cap.decision", "core.session"]), "查不了的只有：追加输入、网页搜索、决策模型（不用）、会话设置（不在群里）", skips)
check(it(ok, "cap.steering")["now"] == "这个插件不拦人：不管追加输入" and it(ok, "cap.web_search")["now"] == "不用", "追加输入 skip「这个插件不拦人」、网页搜索 skip「不用」")
check("只用来不在报错的那条后面补图" in it(ok, "cap.errors")["why"] and "4.29.4" in it(ok, "cap.errors")["now"], "报错识别：写「只用来不在报错的那条后面补图」、这一版走哪一路", it(ok, "cap.errors"))
check("4.30" in it(R(base(caps=caps(run_end_reason=True))), "cap.errors")["now"], "4.30（有 run_end_reason）：写看 run_end_reason 那一路")
check(set(ok) >= {"plugin", "name", "version", "astrbot", "at", "summary", "items"} and set(ok["summary"]) >= {"error", "warn", "ok", "skip"},
      "结构照三.2：plugin / name / version / astrbot / at / summary / items", list(ok))
x0 = ok["items"][0]
check(set(x0) >= {"id", "group", "status", "title", "now", "why", "fix", "where", "ref", "scope"} and all(x["scope"] == "global" for x in ok["items"]),
      "每一项：id / group / status / title / now / why / fix / where / ref / scope（全局查的都是 global）", x0)
check(all(x["status"] in C.STATUS for x in ok["items"]), "status 只有四种")

print("\n[2 每条规则：触发 / 不触发]")
# 版本
check(st(ok, "core.version") == "ok" and "测过" in it(ok, "core.version")["now"], "版本 4.29.4：正常（测过）")
check(st(R(base(astrbot="4.30.0-beta.2")), "core.version") == "ok", "4.30.0-beta.2（规整成 4.30.0b2）：正常")
r = R(base(astrbot="4.29.2"))
check(st(r, "core.version") == "warn" and "没有决策模型" in it(r, "core.version")["now"], "4.29.2：警告「没测过」，另写这一版没有决策模型", it(r, "core.version"))
check(st(R(base(astrbot="4.31.0")), "core.version") == "warn" and st(R(base(astrbot="")), "core.version") == "skip", "没测过的新版本：警告；读不到版本：查不了")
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
check(st(ok, "core.enabled") == "ok" and st(r, "core.enabled") == "warn", "总开关：开着正常，关着警告")
r = R(base(group=group(serve_on=False)))
x = it(r, "core.groups.here")
check(x and x["status"] == "warn" and x["scope"] == "group:群#abcd", "这个群不在发的名单里：警告（本群那一项）", x)
check(st(R(base(group=group(collect_on=False))), "core.groups.here") == "ok+tip", "这个群只发不收：提示")
check(st(R(base(group=group())), "core.groups.here") == "ok", "这个群收、发都开着：正常")
r = R(base(group=group(session={"ok": False, "why": "这个会话关了 AI", "how": "provider_settings.enable"})))
check(st(r, "core.session") == "ok+tip" and it(r, "core.session")["title"].startswith("提示：") and "关了 AI" in it(r, "core.session")["now"],
      "4.30 会话覆盖关了 AI / 插件：提示（在群里发时按本群查）", it(r, "core.session"))
check(st(R(base(group=group())), "core.session") == "ok", "会话设置没关东西：正常")
# 能力
r = R(base(caps=caps(temp_part=False)))
check(st(ok, "cap.temp_part") == "ok" and st(r, "cap.temp_part") == "error", "本轮临时段：有 → 正常；没有 → 错误（一轮都不给候选）")
check(st(R(base(caps=caps(qq_sticker={"sticker": False, "why": "x"}))), "cap.send_wrap") == "warn", "表情包组件建不出来：警告（发普通大图）")
check(st(R(base(caps=caps(send_wrap={"ok": False, "why": "QQ 适配器不是核对过的那种"}))), "cap.send_wrap") == "warn", "send 包不上：警告")
r = R(base(conf=conf(serve={"qq_sticker": False})))
check(st(ok, "cap.send_wrap") == "ok" and st(r, "cap.send_wrap") == "ok" and "关着" in it(r, "cap.send_wrap")["now"], "表情包样式：能 → 正常；自己关了 → 正常（写「关着」）")
check(st(ok, "cap.stream_wrap") == "ok" and st(R(base(caps=caps(stream_wrap={"ok": False, "why": "x"}))), "cap.stream_wrap") == "warn"
      and st(R(base(caps=caps(stream_wrap={"ok": None, "why": ""}))), "cap.stream_wrap") == "skip", "send_streaming 包装：包得上正常 / 包不上警告 / 看不出查不了")
check(st(ok, "cap.after_sent") == "ok" and st(R(base(caps=caps(after_message_sent=False))), "cap.after_sent") == "warn", "after_message_sent：有正常，没有警告")
check(st(ok, "cap.agent_done") == "ok" and st(R(base(caps=caps(on_agent_done=False))), "cap.agent_done") == "warn", "on_agent_done：有正常，没有警告")
check(st(ok, "cap.waiting") == "ok" and st(R(base(caps=caps(on_waiting_llm_request=False))), "cap.waiting") == "warn", "认插件请求：有正常，没有警告")
for nm in ("get_msg", "delete_msg"):
    a = caps(api={nm: {"ok": 0, "fail": 3}})
    check(st(ok, f"cap.{nm}") == "ok" and st(R(base(caps=a)), f"cap.{nm}") == "warn" and st(R(base(caps=caps(api={}))), f"cap.{nm}") == "skip",
          f"{nm}：调通过 → 正常；调了都没成 → 警告；还没用过 → 查不了")
check(st(ok, "cap.web") == "ok" and st(R(base(caps=caps(web=False))), "cap.web") == "warn", "面板接口：有正常，没有警告")
# 看图模型
r = R(base(vision={"ok": False, "id": "", "how": "没配看图模型和图片转述模型，也拿不到对话模型", "chat_model": False, "missing": "",
                   "image_ok": None, "image_models": ["qwen-vl", "glm-4v"]}))
x = it(r, "model.vision")
check(x["status"] == "error" and "qwen-vl" in x["now"] and "glm-4v" in x["now"], "没有能看图的模型：错误，并列出勾了图像能力的模型", x)
r2 = R(base(vision={"ok": False, "id": "", "how": "认不了", "image_models": []}))
check(st(r2, "model.vision") == "error" and "一个都没有" in it(r2, "model.vision")["now"], "一个能看图的都没有：照样说「一个都没有」")
r = R(base(vision={"ok": True, "id": "chat1", "how": "对话模型（建议另选便宜、不开思考的）", "chat_model": True, "missing": "", "image_ok": None, "image_models": ["chat1"]}))
x = it(r, "model.vision")
check(x["status"] == "warn" and "在用对话模型认图，每天最多 5 张，建议选个便宜的" in x["why"], "退到对话模型认图：警告「在用对话模型认图，每天最多 5 张，建议选个便宜的」", x)
check(C.CHAT_DAILY == stub.load("modules.learn_mod").CHAT_DAILY, "（「每天最多 5 张」跟 learn_mod 的 CHAT_DAILY 是同一个数）")
r = R(base(vision={"ok": True, "id": "cap1", "how": "AstrBot 图片转述模型", "chat_model": False, "missing": "old-vis", "image_ok": True, "image_models": ["cap1"]}))
check(st(r, "model.vision") == "warn" and "old-vis" in it(r, "model.vision")["why"], "配置里选的 ID 不存在了（退到了下一路）：警告", it(r, "model.vision"))
check(st(R(base(vision=dict(base()["vision"], image_ok=False))), "model.vision") == "warn", "选的模型能力里没勾图像：警告")
check(st(ok, "model.vision") == "ok" and "插件配置" in it(ok, "model.vision")["now"], "看图模型正常：写走的哪一路")
# 花费
r = R(base(spend=dict(base()["spend"], breaker_until=5000, breaker_hm="13:40", streak=5)))
check(st(ok, "cost.learn") == "ok" and st(r, "cost.learn") == "warn" and "13:40" in it(r, "cost.learn")["now"], "今天认图 次数 / 上限：正常；熔断中：警告（写到几点）", it(r, "cost.learn"))
check("今天认图 3 / 10 次" in it(ok, "cost.learn")["now"] and "面板重新认 0 / 50 次" in it(ok, "cost.learn")["now"], "learn 和 learn_manual 都写出次数 / 上限", it(ok, "cost.learn")["now"])
check(st(R(base(conf=conf(learn={"daily": 0}), family={"seememe": False, "aiguard": True})), "cost.learn") == "warn"
      and st(R(base(conf=conf(learn={"daily": 0}))), "cost.learn") == "ok", "每天认 0 张、没装看图懂梗：警告；装了看图懂梗：正常")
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
check(st(ok, "core.tz") == "ok" and st(R(base(tz={"label": "北京时间", "doctor": "时区「Mars/Base」认不出"})), "core.tz") == "warn", "时区：Clock.doctor 没话说正常，有话说警告")
# AstrBot 设置：流式
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))]))
x = it(r, "astr.streaming")
check(x["status"] == "ok" and "开着流式：说完再单独补一张" in x["now"], "流式开着、包装能装上：正常「开着流式：说完再单独补一张」", x)
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))], caps=caps(stream_wrap={"ok": False, "why": "设不上"})))
x = it(r, "astr.streaming")
check(x["status"] == "error" and "这一轮不发图" in x["now"], "流式开着、包装装不上：错误「这一轮不发图」", x)
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))], conf=conf(serve={"streaming": False})))
check(st(r, "astr.streaming") == "error" and "开着流式输出时也发" in it(r, "astr.streaming")["now"], "流式开着、「开着流式输出时也发」关着：错误")
r = R(base(profiles=[("默认", astr_cfg(provider_settings__streaming_response=True, provider_settings__unsupported_streaming_strategy="turn_off"))]))
check(st(ok, "astr.streaming") == "ok" and st(r, "astr.streaming") == "ok" and it(r, "astr.streaming")["now"] == "关着",
      "流式关着 / 「不支持流式的平台」选了关闭流式：正常（关着）")
r = R(base(profiles=[("默认", astr_cfg()), ("测试群专用", astr_cfg(provider_settings__streaming_response=True))], caps=caps(stream_wrap={"ok": False, "why": ""})))
xs = [x for x in r["items"] if x["id"].startswith("astr.streaming")]
check([x["status"] for x in xs] == ["ok", "error"] and "配置文件「测试群专用」" in xs[1]["title"], "有几份配置文件就每份都查：第二份开着流式 → 那一份报错误", [(x["id"], x["title"]) for x in xs])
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
check(x["status"] == "ok" and x.get("tip") and x["title"].startswith("提示：") and st(ok, "astr.unique_session") == "ok",
      "隔离对话开着：提示级（status 记 ok、标题写「提示：」）；关着：正常", x)
r = R(base(profiles=[("默认", astr_cfg(admins_id=["astrbot"]))]))
x = it(r, "astr.admins")
check(x["status"] == "ok" and x.get("tip") and "禁" in x["why"] and "待审" in x["why"] and U1 not in json.dumps(it(ok, "astr.admins"), ensure_ascii=False),
      "admins_id 里没有数字 QQ：提示（禁、收、待审要用到它）；有的时候只写几个，不写号码", x)
# 让路、兄弟插件
r = R(base(yields=["meme_manager", "sticker_sense"]))
check(st(r, "peer.meme_manager") == "warn" and "表情包管理器" in it(r, "peer.meme_manager")["title"] and it(r, "peer.meme_manager")["where"],
      "同装表情包管理器：警告（写去哪关）", it(r, "peer.meme_manager"))
check(st(r, "peer.sticker_sense") == "ok+tip" and it(r, "peer.none") is None and st(ok, "peer.none") == "ok", "不用让的（表情感知）：提示；什么都没装：正常")
r = R(base(family={"seememe": False, "aiguard": False}))
check(st(ok, "peer.seememe") == "ok" and st(r, "peer.seememe") == "ok+tip" and st(ok, "peer.aiguard") == "ok" and st(r, "peer.aiguard") == "ok+tip",
      "看图懂梗、认 AI：装了正常，没装提示")
check(st(R(base(conf=conf(learn={"use_seememe": False}))), "peer.seememe") == "ok+tip", "装了看图懂梗、没用它的词典：提示")
# 本插件
r = R(base(counts=dict(base()["counts"], ok=0, wait=3, total=3)))
x = it(r, "own.library")
check(x["status"] == "warn" and "没导入过" in x["now"] and "导入" in x["fix"], "能发的 0 张、又没导入过：警告，引导去导入", x)
r = R(base(counts=dict(base()["counts"], ok=0, src={"import": 4, "take": 0})))
check(st(r, "own.library") == "warn" and "导入过 4 张" in it(r, "own.library")["now"] and st(ok, "own.library") == "ok", "导入过但一张都不能发：也警告（写导入过几张）；有能发的：正常")
r = R(base(counts=dict(base()["counts"], pending=50)))
check(st(r, "own.pending") == "warn" and st(R(base(counts=dict(base()["counts"], pending=49))), "own.pending") == "ok", "待审满 50 张：警告；49 张：正常")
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
check(r["items"][0]["status"] == "skip" and "这一项查不了" in r["items"][0]["now"] and r["items"][1]["id"] == "core.enabled",
      "一项抛异常 → skip，后面那项照跑", r["items"])
r = R(base(vision=C.Err("选模型出错（RuntimeError）"), counts=C.Err("读库出错"), profiles=C.Err("读不到 AstrBot 的配置")))
check(st(r, "x.vision") == "skip" and "选模型出错" in it(r, "x.vision")["now"] and st(r, "x.library") == "skip" and st(r, "x.streaming") == "skip",
      "事实读不出来（Err）：用到它的那几项 skip，原因写进「现在」", [(x["id"], x["now"]) for x in r["items"] if x["status"] == "skip"][:8])
check(st(r, "core.enabled") == "ok" and st(r, "cap.temp_part") == "ok", "别的项照常")
r = C.run_all({"conf": "坏了", "profiles": [("默认", "也坏了")], "caps": "x"})
check(isinstance(r["items"], list) and len(r["items"]) >= 30 and all(x["status"] in C.STATUS for x in r["items"]), "事实全是坏的：照样出一份报告，不抛异常", len(r["items"]))

print("\n[4 plugin: 引用 —— 在 _conf_schema.json 里真有、中文名一字不差；高级项写了「先打开「显示高级项」」]")
seen = {}
for rep in ALL:
    for x in rep["items"]:
        for ref in x.get("refs") or ([x["ref"]] if x.get("ref") else []):
            seen.setdefault(ref, x)
for row in C.faq_rows(SCHEMA):
    for fx in row["fix"]:
        seen.setdefault(fx["ref"], {"where": fx["where"], "id": "faq." + row["id"], "name": fx["name"]})
prefs = sorted(r for r in seen if r.startswith("plugin:"))
check(len(prefs) >= 20, f"体检项和「哪里不对」表里一共指了 {len(prefs)} 个本插件的配置项", prefs)
bad = []
for ref in prefs:
    key = ref[7:]
    g, _, k = key.partition(".")
    desc = (SCHEMA.get(g) or {}).get("items", {}).get(k, {}).get("description") if k else (SCHEMA.get(g) or {}).get("description")
    w = C.plugin_where(key, SCHEMA)
    if not desc:
        bad.append((ref, "schema 里没有"))
    elif f"「{desc}」" not in w:
        bad.append((ref, "中文名对不上", w))
    elif (tier_of(key) == ADVANCED) != ("先打开「显示高级项」" in w):
        bad.append((ref, "高级项要写「先打开「显示高级项」」（常用项不写）", w))
check(not bad, "每个 plugin: 引用都在 schema 里、中文名一字不差、高级项都写了「先打开「显示高级项」」", bad)
for ref, x in seen.items():
    if ref.startswith("plugin:") and x.get("where") and C.plugin_where(ref[7:], SCHEMA) not in x["where"]:
        bad.append((ref, x["id"], x["where"]))
check(not bad, "体检项、「哪里不对」表里写的「在哪改」就是按 schema 算出来的那句", bad[:5])
arefs = sorted(r for r in seen if r.startswith("astrbot:"))
check(arefs and all(r[8:] in C.ASTR for r in arefs), "astrbot: 引用都在 ASTR 表里（WebUI 位置 + 键名）", arefs)
check(all(("（" + r[8:] + "）") in C.ASTR[r[8:]] for r in arefs if "." in r[8:] or r[8:] in ("t2i", "admins_id", "timezone")), "AstrBot 设置的「在哪改」都带键名（两版菜单名可能不一样，键名能搜）")
check(C.plugin_where("basic.enabled", SCHEMA) == "本插件配置 → 总开关 →「开启 鱼力max · 表情包懂你」" and C.plugin_where("serve.streaming", SCHEMA).endswith(C.ADV),
      "写法：「本插件配置 → 分组 →「中文名」」，高级项后面加「（先打开「显示高级项」）」", (C.plugin_where("basic.enabled", SCHEMA), C.plugin_where("serve.streaming", SCHEMA)))
faq = C.faq_rows(SCHEMA)
check(4 <= len(faq) <= 8 and faq[0]["symptom"].startswith("装了没反应") and faq[-1]["id"] == "other" and "/表情包 体检" in faq[-1]["look"]
      and all(set(r) == {"id", "symptom", "look", "fix"} for r in faq),
      "「哪里不对」表：症状 → 先看什么 → 改哪项（4～8 行，第一行「装了没反应」，最后一行指向体检；README「常见问题」也是这张）", [r["symptom"] for r in faq])
check(any("/表情包 试" in r["look"] for r in faq) and any("/表情包 体检" in r["look"] for r in faq), "「哪里不对」表里指了「/表情包 试」和「/表情包 体检」")

print("\n[5 to_chat：最多 6 条、错误在前、不用 emoji；to_log 只写问题行 + 一行汇总]")
many = base(caps=caps(temp_part=False, after_message_sent=False, on_agent_done=False, web=False),
            vision={"ok": False, "id": "", "how": "认不了", "image_models": ["qwen-vl"]},
            counts=dict(base()["counts"], ok=0), conf=conf(basic={"enabled": False}),
            profiles=[("默认", astr_cfg(admins_id=["astrbot"], platform_settings__unique_session=True))])
r = R(many)
txt = C.to_chat(r)
heads = [ln for ln in txt.split("\n") if ln.startswith("【")]
check(len(heads) == C.CHAT_MAX == 6 and heads[0].startswith("【错误】") and heads[1].startswith("【错误】"), "最多列 6 条，错误排在前面", heads)
rank = {"错误": 0, "警告": 1, "提示": 2}
tags = [rank[h[1:3]] for h in heads]
check(tags == sorted(tags) and tags[-1] == 1, "（错误都在警告前面，警告在提示前面）", heads)
one_tip = C.to_chat(R(base(profiles=[("默认", astr_cfg(admins_id=["astrbot"]))])))
check("【提示】1. 「管理员 ID」里没有 QQ 号" in one_tip and "提示：「管理员" not in one_tip, "提示那一项：标签写【提示】，标题里不再重复「提示：」", one_tip)
check("还有 " in txt and "去面板看" in txt and txt.rstrip().endswith("。") and "只读，没改任何设置。" in txt, "多的写「还有 N 条，去面板看」；末行「只读，没改任何设置」", txt[-200:])
check(not _EMOJI.search(txt), "不用 emoji", _EMOJI.findall(txt))
check(txt.split("\n")[0].startswith(f"{C.NAME} v{VER} 体检（AstrBot 4.29.4）：") and "项错误" in txt.split("\n")[0], "第一行：名字 版本 体检（AstrBot 版本）：几项错误、几项警告…", txt.split("\n")[0])
rg = R(base(group=group(cfg=astr_cfg(provider_settings__streaming_response=True)), profiles=[("默认", astr_cfg(provider_settings__streaming_response=True))],
            caps=caps(stream_wrap={"ok": False, "why": ""})))
tg = C.to_chat(rg)
check(st(rg, "astr.streaming") == "error" and st(rg, "own.stream_here") == "error" and tg.count("这一轮不发图") == 1 and "这个群会走流式" in tg,
      "全局那项和本群那项一字不差：聊天里只列一次（列本群那项）", tg)
check(len([ln for ln in C.to_chat(r, max_items=C.PRIVATE_MAX, private=True).split("\n") if ln.startswith("【")]) > C.CHAT_MAX,
      "私聊（AstrBot 管理员）：多列几条（最多 20 条）")
txt2 = C.to_chat(r, panel=False)
check("去面板看" not in txt2 and "私聊发「/表情包 体检」" in txt2, "没有面板时：不叫人去面板（AstrBot 管理员私聊能看全部）")
ok_txt = C.to_chat(ok)
check("没发现问题。" in ok_txt and "正常：" in ok_txt and "【" not in ok_txt, "全过：「正常：…（共 N 项）」「没发现问题」", ok_txt)
lines = C.to_log(r, why="开机")
probs = [x for x in r["items"] if x["status"] in ("error", "warn")]
check(len(lines) == len(probs) + 1 and lines[-1].startswith("体检（开机）：") and all(ln.startswith("体检【") for ln in lines[:-1]),
      "to_log：错误、警告一条一行（提示、正常不写）+ 最后一行汇总", lines[-1])
check(lines[0].startswith("体检【错误】"), "日志里错误在前", lines[:2])
again = C.to_log(r, why="平台加载完", skip_ids={(x["id"], x["status"]) for x in probs})
check(len(again) == 1, "同一个 id + 状态写过一次：下一次只写汇总", again)
check(C.summary_line(r["items"]).startswith("体检：") and "项错误" in C.summary_line(r["items"]) and C.summary_line(ok["items"]) == "体检：没发现问题（发 /表情包 体检 看）",
      "「/表情包 统计」那句：「体检：N 项错误、N 项警告（发 /表情包 体检 看）」", C.summary_line(r["items"]))
vis = C.visible(R(base(group=group(serve_on=False)))["items"], "group:群#zzzz")
check(not any(x["scope"] != "global" for x in vis), "visible：别的群的那几项不给（只给全局的和本群的）")

print("\n[6 打码：输出里没有号码、编的 4 位群号、名字]")
leaky = base(vision={"ok": True, "id": f"vision-{U2}{U3}", "how": "插件配置", "chat_model": False, "missing": "", "image_ok": False,
                     "image_models": [f"m{U4}x"]},
             profiles=[("默认", astr_cfg()), (f"群{G1}专用", astr_cfg(provider_settings__streaming_response=True))],
             caps=caps(stream_wrap={"ok": False, "why": f"出错 {U3}{U3}"}))
r = R(leaky)
blob = C.to_chat(r) + "\n" + "\n".join(C.to_log(r)) + json.dumps(C.public(r), ensure_ascii=False)
check(not fk.find_raw_ids(C.to_chat(r)) and not fk.find_raw_ids("\n".join(C.to_log(r))), "回复、日志里 fk.find_raw_ids 为空（模型 ID、报错里的长数字打掉）", fk.find_raw_ids(blob))
check(G1 not in C.to_chat(r) and G1 not in "\n".join(C.to_log(r)), "配置文件名里拿群号起的名：4 位以上的数字也打掉", [ln for ln in C.to_chat(r).split("\n") if "配置文件" in ln])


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
          "错误、警告各一行（WARNING）+ 一行汇总（INFO）", logged)
    check([t.removeprefix("[表情包懂你] ") for _lv, t in logged] == lines and lines[-1].startswith("体检（开机）："), "boot 返回的就是写进日志的那几行", (lines, logged))
    check(not leaks("\n".join(t for _lv, t in logged)), "日志里没有号码、名字", leaks("\n".join(t for _lv, t in logged)))
    stub.LOGGER.clear()
    await pl.doctor.boot("平台加载完")
    check(len([t for _lv, t in stub.LOGGER.lines if "体检" in t]) == 1, "再跑一次：写过的问题不再写，只有汇总那一行", stub.LOGGER.lines)
    st_txt = pl.panel.stats_text(doctor=await pl.doctor.summary_line(ev_of(G1, U4, role="member")))
    first_line = st_txt.split("\n")[0]
    check(first_line.startswith("（系统提示）鱼力max · 表情包懂你") and "体检：" in first_line and "发 /表情包 体检 看" in first_line,
          "「/表情包 统计」第一行加体检汇总", first_line)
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
    check(x["status"] == "error" and "glm-4v" in x["now"] and "txt" not in x["now"], "没有能看图的模型（没配、没有图片转述模型、拿不到对话模型）：错误，列出勾了图像能力的", x)
    check(st(rep, "own.library") == "warn", "库是空的、没导入过：警告")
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
    check(st(rep, "astr.streaming") == "error" and "这一轮不发图" in it(rep, "astr.streaming")["now"] and st(rep, "cap.stream_wrap") == "warn",
          "包装装不上：流式那一项错误（这一轮不发图）", it(rep, "astr.streaming"))
    snap = await p2.panel.snapshot_async()
    ids = [a["id"] for a in snap.get("alerts") or []]
    check(ids == ["stream", "vision", "empty"] and all(not leaks(a["text"]) for a in snap["alerts"]),
          "面板 state 的醒目提示：会走流式但包装不可用 / 没有看图模型 / 能发的 0 张又没导入过", snap.get("alerts"))
    check(isinstance(snap.get("doctor"), dict) and snap["doctor"]["summary"]["error"] >= 2 and snap["doctor"]["line"].startswith("体检："),
          "state 里带体检条的数据（最近一次全局体检的汇总、头几条问题）", snap.get("doctor"))
    d = await p2.panel.doctor()
    check(set(d) >= {"items", "summary", "faq", "turns", "version", "astrbot"} and len(d["faq"]) == len(C.FAQ), "面板 doctor 接口：三.2 的结构 +「哪里不对」表 + 最近几轮")
    check(not leaks_json(d) and not leaks_json(snap), "doctor 接口、state 的 JSON 里没有号码、名字（时间戳不算）", (leaks_json(d), leaks_json(snap)))
    wd = await p2.panel.web_doctor()
    check(wd["status"] == "ok" and "items" in wd["data"], "web_doctor：{status: ok, data}")
    await p2.terminate()

    ctx3 = stub.FakeContext(providers={"chat1": stub.FakeProvider("chat1")}, chat="chat1")
    ctx3.platform_manager = SimpleNamespace(platform_insts=[Plat(connected=False)])
    p3, _m3 = stub.plugin(Path(tmp) / "c", config=stub.schema_config(), context=ctx3)
    rep = await p3.doctor.report(None, force=True)
    x = it(rep, "model.vision")
    check(x["status"] == "warn" and "在用对话模型认图，每天最多 5 张" in x["why"], "退到对话模型认图：警告", x)
    check(st(rep, "core.platform") == "warn", "QQ 接了、没连上：警告", it(rep, "core.platform"))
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
    check(st(await p4.doctor.report(None, force=True), "core.platform") == "error", "过了开机那一会儿还是一个平台都没有：错误")
    await p4.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(td))

ok_n = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok_n} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
