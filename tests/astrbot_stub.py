# -*- coding: utf-8 -*-
"""单测底座：不装 AstrBot 也能导入 main.py 和 modules/（文件名不叫 test_*，不会被当成测试跑）。

- install()：往 sys.modules 里强制塞一套假的 astrbot 模块（装没装真 AstrBot 都用假的：CI 的 unit 不装，WSL 的 venv 装了）。
  每个假模块都带 __spec__（importlib.util.find_spec 会读它），包带 __path__ = []（找不到的子模块就是没有）。
  有：astrbot、astrbot.api（logger、AstrBotConfig、sp）、astrbot.api.event（AstrMessageEvent、filter 的各个装饰器原样返回函数、
  command_group 返回带 .command() 的对象、EventMessageType、PermissionType、MessageChain）、astrbot.api.provider、astrbot.api.star
  （Context、Star、StarTools）、astrbot.api.message_components（Plain、Image.fromFileSystem、At、Reply、BaseMessageComponent、
  ComponentType）、astrbot.core.agent.message（TextPart.mark_as_temp）。
- load("modules.serve_mod")：把插件目录挂成一个固定名字的别名包（目录名不一定等于插件名），再按包内路径导入，
  这样 main.py / modules/ 里的相对导入（from .. import fishkit、from ..core import …）照常能用。
- FakeEvent / FakeContext / FakeSP / FakeLogger：假事件（send / send_streaming 只记下发了什么）、假 Context（get_config、get_registered_star、llm_generate 计数、
  get_provider_by_id / get_current_chat_provider_id 这几个选模型要用的）、假 sp（会话里关没关插件）、
  假的插件 logger（记下每一行，过滤器照真的 logging 那样跑）。
- 批次 5：QQEvent（像 aiocqhttp 的事件：发的时候照它的规矩把组件转成 OneBot 段记下来；可以带 QQ 群身份 role）、
  FakeBot（假的 call_action：get_msg / delete_msg）、star()（假的插件元数据）。FakeEvent 本身没有 aiocqhttp 的转段方法 ——
  老单测走的还是「图在字里」的老样子（表情包样式只在认得出适配器时才做）。
- 批次 6：schema_config()（照 AstrBot 那样按 _conf_schema.json 的默认值拼完整配置：测「新用户 / 升级以后的默认」用；
  老单测传 {}，缺的项走代码里的兜底值 = 老版本的做法）。
- 批次 8：FakeContext.get_all_providers()（体检列出「勾了图像能力的模型」；providers 不给 = 一个都没有）。
- 批次 9：web(query, body) —— 一段 with 里临时有 astrbot.api.web（假的 request：query.get / await json；error_response、file_response
  回 dict），面板的 web_state / web_doctor / web_action / web_export 能直接调；出了 with 就拿掉（别的单测照旧没有面板接口）。
号码只用编的 5 位以内的数，名字用编的。
"""

import asyncio
import contextlib
import importlib
import importlib.machinery
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

PLUGIN_DIR = Path(__file__).resolve().parent.parent
ALIAS = "fatfish_sticker_under_test"
PLUGIN_NAME = "astrbot_plugin_fatfish_sticker"
DATA_ROOT = {"path": None}  # StarTools.get_data_dir 放在哪（测试里设成临时目录）
_STATE = {"installed": False}


# ───────── 假 logger（像插件专属的 logging.Logger：有 name、filters，过滤器能改记录）─────────
class _Rec:
    def __init__(self, level, msg, args):
        self.levelname, self.msg, self.args = level, msg, args
        self.exc_info = self.exc_text = self.stack_info = None

    def getMessage(self):
        return str(self.msg) % self.args if self.args else str(self.msg)


class FakeLogger:
    def __init__(self, name="astrbot.plugin." + PLUGIN_NAME):
        self.name = name
        self.filters = []
        self.lines = []  # [(级别, 文字)]

    def addFilter(self, f):
        if f not in self.filters:
            self.filters.append(f)

    def removeFilter(self, f):
        if f in self.filters:
            self.filters.remove(f)

    def _log(self, level, msg, *args, **kw):
        r = _Rec(level, msg, args)
        for f in list(self.filters):
            fn = getattr(f, "filter", f)
            if not fn(r):
                return
        self.lines.append((level, r.getMessage()))

    def debug(self, msg, *a, **k):
        self._log("DEBUG", msg, *a, **k)

    def info(self, msg, *a, **k):
        self._log("INFO", msg, *a, **k)

    def warning(self, msg, *a, **k):
        self._log("WARNING", msg, *a, **k)

    warn = warning

    def error(self, msg, *a, **k):
        self._log("ERROR", msg, *a, **k)

    def exception(self, msg, *a, **k):
        self._log("ERROR", msg, *a, **k)

    def text(self, level=None):
        return "\n".join(t for lv, t in self.lines if level is None or lv == level)

    def clear(self):
        self.lines.clear()


