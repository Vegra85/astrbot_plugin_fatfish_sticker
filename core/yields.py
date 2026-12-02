# -*- coding: utf-8 -*-
"""让路表（统一做法一.6）：装了哪些同类插件 / 开了 AstrBot 哪些自带功能时，我们哪一块让路、为什么、去哪关。

这是数据：发图那一步（modules/serve_mod）、面板「装了 xx」那一排（modules/panel_mod）、体检（core/checkup）和
README「和别的插件一起装」的表（md() 生成）、单测都读这一份，别处不再各写一份。

- 只认「装了并启用的」：main 用 fishkit.find_installed（context.get_all_stars() 里 activated 的）按 KEYWORDS 找，
  再交给 match() 按插件名精确对（关键字会互相包含：astrbot_plugin_meme 是 astrbot_plugin_meme_manager_plus 的一截）；
  on_plugin_loaded / on_plugin_unloaded 时重新算，平时最多 60 秒算一次。
- 让路 = 我们重叠的那部分不做（账照记）；绝不去关、去改别的插件，只读、告诉用户去哪改。
- signals：它在这一轮的事件上记的键（duck typing 读，读不到 = 当它这一轮不发图，退回「都发」）。只要事件上有、不为空就让，
  不管认没认出它装了（改了名字的分支版本也认得）。
- IMAGE_TOOLS：别的插件给模型的「直接发一张图」的工具：模型这一轮用它往当前会话发过图 → 我们这一轮不再放（跟
  send_message_to_user 发了图一样，sticker-11），按群限频记一笔。
- FAMILY：鱼力max 自家的兄弟插件（是联动，不是让路），面板那一排照旧列出来。
- 体检（core/checkup.chk_yields，v0.3.0 照十.1）：装了的才列；能自动让开的 → 提示；manual（看不到它这一轮发不发，让不开）、
  needs（要另开本插件的哪一项才不受它影响）没开、或者「别的插件这一条也发图时」选了「两张都发」→ 建议。
- FAMILY_SIGNALS：兄弟插件管着「这一轮还发不发」的信号（活人感刹车 / 叫停时留的 alive_sent_text）：有就不单独补那张表情包
  （serve_mod.after_sent）；面板那一排、体检也列出来。
- 去哪改（v0.3.0，统一做法十一.1）：where 只写「它那边」（第三方插件自己的配置项名，照它的配置写）；我们这边要改的写 ours
  （本插件配置的键）、AstrBot 自带的写 ref（astrbot:键）—— 那句话由 fishkit 1.3.0 的位置表拼（where_of(e, where)：
  体检传这一版 AstrBot 的，docs 那张表两版都写），不在这里写死 WebUI 的叫法。
不 import fishkit（core 是按顶层包导入的，相对导入跨不出去）。不写真实号码。
"""

import re

SERVE = "serve"  # 我们让开的那一块：发表情包（挑图、放图）

