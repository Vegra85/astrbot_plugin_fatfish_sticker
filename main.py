# -*- coding: utf-8 -*-
"""
鱼力max · 表情包懂你（AstrBot 插件）

市面上的表情包插件都是人手动分文件夹、按分类名随机发：机器人不知道「这个群」拿这张图表达什么、什么时候发。
这个插件从群里真人怎么用学意思，发的时候挑对的：
  收：群里真人发的表情包（商城表情、sub_type 是表情包的图）记下来 —— 谁发的（只记哈希）、发之前在聊什么、
      发图的人说了什么、之后谁接了什么；QQ 压缩过的同一张按长相指纹（dHash）合并；截图 / 字太多 / 照片先用规则挡
  学：同一张被 ≥ N 个不同的真人用过 → 认一次（装了看图懂梗、它认过 → 直接用它的词条；不然调看图模型），每天有上限
  找：每轮按最近几句聊天（字符双字词 BM25）挑 3～5 张；冷却中的、这个群最近发得太多就不给
  给：这一轮的临时段里列候选 + 标记怎么写 + 你最近发过几张（只写事实，发不发模型自己定）
  发：「[表情包:编号]」→ 图；认不出的编号去掉；整条只剩标记 → 只发图

钩子（优先级写死，跟别的插件排好了）：
  群消息（sys.maxsize-30）       收：记一次、下载新见到的、够格的存图交给「认」（不拦消息）
  回话请求（-sys.maxsize+50）    给：候选列在临时段里。排在看图懂梗 / 活人感 / 法庭的防伪造（-sys.maxsize+100）后面：
                                 看图懂梗会把别的段落里的「[表情包：」当成用户手打的标记改掉
  模型回完（1000000）            标记 → 占位符。比表情包管理器（99999）早：它开了「过滤所有标签」会删掉方括号
  发送前（1000000）              占位符 → 图。在活人感 / 法庭 / 认 AI（sys.maxsize 附近）之后、表情包管理器（99999）之前
这个文件只注册钩子、读配置、存档；逻辑在 modules/（AstrBot 这一层）和 core/（不依赖 AstrBot）。
"""

import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star, StarTools

from .core import imgfeat
from .core.conf import Sub, as_list, num, truthy
from .core.lib import Library, Writer
from .modules.collect_mod import CollectMod
from .modules.learn_mod import LearnMod
from .modules.panel_mod import PanelMod
from .modules.serve_mod import ServeMod

PLUGIN_NAME = "astrbot_plugin_fatfish_sticker"
VERSION = "0.1.0"
TAG = "[表情包懂你]"
LISTEN_PRIORITY = sys.maxsize - 30
REQ_PRIORITY = -sys.maxsize + 50
RESP_PRIORITY = 1000000
DECO_PRIORITY = 1000000
RETRY_SEC = 300  # 排着等名额的，多久试一次
SAVE_DELAY = 5.0  # 库脏了满几秒才写一次盘（中间再怎么变也只写这一次；关的时候马上写）
MAX_FILES = 1000  # 最多存多少张原图（超了清掉最没用的那些的原图，记录留着；下次有人发时存回来，不用再认）


