#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""面板操控（统一做法十一，fishkit 1.3.0）的单测：python tests/test_ctl.py [插件目录 默认上一层]
不用装 AstrBot（main.py / modules/ 走 tests/astrbot_stub.py 的假包）；要 Pillow。号码只用编的 5 位以内的数，名字用编的。
  A 面板改配置（op set_conf / conf_ack，fishkit ConfEdit）：白名单里的几项改得动（改的是插件手上那同一个配置对象、save_config 一次、
    不重载 = 还是同一个实例、库的名额马上按新的算）、回执逐字对、带撤销、审计打码；白名单外的（名单、价格、AstrBot 的）、越界、
    找不到的模型、类型不对的不改、不写盘；被开着的配置弹窗盖回去 → state.conf_overridden 列出来，「知道了」以后不再提示；
    体检的「去改」（go）里是现在的值（不进缓存）
  B 「这一阵」（op hold / unhold，fishkit Holds）：见过的群（SeenGroups，只给 ref 和打码的编号）；某个群「先别发表情包」——
    那个群不给候选（「最近几轮」记「面板设了先别发表情包」）、别的群照给、模型硬写的标记照样擦掉不发图、「/表情包 试」说清楚；
    「/表情包 统计」第一行下面写着（群里只说所有群和本群的）；所有群「先别学新的」—— 新发的表情包不记、「/表情包 收」不收；
    私聊「先别发」只管私聊；「先别学新的」不收私聊；出错的（认不出的 ref / kind / 时长 / id、「开启」关着）一句人话；
    重启（新建一个插件实例读同一个数据目录）以后还在、过期的没了（到点恢复记一笔）；撤销以后恢复；设 / 撤的日志打码
  C 本群不发（群主在群里「/表情包 禁」的）：面板看得到是哪几个群（只给 ref 和群#编号）、能一个个撤（op gunban）
  D exports/ 清理：两个导出同时清、文件被对方先删了也不报错（以前先 exists() 再 stat()，中间被删会抛 FileNotFoundError）
"""

import asyncio
import json
import re
import sys
import tempfile
import time
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
PM = stub.load("modules.panel_mod")
SERVE = stub.load("modules.serve_mod")
fk = main.fk
RES = []

G1, G2, G3 = "7001", "7002", "7003"
U1, U2, U3 = "10001", "20002", "30003"
NAMES = ("阿木", "小橙", "老王", "八楼读书会", "楼下篮球群")
UMO = "napcat:GroupMessage:"
STK = "QWERTY" * 5 + "QW.png"


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:700]}"))
    return bool(c)


def strings(o):
    if isinstance(o, dict):
        return [s for k, v in o.items() for s in [str(k)] + strings(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings(v)]
    return [o] if isinstance(o, str) else []


_HASHY = re.compile(r"s[0-9a-f]{10}|[0-9a-f]{12}|[0-9a-f]{16}|[0-9a-f]{32}|c[a-z2-7]{20,}|data:image/\S+")


def leaks(o):
    texts = [s for s in strings(o) if not _HASHY.fullmatch(s)] if not isinstance(o, str) else [o]
    return [x for x in (G1, G2, G3, U1, U2, U3) + NAMES for s in texts if x in s]


class SaveConf(dict):
    """假的 AstrBotConfig：save_config 记次数（面板改配置走它；两版都不重载插件）"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.saves = 0

    def save_config(self, replace_config=None):
        self.saves += 1