LOGGER = FakeLogger()


# ───────── 假 sp（4.29.4 的会话级插件开关存在这里）─────────
class FakeSP:
    def __init__(self):
        self.data = {}

    async def get_async(self, scope, scope_id, key, default=None):
        return self.data.get((scope, scope_id, key), default)

    def disable_plugin(self, umo, name=PLUGIN_NAME):
        """WebUI「会话管理」里在这个会话关掉插件（4.29.4 写法：{umo: {"disabled_plugins": [...]}}）"""
        self.data[("umo", umo, "session_plugin_config")] = {umo: {"disabled_plugins": [name]}}


SP = FakeSP()


# ───────── astrbot.api.event ─────────
def _ident(*a, **k):
    def deco(fn):
        return fn

    return deco


class _Group:
    def __init__(self, fn, name):
        self.fn, self.name = fn, name

    def command(self, *a, **k):
        return _ident()

    def group(self, *a, **k):
        return lambda fn: _Group(fn, a[0] if a else "")


class EventMessageType:
    GROUP_MESSAGE = "group"
    PRIVATE_MESSAGE = "private"
    ALL = "all"


class PermissionType:
    ADMIN = "admin"
    MEMBER = "member"


class _Filter:
    """filter.xxx(...) 一律返回「原样返回函数」的装饰器；command_group 返回带 .command() 的对象"""

    EventMessageType = EventMessageType
    PermissionType = PermissionType

    @staticmethod
    def command_group(name, *a, **k):
        return lambda fn: _Group(fn, name)

    def __getattr__(self, name):
        return _ident


class AstrMessageEvent:
    pass


class MessageChain:
    """假的 MessageChain（astrbot.api.event 里那个，两版都有）：chain = 组件列表；type = None（字）/ break / reasoning…"""

    def __init__(self, chain=None, type=None, **kw):
        self.chain = list(chain or [])
        self.type = type
        self.use_t2i_ = None

    def message(self, text):
        self.chain.append(Plain(text))
        return self

    def get_plain_text(self):
        return " ".join(c.text for c in self.chain if isinstance(c, Plain))


# ───────── astrbot.api.message_components ─────────
class BaseMessageComponent:
    """像 AstrBot 的（pydantic 的 BaseModel）：关键字参数就是字段；toDict 照它的默认写法（type 小写 + 其余字段）"""

    type = ""

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)

    def toDict(self):
        data = {k: v for k, v in self.__dict__.items() if k != "type" and v is not None}
        return {"type": str(self.type).lower(), "data": data}


class ComponentType:
    Plain = "Plain"
    Image = "Image"
    At = "At"
    Reply = "Reply"


class Plain(BaseMessageComponent):
    type = "Plain"

    def __init__(self, text="", **kw):
        self.text = text

    def toDict(self):
        return {"type": "text", "data": {"text": self.text}}


class Image(BaseMessageComponent):
    type = "Image"

    def __init__(self, file="", path="", **kw):
        self.file, self.path = file, path

    @classmethod
    def fromFileSystem(cls, path, **kw):
        return cls(file="file:///" + str(path), path=str(path))

    async def convert_to_base64(self):
        """像 AstrBot 的：读文件 → base64（只认本地文件；测试里的图都在临时目录）"""
        import base64

        return base64.b64encode(Path(self.path).read_bytes()).decode()


class At(BaseMessageComponent):
    type = "At"

    def __init__(self, qq="", **kw):
        self.qq = qq

    def toDict(self):
        return {"type": "at", "data": {"qq": str(self.qq)}}


class Reply(BaseMessageComponent):
    type = "Reply"

    def __init__(self, id="", chain=None, sender_id=0, time=0, **kw):
        self.id, self.chain, self.sender_id, self.time = id, list(chain or []), sender_id, time

    def toDict(self):
        return {"type": "reply", "data": {"id": str(self.id)}}


# ───────── astrbot.api.star ─────────
class Context:
    pass