class FatfishSticker(Star):
    """鱼力max · 表情包懂你：从群里真人怎么用学表情包的意思，回话时挑对的那张"""

    def __init__(self, context: Context, config: AstrBotConfig = None):
        super().__init__(context)
        self.config = config if config is not None else {}
        self.version = VERSION
        try:
            self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        except Exception:
            self.data_dir = Path(os.getcwd()) / "data" / "plugin_data" / PLUGIN_NAME
        self.img_dir = self.data_dir / "stickers"
        self.thumb_dir = self.data_dir / "thumbs"
        self.tmp_dir = self.data_dir / "tmp"
        for d in (self.data_dir, self.img_dir, self.thumb_dir, self.tmp_dir):
            d.mkdir(parents=True, exist_ok=True)
        for old in self.tmp_dir.glob("*"):  # 上次没删掉的临时图
            try:
                old.unlink()
            except OSError:
                pass
        self.file = self.data_dir / "library.json"
        self._writer = Writer(self.file)  # 后台写和关的时候那次写别撞上、旧的别盖掉新的
        self.lib = Library()
        self._configure_lib()
        try:
            self.lib.load(json.loads(self.file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.warning(f"{TAG} 读存档失败（从空的开始；旧文件留着没动）：{e!r}"[:200])
            try:
                self.file.replace(self.file.with_suffix(f".bad{int(time.time())}"))
            except OSError:
                pass
        self.collect = CollectMod(self)
        self.learn = LearnMod(self)
        self.serve = ServeMod(self)
        self.panel = PanelMod(self)
        self._tasks = set()
        self._warned = {}
        self._writing = False
        self._loop_task = None
        self._closed = False
        self._register_web()

    async def initialize(self):
        self._ensure_loop()
        c = self.lib.counts()
        logger.info(
            f"{TAG} v{VERSION} 已启用" + ("" if self.on() else "（总开关关着）")
            + f"：库里能发的 {c['ok']} 张、一共跟踪 {c['total']} 张；{self.lib.min_people} 个人用过才认、每天最多认 {self.lib.daily} 张"
        )

    # ───────── 配置 ─────────
    def sub(self, name):
        return Sub(self.config, name)

    def num(self, group, key, default, lo=None, hi=None):
        return num(self.sub(group).get(key, default), default, lo, hi)

    def flag(self, group, key, default=True):
        return truthy(self.sub(group).get(key), default)

    def conf_list(self, group, key):
        return as_list(self.sub(group).get(key))

    def on(self):
        return self.flag("basic", "enabled", True)

    def group_on(self, gid):
        gs = self.conf_list("basic", "groups")
        return not gs or str(gid) in gs

    def _configure_lib(self):
        self.lib.configure(
            self.num("collect", "min_people", 2, 1, 50),
            self.num("learn", "daily", 10, 0, 500),
        )

    # ───────── 文件 ─────────
    def file_path(self, e):
        if not e or not e.get("file"):
            return None
        return self.img_dir / Path(str(e["file"])).name

    def thumb_path(self, e):
        return self.thumb_dir / f"{e['id']}.jpg" if e else None

    def has_file(self, e):
        p = self.file_path(e)
        return bool(p and p.is_file())

    def _store_files(self, eid, data):
        """（在线程里跑）确认是图片 → 存原图 + 面板用的缩略图（Pillow）→ 文件名；不是图片 → \"\""""
        if not imgfeat.is_image(data):
            return ""
        name = f"{eid}{imgfeat.ext_of(data) or '.jpg'}"
        (self.img_dir / name).write_bytes(data)
        th = imgfeat.thumb_jpeg(data)
        if th:
            (self.thumb_dir / f"{eid}.jpg").write_bytes(th)
        return name

    async def store(self, eid, data):
        """原图存进插件数据目录 → 存好了 True；不是图片 / 存不了 → False"""
        try:
            name = await asyncio.to_thread(self._store_files, eid, data)
        except Exception as e:
            self.warn_once("store", f"存图失败：{e!r}"[:200], 300)
            return False
        if name:
            self.lib.set_file(eid, name)
            self.save()
        return bool(name)

    def drop_files(self, eid):
        e = self.lib.get(eid)
        for p in (self.file_path(e), self.thumb_path(e)):
            try:
                if p is not None:
                    p.unlink()
            except OSError:
                pass
        self.lib.set_file(eid, "")

    # ───────── 别的插件（duck typing：没装 / 没开 → None）─────────
    def peer(self, name):
        try:
            md = self.context.get_registered_star(name)
        except Exception:
            return None
        if md is None or getattr(md, "activated", True) is False:
            return None
        return getattr(md, "star_cls", None)

    # ───────── 存档 / 后台 ─────────
    def save(self):
        """记一笔「库变了」。不在这里写盘：收消息、给候选、发图的时候同步写一整份（几 MB）会卡住事件循环；
        后台看到脏了满 5 秒才写一次（关的时候马上写）"""
        self.lib.mark()

    async def _flush(self):
        """写一次盘：分块编码（块和块之间让出事件循环）→ 线程里写"""
        if self._writing:
            return
        self._writing = True
        self.lib.saved()  # 编码、写盘这段时间里又变了的，下一次再写
        seq = self._writer.ticket()
        try:
            parts = []
            for piece in self.lib.dump_pieces():
                parts.append(piece)
                await asyncio.sleep(0)
            await asyncio.to_thread(self._writer.write, "".join(parts), seq)
        except Exception as e:
            self.lib.mark()
            self.warn_once("save", f"存档失败（过一会儿再试）：{e!r}"[:200], 300)
        finally:
            self._writing = False

    def warn_once(self, key, text, every=600):
        now = time.time()
        if now - self._warned.get(key, 0) > every:
            self._warned[key] = now
            logger.warning(f"{TAG} {text}")

    def spawn(self, coro):
        self._ensure_loop()
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._done)
        return t

    def _done(self, t):
        self._tasks.discard(t)
        if not t.cancelled() and t.exception() is not None:
            self.warn_once("task", f"后台任务出错：{t.exception()!r}"[:200], 300)

    def _ensure_loop(self):
        if self._closed:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = loop.create_task(self._loop())

    def trim_files(self, keep=MAX_FILES):
        """原图太多了：清掉最没用的那些（禁用了的先、发得少、用的人少、最久没见），记录留着"""
        gone = self.lib.stale_files(keep)
        for eid in gone:
            self.drop_files(eid)
        if gone:
            logger.info(f"{TAG} 存的原图超过 {keep} 张：清掉了最少用的 {len(gone)} 张的原图（记录留着，下次有人发时存回来）")
        return len(gone)

    async def _loop(self):
        last_retry = 0.0
        while not self._closed:
            await asyncio.sleep(1)
            try:
                self._configure_lib()
                if self.lib.save_due(SAVE_DELAY):
                    await self._flush()
                if self.on() and time.time() - last_retry >= RETRY_SEC:
                    last_retry = time.time()
                    self.learn.retry()
                    self.trim_files()
            except Exception as e:
                self.warn_once("loop", f"后台出错：{e!r}"[:200], 600)

    async def terminate(self):
        self._closed = True
        for t in list(self._tasks):
            t.cancel()
        if self._loop_task:
            self._loop_task.cancel()
        try:  # 关的时候：剩下没写的马上写（不管脏了几秒）
            self._writer.write("".join(self.lib.dump_pieces()), self._writer.ticket())
            self.lib.saved()
        except Exception as e:
            logger.warning(f"{TAG} 关的时候存档失败：{e!r}"[:200])

    # ───────── 钩子（每个都兜住：出错只记日志，不让异常冒到 AstrBot 主流程）─────────
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE, priority=LISTEN_PRIORITY)
    async def on_group(self, event: AstrMessageEvent):
        try:
            self._configure_lib()
            await self.collect.on_group(event)
        except Exception as e:
            self.warn_once("collect", f"收表情包出错（这条不收，不影响别的）：{e!r}"[:200], 60)

    @filter.on_llm_request(priority=REQ_PRIORITY)
    async def on_llm_req(self, event: AstrMessageEvent, req: ProviderRequest):
        try:
            self.serve.on_req(event, req)
        except Exception as e:
            self.warn_once("req", f"挑候选出错（这一轮不给）：{e!r}"[:200], 60)

    @filter.on_llm_response(priority=RESP_PRIORITY)
    async def on_llm_resp(self, event: AstrMessageEvent, resp: LLMResponse):
        try:
            self.serve.on_resp(event, resp)
        except Exception as e:
            self.warn_once("resp", f"认标记出错（发送前再试一次）：{e!r}"[:200], 60)

    @filter.on_decorating_result(priority=DECO_PRIORITY)
    async def on_decorate(self, event: AstrMessageEvent):
        try:
            self.serve.on_deco(event)
        except Exception as e:
            self.warn_once("deco", f"换图出错（这一轮不发表情包）：{e!r}"[:200], 60)

    # ───────── 指令 ─────────
    @filter.command_group("表情包")
    def sticker_cmd(self):
        """表情包懂你：统计 | 禁 <编号> | 解禁 <编号>"""
        pass

    @sticker_cmd.command("统计")
    async def cmd_stats(self, event: AstrMessageEvent):
        """库里有多少能发的、今天认了几张、机器人发了几张"""
        try:
            text = self.panel.stats_text()
        except Exception as e:
            text = f"（系统提示）表情包懂你：读统计出错了（{type(e).__name__}）"
        yield event.plain_result(text)

    @filter.permission_type(filter.PermissionType.ADMIN)
    @sticker_cmd.command("禁")
    async def cmd_ban(self, event: AstrMessageEvent, no: str = ""):
        """禁用一张（以后不给模型看、不发）：/表情包 禁 <编号>（编号在面板和「/表情包 统计」里看）"""
        yield event.plain_result(self._ban_text(no, True, event))

    @filter.permission_type(filter.PermissionType.ADMIN)
    @sticker_cmd.command("解禁")
    async def cmd_unban(self, event: AstrMessageEvent, no: str = ""):
        """解禁：/表情包 解禁 <编号>"""
        yield event.plain_result(self._ban_text(no, False, event))

    def _ban_text(self, no, on, event):
        eid = self.lib.by_no(no)
        if not eid:
            return f"（系统提示）没有编号 {str(no)[:8] or '（没写）'} 这一张。用法：/表情包 {'禁' if on else '解禁'} <编号>"
        e = self.lib.get(eid)
        self.lib.ban(eid, on, event.get_sender_name() or str(event.get_sender_id()))
        self.save()
        name = (e.get("learned") or {}).get("name") or e.get("mface") or ""
        return f"（系统提示）#{e.get('no')}「{name}」" + ("禁用了：以后不给模型看、不发。" if on else "解禁了。")

    # ───────── 面板（AstrBot WebUI → 插件 → 打开页面）─────────
    def _register_web(self):
        try:
            if importlib.util.find_spec("astrbot.api.web") is None:  # 4.29 以后才有：老版本就不开面板
                return
        except Exception:
            return
        self.context.register_web_api(f"/{PLUGIN_NAME}/state", self.panel.web_state, ["GET"], "表情包懂你：状态")
        self.context.register_web_api(f"/{PLUGIN_NAME}/action", self.panel.web_action, ["POST"], "表情包懂你：禁用 / 解禁 / 重新认")
        self.context.register_web_api(f"/{PLUGIN_NAME}/export", self.panel.web_export, ["GET"], "表情包懂你：导出成表情包管理器的包")
