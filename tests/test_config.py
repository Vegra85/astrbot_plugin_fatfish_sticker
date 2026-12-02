#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置分层（统一做法二）的单测：python tests/test_config.py [插件目录 默认上一层]
不用装 AstrBot。看的是 _conf_schema.json 和 core/conf.py 的 CONF_TIERS（每个键归成「新手看得到 / 高级 / 开关」）：
- 分类表跟 schema 两头对得上 —— 以后每加一个配置键都要在 CONF_TIERS 里登记（放对组、挂对 condition），不然这里红
- 新手默认能看到 4 项（≤ 8，不算 show_advanced / show_section），‼️ 2 处（≤ 3）；打开所有「显示高级项」、「还要调别的」选上
  「记哪些表情包」以后，除了 invisible 的（价格三项、老的「显示全部分组」）每一项都看得到
- v0.3.0（统一做法十.3）：最外层「还要调别的」下拉框（show_section）、collect 整组挂在它上面；老的最外层 show_advanced 留着、invisible；
  「开启」收进总开关组的「显示高级项」；组里的开关都叫「显示高级项」；价格三项 invisible
- v0.1.0 的 16 个键都在，组和类型都没变；批次 1 加的 learn.send_usage 挂在 learn 的高级项下面
- condition 只看同一层的键；没有键叫 hint；obvious_hint 都配了 hint；hint ≤ 120 字、不写版本号；type 只用 AstrBot 认的 10 种
显不显示照 AstrBot WebUI 的算法（跟 _fishkit 的契约检查一样）：condition 拿被比的键的默认值比（没写 default 按类型补），全等比较。
"""

import json
import re
import sys
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))

from core.conf import ADVANCED, BASIC, CONF_TIERS, SWITCH, tier_of  # noqa: E402

RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


SCHEMA = json.loads((D / "_conf_schema.json").read_text(encoding="utf-8-sig"))
TYPES = {"int", "float", "bool", "string", "text", "list", "file", "object", "template_list", "dict"}
PYT = {"int": int, "float": (int, float), "bool": bool, "string": str, "text": str, "list": list, "file": list,
       "object": dict, "template_list": list, "dict": dict}
TYPE_DEFAULT = {"int": 0, "float": 0.0, "bool": False, "string": "", "text": "", "list": [], "file": [], "object": {},
                "template_list": [], "dict": {}}
MISSING = object()
# v0.1.0 的 16 个键：组.键 → 类型（不许改名、挪组、改类型：改了老用户这一项的值会丢）
V010 = {
    "basic.enabled": "bool", "basic.groups": "list",
    "collect.min_people": "int", "collect.skip_ai": "bool", "collect.rule_screenshot": "bool", "collect.rule_text": "bool",
    "collect.rule_photo": "bool",
    "learn.daily": "int", "learn.vision_provider_id": "string", "learn.use_seememe": "bool", "learn.bot_names": "list",
    "learn.bot_look": "string",
    "serve.cands": "int", "serve.cooldown_min": "int", "serve.rate_max": "int", "serve.rate_window_min": "int",
}
LATER = {"learn.send_usage": "bool", "learn.extra_rules": "text", "serve.streaming": "bool",
         "serve.qq_sticker": "bool", "serve.yield_images": "string",
         "serve.scope": "string", "serve.private": "bool", "serve.plugin_turns": "bool",
         "collect.groups": "list", "collect.min_people_mface": "int", "collect.skip_users": "list",
         "learn.review": "string", "serve.groups": "list"}  # 后来加的（批次 1、3、4、5、6、7）：同样只增不减


def leaves(items, prefix=""):
    """{组.键: 节点}（只要叶子，分组本身不算）"""
    out = {}
    for k, v in items.items():
        if isinstance(v, dict) and v.get("type") == "object":
            out.update(leaves(v.get("items") or {}, prefix + k + "."))
        else:
            out[prefix + k] = v
    return out


def nodes(items, prefix=""):
    """{路径: 节点}（分组和叶子都算）"""
    out = {}
    for k, v in items.items():
        out[prefix + k] = v
        if isinstance(v, dict) and v.get("type") == "object":
            out.update(nodes(v.get("items") or {}, prefix + k + "."))
    return out


def default_of(items, key, override):
    """condition 里的键（同一层，可以「同组键.子键」往下）的值：override 里有就用它（模拟用户打开了开关），不然用默认值"""
    cur, parts = items, str(key).split(".")
    for i, part in enumerate(parts):
        node = cur.get(part) if isinstance(cur, dict) else None
        if not isinstance(node, dict):
            return MISSING
        if i == len(parts) - 1:
            if id(node) in override:
                return override[id(node)]
            return node["default"] if "default" in node else TYPE_DEFAULT.get(node.get("type"), MISSING)
        if node.get("type") != "object":
            return MISSING
        cur = node.get("items") or {}
    return MISSING


def same(a, b):
    """照 WebUI 的 !== 比：true 不等于 1，也不等于 "true" """
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return type(a) is type(b) and a == b


def visibility(schema, override=None):
    """→ ({路径: 看不看得到}（分组和叶子都有）, [condition 引用不到的路径])"""
    override = override or {}
    seen, bad = {}, []

    def walk(items, prefix, vis):
        for k, v in items.items():
            p = prefix + k
            vv = vis and not v.get("invisible")
            for ck, cv in (v.get("condition") or {}).items():
                dv = default_of(items, ck, override)
                if dv is MISSING:
                    bad.append(f"{p} → {ck}")
                    vv = False
                elif not same(dv, cv):
                    vv = False
            seen[p] = vv
            if v.get("type") == "object":
                walk(v.get("items") or {}, p + ".", vv)

    walk(schema, "", True)
    return seen, bad


LEAVES = leaves(SCHEMA)
NODES = nodes(SCHEMA)
VIS, BAD_REF = visibility(SCHEMA)

# ═════════════════════════════════════════════════════════════════════════
print("[1 分类表（core/conf.py 的 CONF_TIERS）跟 _conf_schema.json 两头对得上]")
missing = sorted(set(LEAVES) - set(CONF_TIERS))
extra = sorted(set(CONF_TIERS) - set(LEAVES))
check(not missing, "schema 里的每一项都在分类表里登记了（以后加键要登记：放对组、挂对 condition）", missing)
check(not extra, "分类表里没有 schema 里已经没了的键（配置键只增不减）", extra)
check(set(CONF_TIERS.values()) <= {BASIC, ADVANCED, SWITCH}, "每一项只归成 basic / advanced / switch 三种之一", set(CONF_TIERS.values()))
check(tier_of("learn.bot_look") == ADVANCED and tier_of("serve.rate_max") == BASIC and tier_of("没有这个") == "", "tier_of 查得到、查不到给空")
switches = sorted(k for k in LEAVES if k.split(".")[-1] in ("show_advanced", "show_section"))
check(switches == ["basic.show_advanced", "learn.show_advanced", "serve.show_advanced", "show_advanced", "show_section"]
      and all(CONF_TIERS[k] == SWITCH for k in switches),
      "开关一共五个：三组里各一个「显示高级项」、最外层的「还要调别的」下拉框、最外层老的「显示全部分组」（藏着）", switches)

# ═════════════════════════════════════════════════════════════════════════
print("\n[2 新手默认看得到的：4 项（≤ 8），‼️ 2 处（≤ 3）]")
UI = ("show_advanced", "show_section")
shown = sorted(k for k, v in LEAVES.items() if VIS[k] and k.split(".")[-1] not in UI)
want = sorted(k for k, t in CONF_TIERS.items() if t == BASIC)
check(shown == want, "默认看得到的正好是分类表里标 basic 的那几项（算法照 AstrBot WebUI：condition 拿默认值全等比）", (shown, want))
check(shown == sorted(["basic.groups", "learn.vision_provider_id", "learn.daily", "serve.rate_max"]),
      "就是这 4 项：群名单、看图模型、每天认几张、每个群最多发几张（「开启」收进了高级项，十.3）", shown)
check(len(shown) <= 8, f"新手默认能看到 {len(shown)} 项（约定 ≤ 8）")
adv_shown = [k for k, t in CONF_TIERS.items() if t == ADVANCED and VIS[k]]
check(not adv_shown, "标 advanced 的默认都藏着", adv_shown)
obvious = sorted(p for p, v in NODES.items() if VIS[p] and v.get("obvious_hint") and v.get("hint"))
check(obvious == ["basic.groups", "learn.vision_provider_id"], "‼️ 只有两处：默认露出的第一项「只在这些群里开」（第一次用，十一.7）、看图模型（最该选）", obvious)
check(len(obvious) <= 3, f"默认看得到的 ‼️ {len(obvious)} 处（约定 ≤ 3）")
gh0 = str(LEAVES["basic.groups"].get("hint", ""))
check("第一次用：" in gh0 and not gh0.startswith("第一次用") and "第一次用" not in str(SCHEMA["basic"].get("hint", "")) and not SCHEMA["basic"].get("obvious_hint"),
      "「第一次用」挂在默认露出的第一项「只在这些群里开」上、先说这一项管什么（十一.7；sticker-24 的「第一次用先看这里」，不用只读的假字段）；组上不再挂",
      (gh0, SCHEMA["basic"].get("hint")))
vh = str(LEAVES["learn.vision_provider_id"].get("hint", ""))
check(vh.startswith("最该选的一项：") and "留空 = 先用 AstrBot 的「图片转述模型」" in vh and "对话模型（往往最贵）" in vh,
      "看图模型的 hint：「最该选的一项：」开头，写明留空先用图片转述模型、再用对话模型（往往最贵）", vh)
long_h80 = [(p, len(str(v.get("hint") or ""))) for p, v in NODES.items() if len(str(v.get("hint") or "")) > 80]
check(not long_h80, "说明都不超过 80 个字（十一.7：长的拆短、细节在 docs）", long_h80)
check(LEAVES["learn.vision_provider_id"].get("_special") == "select_provider", "看图模型用 select_provider 下拉选")
dh = str(LEAVES["learn.daily"].get("hint", ""))
check("失败的不算" in dh and "北京时间" not in dh and "退到对话模型认图时最多 5 张" in dh,
      "每天认几张的 hint：失败的不算、藏着的规则写明（退到对话模型认图时最多 5 张，十一.7）；不写「按北京时间」", dh)
on = {id(v): True for k, v in LEAVES.items() if k.split(".")[-1] == "show_advanced"}
on[id(SCHEMA["show_section"])] = "collect"
VIS_ON, _ = visibility(SCHEMA, on)
hidden = sorted(k for k in LEAVES if not VIS_ON[k])
invisible = sorted(k for k, v in LEAVES.items() if v.get("invisible"))
check(hidden == invisible == ["learn.price_hit", "learn.price_miss", "learn.price_out", "show_advanced"],
      "三组的「显示高级项」都打开、「还要调别的」选「记哪些表情包」：除了 invisible 的（价格三项、老的「显示全部分组」）每一项都看得到", hidden)
print("  —— v0.3.0（十.3）：还要调别的、开启收进高级项、藏起来的 ——")
ss = SCHEMA.get("show_section") or {}
check(ss.get("type") == "string" and ss.get("default") == "none" and ss.get("options") == ["none", "collect"] and ss.get("labels") == ["不调", "记哪些表情包"]
      and ss.get("description") == "还要调别的" and ss.get("hint") == "选哪块就只显示哪块；不调 = 收起来，改过的照样生效。"
      and not ss.get("condition") and list(SCHEMA).index("show_section") == list(SCHEMA).index("collect") - 1,
      "最外层「还要调别的」：string、默认 none、options none / collect、labels 不调 / 记哪些表情包，紧挨在 collect 组前面", ss)
# 体检、常见问题里「去哪改」交给 fishkit 的位置表（照 schema 写下拉框那一项的名字）：test_checkup 对
col = SCHEMA["collect"]
check(col.get("condition") == {"show_section": "collect"} and "collapsed" not in col,
      "collect 整组挂在「还要调别的」=「记哪些表情包」上，去掉了 collapsed（选了就该直接摊开）", {k: col.get(k) for k in ("condition", "collapsed")})
sa0 = SCHEMA["show_advanced"]
check(sa0.get("invisible") is True and sa0.get("type") == "bool" and sa0.get("default") is False,
      "老的最外层「显示全部分组」（show_advanced）留着、invisible（老配置键只能藏不能删）", sa0)
en = LEAVES["basic.enabled"]
bi = list(SCHEMA["basic"]["items"])
check(en.get("condition") == {"show_advanced": True} and not en.get("obvious_hint") and tier_of("basic.enabled") == ADVANCED
      and bi == ["groups", "show_advanced", "enabled"] and "插件卡片右上的开关" in str(en.get("hint")) and "点「停用」" not in str(en.get("hint")),
      "「开启」总开关收进总开关组的「显示高级项」（排在开关后面）；hint 写了也可以关掉插件卡片右上的开关（WebUI 上没有叫「停用」的按钮）", (bi, en))
check("「开启" in str(LEAVES["basic.show_advanced"].get("hint")), "总开关组的「显示高级项」写明收着的是「开启」（体验调研：让人知道点了出什么）",
      LEAVES["basic.show_advanced"].get("hint"))
prices = [k for k in LEAVES if ".price_" in k]
check(len(prices) == 3 and all(LEAVES[k].get("invisible") is True and LEAVES[k].get("condition") == {"show_advanced": True} for k in prices),
      "价格三项 invisible（不在配置页显示、改过的照样生效）", prices)

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 老键只增不减：v0.1.0 的 16 个键都在，组和类型都没变]")
gone = [k for k in V010 if k not in LEAVES]
check(not gone and len(V010) == 16, "16 个键一个不少（没改名、没挪组）", gone)
changed = [(k, LEAVES[k].get("type"), t) for k, t in {**V010, **LATER}.items() if k in LEAVES and LEAVES[k].get("type") != t]
check(not changed, "类型都没变（改类型 = 老用户的值对不上）", changed)
check("learn.send_usage" in LEAVES and LEAVES["learn.send_usage"].get("condition") == {"show_advanced": True}, "批次 1 加的 learn.send_usage 还在 learn 组，挂在这一组的高级项下面")
xr = LEAVES.get("learn.extra_rules") or {}
check(xr.get("type") == "text" and xr.get("default") == "" and xr.get("condition") == {"show_advanced": True} and tier_of("learn.extra_rules") == ADVANCED,
      "批次 3 加的 learn.extra_rules（另外还不收什么）：text、默认空、learn 组的高级项", xr)
ss = LEAVES.get("serve.streaming") or {}
check(ss.get("type") == "bool" and ss.get("default") is True and ss.get("condition") == {"show_advanced": True} and tier_of("serve.streaming") == ADVANCED
      and ss.get("description") == "开着流式输出时也发：说完再单独补一张",
      "批次 4 加的 serve.streaming（开着流式输出时也发）：bool、默认开、serve 组的高级项", ss)
qs = LEAVES.get("serve.qq_sticker") or {}
check(qs.get("type") == "bool" and qs.get("default") is True and qs.get("condition") == {"show_advanced": True} and tier_of("serve.qq_sticker") == ADVANCED
      and "表情包样式" in str(qs.get("description")) and "关掉" in str(qs.get("hint")),
      "批次 5 加的 serve.qq_sticker（QQ 上发成表情包样式）：bool、默认开、serve 组的高级项，hint 写了关掉会怎样（退路）", qs)
yi = LEAVES.get("serve.yield_images") or {}
check(yi.get("type") == "string" and yi.get("default") == "yield" and yi.get("options") == ["yield", "both"]
      and yi.get("labels") == ["只发别的插件那张", "两张都发"]
      and len(yi.get("subtitles") or []) == 2 and yi.get("condition") == {"show_advanced": True} and tier_of("serve.yield_images") == ADVANCED,
      "批次 5 加的 serve.yield_images（别的插件这一条也发图时）：options yield / both、labels 只发别的插件那张 / 两张都发（v0.3.0 起不写「我让」）、"
      "默认 yield、serve 组的高级项", yi)
check(list((SCHEMA["serve"].get("items") or {}))[-6:] == ["qq_sticker", "yield_images", "scope", "private", "plugin_turns", "groups"],
      "新键加在 serve 组最后（老键的先后不动；批次 5 的两个后面接着批次 6 的三个、批次 7 的 groups）", list(SCHEMA["serve"].get("items") or {}))
sc = LEAVES.get("serve.scope") or {}
check(sc.get("type") == "string" and sc.get("default") == "group_plus_common" and sc.get("options") == ["group_plus_common", "all", "group_only"]
      and sc.get("labels") == ["本群用过的 + 通用的", "所有群共用", "只发本群用过的"] and len(sc.get("subtitles") or []) == 3
      and sc.get("condition") == {"show_advanced": True} and tier_of("serve.scope") == ADVANCED,
      "批次 6 加的 serve.scope（表情包在哪些群能发）：三个选项、中文 labels、各一句 subtitles，默认「本群用过的 + 通用的」，serve 组的高级项", sc)
pv = LEAVES.get("serve.private") or {}
check(pv.get("type") == "bool" and pv.get("default") is True and pv.get("condition") == {"show_advanced": True} and tier_of("serve.private") == ADVANCED
      and "好几个群都在用" in str(pv.get("hint")) and "不带任何群里的聊天" in str(pv.get("hint")),
      "批次 6 加的 serve.private（私聊里也发）：bool、默认开、高级项，hint 写了只给通用的图、不带群聊", pv)
pt = LEAVES.get("serve.plugin_turns") or {}
check(pt.get("type") == "bool" and pt.get("default") is False and pt.get("condition") == {"show_advanced": True} and tier_of("serve.plugin_turns") == ADVANCED,
      "批次 6 加的 serve.plugin_turns（别的插件让模型回话时也给候选）：bool、默认关（从轻）、高级项", pt)
gh = str(LEAVES["basic.groups"].get("hint") or "")
check("私聊一律不管" not in gh and "按会话停用" not in gh and gh.startswith("管在哪些群开") and len(gh) <= 80,
      "basic.groups 的 hint：先说这一项管什么，再说第一次用（≤ 80 字）；不再写「也可以在 AstrBot 里按会话停用」（那个地方两版叫法不一样，指错过）", gh)
print("  —— 批次 7 的五个新键 ——")
for k, d in (("collect.groups", "只在这些群里收"), ("serve.groups", "只在这些群里发")):
    v = LEAVES.get(k) or {}
    check(v.get("type") == "list" and v.get("default") == [] and tier_of(k) == ADVANCED and str(v.get("description", "")).startswith(d)
          and "两边都有的群" in str(v.get("hint")), f"批次 7 加的 {k}（{d}）：list、默认空（= 跟总开关的名单一样）、高级项，hint 写了两边都填只在两边都有的群里", v)
check((LEAVES.get("serve.groups") or {}).get("condition") == {"show_advanced": True}, "serve.groups 挂 serve 组的「显示这一组的高级项」")
check("condition" not in (LEAVES.get("collect.groups") or {}) and "condition" not in (LEAVES.get("collect.skip_users") or {})
      and "condition" not in (LEAVES.get("collect.min_people_mface") or {}),
      "collect 组的三个新键不挂 condition（整组已经挂在最外层的「还要调别的」上）")
mf = LEAVES.get("collect.min_people_mface") or {}
check(mf.get("type") == "int" and mf.get("default") == 0 and tier_of("collect.min_people_mface") == ADVANCED,
      "collect.min_people_mface：int、默认 0（= 跟「几个不同的真人用过才认」一样；复核：别默认 1，商城表情会吃光名额）", mf)
su = LEAVES.get("collect.skip_users") or {}
check(su.get("type") == "list" and su.get("default") == [] and tier_of("collect.skip_users") == ADVANCED
      and "日志、面板里不出现" in str(su.get("hint")) and "别记我" in str(su.get("hint")),
      "collect.skip_users：list、默认空、高级项，hint 写了号码不进日志面板、群友自己能说「别记我」", su)
rv = LEAVES.get("learn.review") or {}
check(rv.get("type") == "string" and rv.get("default") == "off" and rv.get("options") == ["off", "unsure", "all"]
      and rv.get("labels") == ["不审", "拿不准的先审", "全部先审"] and len(rv.get("subtitles") or []) == 3
      and rv.get("condition") == {"show_advanced": True} and tier_of("learn.review") == ADVANCED,
      "learn.review：off / unsure / all、labels 不审 / 拿不准的先审 / 全部先审、默认不审（冷启动别卡住）、learn 组的高级项", rv)
check(list((SCHEMA["collect"].get("items") or {})) == ["groups", "min_people", "min_people_mface", "skip_ai", "skip_users",
                                                       "rule_screenshot", "rule_text", "rule_photo"],
      "collect 组：新键插在相关的老键旁边（老键都在、类型没变；AstrBot 按 schema 的先后显示，值不丢）", list(SCHEMA["collect"].get("items") or {}))
check(list(SCHEMA)[:1] == ["basic"] and [k for k in SCHEMA if SCHEMA[k].get("type") == "object"] == ["basic", "collect", "learn", "serve"],
      "分组的先后没动：总开关 / 记哪些表情包 / 学表情包 / 发表情包（键还是 basic / collect / learn / serve）", list(SCHEMA))
check([str(SCHEMA[g]["description"]).split("（")[0] for g in ("basic", "collect", "learn", "serve")] == ["总开关", "记哪些表情包", "学表情包", "发表情包"],
      "分组的叫法（v0.3.0）：「收」「认」「给和发」这种内部分工的说法换成大白话", [SCHEMA[g]["description"] for g in SCHEMA if SCHEMA[g].get("type") == "object"])
check(all(LEAVES[k].get("condition") == {"show_advanced": True} for k, t in CONF_TIERS.items() if t == ADVANCED and not k.startswith("collect.")),
      "总开关 / learn / serve 组里的高级项都挂 {\"show_advanced\": true}（同组的那个开关）")
for k in ("learn.price_miss", "learn.price_hit", "learn.price_out"):
    v = LEAVES.get(k) or {}
    check(v.get("type") == "float" and v.get("default") == 0.0 and isinstance(v.get("default"), float), f"价格 {k}：float 高级项、默认 0（= 只显示 token）", v)

# ═════════════════════════════════════════════════════════════════════════
print("\n[4 写法：AstrBot 两个版本都认、都显示得出来]")
check(not BAD_REF, "condition 只看同一层的键（AstrBot 只在同一层找，找不到就永远不显示）", BAD_REF)
check("hint" not in NODES and not [p for p in NODES if p.split(".")[-1] == "hint"], "没有配置项叫 hint（WebUI 会把它当提示藏掉）")
bad_type = [p for p, v in NODES.items() if v.get("type") not in TYPES]
check(not bad_type, "type 只用 AstrBot 认的 10 种（写别的插件直接加载失败）", bad_type)
bad_def = [p for p, v in LEAVES.items() if "default" in v and (not isinstance(v["default"], PYT[v["type"]]) or (v["type"] in ("int", "float") and isinstance(v["default"], bool)))]
check(not bad_def, "default 的类型跟 type 对得上", bad_def)
no_def = [p for p, v in LEAVES.items() if "default" not in v]
check(not no_def, "每一项都写了 default", no_def)
no_hint = [p for p, v in NODES.items() if v.get("obvious_hint") and not v.get("hint")]
check(not no_hint, "obvious_hint 都配了 hint（没有 hint 就什么都不显示）", no_hint)
long_h = [(p, len(v["hint"])) for p, v in NODES.items() if len(str(v.get("hint") or "")) > 120]
check(not long_h, "hint 都不超过 120 字（细节写 README）", long_h)
ver = [p for p, v in NODES.items() if re.search(r"[vV]\d+(\.\d+)+|\d+\.\d+\.\d+", str(v.get("hint") or "") + str(v.get("description") or ""))]
check(not ver, "描述和 hint 里不写版本号", ver)
sa = [(p, v) for p, v in LEAVES.items() if p.split(".")[-1] == "show_advanced"]
check(all(v.get("type") == "bool" and v.get("default") is False and str(v.get("hint", "")).startswith("关着只是收起来") for _p, v in sa),
      "show_advanced 都是 bool、默认 false，hint「关着只是收起来…」", sa)
check(SCHEMA["show_advanced"].get("description") == "显示全部分组"
      and all(LEAVES[k].get("description") == "显示高级项" for k in ("basic.show_advanced", "learn.show_advanced", "serve.show_advanced")),
      "组里的开关统一叫「显示高级项」（十.3；体检、常见问题写的「先打开这一组的「显示高级项」」对得上）；最外层老的那个照旧叫「显示全部分组」（藏着）")
check(not [p for p, v in NODES.items() if v.get("collapsed") and v.get("type") != "object"], "collapsed 只放在分组上")
nodesc = [p for p, v in LEAVES.items() if not v.get("description")]
check(not nodesc, "每一项都有 description（不然 WebUI 只显示键名）", nodesc)

# ═════════════════════════════════════════════════════════════════════════
print("\n[5 每个键代码里都在读（没有摆设）]")
code = "\n".join(p.read_text(encoding="utf-8") for p in [D / "main.py", *sorted((D / "modules").glob("*.py"))])
unused = [k for k in LEAVES if k.split(".")[-1] not in UI and f'"{k.split(".")[-1]}"' not in code]
check(not unused, "除了 show_advanced / show_section（只管显示），每个配置键在 main.py / modules/ 里都有人读", unused)
check("show_advanced" not in code and "show_section" not in code, "代码不读 show_advanced / show_section（藏起来的照样生效，开关只管显示）")

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