class Star:
    def __init__(self, context, config=None):
        self.context = context
        self.logger = LOGGER  # 真的 AstrBot：LogManager.get_plugin_logger(插件名)


class StarTools:
    @staticmethod
    def get_data_dir(name):
        root = DATA_ROOT["path"]
        if not root:
            raise RuntimeError("测试没设 DATA_ROOT")
        p = Path(root) / str(name)
        p.mkdir(parents=True, exist_ok=True)
        return p


# ───────── astrbot.core.agent.message ─────────
class TextPart:
    def __init__(self, text="", **kw):
        self.type, self.text = "text", text
        self._no_save = False

    def mark_as_temp(self):
        self._no_save = True
        return self


class ProviderRequest:
    def __init__(self, prompt="", contexts=None, system_prompt=""):
        self.prompt = prompt
        self.contexts = list(contexts or [])
        self.system_prompt = system_prompt
        self.extra_user_content_parts = []


class LLMResponse:
    def __init__(self, completion_text="", role="assistant"):
        self.completion_text, self.role = completion_text, role


# ───────── 装假模块 ─────────
def _mod(name, pkg=True, **attrs):
    m = types.ModuleType(name)
    m.__spec__ = importlib.machinery.ModuleSpec(name, None, is_package=pkg)
    if pkg:
        m.__path__ = []
        m.__spec__.submodule_search_locations = []
    m.__dict__.update(attrs)
    return m


def install(force=False):
    """往 sys.modules 里塞假的 astrbot（先清掉已经导入的真 astrbot.*）；装过了不重装（force=True 重装）"""
    if _STATE["installed"] and not force:
        return
    for k in [k for k in sys.modules if k == "astrbot" or k.startswith("astrbot.")]:
        del sys.modules[k]
    mods = {
        "astrbot": _mod("astrbot", __version__="stub"),
        "astrbot.api": _mod("astrbot.api", logger=LOGGER, AstrBotConfig=dict, sp=SP),
        "astrbot.api.event": _mod(
            "astrbot.api.event", AstrMessageEvent=AstrMessageEvent, filter=_Filter(),
            EventMessageType=EventMessageType, PermissionType=PermissionType, MessageChain=MessageChain,
        ),
        "astrbot.api.provider": _mod("astrbot.api.provider", pkg=False, LLMResponse=LLMResponse, ProviderRequest=ProviderRequest),
        "astrbot.api.star": _mod("astrbot.api.star", pkg=False, Context=Context, Star=Star, StarTools=StarTools),
        "astrbot.api.message_components": _mod(
            "astrbot.api.message_components", pkg=False, Plain=Plain, Image=Image, At=At, Reply=Reply,
            BaseMessageComponent=BaseMessageComponent, ComponentType=ComponentType,
        ),
        "astrbot.core": _mod("astrbot.core"),
        "astrbot.core.agent": _mod("astrbot.core.agent"),
        "astrbot.core.agent.message": _mod("astrbot.core.agent.message", pkg=False, TextPart=TextPart),
    }
    for name, m in mods.items():
        sys.modules[name] = m
    for name, m in mods.items():  # 父模块上也挂一份（import a.b.c as x 会按属性找）
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(mods[parent], child, m)
    _STATE["installed"] = True


class FakeQuery:
    """像 AstrBot 的 PluginMultiDict（astrbot/api/web.py）：get(键, 默认, type=转换)；值都是字符串（跟真的查询参数一样）"""

    def __init__(self, d=None):
        self.d = {str(k): str(v) for k, v in (d or {}).items()}

    def get(self, key, default=None, type=None):
        if key not in self.d:
            return default
        v = self.d[key]
        if type is None:
            return v
        try:
            return type(v)
        except (TypeError, ValueError):
            return default


class FakeRequest:
    """面板接口里 `from astrbot.api.web import request` 拿到的那个：query（查询参数）、await json(默认)（POST 的 body）"""

    def __init__(self, query=None, body=None):
        self.query = FakeQuery(query)
        self._body = body

    async def json(self, default=None):
        return self._body if self._body is not None else default


