#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
端到端测试：真的 AstrBot（4.29.4）+ 这个插件 + 假 QQ 端（假 NapCat 反向 WebSocket）+ 假模型（OpenAI 兼容：对话 + 看图）
另外装五个测试用的小插件：
  - 假「认 AI」（astrbot_plugin_fatfish_aiguard）：公开方法 is_bot，说 60001 是别人家的 AI；
  - 假「看图懂梗」（astrbot_plugin_fatfish_seememe）：stickers.get(凭据) 里认过一张商城表情「狗头」；
  - 假「表情包管理器」：模型回完那一步（优先级 99999，跟它一样）把回复里所有方括号删掉（它开了「过滤所有标签」就是这样），只在 7002 群；
  - 假「天使之心」：每一轮叫模型前在事件上记一个 work_id，工作账本被记成结束的写进文件（看我们不发的那一轮有没有替它收口）；
  - 开流式的小插件：7005 群说了「流式」的那一轮在 event 上开 enable_streaming（假模型也会按 SSE 一块块回）。
AstrBot 开着「会话隔离」（群里 unified_msg_origin 是「发送者_群号」，不同的人 @ 会同时处理）。场景：
  A 收 + 认：阿木、小橙两个真人在 7001 先后发同一张表情包（带上下文：之前在聊什么、之后有人接了什么）
    → 第一个人发时只记着（存档也不当场写，脏了满 5 秒才写）；第二个人发 → 认了一次（假看图模型，提示里有真人用法、「两样特征」）
    → 原图存进插件数据目录；老王发了一份被 QQ 压缩过的同一张（文件名、md5 都不一样）→ 按长相指纹合进同一条（3 个人），不再认
  B 给 + 发：老王 @ 机器人说「上班好累 想摸鱼」→ 请求里带候选（编号、名字、意思、这个群里大家什么时候发）+ 标记怎么写 + 发过几张，
    没有「适当发」这类话 → 假模型回「我也想摸鱼[表情包:N]」→ 发出去的是文字 + 图片段（就是存下来的那张）
  C 冷却按群算：换阿木 @「还想摸鱼」→ 候选里没有它 → 模型硬写 [表情包:1] → 标记去掉、不发图
  D 商城表情 + 看图懂梗：两个人发「狗头」（mface）→ 直接拿看图懂梗词典里的词条（不调看图模型）→ 小橙 @「你这是开玩笑吧」
    → 请求里「这个群最近 10 分钟你发过 1 张」（按群算）→ 模型只回「[表情包:N]」→ 发出去只有一张图
  E 频率按群算：这个群 10 分钟里已经发了 2 张 → 阿珍 @ 也不给候选；模型只回了一个发不了的标记 → 这一轮不发（先替天使之心收口）
  F 跟表情包管理器一起装：7002 群它会删掉回复里所有方括号 → 我们的标记在它之前换成占位符 → 照样发出图（它删了别的方括号，说明它真跑了）
  F2 回复里「[贴图]」「【表情包】」「[表情:微笑]」不是我们的写法：原样发出去
  G 别人家的 AI 发的不算；截图不收（规则挡、不调模型）
  G2 两个人同时 @（会话隔离下两条一起处理、回复几乎同时到）→ 两条都带候选，图只放一张（放图之前又查了一次冷却）
  G3 流式输出的那一轮：不给候选；模型硬写了标记也不记「发过」
  H 指令：/表情包 统计（谁都能用）；/表情包 禁 <编号>（不是管理员没权限；管理员禁了以后不再给它）；/表情包 解禁
  I 面板接口：状态（带缩略图）、禁用 / 解禁、导出成表情包管理器的包、面板页认得出、没登录读不到
  J 重启以后库还在（认过的不再认、发过几次还在）；整个过程日志里没有 Traceback
--together：不装上面那几个假的，改装真的活人感 / 认 AI / 看图懂梗 / 法庭（从 --siblings 指的目录拿，默认插件旁边），
  活人感的攒一攒 / 群聊节奏 / 省 token、认 AI 的识别和刹车关掉（会晚回、随机回，测不准）；看真的装在一起时：
  看图懂梗的防伪造不改我们那段、活人感 / 法庭 / 认 AI 的发送前钩子跑完以后照样换成图、冷却照样管用、日志里没有 Traceback。
用法：python tests/e2e_astrbot.py [插件目录 默认上一层] [--keep] [--together [--siblings 目录]]
  要装了 astrbot（测过 4.29.4）的 Python；另外要 aiohttp、pyjwt、websockets、Pillow（装 astrbot 时都会带上）
  只在临时文件夹里跑：模型、QQ 端、图床都是假的，不连外网。名字、QQ 号、群号都是编的。
