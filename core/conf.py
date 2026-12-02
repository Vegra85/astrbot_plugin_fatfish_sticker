# -*- coding: utf-8 -*-
"""配置分组的读法（照活人感的写）：_conf_schema.json 按「总开关 / 收 / 认 / 发」分了组，每组包一层当扁平字典读。
用户手改配置文件改坏了（类型不对、少了一组）也不会报错，一律退回默认值。

配置分层（统一做法二；v0.3.0 照十.3）：新手默认只看得到 CONF_TIERS 里标 basic 的几项，其余收起来 —— 藏起来的照样生效：
  - 「总开关」「学表情包」「发表情包」三组里的高级项挂在组里的「显示高级项」（show_advanced）后面（「开启」总开关也收进去了）；
  - 「记哪些表情包」整组都是高级项：挂在最外层的「还要调别的」（show_section）下拉框上，选了「记哪些表情包」才摊开；
  - 最外层老的「显示全部分组」（show_advanced）留着、invisible（老配置键只能藏不能删）。
这张表是数据：tests/test_config.py 拿它跟 _conf_schema.json 两头对（以后每加一个键都要在这里登记，不然单测红）；
体检、常见问题指到高级项时也按它写「（先打开这一组的「显示高级项」）」（core/checkup.plugin_where）。"""

BASIC, ADVANCED, SWITCH = "basic", "advanced", "switch"
# 键（组.键；最外层的直接写键）→ basic 新手默认看得到 / advanced 收在「显示高级项」后面 / switch 就是那个开关
CONF_TIERS = {
    "basic.groups": BASIC,
    "basic.show_advanced": SWITCH,  # v0.3.0（十.3）：总开关组里的「显示高级项」（「开启」收进来了）
    "basic.enabled": ADVANCED,  # v0.3.0（十.3）：「开启」总开关收进高级项（插件页本来就有启用 / 停用）
    "show_advanced": SWITCH,  # 最外层：老的「显示全部分组」，v0.3.0 起 invisible（键留着）
    "show_section": SWITCH,  # v0.3.0（十.3）：最外层「还要调别的」下拉框（选「记哪些表情包」才摊开 collect 整组）
    "collect.groups": ADVANCED,  # 批次 7（sticker-C7）：只在这些群里收（空 = 跟 basic.groups 一样；两边都填取交集）
    "collect.min_people": ADVANCED,
    "collect.min_people_mface": ADVANCED,  # 批次 7（sticker-03）：商城表情几个人用过就认（0 = 跟 min_people 一样）
    "collect.skip_ai": ADVANCED,
    "collect.skip_users": ADVANCED,  # 批次 7（sticker-C7）：这些人发的不记（QQ 号只在配置里，运行时按 lib.hid 比）
    "collect.rule_screenshot": ADVANCED,
    "collect.rule_text": ADVANCED,
    "collect.rule_photo": ADVANCED,
    "learn.vision_provider_id": BASIC,
    "learn.daily": BASIC,
    "learn.show_advanced": SWITCH,
    "learn.use_seememe": ADVANCED,
    "learn.bot_names": ADVANCED,
    "learn.bot_look": ADVANCED,
    "learn.send_usage": ADVANCED,
    "learn.extra_rules": ADVANCED,  # 批次 3（sticker-14）：群主加的「另外还不收什么」
    "learn.review": ADVANCED,  # 批次 7（sticker-C5）：认好的图先审再发（不审 / 拿不准的先审 / 全部先审，默认不审）
    "learn.price_miss": ADVANCED,
    "learn.price_hit": ADVANCED,
    "learn.price_out": ADVANCED,
    "serve.rate_max": BASIC,
    "serve.show_advanced": SWITCH,
    "serve.cands": ADVANCED,
    "serve.cooldown_min": ADVANCED,
    "serve.rate_window_min": ADVANCED,
    "serve.streaming": ADVANCED,  # 批次 4（sticker-04）：开着流式输出时也发（说完再单独补一张）
    "serve.qq_sticker": ADVANCED,  # 批次 5（sticker-02）：QQ 上发成表情包样式（关掉 = 老样子，图在字里）
    "serve.yield_images": ADVANCED,  # 批次 5（sticker-C6）：别的插件这一条也发图时 我让 / 都发
    "serve.scope": ADVANCED,  # 批次 6（sticker-06）：表情包在哪些群能发（默认「本群用过的 + 通用的」）
    "serve.private": ADVANCED,  # 批次 6（sticker-16）：私聊里也发（只发通用的图）
    "serve.plugin_turns": ADVANCED,  # 批次 6（sticker-C2）：别的插件 / 定时任务让模型回话时也给候选（默认关）
    "serve.groups": ADVANCED,  # 批次 7（sticker-C7）：只在这些群里发（空 = 跟 basic.groups 一样；两边都填取交集）
}


def in_lists(gid, outer, inner):
    """群名单（批次 7）：outer = 总开关的「只在这些群里开」（外边界），inner = 收 / 发各自的名单；空的 = 不限 →
    两边都空 = 所有群；只填了一边 = 按那一边；两边都填 = 取交集"""
    g = str(gid or "")
    return (not outer or g in outer) and (not inner or g in inner)


def tier_of(key):
    """「learn.bot_look」→ advanced；表里没有 → ''"""
    return CONF_TIERS.get(str(key or ""), "")


class Sub:
    """总配置里的一个分组（只读）。总配置是 AstrBotConfig（dict）或者普通 dict；缺了这一组就当空的"""

    def __init__(self, root, name):
        self._root = root if root is not None else {}
        self._name = name

    def _d(self):
        try:
            v = self._root.get(self._name)
        except Exception:
            v = None
        return v if isinstance(v, dict) else {}

    def get(self, key, default=None):
        return self._d().get(key, default)

    def __contains__(self, key):
        return key in self._d()


def truthy(v, default=True):
    """开关：True/False，也认「开 / on / 1 / true」这些字符串；没填用默认"""
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on", "开")


def num(v, default, lo=None, hi=None):
    """数字：按默认值的类型转（int / float），转不了用默认；再夹到 [lo, hi]"""
    try:
        x = type(default)(v)
    except (TypeError, ValueError):
        x = default
    if lo is not None and x < lo:
        x = lo
    if hi is not None and x > hi:
        x = hi
    return x


def streaming_on(provider_settings, override=None, platform_streams=False):
    """这一轮 AstrBot 会不会用流式输出（字边生成边发出去，「发送前」那一步来不及换图）。照 AstrBot 4.29 的判断：
    配置「流式输出」→ 这一轮 event 上的 enable_streaming 能覆盖 → 平台不支持流式、又选了「关掉」时 AstrBot 按普通的一次发。
    插件里用的是 fishkit.turn_streaming（同一套判断，9 个插件共用）；这一份留给单测 [14]"""
    ps = provider_settings if isinstance(provider_settings, dict) else {}
    on = truthy(ps.get("streaming_response"), False)
    if override is not None:
        on = bool(override)
    if not on:
        return False
    strategy = str(ps.get("unsupported_streaming_strategy") or "realtime_segmenting")
    if strategy == "turn_off" and not platform_streams:
        return False
    return True


def as_list(v):
    """列表：真列表、或者「a,b，c」这种逗号隔开的字符串都认；去空、转成字符串"""
    if v is None:
        return []
    if isinstance(v, str):
        v = v.replace("，", ",").replace("\n", ",").split(",")
    if not isinstance(v, (list, tuple, set)):
        v = [v]
    return [str(x).strip() for x in v if str(x).strip()]