@contextlib.contextmanager
def web(query=None, body=None):
    """批次 9：这一段里有 astrbot.api.web（request 是假的；error_response / file_response 回个 dict）。
    出了这一段就拿掉：别的单测里 find_spec("astrbot.api.web") 照旧是 None（插件不注册面板接口）"""
    install()
    req = FakeRequest(query, body)
    m = _mod("astrbot.api.web", pkg=False, request=req,
             error_response=lambda msg, **kw: {"status": "error", "message": str(msg)},
             file_response=lambda path, filename=None, content_type=None, **kw: {"file": str(path), "filename": filename,
                                                                                 "content_type": content_type})
    api = sys.modules["astrbot.api"]
    old_mod, old_attr = sys.modules.get("astrbot.api.web"), getattr(api, "web", None)
    sys.modules["astrbot.api.web"] = m
    api.web = m
    try:
        yield req
    finally:
        if old_mod is None:
            sys.modules.pop("astrbot.api.web", None)
        else:
            sys.modules["astrbot.api.web"] = old_mod
        if old_attr is None:
            try:
                delattr(api, "web")
            except AttributeError:
                pass
        else:
            api.web = old_attr


@contextlib.contextmanager
def no_textpart():
    """这一段里拿不到 TextPart（模拟以后 AstrBot 挪了 / 删了它）"""
    m = sys.modules["astrbot.core.agent.message"]
    old = m.__dict__.pop("TextPart", None)
    try:
        yield
    finally:
        if old is not None:
            m.TextPart = old


def load(sub="main", plugin_dir=None):
    """导入插件里的一个模块（"main"、"modules.serve_mod"、"core.lib"、"fishkit"…）：插件目录挂成别名包 ALIAS"""
    install()
    if ALIAS not in sys.modules:
        d = Path(plugin_dir or PLUGIN_DIR).resolve()
        spec = importlib.machinery.ModuleSpec(ALIAS, None, is_package=True)
        spec.submodule_search_locations = [str(d)]
        pkg = importlib.util.module_from_spec(spec)
        sys.modules[ALIAS] = pkg
    return importlib.import_module(f"{ALIAS}.{sub}")


# ───────── 假事件 / 假 Context ─────────
class FakeResult:
    def __init__(self, chain=None, llm=True, kind="LLM_RESULT"):
        self.chain = list(chain or [])
        self._llm = llm
        self.result_content_type = SimpleNamespace(name=kind)

    def is_llm_result(self):
        return self._llm


class FakeEvent:
    def __init__(self, gid="7001", uid="10001", text="", segs=None, name="阿木", self_id="99999", platform="napcat",
                 admin=False, umo=None, mid=None):
        self.gid, self.uid, self.name, self.self_id, self.platform = str(gid or ""), str(uid), name, str(self_id), platform
        self.unified_msg_origin = umo or (
            f"{platform}:GroupMessage:{self.gid}" if self.gid else f"{platform}:FriendMessage:{self.uid}"
        )
        self.message_str = text
        raw = {"post_type": "message", "message": list(segs) if segs is not None else [{"type": "text", "data": {"text": text}}]}
        self.message_obj = SimpleNamespace(raw_message=raw, group_id=self.gid)
        if mid is not None:  # 消息编号（AstrBot：str(OneBot 的 message_id)）；不给 = 没有这个属性（老单测）
            raw["message_id"] = mid
            self.message_obj.message_id = str(mid)
        self.platform_meta = SimpleNamespace(support_streaming_message=False)
        self.extra = {}
        self._result = None
        self._admin = admin
        self._stopped = False
        self.bot = None
        self.sent = []  # event.send 发出去的 MessageChain（流式那一轮补发的图在这里）
        self.streamed = []  # send_streaming 收到的块（我们过滤之后、平台拿到的）

    async def send(self, chain):
        self.sent.append(chain)

    async def send_streaming(self, generator, use_fallback=False):
        """像 aiocqhttp 的：一块块把流读完（真的会按句子分段发；这里只记下收到的每一块）"""
        async for chunk in generator:
            self.streamed.append(chunk)

    def streamed_text(self):
        """流里收到的字拼起来（只看字的块）"""
        return "".join(
            c.text for ch in self.streamed if ch is not None and getattr(ch, "type", None) in (None, "", "text")
            for c in getattr(ch, "chain", []) if isinstance(c, Plain)
        )

    def get_group_id(self):
        return self.gid

    def get_sender_id(self):
        return self.uid

    def get_self_id(self):
        return self.self_id

    def get_sender_name(self):
        return self.name

    def get_platform_id(self):
        return self.platform

    def get_platform_name(self):
        return "aiocqhttp"

    def is_admin(self):
        return self._admin

    def is_private_chat(self):
        return not self.gid

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    def get_result(self):
        return self._result

    def set_result(self, r):
        self._result = r

    def plain_result(self, text):
        return FakeResult([Plain(text)], llm=False, kind="GENERAL_RESULT")

    def stop_event(self):
        self._stopped = True

    def is_stopped(self):
        return self._stopped


