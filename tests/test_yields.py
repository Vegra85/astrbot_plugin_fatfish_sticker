#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""让路表（core/yields，统一做法一.6）单测：python tests/test_yields.py [插件目录 默认上一层]
不用装 AstrBot（面板那几项走 tests/astrbot_stub.py 的假包）。
- 表是数据：每条都写了插件名、我们哪一块让路、让什么、为什么、去哪关；该有的那几个插件和 AstrBot 自带的三项都在
- 只认装了并启用的（fishkit.find_installed）、按名字精确对（astrbot_plugin_meme 不会被当成 meme_manager_plus）
- 插件加载 / 卸载时重新算；面板「装了 xx」那一排读这张表，结构还是 {name, label, on}（e2e I 在用）
- signal_hit：事件上它记的键不为空才算；builtin_on：读 AstrBot 配置
"""

import asyncio
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import yields as Y  # noqa: E402

import astrbot_stub as stub  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


print("[1 表是数据：每条都齐、该有的都在]")
ids = [e["id"] for e in Y.PLUGINS]
want = {"meme_manager", "outputpro", "smart_imagechat_hub", "stealer", "angel_smile", "sticker_pack", "nekowhale_stickers",
        "dongfengcai_meme", "meme_manager_plus", "sticker_sense"}
check(want <= set(ids) and len(ids) == len(set(ids)), "插件：表情包管理器、outputpro、smart_imagechat_hub、stealer、angel_smile、sticker_pack、nekowhale、"
      "dongfengcai 的 meme、meme_manager_plus、sticker_sense 都在，id 不重", ids)
check({e["id"] for e in Y.BUILTIN} == {"streaming", "t2i", "forward"}, "AstrBot 自带的：流式、文转图、长回复转合并转发", [e["id"] for e in Y.BUILTIN])
need = ("id", "label", "modules", "what", "why")
miss = [(e["id"], k) for e in Y.PLUGINS + Y.BUILTIN for k in need if k not in e or (k != "modules" and not str(e[k]).strip())]
# v0.3.0（统一做法十一.1）：去哪关 = where（它那边，照它自己的配置写）/ ours（我们这边那一项）/ ref（AstrBot 自带的）至少一样，
# 那句话由 fishkit 的位置表拼（Y.where_of），表里不写死 WebUI 的叫法
miss += [(e["id"], "where/ours/ref") for e in Y.PLUGINS + Y.BUILTIN if not (str(e.get("where") or "").strip() or e.get("ours") or e.get("ref"))]
check(not miss, "每条都写了：插件关键字、我们哪一块让路、让什么、为什么、去哪关（它那边 / 我们这边 / AstrBot 的哪一项）", miss)
check(all(str(e.get("ref") or "").startswith("astrbot:") for e in Y.BUILTIN) and all(not e.get("where") for e in Y.BUILTIN)
      and all(str(e.get("ours") or "serve.x").startswith("serve.") for e in Y.PLUGINS),
      "AstrBot 自带的写 ref（astrbot:键）、不写死位置；我们这边写 ours（本插件配置的键）")
old = [e["id"] for e in Y.PLUGINS + Y.BUILTIN + Y.FAMILY_SIGNALS if any(w in str(e.get("where") or "") for w in ("本插件配置", "AstrBot 配置 →", "其他配置"))]
check(not old, "表里没有 WebUI 上没有的老叫法（本插件配置 →、AstrBot 配置 →、其他配置）", old)
wf = Y.where_of(Y.by_id("meme_manager"), lambda ref: "【" + ref + "】")
check(wf.startswith("它那边：") and wf.endswith("；我们这边：【plugin:serve.yield_images】") and Y.where_of(Y.by_id("streaming"), lambda r: "【" + r + "】") == "【astrbot:provider_settings.streaming_response】",
      "where_of：它那边 + 我们这边（交给传进来的位置表拼）；AstrBot 自带的只交 ref", wf)
check(Y.peer_dir(Y.by_id("meme_manager")) == "astrbot_plugin_meme_manager" and Y.peer_dir(Y.by_id("stealer")) == "astrbot_plugin_stealer",
      "peer_dir：体检「去改」复制它的配置弹窗地址用的目录名")
check(all(e["names"] and all(n == n.strip() for n in e["names"]) for e in Y.PLUGINS) and all(e["key"] for e in Y.BUILTIN), "插件都有名字，自带功能都有配置键")
allnames = [Y._norm(n) for e in Y.PLUGINS for n in e["names"]]
check(len(allnames) == len(set(allnames)), "名字不跟别的条目重（精确对才不会认错）", allnames)
check(all(set(e["modules"]) <= {Y.SERVE} for e in Y.PLUGINS + Y.BUILTIN), "让路的那一块只写 serve（给和发）")
check(Y.by_id("sticker_sense")["modules"] == () and "不用让" in Y.by_id("sticker_sense")["what"], "sticker_sense 自己不发图：不用让（表里照样写明）")
check(all(not n.startswith("astrbot_plugin_fatfish_") for e in Y.PLUGINS for n in e["names"]) and {f["name"] for f in Y.FAMILY} == {"astrbot_plugin_fatfish_seememe", "astrbot_plugin_fatfish_aiguard"},
      "自家兄弟插件不在让路表里（是联动），面板另列")
mm = Y.by_id("meme_manager")
check({"found_emotions", "meme_manager_semantic_selected_ids"} <= set(mm["signals"]) and set(Y.SIGNALS) == set(mm["signals"]), "表情包管理器：认它在事件上记的 found_emotions / meme_manager_semantic_selected_ids", mm["signals"])
check("send_meme" in Y.IMAGE_TOOLS and "send_sticker" in Y.IMAGE_TOOLS and "send_message_to_user" not in Y.IMAGE_TOOLS, "发图工具表：别的插件的（send_message_to_user 另算）", Y.IMAGE_TOOLS)
check(all(n in Y.KEYWORDS for e in Y.PLUGINS for n in e["names"]), "给 find_installed 的关键字覆盖每个名字")
check(not [e["id"] for e in Y.PLUGINS + Y.BUILTIN if "（" in e.get("where", "") and "）" not in e.get("where", "")], "（括号都配对）")

print("\n[2 只认装了并启用的；按名字精确对]")
check(Y.match(["meme_manager"]) == ["meme_manager"] and Y.match(["astrbot_plugin_meme_manager"]) == ["meme_manager"], "表情包管理器：metadata 名 / 目录名都认")
check(Y.match(["astrbot_plugin_meme"]) == ["dongfengcai_meme"], "astrbot_plugin_meme（dongfengcai）只对上它自己", Y.match(["astrbot_plugin_meme"]))
check(Y.match(["astrbot_plugin_meme_manager_plus"]) == ["meme_manager_plus"], "meme_manager_plus 不会被当成表情包管理器", Y.match(["astrbot_plugin_meme_manager_plus"]))
check(Y.match(["Astrbot-Plugin-OutputPro"]) == ["outputpro"] and Y.match([]) == [] and Y.match(None) == [], "大小写、横线不管；没装 → 空")
check(Y.match(["astrbot_plugin_stealer", "meme_manager"]) == ["meme_manager", "stealer"], "按表里的顺序")


def run_find(stars):
    """跟 main 一样：fishkit.find_installed（装了并启用的）→ yields.match"""
    fk = stub.load("fishkit")
    return Y.match(fk.find_installed(stub.FakeContext(stars={s.name: s for s in stars}), Y.KEYWORDS))


check(run_find([stub.star("meme_manager"), stub.star("astrbot_plugin_outputpro", activated=False)]) == ["meme_manager"], "装了但停用的（activated=False）不算")
check(run_find([stub.star("astrbot_plugin_meme_manager_plus"), stub.star("astrbot_plugin_proactive_chat")]) == ["meme_manager_plus"], "不在表里的插件不算；关键字包含关系不会认错")
check(run_find([stub.star("astrbot_plugin_fatfish_seememe")]) == [], "自家的兄弟插件不进让路表")

print("\n[3 signal_hit / builtin_on / rows]")
ev = {"found_emotions": [], "meme_manager_semantic_selected_ids": None}
check(Y.signal_hit(ev.get) == ("", ""), "它记的是空的 / None：不算（它这一轮没选）")
ev["meme_manager_semantic_selected_ids"] = ["m1"]
check(Y.signal_hit(ev.get) == ("meme_manager", "meme_manager_semantic_selected_ids"), "不为空：认出是表情包管理器", Y.signal_hit(ev.get))


def boom(k):
    raise RuntimeError("读不了")


check(Y.signal_hit(boom) == ("", "") and Y.signal_hit({"meme_manager_direct_send_attempted": False}.get) == ("", ""), "读出错 / False：不算（退回都发）")
check(Y.builtin_on({}) == [] and Y.builtin_on(None) == [], "AstrBot 配置读不到：都当没开")
cfg = {"provider_settings": {"streaming_response": True}, "t2i": False, "platform_settings": {"forward_threshold": 1500}}
check(Y.builtin_on(cfg) == ["streaming", "forward"], "流式开着、文转图关着、合并转发阈值 > 0（AstrBot 默认 1500）", Y.builtin_on(cfg))
cfg2 = {"provider_settings": {"streaming_response": "关"}, "t2i": True, "platform_settings": {"forward_threshold": 0}}
check(Y.builtin_on(cfg2) == ["t2i"], "写成字符串「关」当没开；阈值 0 当没开", Y.builtin_on(cfg2))
rows = Y.rows(["outputpro"], ["t2i"])
check(len(rows) == len(Y.PLUGINS) + len(Y.BUILTIN) and [r["id"] for r in rows if r["on"]] == ["outputpro", "t2i"]
      and {r["kind"] for r in rows} == {"plugin", "astrbot"}, "rows：给体检 / README 的整张表（装了的标 on）", [r["id"] for r in rows if r["on"]])
blob = repr(Y.PLUGINS) + repr(Y.BUILTIN) + repr(Y.FAMILY)
check("大肥" + "鱼" not in blob, "表里不写系列旧名（单测 [16] 的规矩）")


async def panel(tmp):
    print("\n[4 主程序：插件加载 / 卸载时重新算；面板那一排读这张表]")
    ctx = stub.FakeContext()
    pl, _m = stub.plugin(Path(tmp) / "p1", context=ctx)
    await pl.initialize()
    check(pl.yields_now() == [], "什么都没装：空")
    peers = pl.panel.peers()
    check([p["name"] for p in peers] == ["astrbot_plugin_fatfish_seememe", "astrbot_plugin_fatfish_aiguard", "meme_manager"]
          and all(set(p) == {"name", "label", "on"} and p["on"] is False for p in peers), "面板那一排：兄弟插件 + 表情包管理器，结构还是 {name, label, on}", peers)
    ctx.stars["meme_manager"] = stub.star("meme_manager")
    ctx.stars["astrbot_plugin_fatfish_seememe"] = stub.star("astrbot_plugin_fatfish_seememe")
    stub.LOGGER.clear()
    await pl.on_peer_loaded(ctx.stars["meme_manager"])
    check(pl.yields_now() == ["meme_manager"] and any("装了表情包管理器" in t for _l, t in stub.LOGGER.lines), "on_plugin_loaded：马上重新算，日志说一次", stub.LOGGER.text()[-200:])
    peers = {p["name"]: p["on"] for p in pl.panel.peers()}
    check(peers.get("meme_manager") is True and peers.get("astrbot_plugin_fatfish_seememe") is True, "面板：装了表情包管理器、装了看图懂梗", peers)
    y = pl.panel.snapshot().get("yields")
    check([r["id"] for r in y] == ["meme_manager"] and y[0]["where"], "state 里多一项 yields：装了的那几个、让了什么、去哪关", y)
    ctx.stars["astrbot_plugin_stealer"] = stub.star("astrbot_plugin_stealer")
    check(pl.yields_now() == ["meme_manager"], "没到 60 秒、也没来加载事件：先用上一次算的")
    pl._yield_t = 0
    check(pl.yields_now() == ["meme_manager", "stealer"], "过了 60 秒：重新算", pl.yields_now())
    check("astrbot_plugin_stealer" in {p["name"] for p in pl.panel.peers()}, "装了的才出现在面板那一排（没装的 stealer 之前不列）")
    del ctx.stars["meme_manager"]
    stub.LOGGER.clear()
    await pl.on_peer_unloaded(None)
    check(pl.yields_now() == ["stealer"] and not stub.LOGGER.lines, "on_plugin_unloaded：马上重新算（卸载不刷日志）", (pl.yields_now(), stub.LOGGER.lines))
    st = pl.panel.stats_text()
    pl.lib.today()["yielded"] = 2
    check("让给别的插件" not in st and "让给别的插件 2 次" in pl.panel.stats_text(), "/表情包 统计：今天让过才写「让给别的插件 N 次」")
    await pl.terminate()


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(panel(tmp))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