"""

import asyncio
import base64
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import aiohttp
import jwt
import websockets
from aiohttp import web
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakeimg as FI  # noqa: E402

ARGS = sys.argv[1:]
_SIB = ARGS[ARGS.index("--siblings") + 1] if "--siblings" in ARGS and ARGS.index("--siblings") + 1 < len(ARGS) else ""
_POS = [a for i, a in enumerate(ARGS) if not a.startswith("--") and not (i and ARGS[i - 1] == "--siblings")]
PLUGIN_SRC = Path(_POS[0] if _POS else Path(__file__).resolve().parent.parent).resolve()
KEEP = "--keep" in ARGS
TOGETHER = "--together" in ARGS
SIB_DIR = Path(_SIB).resolve() if _SIB else PLUGIN_SRC.parent
SIBLINGS = [
    n
    for n in ("astrbot_plugin_fatfish_alive", "astrbot_plugin_fatfish_aiguard", "astrbot_plugin_fatfish_seememe", "astrbot_plugin_fatfish_court")
    if TOGETHER and (SIB_DIR / n / "main.py").is_file()
]
PNAME = PLUGIN_SRC.name
ASTRBOT = shutil.which("astrbot") or str(Path(sys.executable).with_name("astrbot"))
SELF, AMU, XIAOCHENG, LAOWANG, AZHEN, OTHERBOT = 99999, 10001, 20002, 30003, 40004, 60001
G1, G2, G3, G4, G5 = 7001, 7002, 7003, 7004, 7005
SECRET = "e2e-secret-0123456789abcdef0123456789"
MFACE_ID = "b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6"
PH = chr(0xE6A0)  # 我们的占位符（不该漏到发出去的消息里）
RES = []


def check(cond, msg, why=""):
    RES.append((bool(cond), msg))
    print(("  [过]   " if cond else "  [没过] ") + msg + ("" if cond or not why else f"\n           {str(why)[:900]}"), flush=True)
    return bool(cond)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


LLM_PORT, WS_PORT, DASH_PORT = free_port(), free_port(), free_port()
ROOT = Path(tempfile.mkdtemp(prefix="astrbot-e2e-sticker-"))
IMG = ROOT / "img"
vision_calls, chat_calls = [], []

# ───────────── 测试用的图（程序画的）─────────────
MOYU_BG, AI_BG = (200, 230, 255), (255, 214, 224)


def make_images():
    IMG.mkdir(parents=True, exist_ok=True)
    moyu = FI.sticker_png(21, bg=MOYU_BG)
    (IMG / "moyu.png").write_bytes(moyu)
    (IMG / "moyu_qq.jpg").write_bytes(FI.recompress(moyu, size=200, quality=55))  # 被 QQ 压缩过的同一张
    (IMG / "goutou.gif").write_bytes(FI.anim_gif(seed=22, size=160))
    (IMG / "aistk.png").write_bytes(FI.sticker_png(23, bg=AI_BG))
    (IMG / "shot.png").write_bytes(FI.screenshot(seed=24))


def file_hash(name):
    return hashlib.md5((IMG / name).read_bytes()).hexdigest().upper() + Path(name).suffix


def md5(b):
    return hashlib.md5(b).hexdigest()


def text_of(m):
    c = m.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return ""


def images_in(m):
    c = m.get("content")
    return [p["image_url"]["url"] for p in c if isinstance(p, dict) and p.get("type") == "image_url"] if isinstance(c, list) else []


def bg_of(url):
    try:
        raw = base64.b64decode(url.split(",", 1)[1]) if url.startswith("data:") else Path(url).read_bytes()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        return im.getpixel((2, 2))
    except Exception:
        return None


def near(c, ref):
    return c is not None and sum(abs(a - b) for a, b in zip(c, ref)) < 40


# ───────────── 假模型 + 假图床 ─────────────
LEARN_MARK = "要把它收进一个群聊机器人的表情包库"


async def chat_completions(request):
    body = await request.json()
    msgs = body.get("messages") or []
    last = msgs[-1] if msgs else {}
    prompt = text_of(last)
    if LEARN_MARK in prompt:
        bg = bg_of((images_in(last) or [""])[0])
        vision_calls.append({"prompt": prompt, "bg": bg, "t": time.time(), "model": body.get("model")})
        if near(bg, MOYU_BG):
            text = (
                "名字：摸鱼猫\n字：「摸鱼中」\n画面：一只圆脸猫趴着发呆\n梗：上班摸鱼\n意思：表示自己在偷懒摸鱼\n"
                "一般用来：有人说上班好累、不想干活的时候\n跟你：无\n坑：无\n收不收：收\n把握：85"
            )
        else:
            text = "名字：某张图\n画面：看不清\n意思：不确定\n收不收：收\n把握：60"
    else:
        user = prompt.split("[表情包懂你]")[0]
        chat_calls.append({"text": prompt, "user": user, "t": time.time()})

        def num(name):
            m = re.search(r"(\d+)\. 「" + re.escape(name) + "」", prompt)
            return m.group(1) if m else None

        if "贴图" in user:
            text = "[贴图] 【表情包】[表情:微笑]"  # 不是我们的写法：原样发出去
        elif "开玩笑" in user:
            text = f"[表情包:{num('狗头') or 9}]"  # 只回一个标记（没给狗头时这个编号发不了）
        elif "摸鱼" in user:
            n = num("摸鱼猫")
            if n:
                text = f"我也想摸鱼[表情包:{n}]"
            elif "还想摸鱼" in user or "流式" in user:
                text = "我也想摸鱼[表情包:1]"  # 没给它，模型也硬写一个编号
            else:
                text = "我也想摸鱼"
            text += " [笑]" if "在二群" in user else ""
        else:
            text = "收到"
        if "同时" in user:
            await asyncio.sleep(1.5)  # 两条请求一起等，回复几乎同时到（看放图前再查一次）
    if body.get("stream"):
        return await sse(request, body, text)
    return web.json_response(
        {
            "id": "x",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model", "fake"),
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }
    )


async def sse(request, body, text):
    """流式请求（OpenAI 兼容的 SSE）：分两块发，最后一块带 finish_reason"""
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await resp.prepare(request)
    base = {"id": "x", "object": "chat.completion.chunk", "created": int(time.time()), "model": body.get("model", "fake")}
    half = max(1, len(text) // 2)
    for i, piece in enumerate((text[:half], text[half:])):
        delta = {"content": piece}
        if i == 0:
            delta["role"] = "assistant"
        await resp.write(("data: " + json.dumps(dict(base, choices=[{"index": 0, "delta": delta, "finish_reason": None}]), ensure_ascii=False) + "\n\n").encode())
    last = dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}], usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
    await resp.write(("data: " + json.dumps(last) + "\n\ndata: [DONE]\n\n").encode())
    await resp.write_eof()
    return resp


async def models(request):
    return web.json_response({"object": "list", "data": [{"id": "fake-model", "object": "model"}]})


async def serve_img(request):
    p = IMG / request.match_info["name"]
    if not p.exists():
        return web.Response(status=404)
    return web.Response(body=p.read_bytes(), content_type="image/gif" if p.suffix == ".gif" else "image/png")


# ───────────── 假 QQ 端（NapCat 反向 WebSocket）─────────────
class FakeQQ:
    def __init__(self):
        self.ws = None
        self.mid = 5000 + int(time.time()) % 1000 * 10
        self.sent = []  # {"gid", "segs", "t"}
        self.names = {SELF: "小柿", AMU: "阿木", XIAOCHENG: "小橙", LAOWANG: "老王", AZHEN: "阿珍", OTHERBOT: "隔壁机器人"}
        self.new_sent = asyncio.Event()

    async def connect(self):
        for _ in range(120):
            try:
                self.ws = await websockets.connect(
                    f"ws://127.0.0.1:{WS_PORT}/ws/",
                    additional_headers={"X-Self-ID": str(SELF), "X-Client-Role": "Universal"},
                )
                break
            except Exception:
                await asyncio.sleep(0.5)
        if not self.ws:
            raise RuntimeError("连不上 AstrBot 的反向 WebSocket")
        asyncio.create_task(self.loop())
        await self.ws.send(json.dumps({"post_type": "meta_event", "meta_event_type": "lifecycle", "sub_type": "connect", "self_id": SELF, "time": int(time.time())}))

    async def loop(self):
        try:
            async for raw in self.ws:
                try:
                    d = json.loads(raw)
                except Exception:
                    continue
                if "action" not in d:
                    continue
                act, p, echo = d["action"], d.get("params") or {}, d.get("echo")
                data = {}
                if act in ("send_group_msg", "send_msg"):
                    self.mid += 1
                    msg = p.get("message")
                    segs = msg if isinstance(msg, list) else [{"type": "text", "data": {"text": str(msg)}}]
                    self.sent.append({"gid": int(p.get("group_id") or 0), "segs": segs, "t": time.time()})
                    data = {"message_id": self.mid}
                    self.new_sent.set()
                elif act == "get_group_member_info":
                    uid = int(p.get("user_id") or 0)
                    data = {"user_id": uid, "nickname": self.names.get(uid, str(uid)), "card": self.names.get(uid, ""), "role": "member"}
                elif act == "get_stranger_info":
                    uid = int(p.get("user_id") or 0)
                    data = {"user_id": uid, "nickname": self.names.get(uid, str(uid))}
                elif act == "get_login_info":
                    data = {"user_id": SELF, "nickname": "小柿"}
                await self.ws.send(json.dumps({"status": "ok", "retcode": 0, "data": data, "echo": echo}))
        except Exception:
            pass

    async def say(self, gid, uid, text="", at_bot=False, sticker=None, mface=None, q=""):
        """sticker：图的文件名（发成 sub_type=1 的表情包）；mface：(图, 名字) 发成商城表情"""
        self.mid += 1
        segs = []
        if at_bot:
            segs.append({"type": "at", "data": {"qq": str(SELF)}})
        if text:
            segs.append({"type": "text", "data": {"text": (" " if at_bot else "") + text}})
        if sticker:
            segs.append(
                {
                    "type": "image",
                    "data": {
                        "file": file_hash(sticker),
                        "url": f"http://127.0.0.1:{LLM_PORT}/img/{sticker}?rkey={q or self.mid}",
                        "summary": "[动画表情]",
                        "sub_type": 1,
                        "file_size": str((IMG / sticker).stat().st_size),
                    },
                }
            )
        if mface:
            segs.append(
                {
                    "type": "mface",
                    "data": {
                        "emoji_id": MFACE_ID,
                        "emoji_package_id": 230012,
                        "key": "k123",
                        "summary": f"[{mface[1]}]",
                        "url": f"http://127.0.0.1:{LLM_PORT}/img/{mface[0]}",
                    },
                }
            )
        ev = {
            "post_type": "message",
            "message_type": "group",
            "sub_type": "normal",
            "message_id": self.mid,
            "group_id": gid,
            "user_id": uid,
            "self_id": SELF,
            "time": int(time.time()),
            "message": segs,
            "raw_message": text,
            "font": 0,
            "sender": {"user_id": uid, "nickname": self.names.get(uid, str(uid)), "card": self.names.get(uid, ""), "role": "member"},
        }
        await self.ws.send(json.dumps(ev, ensure_ascii=False))

    async def wait_reply(self, gid, since, timeout=10.0, settle=1.2):
        """等机器人回（分段回复会发好几条：收到第一条以后再等一会儿收齐）"""
        end = time.time() + timeout
        got = []
        while time.time() < end:
            got = [s for s in self.sent if s["gid"] == gid and s["t"] >= since]
            if got:
                await asyncio.sleep(settle)
                return [s for s in self.sent if s["gid"] == gid and s["t"] >= since]
            self.new_sent.clear()
            try:
                await asyncio.wait_for(self.new_sent.wait(), max(0.05, end - time.time()))
            except asyncio.TimeoutError:
                pass
        return got


def sent_text(rows):
    return "".join((s.get("data") or {}).get("text", "") for r in rows for s in r["segs"] if s.get("type") == "text")


def sent_images(rows):
    out = []
    for r in rows:
        for s in r["segs"]:
            if s.get("type") == "image":
                f = str((s.get("data") or {}).get("file") or "")
                try:
                    out.append(base64.b64decode(f[9:]) if f.startswith("base64://") else b"")
                except Exception:
                    out.append(b"")
    return out


# ───────────── 测试用的小插件 ─────────────
FAKE_AIGUARD = '''
from astrbot.api.star import Context, Star


class FakeAIGuard(Star):
    """测试用：假的「认 AI」（只有公开方法 is_bot）"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    def is_bot(self, uid):
        return str(uid) == "60001"