class QQEvent(FakeEvent):
    """像 AstrBot 的 AiocqhttpMessageEvent（两版 aiocqhttp_message_event.py）：发消息时按它的规矩把组件转成 OneBot 段 ——
    Image → 只有 file=base64://… 的段（sub_type 带不出去）；@ 后面补一个空格段；空白字跳过；别的组件走 toDict()。
    转出来的段记在 onebot 里（一次 send 一个列表），不真发。raw_message 带 sender（role 给了才有）"""

    def __init__(self, *a, role=None, **kw):
        super().__init__(*a, **kw)
        self.onebot = []
        if role is not None:
            self.message_obj.raw_message["sender"] = {"user_id": int(self.uid) if self.uid.isdigit() else self.uid,
                                                       "nickname": self.name, "card": self.name, "role": role}

    @staticmethod
    async def _from_segment_to_dict(segment):
        if isinstance(segment, Image):
            return {"type": "image", "data": {"file": "base64://" + await segment.convert_to_base64()}}
        return segment.toDict()

    @staticmethod
    async def _parse_onebot_json(message_chain):
        ret = []
        for seg in message_chain.chain:
            if isinstance(seg, At):
                ret.append(await QQEvent._from_segment_to_dict(seg))
                ret.append({"type": "text", "data": {"text": " "}})
            elif isinstance(seg, Plain):
                if not seg.text.strip():
                    continue
                ret.append(await QQEvent._from_segment_to_dict(seg))
            else:
                ret.append(await QQEvent._from_segment_to_dict(seg))
        return ret

    async def send(self, chain):
        self.sent.append(chain)
        self.onebot.append(await self._parse_onebot_json(chain))


class FakeBot:
    """假的 aiocqhttp CQHttp：call_action 记下每次调用。msgs：{消息编号(int): get_msg 的返回}；fail：这几个动作直接报错"""

    def __init__(self, msgs=None, fail=()):
        self.msgs = dict(msgs or {})
        self.fail = set(fail)
        self.calls = []

    async def call_action(self, action, **params):
        self.calls.append((action, dict(params)))
        if action in self.fail:
            raise RuntimeError(f"ActionFailed: {action}")
        if action == "get_msg":
            d = self.msgs.get(params.get("message_id"))
            if d is None:
                raise RuntimeError("ActionFailed: 消息不存在")
            return d
        return {}

    def called(self, action):
        return [p for a, p in self.calls if a == action]


def star(name, *, activated=True, config=None, display=""):
    """假的插件元数据（get_registered_star / get_all_stars 给的 StarMetadata）"""
    return SimpleNamespace(name=name, root_dir_name=name, display_name=display, activated=activated, star_cls=object(),
                           config=config if config is not None else {})


def notice_event(gid="7001", uid="10001", notice_type="group_recall", mid=1, operator=None, self_id="99999", platform="napcat", **extra):
    """QQ 的通知事件（照 aiocqhttp 适配器 _convert_handle_notice_event）：群消息类型、字是空的、message_id 是随机的，
    raw_message 是 OneBot 原样的通知（group_recall：message_id = 被撤回的那条、user_id = 那条是谁发的、operator_id = 谁撤的）"""
    ev = FakeEvent(gid, uid, "", segs=[], self_id=self_id, platform=platform)
    raw = {"post_type": "notice", "notice_type": notice_type, "group_id": int(gid) if str(gid).isdigit() else gid,
           "user_id": int(uid) if str(uid).isdigit() else uid, "self_id": int(self_id) if str(self_id).isdigit() else self_id,
           "time": 1}
    if notice_type in ("group_recall", "friend_recall"):
        raw["message_id"] = mid
        raw["operator_id"] = int(operator) if operator is not None and str(operator).isdigit() else (operator or raw["user_id"])
    raw.update(extra)
    ev.message_obj = SimpleNamespace(raw_message=raw, group_id=str(gid), message_id="notice-" + str(mid))
    return ev


