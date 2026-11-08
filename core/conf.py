# -*- coding: utf-8 -*-
"""配置分组的读法（照活人感的写）：_conf_schema.json 按「总开关 / 收 / 认 / 发」分了组，每组包一层当扁平字典读。
用户手改配置文件改坏了（类型不对、少了一组）也不会报错，一律退回默认值。"""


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
    """这一轮 AstrBot 会不会用流式输出（字边生成边发出去，标记来不及换成图）。照 AstrBot 4.29 的判断：
    配置「流式输出」→ 这一轮 event 上的 enable_streaming 能覆盖 → 平台不支持流式、又选了「关掉」时 AstrBot 按普通的一次发"""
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