def learned(name, meaning="", usage="", conf=80):
    return {"name": name, "text": "", "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}


def stocked(pl, names=("摸鱼猫", "狗头"), gids=(G1, G2)):
    """库里几张认好的：每张在 gids 几个群里都有人发过（通用的：哪个群都能给）"""
    ids = []
    for i, nm in enumerate(names):
        e = pl.lib.create([f"f:{'H' * 19}{i}.png"], "image", {"md5": "abcdef"[i] * 32, "dh": ""})
        for g in gids:
            for j, said in enumerate(("又要开会了", "不想上班", "上班好累 想摸鱼")):
                pl.lib.use(e, pl.lib.make_ctx(g, pl.lib.hid(f"u{g}{i}{j}"), [said], ""))
        (pl.img_dir / f"{e}.png").write_bytes(I.sticker_png(60 + i))
        pl.lib.set_file(e, f"{e}.png")
        pl.lib.set_learned(e, learned(nm, "上班好累 摸鱼 " + nm, "上班累的时候"), "model")
        ids.append(e)
    return ids


def seg(name):
    return {"type": "image", "data": {"file": name, "sub_type": 1, "url": "http://127.0.0.1:9/" + name}}


def say(gid, uid, text="", sticker=None, name="阿木", role=None, admin=False):
    segs = ([{"type": "text", "data": {"text": text}}] if text else []) + ([seg(sticker)] if sticker else [])
    if role is None:
        return stub.FakeEvent(gid, uid, text, segs=segs, name=name, admin=admin)
    return stub.QQEvent(gid, uid, text, segs=segs, name=name, role=role, admin=admin)


async def offer(pl, gid=G1, uid=U1, said="上班好累 想摸鱼"):
    ev = stub.FakeEvent(gid, uid, said)
    req = stub.ProviderRequest(said)
    await pl.on_llm_req(ev, req)
    return ev, req


def code(ev):
    row = ev.get_extra(SERVE.TURN)
    return row.get("code") if isinstance(row, dict) else None


async def drain(pl):
    while pl._tasks:
        await asyncio.gather(*list(pl._tasks), return_exceptions=True)


def make(tmp, sub="a", conf=None, ctx=None):
    c = SaveConf(stub.schema_config(conf or {"learn": {"vision_provider_id": "vis"}}))
    ctx = ctx or stub.FakeContext(providers={"vis": stub.FakeProvider("vis"), "cheap": stub.FakeProvider("cheap"),
                                             "txt": stub.FakeProvider("txt", ("text",))})
    pl, _m = stub.plugin(Path(tmp) / sub, config=c, context=ctx)
    pl._closed = True
    return pl, c, ctx


# ═════════════════════════════════════════════════════════════════════════
async def part_conf(tmp):
    print("[A 面板改配置（set_conf：白名单 + 按 schema 校验 + save_config，不重载插件）]")
    pl, conf, _ctx = make(tmp, "a")
    check(set(main.CONF_PANEL) == {"learn.vision_provider_id", "learn.daily", "serve.rate_max", "basic.enabled", "serve.streaming",
                                   "serve.qq_sticker", "learn.use_seememe", "serve.yield_images", "serve.plugin_turns"},
          "白名单只放十一.3 那三类：选模型、每日上限这类数字（带范围）、体检 error / warn 指着的单个开关", sorted(main.CONF_PANEL))
    check(main.CONF_PANEL["learn.daily"] == {"min": 0, "max": 500} and main.CONF_PANEL["serve.rate_max"] == {"min": 0, "max": 50},
          "数字的范围跟代码里夹的一样（learn.daily 0～500、serve.rate_max 0～50）")
    check(not [k for k in main.CONF_PANEL if k.endswith(("groups", "skip_users", "price_miss", "price_hit", "price_out", "bot_names"))],
          "号码 / 群号名单、价格（藏着的）、机器人名字这类不在白名单里")
    n0 = len(pl.lib.log)
    stub.LOGGER.clear()
    out = await pl.panel.action({"op": "set_conf", "key": "learn.daily", "value": 7})
    dd = out.get("data") or {}
    check(out["status"] == "ok" and conf["learn"]["daily"] == 7 and pl.config is conf and conf.saves == 1
          and dd["msg"].startswith("改好了：「每天最多认几张（调看图模型的）」10 → 7，马上生效（不用重载插件）。")
          and "别点保存" in dd["msg"] and dd["undo"] == {"op": "set_conf", "key": "learn.daily", "value": 10},
          "改每日上限：改的是插件手上那同一个配置对象、save_config 一次；回执逐字对（原来多少、不用重载、弹窗别点保存）、带撤销", dd.get("msg"))
    check(pl.lib.daily == 7 and pl.learn.cap(False) == 7, "马上生效：库的名额、账本的上限当场按新的算（不用等后台那一秒）", (pl.lib.daily, pl.learn.cap(False)))
    new = [e for e in pl.lib.log[n0:] if e["kind"] == "conf"]
    check(new and new[-1]["text"] == "面板里改了配置「每天最多认几张（调看图模型的）」：10 → 7（save_config，不用重载插件）"
          and "面板里改了配置「每天最多认几张（调看图模型的）」：10 → 7" in stub.LOGGER.text(),
          "审计：「最近动静」记一笔 + 一行日志（改了哪一项、原来 → 现在）", [e["text"] for e in new])
    check(isinstance(dd.get("counts"), dict) and isinstance(dd.get("holds"), dict), "回的是这一页的状态（外壳拿去重画）")
    errs = []
    for body in ({"op": "set_conf", "key": "serve.groups", "value": [G1]}, {"op": "set_conf", "key": "learn.price_miss", "value": 1.0},
                 {"op": "set_conf", "key": "learn.daily", "value": 501}, {"op": "set_conf", "key": "learn.vision_provider_id", "value": "nope"},
                 {"op": "set_conf", "key": "basic.enabled", "value": "off"}, {"op": "set_conf", "key": "provider_settings.streaming_response", "value": False},
                 {"op": "set_conf", "key": "learn.daily", "value": "七"}):
        r = await pl.panel.action(body)
        errs.append(r.get("message") if r["status"] == "error" else "（改了！）")
    check(errs == ["这一项不能在面板里改：去插件配置里改（插件卡片上的齿轮）"] * 2 + ["要在 0～500 之间", "找不到模型「nope」：刷新一下页面再选",
                                                                             "要选开或关", "这一项不能在面板里改：去插件配置里改（插件卡片上的齿轮）", "要填一个数"]
          and conf.saves == 1 and conf["learn"]["daily"] == 7 and conf["learn"]["price_miss"] == 0.0,
          "白名单外的（名单、价格、AstrBot 自己的设置）、越界、找不到的模型、类型不对的：不改、不写盘，一句人话", errs)
    r = await pl.panel.action({"op": "set_conf", "key": "learn.vision_provider_id", "value": "cheap"})
    check(r["status"] == "ok" and conf["learn"]["vision_provider_id"] == "cheap" and (await pl.learn.pick())["id"] == "cheap",
          "选模型：换成现有的另一个模型（马上用它认图）", r.get("data", {}).get("msg"))
    doc = await pl.panel.doctor()
    gv = next(x for x in doc["items"] if x["id"] == "model.vision")["go"]
    gd = next(x for x in doc["items"] if x["id"] == "cost.learn")["go"]
    check(gv["kind"] == "conf" and gv["value"] == "cheap" and gd["value"] == 7 and any(m["id"] == "cheap" for m in doc.get("models") or []),
          "体检的「去改」里是现在的值（go 不进体检缓存，每次现算）；选模型那条带 models", (gv, gd.get("value")))
    r = await pl.panel.action({"op": "set_conf", "key": "learn.daily", "value": 7})
    check(r["status"] == "ok" and r["data"]["msg"] == "「每天最多认几张（调看图模型的）」本来就是 7，没改。" and not r["data"].get("undo") and conf.saves == 2,
          "改成跟现在一样的：照实说、不写盘", r.get("data", {}).get("msg"))
    conf["learn"]["daily"] = 10  # 配置弹窗先开着、后点了保存：整份旧值盖回去
    st = pl.panel.snapshot()
    check([x["key"] for x in st["conf_overridden"]] == ["learn.daily"] and st["conf_overridden"][0]["want"] == 7,
          "被配置弹窗盖回去：state.conf_overridden 列出来（面板顶上挂一条「再改一次」「知道了」）", st["conf_overridden"])
    r = await pl.panel.action({"op": "conf_ack", "key": "learn.daily"})
    check(r["status"] == "ok" and r["data"]["conf_overridden"] == [] and r["data"]["msg"] == "好，这一项不再提示。", "「知道了」以后不再提示")
    r = await pl.panel.action({"op": "set_conf", "key": "basic.enabled", "value": False})
    doc = await pl.panel.doctor()
    en = next(x for x in doc["items"] if x["id"] == "core.enabled")
    check(r["status"] == "ok" and en["status"] == "warn" and en["go"]["kind"] == "conf" and en["go"]["value"] is False
          and en["go"]["hash"] == "/extension?open_config=astrbot_plugin_fatfish_sticker",
          "改开关：「开启」关着那条体检带就地打开的控件，也给配置弹窗的直达地址（体检缓存跟着作废：马上看得到）", en.get("go"))
    await pl.panel.action({"op": "set_conf", "key": "basic.enabled", "value": True})
    nogo = [x["id"] for x in doc["items"] if x.get("ref") and not x.get("go")]
    check(not nogo, "体检每一条有 ref 的都带「去改」", nogo)
    check(not leaks(stub.LOGGER.text()) and not leaks(st), "日志、state 里没有号码、名字")
    await pl.terminate()


async def part_holds(tmp):
    print("\n[B 「这一阵」：先别发表情包 / 先别学新的（fishkit Holds：到点自己恢复、撤销、重启还在）]")
    pl, conf, ctx = make(tmp, "h")
    ids = stocked(pl)
    for g, nm in ((G1, "八楼读书会"), (G2, "楼下篮球群")):
        ev = say(g, U2, "大家好", name="小橙")
        ev.message_obj.group = type("G", (), {"group_name": nm})()
        await pl.on_group(ev)
    st = pl.panel.snapshot()
    refs = {pl.masker.gid(g): pl.masker.key("g", g) for g in (G1, G2)}
    seen = st["seen"]
    check(len(seen) == 2 and {x["show"] for x in seen} == set(refs) and all(re.fullmatch(r"g:[a-z]{12}", x["ref"]) for x in seen)
          and all(x["name"].endswith("…") for x in seen) and not leaks(seen),
          "见过的群（SeenGroups）：只有 ref（masker.key）、群#编号、打码的群名（前 2 个字 + …），没有群号、完整群名", seen)
    full = pl.panel.snapshot(full=True)["seen"]
    check(sorted(x.get("raw_id") for x in full) == sorted([G1, G2]), "显示完整号码时同一条里多 raw_id（原号只在本插件的数据目录里）")
    check(st["holds"] == {"rows": [], "n": 0} and HOLD_KINDS_OK, "state 带「这一阵」：现在没有临时设置")
    ref1 = refs[pl.masker.gid(G1)]
    ev, req = await offer(pl, G1)
    check(ev.get_extra(SERVE.CANDS), "（没设之前：7001 照常给候选）")

    stub.LOGGER.clear()
    n0 = len(pl.lib.log)
    out = await pl.panel.action({"op": "hold", "kind": "nosend", "scope": ref1, "hours": 2})
    dd = out.get("data") or {}
    show1 = pl.masker.gid(G1)
    check(out["status"] == "ok" and dd["msg"].startswith(f"好了：{show1} 先别发表情包，到") and "（2 小时）自己恢复。" in dd["msg"]
          and dd["msg"].endswith("这期间回话照常，只是不挑图、不发图。") and dd["undo"] == {"op": "unhold", "id": f"nosend|{ref1}"},
          "设好了：回执写哪个群、到几点、多久、这期间怎样；带撤销", dd.get("msg"))
    rows = dd["holds"]["rows"]
    check(len(rows) == 1 and rows[0]["where"] == show1 and rows[0]["what"] == "先别发表情包" and 7100 < rows[0]["left"] <= 7200
          and rows[0]["undo"] == {"op": "unhold", "id": f"nosend|{ref1}"} and not leaks(rows),
          "「现在临时生效的」列出来（群#编号 · 先别发表情包 · 到几点 · 还剩多久 · 撤销），没有群号", rows)
    check(not leaks(pl.state.data.get("holds")) and ref1 in json.dumps(pl.state.data.get("holds")),
          "存档里存的是群的加盐编号（masker.key），不放原号")
    logs = [ln for ln in stub.LOGGER.text().split("\n") if "面板设了" in ln]
    check(logs and f"面板设了「{show1} 先别发表情包」" in logs[0] and not leaks("\n".join(logs))
          and any(e["kind"] == "hold" for e in pl.lib.log[n0:]), "设：一行日志 +「最近动静」一笔（只有群#编号）", logs)
    ev, req = await offer(pl, G1)
    check(not ev.get_extra(SERVE.CANDS) and req.extra_user_content_parts == [] and code(ev) == "paused"
          and "面板设了先别发表情包（到" in ev.get_extra(SERVE.TURN)["text"],
          "7001 真的不给候选了；「最近几轮」记「面板设了先别发表情包（到几点）」", ev.get_extra(SERVE.TURN))
    ev2, _r2 = await offer(pl, G2)
    check(ev2.get_extra(SERVE.CANDS), "7002（没设）照常给候选")
    ev3 = stub.FakeEvent(G1, U1, "上班好累")
    ev3.set_extra(SERVE.CANDS, [{"id": ids[0], "name": "摸鱼猫"}])  # 设之前那一轮已经给了候选：模型回完、放图之前才设的
    resp = stub.LLMResponse("我也想摸鱼[表情包:1]")
    await pl.on_llm_resp(ev3, resp)
    ev3.set_result(stub.FakeResult([stub.Plain(resp.completion_text)]))
    await pl.on_decorate(ev3)
    chain = ev3.get_result().chain
    check(not any(isinstance(c, stub.Image) for c in chain) and "表情包" not in "".join(getattr(c, "text", "") for c in chain),
          "模型回完、放图之前那一刻才设的也拦：标记擦掉、不放图（回话照常）", [getattr(c, "text", c) for c in chain])
    tried = await pl.doctor.try_cmd(say(G1, U1, "/表情包 试 上班好累", role="owner"), "上班好累")
    check("这一轮根本不给：面板设了先别发表情包（到" in tried and "能撤销" in tried, "「/表情包 试」说清楚：这一轮根本不给（面板设了先别发）", tried)
    s1 = pl.panel.stats_text(event=say(G1, U1, "/表情包 统计")).split("\n")
    s2 = pl.panel.stats_text(event=say(G2, U1, "/表情包 统计")).split("\n")
    check(s1[1].startswith(f"临时 1 条：{show1} 先别发表情包（到") and not s2[1].startswith("临时"),
          "「/表情包 统计」第一行下面写着现在的临时设置（十一.6）；别的群里不点这个群的（统一做法一.2）", (s1[:2], s2[:2]))

    print("  —— 所有群「先别学新的」、私聊「先别发」、出错的")

    async def fake_fetch(ref):
        await asyncio.sleep(0)
        return I.sticker_png(77)

    pl.collect.fetch = fake_fetch
    out = await pl.panel.action({"op": "hold", "kind": "nolearn", "scope": "*", "until": "morning"})
    check(out["status"] == "ok" and out["data"]["msg"].startswith("好了：所有群先别学新的，到") and "这期间那里新发的表情包先不记" in out["data"]["msg"],
          "所有群先别学新的，到明早 8 点", out.get("data", {}).get("msg"))
    n_items = len(pl.lib.items)
    await pl.on_group(say(G2, U1, "", sticker=STK))
    await pl.on_group(say(G2, U3, "", sticker=STK, name="老王"))
    await drain(pl)
    check(len(pl.lib.items) == n_items and not pl.lib.by_key("f:" + STK) and pl.collect.chat[G2],
          "群友发的表情包：不记、不下载、不算人头（聊天照样进缓存给「找」用）", len(pl.lib.items) - n_items)
    took = await pl.intake.take(say(G2, U1, "/表情包 收", sticker=STK, role="owner"))
    check("面板设了所有群先别学新的" in took and "收" in took and "撤销" in took, "群主「/表情包 收」也先不收（群里的人改不松：谁更严听谁的）", took)
    r = await pl.panel.action({"op": "hold", "kind": "nolearn", "scope": "p", "hours": 1})
    check(r["status"] == "error" and r["message"].startswith("私聊本来就不记表情包"), "「先别学新的」不收私聊（私聊本来就不记）", r)
    r = await pl.panel.action({"op": "hold", "kind": "nosend", "scope": "p", "hours": 1})
    evp, _rp = await offer(pl, "")
    check(r["status"] == "ok" and r["data"]["msg"].startswith("好了：私聊先别发表情包") and not evp.get_extra(SERVE.CANDS) and code(evp) == "paused",
          "私聊「先别发表情包」：私聊不给候选", (r.get("data", {}).get("msg"), code(evp)))
    ev2, _r2 = await offer(pl, G2)
    check(ev2.get_extra(SERVE.CANDS), "私聊那条不管群（7002 照给）；「所有群」那条也不管私聊")
    bad = []
    for body, want in (({"op": "hold", "kind": "nosend", "scope": "g:zzzzzzzzzzzz", "hours": 1}, PM.STALE),
                       ({"op": "hold", "kind": "mute", "scope": "*", "hours": 1}, "不认识的操作"),
                       ({"op": "hold", "kind": "nosend", "scope": "*", "hours": "两小时"}, "时长看不懂：写小时数（比如 2）"),
                       ({"op": "hold", "kind": "nosend", "scope": "*"}, "要选多久"),
                       ({"op": "unhold", "id": "x"}, PM.STALE), ({"op": "unhold", "id": "quiet|*"}, PM.STALE)):
        r = await pl.panel.action(body)
        if r["status"] != "error" or r["message"] != want:
            bad.append((body, r))
    check(not bad, "认不出的群 ref（页面过期了）、kind、时长、id：error、一句人话", bad)
    r = await pl.panel.action({"op": "hold", "kind": "nosend", "scope": "*", "hours": 500})
    check(r["status"] == "ok" and "按最长 72 小时截了" in r["data"]["msg"], "超过最长 72 小时：截了、照实说", r.get("data", {}).get("msg"))
    await pl.panel.action({"op": "unhold", "id": "nosend|*"})
    conf["basic"]["enabled"] = False
    r = await pl.panel.action({"op": "hold", "kind": "nosend", "scope": "*", "hours": 1})
    check(r["status"] == "error" and "「开启 鱼力max · 表情包懂你」关着" in r["message"] and "插件卡片上的齿轮" in r["message"],
          "「开启」关着：不让设（设了也不生效），说清楚去哪打开", r)
    conf["basic"]["enabled"] = True

    print("  —— 重启以后还在、过期的没了、撤销以后恢复")
    pl.holds.add("nosend", refs[pl.masker.gid(G2)], hours=1, show=pl.masker.gid(G2), now=time.time() - 7200)  # 两小时前设的一小时：早过期了
    pl.state.save(force=True)
    p2, _c2, _x2 = make(tmp, "h", conf=dict(conf), ctx=ctx)
    stub.LOGGER.clear()
    rows2 = p2.panel.snapshot()["holds"]["rows"]
    kinds = sorted((r["kind"], r["gk"]) for r in rows2)
    check(kinds == sorted([("nosend", ref1), ("nolearn", "*"), ("nosend", "p")]) and "到点了，恢复" in stub.LOGGER.text(),
          "新的插件实例读同一个数据目录（跟重启 / 重载一样）：没到点的三条还在，过期的那条没了（到点恢复记一笔）", kinds)
    stocked(p2)
    ev, _r = await offer(p2, G1)
    check(not ev.get_extra(SERVE.CANDS) and code(ev) == "paused", "重启以后照样拦（存的是绝对时间）")
    check(len(p2.panel.snapshot()["seen"]) == 2, "见过的群重启以后还在（选群下拉不空）")
    stub.LOGGER.clear()
    out = await p2.panel.action({"op": "unhold", "id": f"nosend|{ref1}"})
    ev, _r = await offer(p2, G1)
    check(out["status"] == "ok" and out["data"]["msg"].startswith(f"撤销了：{show1} 先别发表情包（原来到") and ev.get_extra(SERVE.CANDS)
          and f"面板撤销了「{show1} 先别发表情包」" in stub.LOGGER.text(),
          "撤销：恢复（又给候选）、回执、日志", out.get("data", {}).get("msg"))
    out = await p2.panel.action({"op": "unhold", "id": f"nosend|{ref1}"})
    check(out["status"] == "ok" and out["data"]["msg"] == "那一条已经没了（到点了，或者撤过了）。", "撤过的再撤：照实说")
    check(not leaks(stub.LOGGER.text()) and not leaks(p2.panel.snapshot()), "日志、state 里没有号码、名字（群只有群#编号）")
    await p2.terminate()
    await pl.terminate()


HOLD_KINDS_OK = set(PM.HOLD_KINDS) == {"nosend", "nolearn"} and main.HOLD_KINDS is PM.HOLD_KINDS


async def part_gunban(tmp):
    print("\n[C 本群不发（群主在群里禁的）：面板看得到是哪几个群、能一个个撤]")
    pl, _conf, _ctx = make(tmp, "g")
    ids = stocked(pl)
    k1, k2 = f"{UMO}{G1}", f"{UMO}{G2}"
    pl.lib.group_ban(ids[0], k1, True, who="群主", where=pl.masker.gid(G1))
    pl.lib.group_ban(ids[0], k2, True, who="群管理员", where=pl.masker.gid(G2))
    st = pl.panel.snapshot()
    row = next(r for r in st["list"] if r["id"] == ids[0])
    check(row["off_groups"] == 2 and sorted(x["show"] for x in row["off"]) == sorted([pl.masker.gid(G1), pl.masker.gid(G2)])
          and not leaks(row["off"]) and all("raw" not in x for x in row["off"]),
          "列表里那张：2 个群里不发，off 给 ref + 群#编号（不回群号）", row.get("off"))
    full = pl.panel.snapshot(full=True)
    rowf = next(r for r in full["list"] if r["id"] == ids[0])
    check(sorted(x.get("raw") for x in rowf["off"]) == sorted([G1, G2]), "显示完整号码时多 raw")
    ref = next(x["ref"] for x in row["off"] if x["show"] == pl.masker.gid(G1))
    out = await pl.panel.action({"op": "gunban", "id": ids[0], "ref": ref})
    check(out["status"] == "ok" and not pl.lib.is_off(ids[0], k1) and pl.lib.is_off(ids[0], k2)
          and out["data"]["msg"].startswith(f"#{pl.lib.get(ids[0])['no']} 在 {pl.masker.gid(G1)} 又能发了"),
          "点「这个群能发了」：只撤那一个群的（另一个群照旧不发）", out.get("data", {}).get("msg"))
    check(pl.lib.log[-1]["kind"] == "gunban" and "面板" in pl.lib.log[-1]["text"] and not leaks(pl.lib.log[-1]["text"]), "动态记录：「面板」撤的（只有群#编号）")
    r = await pl.panel.action({"op": "gunban", "id": ids[0], "ref": ref})
    r2 = await pl.panel.action({"op": "gunban", "id": ids[0], "ref": "g:nopenopenope"})
    check(r["status"] == "error" and r2["status"] == "error" and "刷新" in r2["message"], "撤过的、认不出的 ref：error、一句人话", (r, r2))
    await pl.terminate()


def part_prune(tmp):
    print("\n[D exports/ 清理：两个导出同时清，文件被对方先删了也不报错]")

    class Gone:
        """假的导出文件：glob 里还在、is_file() 还是 True，下一次 stat() 就没了（另一个导出刚把它删了）"""

        def __init__(self, name, t):
            self.name, self.t, self.calls, self.unlinked = name, t, 0, False

        def is_file(self):
            return True

        def stat(self):
            self.calls += 1
            if self.calls >= 1:
                raise FileNotFoundError(self.name)
            return type("S", (), {"st_mtime": self.t})()

        def unlink(self):
            raise FileNotFoundError(self.name)

    class Real(Gone):
        def stat(self):
            return type("S", (), {"st_mtime": self.t})()

        def unlink(self):
            self.unlinked = True

    old = time.time() - 3600
    files = [Real(f"{PM.EXPORT_NAME}-{i}.zip", old - i) for i in range(8)] + [Gone(f"{PM.EXPORT_NAME}-gone.zip", old)]

    class Dir:
        def glob(self, pat):
            return list(files)

    err = None
    try:
        PM.PanelMod._prune_exports(Dir(), None)
    except Exception as e:  # noqa: BLE001
        err = e
    check(err is None, "被对方先删掉的那份（stat 抛 FileNotFoundError）：跳过，不报错（以前 exists() 和 stat() 之间被删会抛）", repr(err))
    check(sum(1 for f in files if getattr(f, "unlinked", False)) == 3, "别的照样清：只留最近 5 份（这 8 份里最旧的 3 份删了）",
          [f.name for f in files if getattr(f, "unlinked", False)])
    check(PM.PanelMod._mtime(Path(tmp) / "没有这个文件.zip") == 0, "_mtime：文件没了 → 0（不抛）")


with tempfile.TemporaryDirectory() as td:
    asyncio.run(part_conf(td))
    asyncio.run(part_holds(td))
    asyncio.run(part_gunban(td))
    part_prune(td)

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
