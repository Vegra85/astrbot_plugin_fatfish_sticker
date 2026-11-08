# -*- coding: utf-8 -*-
"""认：够格的那张认一次（名字 / 字 / 画面 / 梗 / 意思 / 一般什么时候发 / 收不收 / 把握）

1. 装了「鱼力max · 看图懂梗」、它的表情包词典里已经认过这张 → 直接拿它的词条（不花钱、不扣名额）；
2. 没有 → 自己调看图模型认（提示照看图懂梗的深度认：帧号水印不算字、「画的是机器人自己」要对上两样特征，
   带上群里真人用它时前后在说什么）。每天认几张有上限（按北京时间分天）；名额用完的排着，第二天接着认。
认完过第二道不收的规矩（看图模型说不收、有坑、写着截图 / 照片这类词、字太多）：不收的图删掉，只留结论。
"""

import asyncio
import io
import os
import time

from astrbot.api import logger

from ..core import entry as E
from ..core.lib import day_of
from ..core.rules import judge_entry

try:
    from astrbot.core.utils.media_utils import prepare_model_image
except Exception:  # 老版本 / 以后挪了地方：自己转一张 PNG（动图只给第一帧）
    prepare_model_image = None

TAG = "[表情包懂你]"
SEEMEME = "astrbot_plugin_fatfish_seememe"
TIMEOUT = 60.0  # 认一张最多等多久


def _first_frame_png(path, out, size=1024):
    """（在线程里跑）第一帧转成 PNG（AstrBot 准备不了图时的退路）"""
    from PIL import Image

    with Image.open(path) as im:
        im.seek(0)
        rgb = im.convert("RGB")
    rgb.thumbnail((size, size))
    buf = io.BytesIO()
    rgb.save(buf, "PNG")
    out.write_bytes(buf.getvalue())


class LearnMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.busy = set()
        self._sem = None  # 一次只认一张（别一下子并发好几个看图请求）
        self.last_umo = ""

    def kick(self, eid, umo="", admin=False):
        if umo:
            self.last_umo = umo
        if eid in self.busy:
            return
        self.host.spawn(self.learn(eid, admin=admin))

    def retry(self):
        """排着的（名额用完、看图模型没配、出过错的）：有名额了接着认，一次最多 3 张"""
        if self.lib.quota_left() <= 0:
            return 0
        n = 0
        for eid, e in list(self.lib.items.items()):
            if n >= 3:
                break
            if e.get("want") and int(e.get("fails") or 0) < 5 and self.lib.due(eid) and self.host.has_file(e) and eid not in self.busy:
                self.kick(eid)
                n += 1
        return n

    # ───────── 看图懂梗的词典（duck typing）─────────
    def from_seememe(self, e):
        """它装了、开着、词典里认过这张（把握够）→ 我们格式的词条；不然 None。
        凭据跟它一样：「f:」+ QQ 文件名 / 商城表情 id，「m:」+ 内容 md5"""
        star = self.host.peer(SEEMEME)
        sd = getattr(star, "stickers", None)
        get = getattr(sd, "get", None)
        if not callable(get):
            return None
        ok = getattr(sd, "usable", None)
        for k in e.get("keys") or []:
            try:
                x = get(k)
                if not isinstance(x, dict) or not isinstance(x.get("deep"), dict):
                    continue
                if callable(ok) and not ok(x):
                    continue
                ent = E.from_seememe(x["deep"])
                if ent:
                    return ent
            except Exception:
                continue
        return None

    # ───────── 看图模型 ─────────
    @staticmethod
    def _supports_image(prov):
        m = (getattr(prov, "provider_config", None) or {}).get("modalities", None)
        return m == [] or (isinstance(m, list) and "image" in m)

    async def vision_pid(self, umo=None):
        """配置里选的 → 对话模型能看图就用它 → AstrBot 的「图片转述模型」→ 都没有 None"""
        pid = str(self.host.sub("learn").get("vision_provider_id") or "").strip()
        if pid:
            return pid
        try:
            prov = await self.host.context.get_using_provider_async(umo or None)
        except Exception:
            prov = None
        if prov is not None and self._supports_image(prov):
            try:
                return prov.meta().id
            except Exception:
                pass
        try:
            cap = (self.host.context.get_config(umo=umo or None).get("provider_settings") or {}).get(
                "default_image_caption_provider_id"
            )
        except Exception:
            cap = ""
        return cap or None

    async def _prepare(self, path):
        """→ (给看图模型的那张, 是不是动图拼帧, 用完要删的)；动图交给 AstrBot 抽帧拼成一张"""
        if prepare_model_image is not None:
            try:
                got = await prepare_model_image(str(path), max_size=1024, output_dir=self.host.tmp_dir)
                if got:
                    p, montage, cleanup, _orig = got
                    return p, bool(montage), ([p] if cleanup and p != str(path) else [])
            except Exception as e:
                self.host.warn_once("prep", f"AstrBot 准备图片失败，改成自己转：{e!r}"[:200], 600)
        out = self.host.tmp_dir / f"learn_{int(time.time() * 1000)}.png"
        try:
            await asyncio.to_thread(_first_frame_png, path, out)  # Pillow 放线程，别卡事件循环
            return str(out), False, [str(out)]  # 只给了第一帧：不算动图拼帧
        except Exception:
            return None, False, []

    async def learn(self, eid, admin=False):
        """认一张 → 一句结果（面板「重新认」显示用）"""
        if eid in self.busy:
            return "正在认"
        self.busy.add(eid)
        try:
            return await self._learn(eid, admin)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            self.lib.fail(eid)
            self.host.warn_once("timeout", f"认表情包超时（{int(TIMEOUT)} 秒），过一会儿再试")
            return "看图超时"
        except Exception as ex:
            self.lib.fail(eid)
            self.host.warn_once("learn", f"认表情包出错（过一会儿再试）：{ex!r}"[:200], 300)
            return "出错了（看日志）"
        finally:
            self.busy.discard(eid)
            self.host.save()

    async def _learn(self, eid, admin):
        e = self.lib.get(eid)
        if not e or not self.lib.due(eid):
            return "不用认"
        if self.host.flag("learn", "use_seememe", True):
            ent = self.from_seememe(e)
            if ent:
                return self._done(eid, ent, "seememe")
        if not admin and self.lib.quota_left() <= 0:
            e["want"] = True
            self.lib.mark()
            self.host.warn_once(
                "quota" + day_of(time.time()),
                f"今天认表情包的名额用完了（每天 {self.lib.daily} 张），够格的先排着，明天接着认（配置 → 认 → 每天最多认几张）",
                86400,
            )
            return "今天的名额用完了"
        pid = await self.vision_pid(self.last_umo)
        if not pid:
            e["want"] = True
            self.lib.mark()
            self.host.warn_once(
                "nopid",
                "没有能看图的模型，认不了表情包：去插件配置「认 → 看图用哪个模型」选一个，"
                "或者在 AstrBot 的模型设置里给对话模型的「模型能力」勾上「图像」",
                3600,
            )
            return "没有能看图的模型"
        path = self.host.file_path(e)
        if not path or not path.is_file():
            self.lib.set_file(eid, "")
            return "图没了（下次有人发的时候再存）"
        if self._sem is None:
            self._sem = asyncio.Semaphore(1)
        async with self._sem:
            img, anim, junk = await self._prepare(path)
            if not img:
                self.lib.fail(eid)
                return "图准备不了"
            try:
                self.lib.charge()
                prompt = E.learn_prompt(
                    self.host.collect.bot_names(),
                    str(self.host.sub("learn").get("bot_look") or "").strip()[:120],
                    self.lib.usage_lines(eid),
                    e.get("mface") or "",
                    anim,
                )
                resp = await asyncio.wait_for(
                    self.host.context.llm_generate(chat_provider_id=pid, prompt=prompt, image_urls=[img]),
                    TIMEOUT,
                )
            finally:
                for j in junk:
                    try:
                        os.remove(j)
                    except OSError:
                        pass
        raw = getattr(resp, "completion_text", "") or ""
        ent = E.parse_entry(raw)
        if not ent:
            self.lib.fail(eid)
            self.host.warn_once("parse", f"看图模型的回复拆不出词条（这张过一会儿再认）：{raw[:80]!r}", 600)
            return "看图模型的回复拆不出来"
        return self._done(eid, ent, "model", pid)

    def _done(self, eid, ent, src, model=""):
        why = judge_entry(ent)
        self.lib.set_learned(eid, ent, src, model=model)
        e = self.lib.get(eid) or {}
        tag = f"#{e.get('no') or '-'}「{ent.get('name') or ent.get('meaning') or eid}」"
        if why:
            self.lib.reject(eid, why, "认图结果")
            self.host.drop_files(eid)  # 不收的图不留（截图、照片里可能有别人的隐私）
            logger.info(f"{TAG} {tag} {why}：不收")
            return "不收：" + why
        if not E.usable(ent):
            logger.info(f"{TAG} {tag} 认了，但把握不够（{ent.get('conf')}），先不拿来发")
            return f"认了，把握不够（{ent.get('conf')}）"
        how = "用了看图懂梗词典里的" if src == "seememe" else f"看图模型 {model}"
        logger.info(f"{TAG} 认好了 {tag}：{(ent.get('meaning') or '')[:30]}（{how}，把握 {ent.get('conf')}）")
        return "认好了"