'''

FAKE_SEEMEME = f'''
from astrbot.api.star import Context, Star


class _Dict:
    def __init__(self):
        self.items = {{
            "f:{MFACE_ID}": {{
                "n": 3,
                "deep": {{
                    "name": "狗头", "text": "", "scene": "一个歪嘴笑的狗头", "meme": "狗头保命",
                    "meaning": "开玩笑别当真", "usage": "说完玩笑话保命的时候", "conf": 88, "cap": "表情包「狗头」",
                }},
            }}
        }}

    def get(self, key):
        return self.items.get(key)

    def usable(self, e):
        dp = (e or {{}}).get("deep") or {{}}
        return bool(dp.get("cap")) and int(dp.get("conf") or 0) >= 40


class FakeSeeMeme(Star):
    """测试用：假的「看图懂梗」（只有表情包词典 stickers）"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)
        self.stickers = _Dict()
'''

FAKE_STRIPPER = '''
import re

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse
from astrbot.api.star import Context, Star


class FakeMemeManager(Star):
    """测试用：学表情包管理器开了「过滤所有标签」——模型回完（优先级 99999）把回复里的方括号全删掉（只在 7002 群）"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    @filter.on_llm_response(priority=99999)
    async def strip(self, event: AstrMessageEvent, resp: LLMResponse):
        if str(event.get_group_id()) != "7002":
            return
        resp.completion_text = re.sub(r"\\[[^\\[\\]\\r\\n]{1,256}\\]", "", resp.completion_text or "")