PLUGINS = (
    {
        "id": "meme_manager",
        "names": ("meme_manager", "astrbot_plugin_meme_manager"),
        "label": "表情包管理器（meme_manager）",
        "modules": (SERVE,),
        "what": "它这一轮也要发图时（事件上它选好的表情不为空），我们这张不发、不记发过；标记不打架（我们先换成占位符）",
        "why": "两边都往请求里塞表情包菜单，模型可能一条回复里两边都写：一条带两张像刷屏",
        "where": "它那边：它的配置（它卡片底部的齿轮）→「表情发送概率」（generation.emotion.probability）",
        "ours": "serve.yield_images",  # 我们这边要改的那一项（体检、README 的表里由 fishkit 的位置表拼出「插件卡片上的齿轮 → …」）
        "signals": ("found_emotions", "meme_manager_semantic_selected_ids", "meme_manager_pending_images",
                    "meme_manager_direct_send_attempted"),
    },
    {
        "id": "outputpro",
        "names": ("astrbot_plugin_outputpro",),
        "label": "输出增强（outputpro）",
        "modules": (SERVE,),
        "what": "只剩一张表情包的那一轮不换成表情包样式：照普通图交给它的「图片外显」发（不抢在它前面发出去）",
        "why": "它在发送前（优先级 15）看到这一条只有一张图，就自己发出去、再清空这一条",
        "where": "它的配置（它卡片底部的齿轮）→ 管道 →「启用的步骤」去掉「summary(图片外显)」：去掉以后那一轮照样发成表情包样式",
        "signals": (),
    },
    {
        "id": "smart_imagechat_hub",
        "names": ("astrbot_plugin_smart_imagechat_hub",),
        "label": "智能图片对话（smart_imagechat_hub）",
        "modules": (SERVE,),
        "what": "回复里已经有它放的图时，我们这张不发",
        "why": "它的「主动发送表情包」「群聊智能斗图」会往回复里配图、连发，跟我们一起就是一条两张",
        "where": "它的配置（它卡片底部的齿轮）→「启用主动发送表情包」（proactive_emoji_reply.enabled）、「开启群聊智能斗图功能」（meme_combat.enabled）",
        "signals": (),
    },
    {
        "id": "stealer",
        "names": ("astrbot_plugin_stealer",),
        "label": "表情包小偷（stealer）",
        "modules": (SERVE,),
        "what": "看不到它这一轮发不发：它在回复以后等几秒自己补一张（不经过发送前那一步）；模型用它的 send_meme 发过图时我们这一轮不再放",
        "why": "它的「自动随聊发送表情包」默认开，回复以后自己补发，可能一条回复跟着两张",
        "where": "它的配置（它卡片底部的齿轮）→「自动随聊发送表情包」（auto_send_meme）；嫌多就关一边",
        "signals": (),
        "manual": True,  # 体检：它自己补发的那张我们看不到、让不开 → 建议（别的能自动让开的只提示）
    },
    {
        "id": "angel_smile",
        "names": ("astrbot_plugin_angel_smile",),
        "label": "天使之笑（angel_smile）",
        "modules": (SERVE,),
        "what": "回复里已经有它换好的贴纸时，我们这张不发",
        "why": "它也让模型在回复里写贴纸标记、发送前换成图",
        "where": "它的配置（它卡片底部的齿轮）→「每条消息最多使用的贴纸数量」（max_stickers_per_message），或者关掉它卡片右上的开关",
        "signals": (),
    },
    {
        "id": "sticker_pack",
        "names": ("astrbot_plugin_sticker_pack",),
        "label": "表情包收藏库（sticker_pack）",
        "modules": (SERVE,),
        "what": "模型这一轮用它的工具（send_sticker / send_archive_sticker）发过图时，我们这一轮不再放",
        "why": "它让模型自己调工具发收藏的图，跟我们的标记一起就是一条两张",
        "where": "它的配置（它卡片底部的齿轮）里关掉对应的工具，或者在 AstrBot 左侧「插件」→「管理行为」→「函数工具」里停用 send_sticker",
        "signals": (),
    },
    {
        "id": "nekowhale_stickers",
        "names": ("astrbot_plugin_nekowhale_stickers",),
        "label": "nekowhale 表情包（nekowhale_stickers）",
        "modules": (SERVE,),
        "what": "回复里已经有它配的图、或者模型这一轮用它的工具发过图时，我们这张不发",
        "why": "它默认每条回复都在正文后补一张（「启用自动配图」默认开）",
        "where": "它的配置（它卡片底部的齿轮）→「启用自动配图」（enabled）",
        "signals": (),
    },
    {
        "id": "dongfengcai_meme",
        "names": ("astrbot_plugin_meme",),
        "label": "表情包（astrbot_plugin_meme）",
        "modules": (SERVE,),
        "what": "回复里已经有它放的图时，我们这张不发",
        "why": "它也让模型按语境发表情包，跟我们一起可能一条两张",
        "where": "它的配置（它卡片底部的齿轮）→「允许模型发表情包」（send_enabled）",
        "signals": (),
    },
    {
        "id": "meme_manager_plus",
        "names": ("astrbot_plugin_meme_manager_plus",),
        "label": "角色扮演图片聊天（meme_manager_plus）",
        "modules": (SERVE,),
        "what": "回复里已经有它放的图时，我们这张不发",
        "why": "它按「表达欲望」给回复配图 / 生图，跟我们一起可能一条两张",
        "where": "它的配置（它卡片底部的齿轮）→「启用插件」（enabled），或者调高「表达欲望门槛」（probability_settings.expression_threshold）",
        "signals": (),
    },
    {
        "id": "group_chat_plus",
        "names": ("astrbot_plugin_group_chat_plus",),
        "label": "群聊增强（group_chat_plus）",
        "modules": (SERVE,),
        "what": "它接管了群聊回复（普通回复也走 request_llm）：我们把它发起的回话当成别的插件发起的，默认不挑图、不配图",
        "why": "别的插件让模型回话（翻译、总结这类）默认不挑图，免得回答后面跟一张图；它的普通回复也走这一路，分不出来",
        "where": "",
        "ours": "serve.plugin_turns",  # 要它的回复也带表情包：打开我们这一项（fishkit 的位置表拼出在哪）
        "signals": (),
        "needs": "serve.plugin_turns",  # 体检：这一项关着 = 它接管的群聊回复一张都不配（建议）；开着 = 提示
        "fix": "要它接管的群聊回复也带表情包：打开这一项",
    },
    {
        "id": "sticker_sense",
        "names": ("astrbot_plugin_sticker_sense",),
        "label": "表情感知（sticker_sense）",
        "modules": (),
        "what": "不用让：它只把群友发的表情翻成字给模型看，自己不发图",
        "why": "它的「双向斗图倾向提示」开着时会叫模型多回表情包（我们这边按群限频照旧管着）",
        "where": "它的配置（它卡片底部的齿轮）→「启用双向斗图倾向提示」（enable_meme_reaction，默认关）",
        "signals": (),
    },
)