class FakeProvider:
    """假模型：provider_config.modalities（["text", "image"] = 能看图；[] = 老配置，AstrBot 当支持）、text_chat、meta().id"""

    def __init__(self, pid, modalities=("text", "image")):
        self.id = pid
        self.provider_config = {"id": pid, "modalities": list(modalities) if modalities is not None else None}

    def meta(self):
        return SimpleNamespace(id=self.id)

    async def text_chat(self, **kw):
        return SimpleNamespace(completion_text="", role="assistant")


class FakeContext:
    """假 Context。模型：providers 不给 = 「配了什么 ID 都有、都能看图」（老单测只管配置里填的那个）；
    给了 {id: FakeProvider} = 只有这几个。chat = 当前会话的对话模型 ID（None = 没有，跟 AstrBot 一样抛错）。
    reply：llm_generate 回什么 —— 字符串；或者 callable(这一次调用) → 字符串 / 回复对象，也可以直接抛异常。
    yields：llm_generate 回之前让出事件循环几次（模拟网络，并发测试用；不 sleep 真时间）"""

    def __init__(self, config=None, stars=None, reply="", agent=False, providers=None, chat=None, yields=0):
        self.config = config if config is not None else {"provider_settings": {}}
        self.stars = dict(stars or {})
        self.reply = reply  # llm_generate 回什么
        self.providers = providers
        self.chat = chat
        self.yields = int(yields)
        self.llm_calls = []
        self.web_apis = []
        if agent:  # 4.30 才有 context.agent（fishkit.hook_allows 看到它就直接放行）
            self.agent = object()

    def get_config(self, umo=None):
        return self.config

    def get_registered_star(self, name):
        return self.stars.get(name)

    def get_all_stars(self):
        return list(self.stars.values())

    async def llm_generate(self, chat_provider_id=None, prompt=None, image_urls=None, **kw):
        call = {"provider": chat_provider_id, "prompt": prompt, "images": list(image_urls or [])}
        self.llm_calls.append(call)
        for _ in range(self.yields):
            await asyncio.sleep(0)
        r = self.reply(call) if callable(self.reply) else self.reply
        if isinstance(r, str):
            return SimpleNamespace(completion_text=r, role="assistant")
        return r

    def get_provider_by_id(self, pid):
        if not pid:
            return None
        if self.providers is None:
            return FakeProvider(pid)
        return self.providers.get(pid)

    def get_all_providers(self):
        """批次 8（体检列「勾了图像能力的模型」）：providers 给了才有；不给 = 一个都没有"""
        return list((self.providers or {}).values())

    async def get_current_chat_provider_id(self, umo=None):
        if not self.chat:
            raise RuntimeError("Provider not found")  # AstrBot：ProviderNotFoundError
        return self.chat

    async def get_using_provider_async(self, umo=None):
        return self.get_provider_by_id(self.chat) if self.chat else None

    def get_using_provider(self, umo=None):
        return self.get_provider_by_id(self.chat) if self.chat else None

    def register_web_api(self, route, fn, methods, desc=""):
        self.web_apis.append(route)


def schema_config(overrides=None, plugin_dir=None):
    """照 AstrBot 加载插件时那样，按 _conf_schema.json 的默认值拼一份完整配置（AstrBotConfig 会把缺的项补上默认值）；
    overrides：{组: {键: 值}} 盖上去。老单测传的是 {}（缺项 = 代码里的兜底值），批次 6 起要测「新用户 / 升级后的默认」就用这个"""
    import json

    d = Path(plugin_dir or PLUGIN_DIR)
    schema = json.loads((d / "_conf_schema.json").read_text(encoding="utf-8-sig"))
    blank = {"int": 0, "float": 0.0, "bool": False, "string": "", "text": "", "list": [], "file": [], "dict": {}, "template_list": []}

    def walk(items):
        out = {}
        for k, v in items.items():
            if v.get("type") == "object":
                out[k] = walk(v.get("items") or {})
            else:
                out[k] = v["default"] if "default" in v else blank.get(v.get("type"))
        return out

    conf = walk(schema)
    for g, kv in (overrides or {}).items():
        if isinstance(kv, dict) and isinstance(conf.get(g), dict):
            conf[g].update(kv)
        else:
            conf[g] = kv
    return conf


def plugin(tmp, config=None, context=None):
    """一个装好的插件实例（数据目录在 tmp 下）→ (插件, main 模块)"""
    DATA_ROOT["path"] = str(Path(tmp) / "plugin_data")
    main = load("main")
    ctx = context if context is not None else FakeContext()
    return main.FatfishSticker(ctx, config if config is not None else {}), main