'''

FAKE_ANGEL = '''
import json

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star

LOG = __LOG__


class _Ledger:
    def complete_work(self, chat_id, work_id, status="done", result_summary=""):
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"chat": chat_id, "wid": work_id, "status": status, "why": result_summary}, ensure_ascii=False) + "\\n")


class _Ctx:
    def __init__(self):
        self.work_ledger = _Ledger()


class FakeAngel(Star):
    """测试用：假的天使之心（每一轮叫模型前在事件上记一个 work_id；工作账本记成结束的写进文件）"""

    def __init__(self, context: Context, config=None):
        super().__init__(context)
        self.angel_context = _Ctx()
        self.n = 0

    @filter.on_llm_request(priority=100)
    async def mark(self, event: AstrMessageEvent, req: ProviderRequest):
        self.n += 1
        event.set_extra("angelheart_work_id", "w" + str(self.n))
'''


FAKE_STREAMER = """
import asyncio
import sys

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse
from astrbot.api.star import Context, Star


class FakeStreamer(Star):
    \"\"\"测试用：7005 群里说了「流式」的这一轮开流式输出（AstrBot 认 event 上的 enable_streaming）；
    说了「同时」的那几条：模型回完以后（在表情包懂你那一步之后）多等 1 秒 —— 两条都过了「模型回完」、都还没到「发送前」\"\"\"

    def __init__(self, context: Context, config=None):
        super().__init__(context)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE, priority=sys.maxsize - 5)
    async def on_msg(self, event: AstrMessageEvent):
        if str(event.get_group_id()) == "7005" and "流式" in (event.message_str or ""):
            event.set_extra("enable_streaming", True)

    @filter.on_llm_response(priority=0)
    async def hold(self, event: AstrMessageEvent, resp: LLMResponse):
        if "同时" in (event.message_str or ""):
            await asyncio.sleep(1.0)
"""


def add_plugin(name, code):
    p = ROOT / "data" / "plugins" / name
    p.mkdir(parents=True, exist_ok=True)
    (p / "metadata.yaml").write_text(f"name: {name}\ndisplay_name: {name}\ndesc: e2e 测试用\nversion: v0.0.1\nauthor: e2e\nrepo: https://example.invalid/e2e\n", encoding="utf-8")
    (p / "main.py").write_text(code, encoding="utf-8")


def setup_root():
    env = dict(os.environ, ASTRBOT_ROOT=str(ROOT))
    subprocess.run([ASTRBOT, "init", "-y"], cwd=ROOT, env=env, check=True, capture_output=True)
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "tests")
    shutil.copytree(PLUGIN_SRC, ROOT / "data" / "plugins" / PNAME, ignore=ignore)
    cdir = ROOT / "data" / "config"
    cdir.mkdir(parents=True, exist_ok=True)
    if TOGETHER:
        for n in SIBLINGS:
            shutil.copytree(SIB_DIR / n, ROOT / "data" / "plugins" / n, ignore=ignore)
        # 活人感的攒一攒（晚几秒回）、群聊节奏（没 @ 也可能接）、省 token（掷骰子）关掉；认 AI 的识别和刹车关掉（测试里大家说话都很快）
        (cdir / "astrbot_plugin_fatfish_alive_config.json").write_text(
            json.dumps({"gather": {"enable": False}, "rhythm": {"enable": False}, "budget": {"enable": False}}), encoding="utf-8"
        )
        (cdir / "astrbot_plugin_fatfish_aiguard_config.json").write_text(json.dumps({"enable_detect": False, "brake_enable": False}), encoding="utf-8")
    else:
        add_plugin("astrbot_plugin_fatfish_aiguard", FAKE_AIGUARD)
        add_plugin("astrbot_plugin_fatfish_seememe", FAKE_SEEMEME)
        add_plugin("astrbot_plugin_e2e_memestrip", FAKE_STRIPPER)
        add_plugin("astrbot_plugin_angel_heart", FAKE_ANGEL.replace("__LOG__", repr(str(ROOT / "angel.jsonl"))))
        add_plugin("astrbot_plugin_e2e_streamer", FAKE_STREAMER)
    code = f"from astrbot.core.config.astrbot_config import AstrBotConfig;AstrBotConfig(config_path=r'{ROOT / 'data' / 'cmd_config.json'}')"
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True, capture_output=True)
    p = ROOT / "data" / "cmd_config.json"
    cfg = json.loads(p.read_text(encoding="utf-8-sig"))
    cfg["platform"] = [{"id": "napcat", "type": "aiocqhttp", "enable": True, "ws_reverse_host": "127.0.0.1", "ws_reverse_port": WS_PORT, "ws_reverse_token": ""}]
    base = {"type": "openai_chat_completion", "provider_type": "chat_completion", "enable": True, "key": ["sk-fake"], "api_base": f"http://127.0.0.1:{LLM_PORT}/v1", "timeout": 30}
    cfg["provider"] = [
        {"id": "fake", **base, "model": "fake-model", "modalities": ["text"]},
        {"id": "fakevision", **base, "model": "fake-vision", "modalities": ["text", "image"]},
    ]
    cfg.setdefault("provider_settings", {})["default_provider_id"] = "fake"
    cfg["provider_settings"]["default_image_caption_provider_id"] = ""
    cfg["admins_id"] = [str(AZHEN)]
    cfg["platform_settings"]["rate_limit"]["count"] = 1000
    if not TOGETHER:
        # 开 AstrBot 的「会话隔离」：群里 unified_msg_origin 变成「发送者_群号」—— 冷却、上限要按群记（几个人轮流 @ 也不能多发）；
        # 不同的人 @ 也会同时处理（看放图前再查一次）。--together 那轮用默认（不隔离）
        cfg["platform_settings"]["unique_session"] = True
    cfg.setdefault("dashboard", {})["port"] = DASH_PORT
    cfg["dashboard"]["host"] = "127.0.0.1"
    cfg["dashboard"]["jwt_secret"] = SECRET
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (cdir / f"{PNAME}_config.json").write_text(json.dumps({"learn": {"vision_provider_id": "fakevision"}}), encoding="utf-8")


def log_text():
    return (ROOT / "astrbot_stdout.log").read_text(encoding="utf-8", errors="replace")


async def main():
    make_images()
    setup_root()
    app = web.Application()
    app.router.add_post("/v1/chat/completions", chat_completions)
    app.router.add_get("/v1/models", models)
    app.router.add_get("/img/{name}", serve_img)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", LLM_PORT).start()
    env = dict(os.environ, ASTRBOT_ROOT=str(ROOT), DASHBOARD_PORT=str(DASH_PORT), PYTHONUNBUFFERED="1", ASTRBOT_DISABLE_METRICS="1")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env[k] = "http://127.0.0.1:9"  # 不连外网：AstrBot 自己要去拿的东西都走一个没人听的代理；本机的假服务直连
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    log = open(ROOT / "astrbot_stdout.log", "w", encoding="utf-8")
    proc = subprocess.Popen([ASTRBOT, "run"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    token = jwt.encode({"username": "astrbot", "exp": int(time.time()) + 3600}, SECRET, algorithm="HS256")
    hdr = {"Authorization": f"Bearer {token}"}
    api = f"http://127.0.0.1:{DASH_PORT}/api/v1/plugins/extensions/{PNAME}"
    pdata = ROOT / "data" / "plugin_data" / PNAME

    async def state(st=""):
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{api}/state", headers=hdr, params={"state": st} if st else None) as r:
                d = await r.json(content_type=None)
        return (d or {}).get("data") or {}

    async def find(name, st=""):
        return next((x for x in (await state(st)).get("list", []) if x.get("name") == name), None)

    async def wait_vision(n0, timeout=15):
        end = time.time() + timeout
        while time.time() < end and len(vision_calls) <= n0:
            await asyncio.sleep(0.3)
        await asyncio.sleep(1.0)
        return len(vision_calls) > n0

    async def turn(qq, gid, uid, text):
        """@ 机器人说一句 → (发出去的几条, 这一轮给对话模型的请求)"""
        n, t0 = len(chat_calls), time.time()
        await qq.say(gid, uid, text, at_bot=True)
        rows = await qq.wait_reply(gid, t0)
        await asyncio.sleep(0.3)
        req = next((c for c in chat_calls[n:] if text[:6] in c["user"]), chat_calls[n] if len(chat_calls) > n else None)
        return rows, (req or {}).get("text", "")

    async def full(qq):
        nonlocal proc
        # ═════════ A 收 + 认 ═════════
        print("\n[A 两个真人先后发同一张表情包 → 认一次]")
        await qq.say(G1, AMU, "今天好累啊")
        await asyncio.sleep(0.3)
        await qq.say(G1, AMU, "又要开会了")
        await asyncio.sleep(0.3)
        await qq.say(G1, AMU, sticker="moyu.png", q="a1")
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, "哈哈哈 太真实了")
        await asyncio.sleep(1.0)
        check(not (pdata / "library.json").exists(), "收了第一张：只记「脏了」，不当场写一整份存档（脏了满 5 秒才写，写盘在线程里）")
        await asyncio.sleep(1.0)
        check(not vision_calls, "第一个人发了：只记着、还没认（要 2 个不同的真人）", len(vision_calls))
        st = await state("track")
        check(any(r.get("people") == 1 and r.get("uses") == 1 for r in st.get("list", [])), "面板「在跟踪」里有它（1 个人用过 1 次）", st.get("list"))
        await qq.say(G1, XIAOCHENG, "周一不想上班")
        await asyncio.sleep(0.3)
        await qq.say(G1, XIAOCHENG, sticker="moyu.png", q="b2")
        got = await wait_vision(0)
        check(got and len(vision_calls) == 1, "第二个人发了同一张 → 调看图模型认了一次", len(vision_calls))
        vp = vision_calls[0]["prompt"] if vision_calls else ""
        check(
            "两样" in vp and "帧的顺序" in vp and "收不收" in vp and "之前：今天好累啊 / 又要开会了" in vp and "之后有人接：哈哈哈 太真实了" in vp,
            "认图的提示：带真人怎么用它（之前在聊什么、之后谁接了什么）、「画的是它自己要对上两样特征」、帧号水印不算字、收不收",
            vp[:900],
        )
        check(vision_calls and vision_calls[0]["model"] == "fake-vision", "用的是配置里选的看图模型")
        check("小柿" in vp, "提示里告诉看图模型机器人叫什么（QQ 昵称）", vp[:300])
        stored = list((pdata / "stickers").glob("*"))
        check(len(stored) == 1 and md5(stored[0].read_bytes()) == md5((IMG / "moyu.png").read_bytes()), "原图存进了插件数据目录（stickers/）", stored)
        m = await find("摸鱼猫", "ok")
        check(m and m["people"] == 2 and m["no"] == 1 and m["thumb"].startswith("data:image/jpeg;base64,") and m["meaning"].startswith("表示自己在偷懒"), "面板：#1「摸鱼猫」能发（2 个人用过、有缩略图、意思）", m)
        await qq.say(G1, LAOWANG, sticker="moyu_qq.jpg", q="c3")
        await asyncio.sleep(2.0)
        m = await find("摸鱼猫", "ok")
        check(m and m["people"] == 3 and m["uses"] == 3, "老王发的是被 QQ 压缩过的同一张（文件名、md5 都不一样）→ 按长相指纹合进同一条（3 个人）", m)
        check(len(vision_calls) == 1, "认过的不再认（看图模型还是只调了 1 次）", len(vision_calls))
        for _ in range(20):
            if (pdata / "library.json").exists():
                break
            await asyncio.sleep(0.5)
        check((pdata / "library.json").exists(), "脏了以后过几秒在后台写了一次存档")

        # ═════════ B 给 + 发 ═════════
        print("\n[B @ 机器人说相关的话 → 请求里带候选 → 模型写 [表情包:N] → 发出去的是图（开着会话隔离）]")
        rows, req = await turn(qq, G1, LAOWANG, "上班好累 想摸鱼")
        check("[表情包懂你]" in req and "「摸鱼猫」" in req and "[表情包:编号]" in req, "请求里带候选（编号、名字）和标记怎么写", req[-700:])
        check("这个群里 3 个人发过 3 次" in req and "发之前在聊" in req, "候选写着这个群里大家什么时候发它", req[-500:])
        check("最近 10 分钟你发过 0 张表情包" in req, "事实：这个群最近 10 分钟你发过几张", req[-300:])
        blk = req[req.find("[表情包懂你]") :] if "[表情包懂你]" in req else ""
        bad = [w for w in ("适当", "可以发", "记得", "试试", "建议", "最好", "你可以", "语气", "活跃气氛") if w in blk]
        check(blk and not bad, "E1：候选那段只有事实和规矩，没有「适当发个表情包」这类话", bad or blk[:300])
        imgs = sent_images(rows)
        check(len(imgs) == 1 and md5(imgs[0]) == md5((IMG / "moyu.png").read_bytes()), "发出去的有一个图片段，就是存下来的那张", [r["segs"] for r in rows])
        st_txt = sent_text(rows)
        check("我也想摸鱼" in st_txt and "表情包" not in st_txt and PH not in st_txt, "文字照发，标记 / 占位符都没漏出去", st_txt)

        # ═════════ C 冷却 ═════════
        print("\n[C 同一张冷却内不再给（换个人 @ 也一样：按群记）]")
        rows, req = await turn(qq, G1, AMU, "还想摸鱼")
        check(req and "「摸鱼猫」" not in req, "老王刚让机器人发过摸鱼猫，阿木再 @：候选里没有它（30 分钟冷却按群算）", req[-500:])
        check(not sent_images(rows) and "我也想摸鱼" in sent_text(rows) and "[表情包" not in sent_text(rows), "模型硬写了 [表情包:1]：标记去掉、不发图", [r["segs"] for r in rows])

        # ═════════ D 商城表情 + 看图懂梗 ═════════
        print("\n[D 商城表情：直接用看图懂梗词典里的词条；整条只剩标记 → 只发图]")
        n_v = len(vision_calls)
        await qq.say(G1, AMU, "你是笨蛋吧", mface=("goutou.gif", "狗头"))
        await asyncio.sleep(0.6)
        await qq.say(G1, XIAOCHENG, mface=("goutou.gif", "狗头"))
        await asyncio.sleep(3.0)
        g = await find("狗头", "ok")
        check(g and g["src"] == "seememe" and g["meaning"] == "开玩笑别当真" and g["kind"] == "mface", "两个人发了「狗头」（只有商城表情、没字的消息也收得到）→ 拿了看图懂梗词典里的词条", g)
        check(len(vision_calls) == n_v, "没调看图模型（不花钱、不扣名额）", len(vision_calls) - n_v)
        rows, req = await turn(qq, G1, XIAOCHENG, "你这是开玩笑吧")
        check("「狗头」" in req, "请求里有狗头", req[-500:])
        check("最近 10 分钟你发过 1 张表情包" in req, "换成小橙问：「这个群最近 10 分钟你发过 1 张」（按群算，不是每人各算）", req[-300:])
        imgs = sent_images(rows)
        check(
            len(imgs) == 1 and md5(imgs[0]) == md5((IMG / "goutou.gif").read_bytes()) and not sent_text(rows).strip(),
            "模型只回了「[表情包:N]」→ 发出去只有一张图（动图原样）",
            [r["segs"] for r in rows],
        )

        # ═════════ E 频率 ═════════
        print("\n[E 这个群最近发得太多 → 这一轮不给（第三个人 @ 也一样）]")
        rows, req = await turn(qq, G1, AZHEN, "上班好累 想摸鱼 开玩笑的")
        check(req and "[表情包懂你]" not in req, "这个群 10 分钟里已经发了 2 张（老王、小橙各一张）：阿珍 @ 也不给候选", req[-400:])
        check(not rows, "模型只回了一个发不了的标记：这一轮什么都不发（标记不会原样发出去）", [r["segs"] for r in rows])
        led = [json.loads(x) for x in (ROOT / "angel.jsonl").read_text(encoding="utf-8").splitlines()] if (ROOT / "angel.jsonl").exists() else []
        check(
            any("回复里只有发不了的表情包标记" in x["why"] and x["status"] == "failed" for x in led),
            "这一轮不发之前，替天使之心把它那一轮记成结束（不然它要等 300 秒）",
            led,
        )

        # ═════════ F 跟表情包管理器一起装 ═════════
        print("\n[F 表情包管理器删方括号：我们的标记在它之前换成占位符]")
        rows, req = await turn(qq, G2, AMU, "在二群也想摸鱼 上班好累")
        check("「摸鱼猫」" in req, "别的群不受那个群的冷却影响：有摸鱼猫", req[-400:])
        imgs, txt = sent_images(rows), sent_text(rows)
        check(len(imgs) == 1 and md5(imgs[0]) == md5((IMG / "moyu.png").read_bytes()), "它把回复里的方括号都删了，图照样发出去", [r["segs"] for r in rows])
        check("[笑]" not in txt and "我也想摸鱼" in txt, "回复里别的方括号（[笑]）被它删了：说明它真的在我们后面跑了", txt)

        # ═════════ F2 不是我们的写法：原样发 ═════════
        print("\n[F2 回复里「[贴图]」「【表情包】」「[表情:微笑]」这些不是我们的写法：一个字都不动]")
        rows, req = await turn(qq, G3, LAOWANG, "给我个贴图")
        check(sent_text(rows) == "[贴图] 【表情包】[表情:微笑]" and not sent_images(rows), "原样发出去（不会被删、整条也不会不发）", [r["segs"] for r in rows])

        # ═════════ G 别人家的 AI、截图 ═════════
        print("\n[G 别人家的 AI 发的不算；截图不收]")
        n_v = len(vision_calls)
        await qq.say(G3, OTHERBOT, sticker="aistk.png", q="d1")
        await asyncio.sleep(0.5)
        await qq.say(G3, AMU, sticker="aistk.png", q="d2")
        await asyncio.sleep(0.5)
        await qq.say(G3, XIAOCHENG, sticker="shot.png", q="e1")
        await asyncio.sleep(0.5)
        await qq.say(G3, LAOWANG, sticker="shot.png", q="e2")
        await asyncio.sleep(3.0)
        check(len(vision_calls) == n_v, "都没调看图模型", len(vision_calls) - n_v)
        tr = (await state("track")).get("list", [])
        check(any(r["people"] == 1 and r["uses"] == 1 for r in tr), "机器人 + 一个真人发的那张：只算 1 个人（机器人那次不记）", tr)
        rj = (await state("reject")).get("list", [])
        check(any("截图" in r["reject"] and r["reject_by"] == "规则" and not r["thumb"] for r in rj), "截图：规则挡下（不收、不调模型、不留图）", rj)
        check(len(list((pdata / "stickers").glob("*"))) == 2, "插件数据目录里只存了能发的两张", list((pdata / "stickers").glob("*")))

        # ═════════ G2 两条回复几乎同时完成 ═════════
        print("\n[G2 同一个群两个人同时 @（会话隔离：两条一起处理）→ 只发一张]")
        n, t0 = len(chat_calls), time.time()
        await asyncio.gather(qq.say(G4, AMU, "同时 上班好累 想摸鱼", at_bot=True), qq.say(G4, XIAOCHENG, "同时 我也上班好累 想摸鱼", at_bot=True))
        await asyncio.sleep(8)
        rows = [r for r in qq.sent if r["gid"] == G4 and r["t"] >= t0]
        reqs = [c for c in chat_calls[n:] if "同时" in c["user"]]
        check(len(reqs) == 2 and all("「摸鱼猫」" in c["text"] for c in reqs), "两条请求都带了摸鱼猫（那时候这个群还没发过）", [c["text"][-200:] for c in reqs])
        imgs = sent_images(rows)
        check(len(imgs) == 1 and sent_text(rows).count("我也想摸鱼") == 2, "两条回复都发了，图只放了一张", [r["segs"] for r in rows])
        check(
            "放图之前又查了一次，这张不发了：这张刚发过" in log_text(),
            "两条都过了「模型回完」那一步才到「发送前」：第二条是放图之前那次查出来的（只在模型回完时查一次就会连发两张）",
            [ln for ln in log_text().splitlines() if "[表情包懂你]" in ln][-4:],
        )

        # ═════════ G3 流式输出 ═════════
        print("\n[G3 这一轮是流式输出：不给候选、不记发过]")
        before = (await find("摸鱼猫", "ok")) or {}
        sent0 = ((await state()).get("counts") or {}).get("today", {}).get("sent")
        rows, req = await turn(qq, G5, AZHEN, "上班好累 想摸鱼 流式")
        check(req and "[表情包懂你]" not in req, "流式（字边生成边发，标记来不及换成图）：请求里没有候选", req[-300:])
        after = (await find("摸鱼猫", "ok")) or {}
        sent1 = ((await state()).get("counts") or {}).get("today", {}).get("sent")
        check(rows and not sent_images(rows), "字照常流式发出去了，没有图", [r["segs"] for r in rows])
        check(before.get("sent") == after.get("sent") and sent0 == sent1, "模型硬写了标记也不记「发过」（发图次数、今天发了几张都没多算）", (before.get("sent"), after.get("sent"), sent0, sent1))

        # ═════════ H 指令 ═════════
        print("\n[H 指令]")
        t0 = time.time()
        await qq.say(G1, LAOWANG, "/表情包 统计")
        rows = await qq.wait_reply(G1, t0)
        txt = sent_text(rows)
        check("（系统提示）" in txt and "库里能发的 2 张" in txt and "机器人发了 4 张" in txt, "/表情包 统计：谁都能看（系统口吻）", txt)
        t0 = time.time()
        await qq.say(G1, LAOWANG, "/表情包 禁 1")
        rows = await qq.wait_reply(G1, t0, timeout=4)
        check("禁用了" not in sent_text(rows), "不是管理员：禁不了", sent_text(rows))
        t0 = time.time()
        await qq.say(G1, AZHEN, "/表情包 禁 1")
        rows = await qq.wait_reply(G1, t0)
        check("#1「摸鱼猫」禁用了" in sent_text(rows), "管理员 /表情包 禁 1：禁了", sent_text(rows))
        rows, req = await turn(qq, G2, XIAOCHENG, "周末也想摸鱼")
        check(req and "「摸鱼猫」" not in req and not sent_images(rows), "禁了以后：不再给、不发", req[-300:])
        t0 = time.time()
        await qq.say(G1, AZHEN, "/表情包 解禁 1")
        rows = await qq.wait_reply(G1, t0)
        check("解禁了" in sent_text(rows), "管理员 /表情包 解禁 1", sent_text(rows))

        # ═════════ I 面板接口 ═════════
        print("\n[I 面板接口]")
        d = await state()
        c = d.get("counts") or {}
        check(c.get("ok") == 2 and c.get("reject") == 1 and (c.get("today") or {}).get("sent") == 4, "状态：能发 2、不收 1、今天发了 4", c)
        check(any(p["name"] == "astrbot_plugin_fatfish_seememe" and p["on"] for p in d.get("peers", [])), "状态里认出装了看图懂梗", d.get("peers"))
        mid = (await find("摸鱼猫", "ok"))["id"]
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{api}/action", headers=hdr, json={"op": "ban", "id": mid}) as r:
                dd = (await r.json(content_type=None)).get("data") or {}
            check(r.status == 200 and dd.get("msg", "").startswith("禁用了") and (dd.get("counts") or {}).get("ban") == 1, "面板「禁用」", str(dd)[:300])
            async with s.post(f"{api}/action", headers=hdr, json={"op": "unban", "id": mid}) as r:
                dd = (await r.json(content_type=None)).get("data") or {}
            check((dd.get("counts") or {}).get("ok") == 2, "面板「解禁」", str(dd.get("counts")))
            async with s.post(f"{api}/action", headers=hdr, json={"op": "nope", "id": mid}) as r:
                dd = await r.json(content_type=None)
            check(dd.get("status") == "error", "不认识的操作：报错，不乱改")
            async with s.get(f"{api}/export", headers=hdr) as r:
                raw = await r.read()
            try:
                z = zipfile.ZipFile(io.BytesIO(raw))
                man = json.loads(z.read("manifest.json"))
                ok = set(man["categories"]) == {"摸鱼猫", "狗头"} and any(n.startswith("memes/摸鱼猫/") for n in z.namelist())
            except Exception as e:
                ok, man = False, repr(e)
            check(r.status == 200 and ok, "导出成表情包管理器的包：zip 里 manifest.json 两个分类、memes/<分类>/ 下有图", man)
            async with s.get(f"{api}/state") as r:
                check(r.status in (401, 403), f"没登录读不到（{r.status}）")
            async with s.get(f"http://127.0.0.1:{DASH_PORT}/api/v1/plugins/{PNAME}/views/panel", headers=hdr) as r:
                d = await r.json(content_type=None)
            url = None
            for v in re.findall(r'"([^"]*?/_t/[^"]*)"', json.dumps(d, ensure_ascii=False)):
                url = url or v
            check(r.status == 200 and url, "面板页认出来了（插件页面里能打开）", json.dumps(d, ensure_ascii=False)[:400])
            if url:
                page = url if url.startswith("http") else f"http://127.0.0.1:{DASH_PORT}{url}"
                async with s.get(page, headers=hdr) as r2:
                    html = await r2.text()
                check(r2.status == 200 and "鱼力max · 表情包懂你" in html and "bridge-sdk.js" in html, "面板页 HTML 拿得到、AstrBot 插上了桥接脚本", html[:200])

        # ═════════ J 重启 ═════════
        print("\n[J 重启以后库还在]")
        await asyncio.sleep(8)  # 脏了满 5 秒才写一次（后台每秒看一眼）
        lj = json.loads((pdata / "library.json").read_text(encoding="utf-8"))
        dump = json.dumps(lj)
        check(len(lj.get("items") or {}) >= 4 and all(str(u) not in dump for u in (AMU, XIAOCHENG, LAOWANG)), "库存在 library.json 里（不存 QQ 号）", list(lj))
        text = log_text()
        tb = [x[:1500] for x in text.split("Traceback (most recent call last):")[1:]]
        check(not tb, "整个过程 AstrBot 日志里没有 Traceback", tb[:1])
        mine = [ln for ln in text.splitlines() if "[表情包懂你]" in ln and "出错" in ln]
        check(not mine, "插件的日志里没有「出错」", mine[:3])
        proc.terminate()
        proc.wait(15)
        await qq.ws.close()
        proc = subprocess.Popen([ASTRBOT, "run"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        qq2 = FakeQQ()
        await qq2.connect()
        await asyncio.sleep(4)
        m = await find("摸鱼猫", "ok")
        check(m and m["sent"] == 3 and m["people"] == 3, "重启以后：摸鱼猫还在、发过 3 次、3 个人用过", m)
        n_v = len(vision_calls)
        await qq2.say(G1, AZHEN, sticker="moyu.png", q="f1")
        await asyncio.sleep(2)
        check(len(vision_calls) == n_v and (await find("摸鱼猫", "ok"))["people"] == 4, "重启以后又有人发：认得出（4 个人），不再认", len(vision_calls) - n_v)

    async def together(qq):
        """--together：真的活人感 / 认 AI / 看图懂梗 / 法庭装在旁边（它们会改请求、发送前也有钩子）"""
        print(f"\n[一起装：{'、'.join(SIBLINGS) or '旁边一个都没找到'}]")
        check(SIBLINGS, f"找到了旁边的鱼力max 插件（{SIB_DIR}）", SIB_DIR)
        text = log_text()
        for n in SIBLINGS:
            check(n in text, f"真的 {n} 也加载了", text[-600:])
        await qq.say(G1, AMU, "今天好累啊")
        await asyncio.sleep(0.4)
        await qq.say(G1, AMU, sticker="moyu.png", q="t1")
        await asyncio.sleep(0.8)
        await qq.say(G1, XIAOCHENG, "周一不想上班")
        await asyncio.sleep(0.4)
        await qq.say(G1, XIAOCHENG, sticker="moyu.png", q="t2")
        check(await wait_vision(0) and len(vision_calls) == 1, "两个真人发同一张 → 认了一次", len(vision_calls))
        rows, req = await turn(qq, G1, LAOWANG, "上班好累 想摸鱼")
        check("「摸鱼猫」" in req and "[表情包:编号]" in req, "请求里带候选和标记怎么写", req[-600:])
        check("他打的字：表情包" not in req, "看图懂梗的防伪造没改到我们那段（我们排在它后面加）", req[-600:])
        imgs = sent_images(rows)
        check(len(imgs) == 1 and md5(imgs[0]) == md5((IMG / "moyu.png").read_bytes()), "照样发出图（活人感 / 法庭 / 认 AI 的发送前钩子都跑过以后换的图）", [r["segs"] for r in rows])
        txt = sent_text(rows)
        check("我也想摸鱼" in txt and "表情包" not in txt and PH not in txt, "文字照发，标记 / 占位符没漏出去", txt)
        rows, req = await turn(qq, G1, LAOWANG, "还想摸鱼")
        check(req and "「摸鱼猫」" not in req and not sent_images(rows) and "[表情包" not in sent_text(rows), "冷却内不再给；模型硬写的标记照样去掉", [r["segs"] for r in rows])
        await asyncio.sleep(1)
        tb = [x[:1500] for x in log_text().split("Traceback (most recent call last):")[1:]]
        check(not tb, "一起装：整个过程日志里没有 Traceback", tb[:1])

    try:
        qq = FakeQQ()
        await qq.connect()
        await asyncio.sleep(5 if TOGETHER else 4)
        text = log_text()
        check(PNAME in text and "Traceback" not in text, "AstrBot 起来了、插件加载了、没有报错", text[-1500:])
        check("[表情包懂你] v0.1.0 已启用" in text, "插件启动日志", text[-800:])
        await (together(qq) if TOGETHER else full(qq))
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()
        await runner.cleanup()
        log.close()

    ok = sum(1 for c, _ in RES if c)
    bad = [m for c, m in RES if not c]
    print("\n" + "=" * 60)
    print(f"  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
    for m in bad:
        print("    -", m)
    print("=" * 60)
    if KEEP or bad:
        print("AstrBot 目录留着：", ROOT)
    else:
        shutil.rmtree(ROOT, ignore_errors=True)
    sys.exit(1 if bad else 0)


asyncio.run(main())