# AstrBot 自带的、会跟「发图」打架的（只提示，不替用户关：三.5）。key = AstrBot 配置里的键（点号分层）
BUILTIN = (
    {
        "id": "streaming",
        "key": "provider_settings.streaming_response",
        "label": "AstrBot 流式输出",
        "modules": (SERVE,),
        "what": "字边生成边发：字里的标记边发边去掉，说完单独补一张；「开着流式输出时也发」关掉 = 这一轮不挑图",
        "why": "流式的那一轮发送前那一步拿不到全文，来不及把标记换成图",
        "ref": "astrbot:provider_settings.streaming_response",  # 在哪改由 fishkit 的位置表拼（两版 WebUI 上真有的叫法）
    },
    {
        "id": "t2i",
        "key": "t2i",
        "label": "AstrBot 文本转图像",
        "modules": (SERVE,),
        "what": "开着「QQ 上发成表情包样式」时表情包单独发、不受影响；关着时长回复转成图会把夹在字里的表情包一起丢掉",
        "why": "文转图把整条回复换成一张渲染出来的图",
        "ref": "astrbot:t2i",
    },
    {
        "id": "forward",
        "key": "platform_settings.forward_threshold",
        "label": "AstrBot 长回复转合并转发",
        "modules": (SERVE,),
        "what": "开着「QQ 上发成表情包样式」时表情包单独发、不受影响；关着时长回复转成合并转发会把表情包也打包进去",
        "why": "字数超过阈值的回复整条打包成一条合并转发",
        "ref": "astrbot:platform_settings.forward_threshold",
    },
)

# 鱼力max 自家（联动，不是让路）：面板「装了 xx」那一排列出来；name 是插件全名（get_registered_star 用）
FAMILY = (
    {"id": "seememe", "name": "astrbot_plugin_fatfish_seememe", "label": "看图懂梗（认过的直接用它的词条）"},
    {"id": "aiguard", "name": "astrbot_plugin_fatfish_aiguard", "label": "认 AI（别人家的 AI 发的不算）"},
)

# 兄弟插件管着「这一轮还发不发」的信号（不是让路表：它们没跟我们抢发图，是这一轮的字被它们叫停了）。
# signal：它在事件上留的键 —— 不为 None（空串也算：第一段就停了、一个字都没发）= 这一轮被它刹车 / 叫停了，我们不再单独补那张表情包
# （只剩图的那一轮走 event.send、本来就被它的包装挡住；漏的只有字发完以后单独补发这一路）。面板「装了 xx」那一排、体检也读这一份
FAMILY_SIGNALS = (
    {"id": "alive", "name": "astrbot_plugin_fatfish_alive", "label": "活人感（它刹车 / 叫停的那一轮不补表情包）",
     "signal": "alive_sent_text", "why": "活人感刹车 / 叫停了这一轮（群友撤回、说「算了 / 别说了」）",
     "ref": "peer:astrbot_plugin_fatfish_alive/撤回 / 算了：剩下的不发"},
)

# 别的插件给模型的「直接发一张图」的工具（模型这一轮用它发过图 → 我们这一轮不再放）
IMAGE_TOOLS = ("send_meme", "send_sticker", "send_archive_sticker", "nekowhale_sticker_send", "nekowhale_meme_render")

# 给 fishkit.find_installed 的关键字（只用来粗找；精确对在 match 里）
KEYWORDS = tuple(sorted({n for e in PLUGINS for n in e["names"]}))
# 事件上读的那几个键（不管认没认出它装了）
SIGNALS = tuple(k for e in PLUGINS for k in e.get("signals") or ())
PANEL_ALWAYS = ("meme_manager",)  # 没装也在面板那一排列出来（「没装 表情包管理器」）：最常一起装的


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def by_id(pid):
    """id → 那一条（PLUGINS / BUILTIN 里找）；没有 → None"""
    return next((e for e in PLUGINS + BUILTIN if e["id"] == pid), None)


def match(installed):
    """装了并启用的插件名（fishkit.find_installed 给的）→ 让路表里对上的 id（按表里的顺序）。按名字精确对（忽略大小写和符号）"""
    got = {_norm(n) for n in installed or () if _norm(n)}
    return [e["id"] for e in PLUGINS if any(_norm(n) in got for n in e["names"])]


