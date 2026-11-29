# -*- coding: utf-8 -*-
"""e2e 共用的小底座（tests/e2e_flows.py、e2e_turns.py、e2e_cost.py 用；文件名不以 e2e / test_ 开头：CI 不会把它当测试跑）。
真的 AstrBot + 假 QQ（NapCat 反向 WebSocket）+ 假模型（OpenAI 兼容：对话 / 看图 / 流式 / 工具调用）+ 假图床，全在临时目录、随机端口，不连外网。
号码都是编的 5 位以内的数，名字都是编的。约定照统一做法五.2：
  - 第一个位置参数是插件目录（默认上一层）；认 --alone（这几个脚本不装兄弟插件，忽略它）、--keep；
  - 每条打印「[过] / [没过]」，有没过就退出码 1 并保留临时目录；
  - 找 astrbot 命令：先找 python 旁边的，再找 PATH；对时间敏感的等待乘 E2E_SLOW（默认 1，CI 设 2）；
  - 最后两条固定：日志里没有本插件的 Traceback、隐私守护（Run.finish）。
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

ARGS = [a for a in sys.argv[1:]]
POS = [a for a in ARGS if not a.startswith("--")]
PLUGIN_SRC = Path(POS[0] if POS else Path(__file__).resolve().parent.parent).resolve()
PNAME = PLUGIN_SRC.name
KEEP = "--keep" in ARGS
_NEAR = Path(sys.executable).with_name("astrbot")
ASTRBOT = str(_NEAR) if _NEAR.exists() else (shutil.which("astrbot") or str(_NEAR))
try:
    SLOW = max(1.0, float(os.environ.get("E2E_SLOW", "1") or 1))
except ValueError:
    SLOW = 1.0
try:
    from importlib.metadata import version as _pkg_version

    AB_VER = _pkg_version("AstrBot")
except Exception:  # noqa: BLE001
    AB_VER = ""
IS430 = AB_VER.startswith("4.30")

TAG = "[表情包懂你]"
HEAD = "# 表情包懂你"
PH_L, PH_R = chr(0xE6A0), chr(0xE6A1)
LEARN_MARK = "要把它收进一个群聊机器人的表情包库"
SECRET = "e2e-secret-k3fa9c1e-b7d2-q4wx-m8np-z6ty"
SELF = 99999
BOT_NAME = "小柿"


def W(sec):
    """对时间敏感的等待（等回复、等认图、等后台处理）乘 E2E_SLOW"""
    return sec * SLOW


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def md5(b):
    return hashlib.md5(b).hexdigest()


def text_of(m):
    c = m.get("content") if isinstance(m, dict) else None
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return ""


def images_in(m):
    c = m.get("content") if isinstance(m, dict) else None
    return [p["image_url"]["url"] for p in c if isinstance(p, dict) and p.get("type") == "image_url"] if isinstance(c, list) else []


def bg_of(url):
    """看图模型收到的图左上角的颜色（每张测试图的底色不一样，假看图模型按它认是哪一张）"""
    try:
        raw = base64.b64decode(url.split(",", 1)[1]) if url.startswith("data:") else Path(url).read_bytes()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        return im.getpixel((2, 2))
    except Exception:  # noqa: BLE001
        return None


def near(c, ref):
    return c is not None and sum(abs(a - b) for a, b in zip(c, ref)) < 40


def sent_text(rows):
    return "".join((s.get("data") or {}).get("text", "") for r in rows for s in r["segs"] if s.get("type") == "text")


def img_segs(rows):
    return [s for r in rows for s in r["segs"] if s.get("type") == "image"]


def sent_images(rows):
    out = []
    for s in img_segs(rows):
        f = str((s.get("data") or {}).get("file") or "")
        try:
            out.append(base64.b64decode(f[9:]) if f.startswith("base64://") else b"")
        except Exception:  # noqa: BLE001
            out.append(b"")
    return out


def qq_face(seg):
    d = (seg or {}).get("data") or {}
    return str(d.get("sub_type")) == "1" and d.get("summary") == "[动画表情]"


def only_image(row):
    segs = [s for s in row["segs"] if not (s.get("type") == "text" and not str((s.get("data") or {}).get("text") or "").strip())]
    return len(segs) == 1 and segs[0].get("type") == "image"


def _napcat_segs(segs):
    """机器人发出去的段 → get_msg 回的样子（图片的 file 是「内容 md5 + 扩展名」）"""
    out = []
    for s in segs or ():
        d = dict(s.get("data") or {})
        f = str(d.get("file") or "")
        if s.get("type") == "image" and f.startswith("base64://"):
            try:
                raw = base64.b64decode(f[9:])
            except Exception:  # noqa: BLE001
                raw = b""
            d["file"] = hashlib.md5(raw).hexdigest().upper() + ".png"
        out.append({"type": s.get("type"), "data": d})
    return out


# ───────────── 假模型 + 假图床 ─────────────
class Reply:
    """假模型这一次怎么回：text（字）/ pieces（流式时一块块发的字）/ tools（[(工具名, 参数 dict)]，回 tool_calls）/
    status（≠200：接口报错）/ delay（先等几秒）"""

    def __init__(self, text="", pieces=None, tools=None, status=200, delay=0.0):
        self.text, self.pieces, self.tools, self.status, self.delay = text, pieces, tools, status, delay


class FakeLLM:
    """OpenAI 兼容的假模型：看图（提示里有 LEARN_MARK）交给 vision(prompt, bg, body)，别的交给 chat(call)；两个都回 Reply / 字。
    每次调用记进 vision_calls / chat_calls：{"prompt", "user"（候选段前面那截）, "msgs", "tools"（请求里给了哪些工具）, "body", "t"}"""

    def __init__(self, img_dir, vision=None, chat=None):
        self.img_dir = Path(img_dir)
        self.vision = vision
        self.chat = chat
        self.vision_calls, self.chat_calls = [], []
        self.port = free_port()
        self.runner = None

    async def start(self):
        app = web.Application(client_max_size=64 << 20)
        app.router.add_post("/v1/chat/completions", self._completions)
        app.router.add_get("/v1/models", self._models)
        app.router.add_get("/img/{name}", self._img)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", self.port).start()

    async def stop(self):
        if self.runner is not None:
            await self.runner.cleanup()

    def url(self, name, q=""):
        return f"http://127.0.0.1:{self.port}/img/{name}" + (f"?rkey={q}" if q else "")

    async def _models(self, request):
        return web.json_response({"object": "list", "data": [{"id": "fake-model", "object": "model"}]})

    async def _img(self, request):
        """假图床（sticker-01）：按 3 块写出、每块隔 50ms；png / jpg 带 Content-Length，gif 不带（chunked）"""
        p = self.img_dir / request.match_info["name"]
        if not p.exists():
            return web.Response(status=404)
        data = p.read_bytes()
        resp = web.StreamResponse(headers={"Content-Type": "image/gif" if p.suffix == ".gif" else "image/png"})
        if p.suffix != ".gif":
            resp.content_length = len(data)
        await resp.prepare(request)
        step = max(1, -(-len(data) // 3))
        for i in range(3):
            await resp.write(data[i * step : (i + 1) * step])
            await asyncio.sleep(0.05)
        await resp.write_eof()
        return resp

    async def _completions(self, request):
        body = await request.json()
        msgs = body.get("messages") or []
        last = msgs[-1] if msgs else {}
        prompt = text_of(last)
        tools = [((t.get("function") or {}).get("name") or "") for t in (body.get("tools") or []) if isinstance(t, dict)]
        if LEARN_MARK in prompt:
            bg = bg_of((images_in(last) or [""])[0])
            call = {"prompt": prompt, "bg": bg, "t": time.time(), "model": body.get("model"), "body": body}
            self.vision_calls.append(call)
            r = self.vision(call) if self.vision else "名字：某张图\n画面：看不清\n意思：不确定\n收不收：收\n把握：60"
        else:
            call = {"text": prompt, "user": prompt.split(HEAD)[0], "msgs": msgs, "tools": tools, "t": time.time(), "body": body,
                    "last_role": last.get("role")}
            self.chat_calls.append(call)
            r = self.chat(call) if self.chat else "收到"
            if asyncio.iscoroutine(r):
                r = await r
        if not isinstance(r, Reply):
            r = Reply(text=str(r or ""))
        if r.delay:
            await asyncio.sleep(r.delay)
        if r.status != 200:
            return web.json_response({"error": {"message": "fake upstream error", "type": "server_error"}}, status=r.status)
        if body.get("stream"):
            return await self._sse(request, body, r)
        message = {"role": "assistant", "content": r.text or None}
        finish = "stop"
        if r.tools:
            message["tool_calls"] = [
                {"id": f"call_{len(self.chat_calls)}_{i}", "type": "function",
                 "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
                for i, (name, args) in enumerate(r.tools)
            ]
            finish = "tool_calls"
        return web.json_response(
            {
                "id": "x",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": body.get("model", "fake"),
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            }
        )

    async def _sse(self, request, body, r):
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await resp.prepare(request)
        base = {"id": "x", "object": "chat.completion.chunk", "created": int(time.time()), "model": body.get("model", "fake")}
        text = r.text or ""
        half = max(1, len(text) // 2)
        for i, piece in enumerate(r.pieces or (text[:half], text[half:])):
            delta = {"content": piece}
            if i == 0:
                delta["role"] = "assistant"
            await resp.write(("data: " + json.dumps(dict(base, choices=[{"index": 0, "delta": delta, "finish_reason": None}]), ensure_ascii=False) + "\n\n").encode())
            await asyncio.sleep(0.05)
        last = dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}], usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})
        await resp.write(("data: " + json.dumps(last) + "\n\ndata: [DONE]\n\n").encode())
        await resp.write_eof()
        return resp


# ───────────── 假 QQ 端（NapCat 反向 WebSocket）─────────────
class FakeQQ:
    """names：号 → 昵称；cards：号 → 名片（冒充群主这种）；roles：(群, 号) → owner / admin；group_names：群 → 群名。
    记下机器人发的每一条（sent：{"gid", "uid"（私聊）, "segs", "t", "mid"}）、OneBot 接口调用（actions）、撤回（deleted）"""

    def __init__(self, ws_port, names, cards=None, roles=None, group_names=None, llm=None):
        self.ws_port = ws_port
        self.ws = None
        self.mid = 5000 + int(time.time()) % 1000 * 10
        self.sent = []
        self.names = dict(names)
        self.names.setdefault(SELF, BOT_NAME)
        self.cards = dict(cards or {})
        self.roles = dict(roles or {})
        self.group_names = dict(group_names or {})
        self.llm = llm
        self.msgs = {}
        self.deleted = []
        self.actions = []
        self.new_sent = asyncio.Event()

    async def connect(self):
        for _ in range(120):
            try:
                self.ws = await websockets.connect(f"ws://127.0.0.1:{self.ws_port}/ws/", additional_headers={"X-Self-ID": str(SELF), "X-Client-Role": "Universal"})
                break
            except Exception:  # noqa: BLE001
                await asyncio.sleep(0.5)
        if not self.ws:
            raise RuntimeError("连不上 AstrBot 的反向 WebSocket")
        asyncio.create_task(self._loop())
        await self.ws.send(json.dumps({"post_type": "meta_event", "meta_event_type": "lifecycle", "sub_type": "connect", "self_id": SELF, "time": int(time.time())}))

    async def close(self):
        try:
            await self.ws.close()
        except Exception:  # noqa: BLE001
            pass

    def next_mid(self):
        self.mid += 1
        return self.mid

    async def _loop(self):
        try:
            async for raw in self.ws:
                try:
                    d = json.loads(raw)
                except Exception:  # noqa: BLE001
                    continue
                if "action" not in d:
                    continue
                act, p, echo = d["action"], d.get("params") or {}, d.get("echo")
                self.actions.append(act)
                data, status, retcode = {}, "ok", 0
                if act in ("send_group_msg", "send_private_msg", "send_msg"):
                    mid = self.next_mid()
                    msg = p.get("message")
                    segs = msg if isinstance(msg, list) else [{"type": "text", "data": {"text": str(msg)}}]
                    gid, uid = int(p.get("group_id") or 0), int(p.get("user_id") or 0)
                    if act == "send_msg" and str(p.get("message_type") or "") == "private":
                        gid = 0
                    self.sent.append({"gid": gid, "uid": 0 if gid else uid, "segs": segs, "t": time.time(), "mid": mid})
                    self.msgs[mid] = {"message_id": mid, "time": int(time.time()), "message_type": "group" if gid else "private", "group_id": gid,
                                      "user_id": SELF, "sender": {"user_id": SELF, "nickname": self.names[SELF]}, "message": _napcat_segs(segs)}
                    data = {"message_id": mid}
                    self.new_sent.set()
                elif act == "get_msg":
                    got = self.msgs.get(int(p.get("message_id") or 0))
                    if got is None:
                        status, retcode = "failed", 100
                    else:
                        data = got
                elif act == "delete_msg":
                    self.deleted.append(int(p.get("message_id") or 0))
                elif act == "get_group_member_info":
                    uid, gid = int(p.get("user_id") or 0), int(p.get("group_id") or 0)
                    data = {"user_id": uid, "nickname": self.names.get(uid, str(uid)), "card": self.cards.get(uid, self.names.get(uid, "")),
                            "role": self.roles.get((gid, uid), "member")}
                elif act == "get_group_info":
                    gid = int(p.get("group_id") or 0)
                    data = {"group_id": gid, "group_name": self.group_names.get(gid, "群"), "member_count": 9, "max_member_count": 200}
                elif act == "get_group_list":
                    data = [{"group_id": g, "group_name": n, "member_count": 9, "max_member_count": 200} for g, n in self.group_names.items()]
                elif act == "get_stranger_info":
                    uid = int(p.get("user_id") or 0)
                    data = {"user_id": uid, "nickname": self.names.get(uid, str(uid))}
                elif act == "get_login_info":
                    data = {"user_id": SELF, "nickname": self.names[SELF]}
                elif act == "get_friend_list":
                    data = [{"user_id": u, "nickname": n} for u, n in self.names.items() if u != SELF]
                await self.ws.send(json.dumps({"status": status, "retcode": retcode, "data": data, "echo": echo}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass

    def _sticker_seg(self, name, q, img_dir):
        p = Path(img_dir) / name
        return {"type": "image", "data": {"file": md5(p.read_bytes()).upper() + p.suffix, "url": self.llm.url(name, q or str(self.mid)),
                                          "summary": "[动画表情]", "sub_type": 1, "file_size": str(p.stat().st_size)}}

    async def say(self, gid, uid, text="", at_bot=False, sticker=None, q="", reply_to=None, mid=None, img_dir=None, photo=None):
        """群消息 → 这条的 message_id。sticker：图的文件名（sub_type=1 的表情包）；photo：图的文件名（普通图片 sub_type=0）；
        reply_to：回复哪一条；mid：指定这条的 message_id（撤回通知先到那一种）"""
        if mid is None:
            mid = self.next_mid()
        segs = []
        if reply_to:
            segs.append({"type": "reply", "data": {"id": str(reply_to)}})
        if at_bot:
            segs.append({"type": "at", "data": {"qq": str(SELF)}})
        if text:
            segs.append({"type": "text", "data": {"text": (" " if at_bot else "") + text}})
        if sticker:
            segs.append(self._sticker_seg(sticker, q, img_dir or self.llm.img_dir))
        if photo:
            s = self._sticker_seg(photo, q, img_dir or self.llm.img_dir)
            s["data"].update(sub_type=0, summary="[图片]")
            segs.append(s)
        sender = {"user_id": uid, "nickname": self.names.get(uid, str(uid)), "card": self.cards.get(uid, self.names.get(uid, "")),
                  "role": self.roles.get((gid, uid), "member")}
        ev = {"post_type": "message", "message_type": "group", "sub_type": "normal", "message_id": mid, "group_id": gid, "user_id": uid,
              "self_id": SELF, "time": int(time.time()), "message": segs, "raw_message": text, "font": 0, "sender": sender}
        self.msgs[mid] = {"message_id": mid, "time": ev["time"], "message_type": "group", "group_id": gid, "user_id": uid, "sender": dict(sender),
                          "message": [s for s in segs if s.get("type") != "reply"]}
        await self.ws.send(json.dumps(ev, ensure_ascii=False))
        return mid

    async def say_private(self, uid, text="", sticker=None, q=""):
        """私聊（好友）→ 这条的 message_id"""
        mid = self.next_mid()
        segs = [{"type": "text", "data": {"text": text}}] if text else []
        if sticker:
            segs.append(self._sticker_seg(sticker, q, self.llm.img_dir))
        sender = {"user_id": uid, "nickname": self.names.get(uid, str(uid))}
        ev = {"post_type": "message", "message_type": "private", "sub_type": "friend", "message_id": mid, "user_id": uid, "self_id": SELF,
              "time": int(time.time()), "message": segs, "raw_message": text, "font": 0, "sender": sender}
        self.msgs[mid] = {"message_id": mid, "time": ev["time"], "message_type": "private", "user_id": uid, "sender": dict(sender), "message": segs}
        await self.ws.send(json.dumps(ev, ensure_ascii=False))
        return mid

    async def recall(self, gid, uid, mid):
        """群消息撤回的通知（OneBot v11 notice group_recall；自己撤自己的）"""
        ev = {"post_type": "notice", "notice_type": "group_recall", "group_id": gid, "user_id": uid, "operator_id": uid, "message_id": mid,
              "self_id": SELF, "time": int(time.time())}
        await self.ws.send(json.dumps(ev, ensure_ascii=False))

    def rows(self, since, gid=None, uid=None):
        return [s for s in self.sent if s["t"] >= since and (gid is None or s["gid"] == gid) and (uid is None or (not s["gid"] and s["uid"] == uid))]

    async def wait_reply(self, since, gid=None, uid=None, timeout=10.0, settle=1.2):
        """等机器人回（群：gid；私聊：uid）：收到第一条以后再等一会儿收齐。等的时间乘 E2E_SLOW"""
        end = time.time() + W(timeout)
        while time.time() < end:
            if self.rows(since, gid, uid):
                await asyncio.sleep(W(settle))
                return self.rows(since, gid, uid)
            self.new_sent.clear()
            try:
                await asyncio.wait_for(self.new_sent.wait(), max(0.05, end - time.time()))
            except asyncio.TimeoutError:
                pass
        return self.rows(since, gid, uid)


# ───────────── 一次跑（AstrBot 的临时目录、配置、启动 / 重启、面板接口、检查和收尾）─────────────
class Run:
    def __init__(self, label, prefix="astrbot-e2e-sticker-"):
        self.label = label
        self.root = Path(tempfile.mkdtemp(prefix=prefix))
        self.img = self.root / "img"
        self.img.mkdir(parents=True, exist_ok=True)
        self.ws_port, self.dash_port = free_port(), free_port()
        self.res = []
        self.panel_json = []  # 面板接口回的 JSON（隐私守护搜；带 full=1 的不记）
        self.cmd_replies = []  # 指令回复（隐私守护搜）
        self.exports = []  # 导出的 zip（隐私守护搜）
        self.proc = None
        self.log = None
        self.env = None
        self.pdata = self.root / "data" / "plugin_data" / PNAME
        self.cdir = self.root / "data" / "config"
        self.api = f"http://127.0.0.1:{self.dash_port}/api/v1/plugins/extensions/{PNAME}"
        token = jwt.encode({"username": "astrbot", "exp": int(time.time()) + 7200}, SECRET, algorithm="HS256")
        self.hdr = {"Authorization": f"Bearer {token}"}
        self.test_nums, self.test_names = (), ()
        self.plugins = set()  # 测试装的小插件（它们自己的 plugin_data 目录不算本插件建的）
        self.pdata_before = None  # AstrBot 第一次起来之前 plugin_data 下已经有的（astrbot init、测试自己放的）

    # ───── 检查 ─────
    def check(self, cond, msg, why=""):
        self.res.append((bool(cond), msg))
        print(("  [过]   " if cond else "  [没过] ") + msg + ("" if cond or not why else f"\n           {str(why)[:900]}"), flush=True)
        return bool(cond)

    def note(self, msg):
        """不算检查的一行说明（这一版不测的那种）"""
        print("  [说明] " + msg, flush=True)

    # ───── 搭 AstrBot ─────
    def add_plugin(self, name, code):
        self.plugins.add(name)
        p = self.root / "data" / "plugins" / name
        p.mkdir(parents=True, exist_ok=True)
        (p / "metadata.yaml").write_text(f"name: {name}\ndisplay_name: {name}\ndesc: e2e 测试用\nversion: v0.0.1\nauthor: e2e\nrepo: https://example.invalid/e2e\n", encoding="utf-8")
        (p / "main.py").write_text(code, encoding="utf-8")

    def setup(self, llm_port, plugins=None, plugin_conf=None, tweak=None, admins=(), unique_session=False, vision_modal=True,
              chat_modal=("text",)):
        """astrbot init → 拷插件（不带 tests）→ 装测试用的小插件 → 改 cmd_config（QQ 平台、两个假模型、管理员、限流放开、面板端口和密钥）
        → 本插件的配置。tweak(cfg)：再改 cmd_config 的别的项。chat_modal：对话模型的「模型能力」（要工具调用得带 tool_use：
        两版的 runner 看到 modalities 里没有 tool_use 就不把工具给模型，tool_loop_agent_runner._func_tool_for_provider）"""
        env = dict(os.environ, ASTRBOT_ROOT=str(self.root))
        subprocess.run([ASTRBOT, "init", "-y"], cwd=self.root, env=env, check=True, capture_output=True)
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "tests")
        shutil.copytree(PLUGIN_SRC, self.root / "data" / "plugins" / PNAME, ignore=ignore)
        self.cdir.mkdir(parents=True, exist_ok=True)
        for name, code in (plugins or {}).items():
            self.add_plugin(name, code)
        code = f"from astrbot.core.config.astrbot_config import AstrBotConfig;AstrBotConfig(config_path=r'{self.root / 'data' / 'cmd_config.json'}')"
        subprocess.run([sys.executable, "-c", code], cwd=self.root, env=env, check=True, capture_output=True)
        p = self.root / "data" / "cmd_config.json"
        cfg = json.loads(p.read_text(encoding="utf-8-sig"))
        cfg["platform"] = [{"id": "napcat", "type": "aiocqhttp", "enable": True, "ws_reverse_host": "127.0.0.1", "ws_reverse_port": self.ws_port, "ws_reverse_token": ""}]
        base = {"type": "openai_chat_completion", "provider_type": "chat_completion", "enable": True, "key": ["sk-fake"],
                "api_base": f"http://127.0.0.1:{llm_port}/v1", "timeout": 30}
        cfg["provider"] = [{"id": "fake", **base, "model": "fake-model", "modalities": list(chat_modal)}]
        if vision_modal:
            cfg["provider"].append({"id": "fakevision", **base, "model": "fake-vision", "modalities": ["text", "image"]})
        cfg.setdefault("provider_settings", {})["default_provider_id"] = "fake"
        cfg["provider_settings"]["default_image_caption_provider_id"] = ""
        cfg["admins_id"] = [str(a) for a in admins]
        cfg["platform_settings"]["rate_limit"]["count"] = 1000
        cfg["platform_settings"]["unique_session"] = bool(unique_session)
        cfg.setdefault("dashboard", {})["port"] = self.dash_port
        cfg["dashboard"]["host"] = "127.0.0.1"
        cfg["dashboard"]["jwt_secret"] = SECRET
        if tweak:
            tweak(cfg)
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.cdir / f"{PNAME}_config.json").write_text(json.dumps(plugin_conf or {}, ensure_ascii=False), encoding="utf-8")
        self.env = dict(os.environ, ASTRBOT_ROOT=str(self.root), DASHBOARD_PORT=str(self.dash_port), PYTHONUNBUFFERED="1", ASTRBOT_DISABLE_METRICS="1")
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            self.env[k] = "http://127.0.0.1:9"  # 不连外网：AstrBot 自己要去拿的东西走一个没人听的代理；本机的假服务直连
        self.env["NO_PROXY"] = self.env["no_proxy"] = "127.0.0.1,localhost"

    def pdata_names(self):
        pd = self.root / "data" / "plugin_data"
        return sorted(p.name for p in pd.iterdir()) if pd.is_dir() else []

    def start(self):
        if self.pdata_before is None:
            self.pdata_before = set(self.pdata_names())
        if self.log is None:
            self.log = open(self.root / "astrbot_stdout.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen([ASTRBOT, "run"], cwd=self.root, env=self.env, stdout=self.log, stderr=subprocess.STDOUT)

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except Exception:  # noqa: BLE001
                self.proc.kill()
            self.proc = None

    def log_text(self):
        try:
            return (self.root / "astrbot_stdout.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def boots(self):
        """日志里本插件「已启用」几次（热重载、重启一次多一行）"""
        return self.log_text().count(f"{TAG} v")

    async def wait_boot(self, n_before, timeout=40):
        end = time.time() + W(timeout)
        while time.time() < end:
            if self.boots() > n_before:
                await asyncio.sleep(W(1.0))
                return True
            await asyncio.sleep(0.3)
        return False

    # ───── 面板接口 ─────
    async def get(self, name, params=None, raw=False):
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{self.api}/{name}", headers=self.hdr, params=params or None) as r:
                d = await r.json(content_type=None)
        if not str((params or {}).get("full") or ""):
            self.panel_json.append((name, json.dumps(d, ensure_ascii=False)))
        return d if raw else ((d or {}).get("data") or {})

    async def action(self, body):
        """POST action → 整个 JSON（{status, data / message}）"""
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{self.api}/action", headers=self.hdr, json=body) as r:
                d = await r.json(content_type=None)
        self.panel_json.append(("action", json.dumps(d, ensure_ascii=False)))
        return d or {}

    async def export(self, mode=""):
        async with aiohttp.ClientSession() as s:
            async with s.get(f"{self.api}/export", headers=self.hdr, params={"mode": mode} if mode else None) as r:
                raw = await r.read()
                st = r.status
        self.exports.append((mode or "each", raw))
        return st, raw

    async def state(self, st="", **kw):
        p = dict(kw)
        if st:
            p["state"] = st
        return await self.get("state", p)

    async def find(self, name, st=""):
        return next((x for x in (await self.state(st)).get("list", []) if x.get("name") == name), None)

    async def plugin_config(self):
        """本插件现在的配置（AstrBot 面板的插件配置接口，两版都有）"""
        async with aiohttp.ClientSession() as s:
            async with s.get(f"http://127.0.0.1:{self.dash_port}/api/v1/plugins/{PNAME}/config", headers=self.hdr) as r:
                d = await r.json(content_type=None)
        data = (d or {}).get("data") or {}
        return data.get("config") if isinstance(data.get("config"), dict) else data

    async def set_config(self, change):
        """改本插件的配置（{组: {键: 值}}，跟用户在面板上点「保存」一样）：AstrBot 存下来、热重载插件 → 重载完了没有"""
        cur = await self.plugin_config()
        new = json.loads(json.dumps(cur or {}))
        for g, kv in change.items():
            if isinstance(kv, dict):
                new.setdefault(g, {}).update(kv)
            else:
                new[g] = kv
        n0 = self.boots()
        async with aiohttp.ClientSession() as s:
            async with s.put(f"http://127.0.0.1:{self.dash_port}/api/v1/plugins/{PNAME}/config", headers=self.hdr, json={"config": new}) as r:
                d = await r.json(content_type=None)
        ok = str((d or {}).get("status") or "") == "ok"
        if not ok:
            print("  [配置没改成]", d, flush=True)
            return False
        return await self.wait_boot(n0)

    # ───── 指令 ─────
    async def command(self, qq, gid, uid, text, timeout=10.0, reply_to=None, private=False):
        """发一条「/表情包 …」指令 → (回了几条, 回复的字)；回复记进 cmd_replies"""
        t0 = time.time()
        if private:
            await qq.say_private(uid, text)
            rows = await qq.wait_reply(t0, uid=uid, timeout=timeout)
        else:
            await qq.say(gid, uid, text, reply_to=reply_to)
            rows = await qq.wait_reply(t0, gid=gid, timeout=timeout)
        txt = sent_text(rows)
        if txt:
            self.cmd_replies.append((text, txt))
        return rows, txt

    # ───── 收尾：本插件的 Traceback + 隐私守护（统一做法五.2 最后两条）─────
    def mine_tracebacks(self, text=None):
        text = self.log_text() if text is None else text
        out = []
        for chunk in text.split("Traceback (most recent call last):")[1:]:
            body = []
            for ln in chunk.splitlines()[1:]:
                if re.match(r"^\s*\[\d{1,4}[-:/]\d", ln):
                    break
                body.append(ln)
            tb = "\n".join(body)
            if PNAME in tb:
                out.append(tb[:1500])
        return out

    def leaks(self, text):
        s = str(text or "")
        out = [str(n) for n in self.test_nums if re.search(r"(?<!\d)" + str(n) + r"(?!\d)", s)]
        return out + [w for w in self.test_names if w and w in s]

    def num_leaks(self, text):
        s = str(text or "")
        return [str(n) for n in self.test_nums if re.search(r"(?<!\d)" + str(n) + r"(?!\d)", s)]

    def event_log_blocks(self):
        """4.30 的对话事件日志（data/*.db 的 conversation_events）里我们那段候选 → [(字, 有没有 _no_save)]；没有这张表 → None"""
        import sqlite3

        found, seen = [], False

        def walk(o):
            if isinstance(o, dict):
                t = o.get("text")
                if isinstance(t, str) and HEAD in t:
                    found.append((t, bool(o.get("_no_save"))))
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        for db in sorted((self.root / "data").glob("*.db")):
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                try:
                    rows = con.execute("select payload from conversation_events").fetchall()
                    seen = True
                finally:
                    con.close()
            except sqlite3.Error:
                continue
            for (payload,) in rows:
                try:
                    walk(json.loads(payload) if isinstance(payload, (str, bytes)) else payload)
                except ValueError:
                    continue
        return found if seen else None

    def privacy_guard(self):
        text = self.log_text()
        lines = [ln.split(TAG, 1)[1] for ln in text.splitlines() if TAG in ln]
        bad = [(ln[:160], self.leaks(ln)) for ln in lines if self.leaks(ln)]
        self.check(lines and not bad, f"隐私守护：本插件的日志行（{len(lines)} 行）里没有测试用的群号、QQ 号、名字、群名", bad[:5])
        if self.panel_json:
            pbad = [(n, self.leaks(j)) for n, j in self.panel_json if self.leaks(j)]
            self.check(not pbad, f"隐私守护：面板接口回的 JSON（{len(self.panel_json)} 次）里没有（带 full=1 的那次除外）", pbad[:3])
        if self.exports:
            ebad = []
            for mode, raw in self.exports:
                try:
                    z = zipfile.ZipFile(io.BytesIO(raw))
                    blob = " ".join(z.namelist()) + " " + " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".json"))
                except Exception as e:  # noqa: BLE001
                    blob = repr(e)
                if self.leaks(blob):
                    ebad.append((mode, self.leaks(blob)))
            self.check(not ebad, f"隐私守护：导出的 zip（{len(self.exports)} 份）里没有", ebad)
        if self.cmd_replies:
            cbad = [(c, self.leaks(t)) for c, t in self.cmd_replies if self.leaks(t)]
            self.check(not cbad, f"隐私守护：指令回复（{len(self.cmd_replies)} 条）里没有", cbad[:3])
        if IS430:
            blocks = self.event_log_blocks()
            if blocks:
                nb = [(t[:120], self.num_leaks(t)) for t, _ns in blocks if self.num_leaks(t)]
                self.check(not nb, f"隐私守护：4.30 的对话事件日志里我们那段候选（{len(blocks)} 段）没有群号、QQ 号", nb[:2])

    def plugin_data_guard(self):
        """插件市场规则（v0.2.1）：本插件只读写自己的 data/plugin_data/<插件名>/。跑完以后 plugin_data 下比 AstrBot 起来之前多出来的，
        只能是本插件自己的目录和测试装的小插件的目录（老的九个插件共用的 fatfish_common/ 也不建）"""
        now = self.pdata_names()
        new = [n for n in now if n not in (self.pdata_before or set()) and n != PNAME and n not in self.plugins]
        self.check(PNAME in now and not new and "fatfish_common" not in now,
                   f"plugin_data 下除了本插件自己的目录，没有被它建出来的别的目录或文件（AstrBot 起来之前就有的：{sorted(self.pdata_before or ())}）",
                   (now, new))

    def finish(self, guard=True):
        """最后三条固定（本插件的 Traceback、只写自己的数据目录、隐私守护）→ 汇总 → 退出码"""
        tb = self.mine_tracebacks()
        self.check(not tb, "日志里没有本插件的 Traceback", tb[:1])
        if self.pdata_before is not None:
            self.plugin_data_guard()
        if guard:
            self.privacy_guard()
        ok = sum(1 for c, _ in self.res if c)
        bad = [m for c, m in self.res if not c]
        print("\n" + "=" * 60)
        print(f"  {self.label}（AstrBot {AB_VER or '?'}）结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
        for m in bad:
            print("    -", m)
        print("=" * 60)
        return bad

    def cleanup(self, bad):
        if self.log is not None:
            try:
                self.log.close()
            except Exception:  # noqa: BLE001
                pass
        if KEEP or bad:
            print("AstrBot 目录留着：", self.root)
        else:
            shutil.rmtree(self.root, ignore_errors=True)


def run_main(coro_fn, label):
    """脚本入口：跑 coro_fn(run)，不管怎样都停 AstrBot、收尾、按结果退出"""

    async def _go():
        run = Run(label)
        bad = ["没跑完"]
        try:
            await coro_fn(run)
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            run.check(False, f"脚本自己出错了：{e!r}"[:300])
        finally:
            run.stop()
            bad = run.finish(guard=getattr(run, "guard_ready", True))
            run.cleanup(bad)
        return bad

    bad = asyncio.run(_go())
    sys.exit(1 if bad else 0)