def _get(cfg, dotted):
    cur = cfg
    for part in str(dotted).split("."):
        try:
            cur = cur.get(part) if hasattr(cur, "get") else None
        except Exception:  # noqa: BLE001
            return None
        if cur is None:
            return None
    return cur


def _on(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v > 0
    return str(v or "").strip().lower() in ("1", "true", "yes", "on", "开")


def builtin_on(cfg):
    """AstrBot 配置（dict）→ 开着的那几项自带功能的 id。合并转发按「阈值 > 0」算开着（AstrBot 默认 1500 字）；读不到 = 没开"""
    cfg = cfg if hasattr(cfg, "get") else {}
    return [e["id"] for e in BUILTIN if _on(_get(cfg, e["key"]))]


def signal_hit(get):
    """get(键) → 值（一般是 event.get_extra）：让路表里哪个插件在这一轮的事件上记了「我也要发图」→ (id, 键)；都没有 → ("", "")。
    值是空列表 / None / False → 不算（它这一轮没选）；读出错的键跳过"""
    for e in PLUGINS:
        for k in e.get("signals") or ():
            try:
                v = get(k)
            except Exception:  # noqa: BLE001
                continue
            if v is None or v is False:
                continue
            if isinstance(v, (list, tuple, set, dict, str)) and not v:
                continue
            return e["id"], k
    return "", ""


def family_braked(get):
    """get(键) → 值（一般是 event.get_extra）：兄弟插件这一轮叫停了没有（FAMILY_SIGNALS）→ 原因 / ''。
    值不是 None 就算（空串 = 第一段就停了）；读出错的跳过"""
    for e in FAMILY_SIGNALS:
        try:
            v = get(e["signal"])
        except Exception:  # noqa: BLE001
            continue
        if v is not None:
            return e["why"]
    return ""


def peer_dir(e):
    """表里那个插件的目录名（体检「去改」的 peer:<目录名>：复制直达地址直接弹出它的配置弹窗）"""
    names = list((e or {}).get("names") or ())
    return next((n for n in names if n.startswith("astrbot_plugin_")), names[0] if names else "")


def where_of(e, where=None):
    """一条 → 去哪改那句话：它那边（表里写死的，第三方插件的项名照它自己的配置）+ 我们这边（ours：本插件的那一项）/
    AstrBot 自带的（ref）。where(ref) → 那一句（main / 单测挂的 fishkit.where_text）；不给 → 只写名字（core 不 import fishkit）"""
    def w(ref):
        if callable(where):
            try:
                return str(where(ref) or "")
            except Exception:  # noqa: BLE001
                pass
        return str(ref).split(":", 1)[-1]

    bits = [str(e.get("where") or "")] if e.get("where") else []
    if e.get("ref"):
        bits.append(w(e["ref"]))
    if e.get("ours"):
        bits.append(("我们这边：" if bits else "") + w("plugin:" + e["ours"]))
    return "；".join(b for b in bits if b)


def md(where=None):
    """README「和别的插件一起装」里那张表（Markdown）：别的表情包插件 + AstrBot 自带的会打架的功能（PLUGINS + BUILTIN，跟体检、
    面板、发图那一步同一份数据）。where(ref) → 去哪改那一句（docs 里写的是两版都写的那种：fishkit.where_text(…, astrbot="")）。
    改了这张表就重新生成 docs 里的那一段（tests/test_docs.py 会对）"""
    lines = ["| 插件 / AstrBot 功能 | 一起开会怎样 | 谁让谁、去哪关 |", "|---|---|---|"]
    for e in PLUGINS + BUILTIN:
        lines.append(f"| {e['label']} | {e['why']} | {e['what']}。在哪改：{where_of(e, where)} |")
    return "\n".join(lines)


def rows(active=(), builtin_active=(), where=None):
    """给体检 / 面板的表：每条一行 {id, label, kind, on, modules, what, why, where}（插件在前，AstrBot 自带的在后）；
    where(ref) 同 md()"""
    act, bact = set(active or ()), set(builtin_active or ())
    out = []
    for e in PLUGINS:
        out.append({"id": e["id"], "label": e["label"], "kind": "plugin", "on": e["id"] in act, "modules": list(e["modules"]),
                    "what": e["what"], "why": e["why"], "where": where_of(e, where)})
    for e in BUILTIN:
        out.append({"id": e["id"], "label": e["label"], "kind": "astrbot", "on": e["id"] in bact, "modules": list(e["modules"]),
                    "what": e["what"], "why": e["why"], "where": where_of(e, where)})
    return out
