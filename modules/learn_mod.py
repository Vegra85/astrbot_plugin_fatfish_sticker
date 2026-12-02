# -*- coding: utf-8 -*-
"""认：够格的那张认一次（名字 / 字 / 画面 / 梗 / 意思 / 一般什么时候发 / 收不收 / 把握）

1. 装了「鱼力max · 看图懂梗」、它已经认过这张 → 直接拿它的词条（不花钱、不扣名额；v0.3.0 起走它的公开方法 sticker_entry）；
2. 没有 → 自己调看图模型认（提示照看图懂梗的深度认：帧号水印不算字、「画的是机器人自己」要对上两样特征，
   带上群里真人用它时前后在说什么）。
认完过第二道不收的规矩（看图模型说不收、有坑、写着截图 / 照片这类词、字太多）：不收的图删掉，只留结论。
「认图时带上群友原话」（learn.send_usage）关掉：只发图，不带群友发它时前后说的话（在意隐私的选这一档，比每天认 0 张细）。

花钱可控（统一做法一.3、sticker-12）—— 只有「认」花钱，每次都过花费账本（host.ledger，存在 state.json 里，重启不丢）：
- 两个用途：learn = 自动认（够格了自己认、排着的接着认；以后的「/表情包 收」、批量重认也算这一路），
  每天最多 learn.daily 次（填 0 = 不调，只用看图懂梗认过的），每小时最多「每日上限的四分之一、至少 5 次」（只数真调成了的）；
  learn_manual = 面板上单张点「重新认」（管理员亲手点的）：不受 learn.daily 的张数限制，每天最多 MANUAL_DAILY 次兜底
  （退到对话模型时 CHAT_DAILY 次）；learn.daily 填 0 = 这一路也不调（「填 0 = 不调看图模型」对面板一样算数，统一做法一.3 的开关）。
  两路都照旧扣库里当天的名额（lib.charge），所以手动点过的也会让自动认少认几张。「今天」按 AstrBot 设置的时区。
- 先占名额再调：拿到锁以后「查名额 → 占账本 → 扣库里的名额」是一段同步代码（中间没有 await），几张同时够格也不会超。
- 失败不扣：超时、出错、模型回了 role=err、图准备不了 → 库里的名额、账本的次数、每小时窗口里那一格都退回去（账本照记一次失败，
  不按提示估 token）；模型回了、只是拆不出词条 → 照扣（钱已经花了）。
- 熔断：调看图模型连续失败 BREAK_FAILS 次 → BREAK_SEC 秒内自动认不再调（够格的标「排着」、不加失败次数）；同一张图最多算
  STREAK_PER_IMAGE 次（一张被提供商拒收的图自己攒不满，熔断只在好几张都没成时才开）。熔断状态存进 state.json，重启不丢。
  过了时间再失败一次就接着熔断（不用再攒 5 次）；成功一次就清零。面板上手点的「重新认」不看熔断（管理员亲手点的，点成了顺带解除熔断）。
- 一张图今天认失败（hard）够 FAIL_MAX 次：自动认（群友再发、后台 retry、「/表情包 收」）今天都不再调它；隔天清零，面板上能点「重新认」。
- 看图模型的顺序（fishkit.pick_provider，默认先用便宜的）：插件配置（选的 ID 不存在了就往下走）→ AstrBot 的「图片转述模型」
  → 能看图的对话模型（往往最贵：这一路自动认每天最多 CHAT_DAILY 张，日志每天说一次）→ 都没有：认不了（日志会说）。
fishkit 的 guarded_llm 失败照扣、没有熔断（fishkit 1.1.1），所以这里直接用 ledger.reserve / record / refund 包了一层。

失败分两种（sticker-13）：超时、429、5xx、连不上（fail_kind = temp）过一会儿多半就好 —— 不加这张的失败次数（fails），
只退名额、记熔断；拆不出词条、图准备不了、别的说不清的错（hard）才 fails +1。fails 按天算（隔天清零），到 FAIL_MAX 后台不再挑它
（真人再发这张时照样会认）。
重新认（面板点的，lib.redo 先把旧结论存进 prev）：这一次没认出新结论（超时、出错、拆不出、没名额、没模型、熔断、图没了……）
→ lib.restore 把旧词条 / 不收放回去（能发的照旧能发），重新认照样排着；认成了才替换。
「收不收」：认图提示里写明了血腥暴力恐怖、广告引流、赌博、辱骂歧视（sticker-14）；群主还能在 learn.extra_rules 里加（只给看图模型看）。

先审后发（sticker-C5，批次 7；learn.review：off 不审（默认）/ unsure 拿不准的先审 / all 全部先审）：
- 认好了、过了第二道过滤、把握够发的，按这一档定要不要先进待审（lib.set_pending：不进索引、不发，state_of = pending）。
  「拿不准」= 把握低于 UNSURE_CONF，或者「跟你」不为空（画的可能是机器人自己），或者名字 / 画面 / 梗 / 意思里写着真人、人物这类词。
  看图懂梗复用的词条也一样走审核；导入的、AstrBot 管理员「/表情包 收」进来的（亲手挑的）不审；群主 / 群管理员收的照档位审。
- 待审积到 PENDING_MAX 张：自动认先不认新的（省钱；够格的排着，审掉一些再接着认）；面板上点「重新认」、AstrBot 管理员「/表情包 收」的不受影响。
- 「/表情包 待审」私聊里列最多 PENDING_SHOW 张（#编号「名字」意思）、群里只回几张（明细不在群里列）；「/表情包 通过 / 不收 <编号>」：
  先只给 AstrBot 管理员。审了不收的原图先挪进回收站（host.trash_files，TRASH_SEC 内面板点「重新认」能找回来），之后自动删。
  review 关着时不会出现待审（老行为不变）；从开改成关，已经在待审里的照旧等审（不自动放行）。

面板管理（sticker-09，批次 9）：
- 管理员在面板上改过的那几项（learned["manual"]：名字 / 图上的字 / 意思 / 一般用来）：重新认、看图懂梗复用得到新词条时
  照旧用人写的（_done 里 lib.keep_manual；把握至少 lib.MANUAL_CONF）；第二道不收的规矩只看没被人改过的那几项；改过的不进待审。
- 面板「把握不够的批量重认」（panel_mod 的 redo_weak）：只是给那几张标 force / want（lib.queue_redo），由 retry / 有人再发时
  走自动认这一路（admin=False：learn 用途，受 learn.daily、每小时上限、熔断、对话模型降上限约束），一次最多排今天还能认的那么多张。
"""

import asyncio
import io
import os
import re
import time

from astrbot.api import logger

from .. import fishkit as fk
from ..core import entry as E
from ..core.rules import judge_entry

try:
    from astrbot.core.utils.media_utils import prepare_model_image
except Exception:  # 老版本 / 以后挪了地方：自己转一张 PNG（动图只给第一帧）
    prepare_model_image = None

TAG = "[表情包懂你]"
SEEMEME = "astrbot_plugin_fatfish_seememe"
TIMEOUT = 60.0  # 认一张最多等多久
FEATURE = "learn"  # 账本里的用途：自动认
FEATURE_MANUAL = "learn_manual"  # 账本里的用途：面板上单张点「重新认」
NAMES = {FEATURE: "认图", FEATURE_MANUAL: "面板重新认"}
MANUAL_DAILY = 50  # 面板「重新认」每天最多几次（兜底：管理员亲手点的不受 learn.daily 的张数限制；learn.daily 填 0 = 这一路也不调）
CHAT_DAILY = 5  # 退到对话模型认图时，自动认每天最多几张（learn.daily 更小就按它）；面板「重新认」那一路也降到这么多
MANUAL_OFF = "「每天最多认几张（调看图模型的）」填的 0：不调看图模型认图（面板上的「重新认」也不调；要认先把这一项调大"  # + 去哪改（manual_off）
BREAK_FAILS = 5  # 连续失败几次熔断
BREAK_SEC = 600  # 熔断多久（秒）
STREAK_PER_IMAGE = 2  # 同一张图连续失败最多算几次进「连续失败」（一张被提供商拒收的图自己卡不住所有图的自动认）
STREAK_IDS = 12  # 「连续失败」里最多记几张图（state.json 里只存库里的 id）
RETRY_MAX = 3  # 排着的一次最多接着认几张（还要不超过今天还能认的）
FAIL_MAX = 5  # 一张认失败几次以后不再自动接着认（面板上能点「重新认」）
PICK_TTL = 60.0  # 面板显示「看图模型」时，多久重新选一次（配置里的 ID 不存在时，每选一次 AstrBot 都会打一行警告）
REVIEW_MODES = ("off", "unsure", "all")  # learn.review（批次 7）：不审 / 拿不准的先审 / 全部先审
REVIEW_ALIAS = {"不审": "off", "拿不准的先审": "unsure", "全部先审": "all"}
UNSURE_CONF = 70  # 「拿不准」：把握低于这个
PENDING_MAX = 50  # 待审积到这么多张：先不认新的
PENDING_SHOW = 10  # 「/表情包 待审」最多列几张
_PEOPLE = re.compile(r"真人|人物|明星|网红|主播|博主|艺人|模特")  # 看图模型写了这些：拿不准（可能是真人的图）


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


def hourly_of(cap):
    """每小时最多调几次：每日上限的四分之一、至少 5 次（跟 fishkit 的默认一样）；每日上限 0 → 0（不调）"""
    cap = int(cap or 0)
    return max(5, cap // 4) if cap > 0 else 0


# 暂时失败（过一会儿多半就好）：HTTP 429 / 408 / 5xx、超时、限流、连不上、服务过载
_TEMP_CODE = re.compile(r"(?<!\d)(429|408|500|502|503|504|529)(?!\d)")  # 只认这几个（别把「512 像素」当成 5xx）
_TEMP_WORDS = re.compile(
    r"rate.?limit|too many requests|timed? ?out|timeout|overload|temporar|unavailable|bad gateway|gateway time|"
    r"server error|connection (?:error|reset|refused|aborted)|cannot connect|connect(?:ion)? ?error|限流|超时|频繁|繁忙|过载",
    re.I,
)
_TEMP_TYPES = ("Timeout", "RateLimit", "Connection", "Connect", "ServiceUnavailable", "InternalServer", "Overloaded", "ServerError")


def _status_of(ex):
    """异常里带的 HTTP 状态码（openai / httpx / aiohttp 各有各的写法）；没有 → 0"""
    for obj in (ex, getattr(ex, "response", None)):
        for name in ("status_code", "status", "code", "http_status"):
            try:
                v = getattr(obj, name, None)
                if v is not None and str(v).isdigit():
                    return int(v)
            except Exception:
                continue
    return 0


def fail_kind(ex=None, text=""):
    """调看图模型没成 → "temp"（超时、429、5xx、连不上：过一会儿多半就好，不加这张的失败次数）
    / "hard"（别的：4xx、图片格式不认、说不清的错 —— 多半跟这张图有关，加一次，免得一直拿它重试）。
    先看类型（超时 / 连不上的异常）和状态码；没有再看报错文字里有没有 429、5xx、timeout 这些（AstrBot 自己也是看 \"429\" in str(e)）"""
    if isinstance(ex, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return "temp"
    code = _status_of(ex) if ex is not None else 0
    if code == 429 or code == 408 or 500 <= code <= 599:
        return "temp"
    if 400 <= code <= 499:
        return "hard"
    name = type(ex).__name__ if ex is not None else ""
    if any(w in name for w in _TEMP_TYPES):
        return "temp"
    s = (str(ex) if ex is not None else "") + " " + str(text or "")
    if _TEMP_CODE.search(s) or _TEMP_WORDS.search(s):
        return "temp"
    return "hard"


class LearnMod:
    def __init__(self, host):
        self.host = host
        self.lib = host.lib
        self.busy = set()
        self._sem = None  # 一次只认一张（别一下子并发好几个看图请求）
        self.last_umo = ""
        self.picked = {}  # 上一次选出来的看图模型 {"id", "how", "chat_model", "ok", "missing", "t"}（面板、体检看）
        st = self._st()
        # 「open」→ 熔断到几点。读的时候不按现在清（now=0），过期的在查的时候丢：单测换了钟也对得上
        self.brk = fk.Expiring(st.get("breaker"), now=0.0)
        try:
            self.streak = max(0, int(st.get("streak") or 0))  # 连续失败了几次（每张图最多算 STREAK_PER_IMAGE 次）
        except (TypeError, ValueError):
            self.streak = 0
        sb = st.get("streak_by")  # 这一串连续失败里每张图各算了几次（库里的 id → 次数）
        self.streak_by = {str(k): int(v) for k, v in sb.items() if str(v).isdigit()} if isinstance(sb, dict) else {}

    # ───────── 小工具 ─────────
    def now(self):
        return self.lib.now()  # 跟库用同一个钟（单测换 lib.clock 就能拨时间）

    @property
    def ledger(self):
        return self.host.ledger

    def _st(self):
        """state.json 里「认」这一节：{"breaker": 熔断（Expiring）, "streak": 连续失败几次}"""
        data = self.host.state.data
        st = data.get("learn")
        if not isinstance(st, dict):
            st = data["learn"] = {}
        return st

    def _persist(self):
        st = self._st()
        st["breaker"] = self.brk.dump()
        st["streak"] = int(min(self.streak, 999))
        if self.streak_by:
            st["streak_by"] = dict(list(self.streak_by.items())[-STREAK_IDS:])
        else:
            st.pop("streak_by", None)
        self.host.state.mark()

    def hm(self, ts):
        try:
            return self.host.clock.hm(ts)
        except Exception:
            return time.strftime("%H:%M", time.localtime(ts))

    @staticmethod
    def _scope():
        """账本的 scope：留空（全局记）。认图是跨群的（一张图只认一次，算到哪个群头上都不对）；而且 CostLedger 的
        「每小时上限」按 scope 分窗口，带上群就成了每个群各算一份。真要按群记时用 masker.key（12 个字母，没有群号）"""
        return ""

    def _want(self, e):
        """先排着（有名额 / 熔断过了 / 配好模型以后接着认），不加失败次数"""
        if e is not None:
            e["want"] = True
            self.lib.mark()

    # ───────── 先审后发（sticker-C5）─────────
    def review_mode(self):
        """learn.review → off / unsure / all（也认中文标签）；没填、认不出 → off（跟以前一样）"""
        v = str(self.host.sub("learn").get("review", "off") or "").strip()
        v = REVIEW_ALIAS.get(v, v.lower())
        return v if v in REVIEW_MODES else "off"

    def review_why(self, e, ent):
        """这张认好了、要不要先进待审 → 原因；直接能发 → ''。导入的、AstrBot 管理员「/表情包 收」的不审（亲手挑的）；
        群主 / 群管理员收的照「认好的图先审再发」那一档走（审核是 AstrBot 管理员设的全局闸门，群主只管本群：统一做法一.8）。
        管理员在面板上改过词条的（批次 9：learned["manual"]）也不审 —— 他已经看过这张了"""
        mode = self.review_mode()
        e = e or {}
        if mode == "off" or self.lib.taken_by_admin(e) or e.get("imported") or self.lib.manual_fields(ent):
            return ""
        if mode == "all":
            return "全部先审"
        try:
            conf = int(ent.get("conf") or 0)
        except (TypeError, ValueError):
            conf = 0
        if conf < UNSURE_CONF:
            return f"把握 {conf}，不到 {UNSURE_CONF}"
        if str(ent.get("you") or "").strip():
            return "画的可能是机器人自己"
        blob = " ".join(str(ent.get(k) or "") for k in ("name", "scene", "meme", "meaning"))
        m = _PEOPLE.search(blob)
        if m:
            return f"看图模型写了「{m.group(0)}」"
        return ""

    def manual_off(self):
        """「每天最多认几张」填的 0 时面板「重新认」那句：带上去哪改（fishkit 的位置表；面板「体检明细」里也能直接改）"""
        where = self.host.where("plugin:learn.daily")
        return MANUAL_OFF + (f"：{where}；面板最上面「体检明细」里也能直接改）" if where else "）")

    def _admin_only(self, event):
        """待审 / 通过 / 不收：先只给 AstrBot 管理员 → 不行的话一句回执；行 → ''"""
        if fk.is_astrbot_admin(event, self.host.context):
            return ""
        return "（系统提示）待审、通过、不收先只给 AstrBot 管理员用（面板「表情包库」→「待审」里也能审）。"

    async def pending_cmd(self, event):
        """「/表情包 待审」→ 私聊：最多 PENDING_SHOW 张 #编号「名字」意思（为什么先审）；群里只回几张（待审的是拿不准、可能涉及真人的图，
        各群的都有：明细只在私聊回给 AstrBot 管理员，统一做法一.2）"""
        no = self._admin_only(event)
        if no:
            return no
        ids = self.lib.pending_ids()
        if not ids:
            return "（系统提示）现在没有待审的表情包" + ("。" if self.review_mode() != "off" else "（「认好的图先审再发」是「不审」）。")
        if fk.group_id_of(event):
            return f"（系统提示）待审的有 {len(ids)} 张：明细不在群里列，私聊发「/表情包 待审」，或者去面板「表情包库」→「待审」里看。"
        lines = [f"（系统提示）待审的 {len(ids)} 张" + (f"（列了前 {PENDING_SHOW} 张，别的在面板「表情包库」→「待审」里）" if len(ids) > PENDING_SHOW else "")
                 + "："]
        for eid in ids[:PENDING_SHOW]:
            e = self.lib.get(eid) or {}
            L = e.get("learned") or {}
            mean = fk.clip(L.get("meaning") or "", 24)
            lines.append(f"#{e.get('no') or '-'}「{fk.clip(L.get('name') or '', 16)}」{mean}（{fk.clip(e.get('review_why') or '', 20)}）")
        lines.append("能发：/表情包 通过 <编号>；不收：/表情包 不收 <编号>")
        return "\n".join(lines)

    async def review_cmd(self, event, no, ok=True):
        """「/表情包 通过 / 不收 <编号>」→ 回执"""
        msg = self._admin_only(event)
        if msg:
            return msg
        verb = "通过" if ok else "不收"
        s = str(no or "").strip().lstrip("#＃")
        eid = self.lib.by_no(s) if s.isdigit() and len(s) <= 5 else None
        if not eid:
            return f"（系统提示）没有编号 {fk.clip(s, 8) or '（没写）'} 这一张。用法：/表情包 {verb} <编号>（发 /表情包 待审 看编号）"
        return self.review(eid, ok, "AstrBot 管理员")

    def review(self, eid, ok=True, who="面板"):
        """审一张：ok = 能发了；不然 = 不收（原图删掉）→ 一句回执（面板和指令共用）"""
        e = self.lib.get(eid) or {}
        n = e.get("no") or "-"
        name = fk.clip((e.get("learned") or {}).get("name") or "", 16)
        if not self.lib.is_pending(e):
            return f"（系统提示）#{n}「{name}」不在待审里（现在是「{self.lib.state_of(e) if e else '没有'}」）。"
        if ok:
            self.lib.approve(eid, who)
            self.host.save()
            logger.info(f"{TAG} #{n} 审过了，能发了（{who}）")
            return f"（系统提示）#{n}「{name}」审过了：能发了。"
        self.lib.decline(eid, who)
        kept = self.host.trash_files(eid)  # 审了不收：原图先挪进回收站（TRASH_SEC 内面板点「重新认」能找回来，编号打错了也救得回），之后自动删
        self.host.save()
        logger.info(f"{TAG} #{n} 审了不收（{who}）")
        if kept:
            return f"（系统提示）#{n}「{name}」不收了（原图先放进回收站，{self.host.trash_hours()} 小时内在面板点它的「重新认」能找回来）。"
        return f"（系统提示）#{n}「{name}」不收了（原图删了）。"

    # ───────── 名额 ─────────
    def cap(self, chat_model=False):
        """自动认今天最多调几次：learn.daily；退到对话模型时再降到 CHAT_DAILY（统一做法一.3：这一路的默认上限按更低的算）"""
        d = max(0, int(self.lib.daily))
        return min(d, CHAT_DAILY) if chat_model else d

    def manual_cap(self, chat_model=False):
        """面板上单张点「重新认」（learn_manual）今天最多调几次：MANUAL_DAILY 兜底；learn.daily 填 0 → 0（这一路也不调，统一做法一.3 的开关）；
        退到对话模型时降到 CHAT_DAILY（按更低的算）"""
        if int(self.lib.daily) <= 0:
            return 0
        return min(MANUAL_DAILY, CHAT_DAILY) if chat_model else MANUAL_DAILY

    def breaker_until(self, now=None):
        """熔断到几点（Unix 秒）；没熔断 → 0"""
        now = self.now() if now is None else now
        return self.brk.until("open") if self.brk.get("open", now=now) else 0.0

    def left(self, chat_model=None, now=None):
        """自动认今天还能调几次（面板「还能认」、retry 用）：库里的名额和账本取小的；熔断中 = 0。
        chat_model 不给 = 按上一次选出来的那一路算"""
        now = self.now() if now is None else now
        if self.breaker_until(now):
            return 0
        if chat_model is None:
            chat_model = bool(self.picked.get("chat_model"))
        used = self.ledger.used(FEATURE, now=now)
        return max(0, min(self.lib.quota_left(now), self.cap(chat_model) - used))

    def today(self, now=None):
        """今天两路各调了几次 / 上限 / 失败几次、熔断到几点（面板、统计用；只有数字）"""
        now = self.now() if now is None else now
        st = self.ledger.stats(now=now)
        by = st.get("by") or {}
        chat = bool(self.picked.get("chat_model"))
        out = {"day": self.ledger.day(now), "breaker_until": self.breaker_until(now), "streak": self.streak, "left": self.left(chat, now)}
        for feat, cap in ((FEATURE, self.cap(chat)), (FEATURE_MANUAL, self.manual_cap(chat))):
            b = by.get(feat) or {}
            out[feat] = {"calls": int(b.get("calls", 0)), "cap": cap, "fail": int(b.get("fail", 0)),
                         "tokens": int(b.get("in", 0)) + int(b.get("hit", 0)) + int(b.get("out", 0))}
        return out

    # ───────── 排着的接着认 ─────────
    def kick(self, eid, umo="", admin=False):
        if umo:
            self.last_umo = umo
        if eid in self.busy:
            return
        self.host.spawn(self.learn(eid, admin=admin))

    def retry(self):
        """排着的（名额用完、熔断、看图模型没配、出过错的）：有名额了接着认，一次最多 min(3, 今天还能认几张) 张。
        今天认失败（hard）够 FAIL_MAX 次的先不挑（隔天清零；超时、429 这种暂时的不算失败）"""
        n_max = min(RETRY_MAX, self.left())
        if n_max <= 0:
            return 0
        n = 0
        for eid, e in list(self.lib.items.items()):
            if n >= n_max:
                break
            if (
                e.get("want") and self.lib.fails_today(e) < FAIL_MAX and self.lib.due(eid)
                and self.host.has_file(e) and eid not in self.busy
            ):
                self.kick(eid)
                n += 1
        return n

    # ───────── 看图懂梗认过的（duck typing，走它的公开方法 sticker_entry）─────────
    def from_seememe(self, e):
        """它装了、开着、认过这张（把握够）→ 我们格式的词条；不然 None。
        v0.3.0（统一做法十.7）：走它给别的插件用的公开方法 sticker_entry(凭据或一组凭据) → {name, text, scene, meme, meaning, usage,
        you, trap（有的才给）, conf} / None，不再直接读它的表情包词典（内部结构它说了以后可能改）。
        凭据跟它一样：「f:」+ QQ 文件名 / 商城表情 id，「m:」+ 内容 md5；一次给一组（它最多看 10 个，我们最多存 8 个）。
        没装、没开、老版本没有这个方法、返回 None / 不是 dict、抛异常 → 都当它没认过（自己认）"""
        star = self.host.peer(SEEMEME)
        fn = getattr(star, "sticker_entry", None)
        if not callable(fn):
            return None
        keys = [str(k) for k in (e.get("keys") or []) if isinstance(k, str) and k][:10]
        if not keys:
            return None
        try:
            got = fn(keys)
        except Exception:  # noqa: BLE001  它出错：当它没认过
            return None
        if not isinstance(got, dict):
            return None
        try:
            return E.from_seememe(got)
        except Exception:  # noqa: BLE001
            return None

    # ───────── 看图模型 ─────────
    async def pick(self, umo=None):
        """看图用哪个模型 → {"id", "how"（从哪一路选出来的）, "chat_model", "ok", "missing"（配置里选了、但找不到的 ID）}：
        插件配置（ID 不存在就往下走）→ AstrBot 的「图片转述模型」→ 能看图的对话模型 → 都没有 ok=False（认不了）"""
        conf = str(self.host.sub("learn").get("vision_provider_id") or "").strip()
        try:
            got = dict(
                await fk.pick_provider(self.host.context, umo or None, configured=conf, purpose="image", allow_chat_model=True)
            )
        except Exception as ex:
            got = {"id": "", "how": f"选模型出错（{type(ex).__name__}）", "chat_model": False, "ok": False}
        got["id"] = str(got.get("id") or "")
        got["ok"] = bool(got.get("ok") and got["id"])
        got["chat_model"] = bool(got.get("chat_model")) and got["ok"]
        if not got["ok"] and str(got.get("how") or "").startswith("对话模型（"):  # 连对话模型都拿不到
            got["how"] = "没配看图模型和图片转述模型，也拿不到对话模型"
        got["missing"] = conf if conf and got.get("how") != "插件配置" else ""
        got["t"] = time.time()
        self.picked = got
        return got

    async def picked_recent(self, umo=None):
        """面板用：上一次选的还新（PICK_TTL 秒内）就直接用，不然重选一次"""
        p = self.picked
        if p and time.time() - float(p.get("t") or 0) < PICK_TTL:
            return p
        return await self.pick(umo or self.last_umo)

    @staticmethod
    def label(p):
        """面板「看图模型」那一栏：「模型 ID（从哪一路选出来的）」；认不了 → ''"""
        p = p or {}
        if not p.get("ok"):
            return ""
        how = str(p.get("how") or "")
        if p.get("chat_model"):
            how = f"对话模型，自动认每天最多 {CHAT_DAILY} 张；建议另选便宜的看图模型（面板「体检明细」里能直接选）"
        return f"{p.get('id')}（{how}）"

    async def vision_pid(self, umo=None):
        """（老接口）看图用哪个模型的 ID；认不了 → None"""
        got = await self.pick(umo)
        return got["id"] if got["ok"] else None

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

    # ───────── 认 ─────────
    async def learn(self, eid, admin=False):
        """认一张 → 一句结果（面板「重新认」显示用）。admin=True = 面板上单张点的「重新认」（learn_manual 那一路）。
        重新认的（有 prev）这一次没认出新结论 → 旧词条 / 不收放回去，结果写「重新认没成（原因），还用原来的」"""
        if eid in self.busy:
            return "正在认"
        self.busy.add(eid)
        try:
            msg = await self._learn(eid, admin)
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            self.lib.fail(eid)  # 说不清的错：算一次失败（hard）
            self.host.warn_once("learn", f"认表情包出错（过一会儿再试）：{ex!r}"[:200], 300)
            msg = "出错了（看日志：WebUI 左侧「数据与日志」→「日志」）"
        finally:
            self.busy.discard(eid)
            self.host.save()
        return self.settle(eid, msg)

    def settle(self, eid, msg):
        """认完（不管成没成）：还留着 prev = 这次重新认没认出新结论 → 放回旧的（不收的连原图一起删）→ 给面板的那句话"""
        if not self.lib.restore(eid):
            return msg
        e = self.lib.get(eid) or {}
        if e.get("reject"):
            self.host.drop_files(eid)  # 放回去的是「不收」：原图不留（跟判不收时一样）
        self.host.save()
        logger.info(f"{TAG} #{e.get('no') or '-'} 重新认没成（{msg}），还用原来的")
        return f"重新认没成（{msg}），还用原来的"

    async def _learn(self, eid, admin):
        e = self.lib.get(eid)
        if not e or not self.lib.due(eid):
            return "不用认"
        if not admin and self.lib.fails_today(e) >= FAIL_MAX:
            # 这张今天认失败（跟图有关的：拆不出、4xx、图坏了）够 FAIL_MAX 次了：群友再发也先不认（不然一张被提供商拒收的热门图，
            # 每被发一次就调一次模型；拆不出的每次还扣名额）。隔天清零；面板上点「重新认」不受这一条限制
            self._want(e)
            return f"这张今天认失败 {FAIL_MAX} 次了，明天再认（面板上能点「重新认」）"
        if not admin and not self.lib.taken_by_admin(e) and self.review_mode() != "off":  # 待审积满了：先不认新的（省钱）
            n = self.lib.pending_count()
            if n >= PENDING_MAX:
                self._want(e)
                self.host.warn_once(
                    "pending_full", f"待审的已经有 {n} 张（上限 {PENDING_MAX}）：先不认新的，够格的排着；去面板「表情包库」→「待审」里审掉一些就接着认", 3600
                )
                return f"待审的满了（{PENDING_MAX} 张），先不认新的"
        if self.host.flag("learn", "use_seememe", True):
            ent = self.from_seememe(e)
            if ent:
                return self._done(eid, ent, "seememe")
        if not admin:  # 先粗看一眼（不占名额）：熔断中 / 今天没名额了 → 排着，不用去选模型、排队；真的「查 + 占」在锁里
            why = self._hold_why(e, self.now())
            if why:
                return why
        got = await self.pick(self.last_umo)
        vis = self.host.where("plugin:learn.vision_provider_id")  # 去哪改：fishkit 的位置表（统一做法十一.1）
        if got["missing"]:
            self.host.warn_once(
                "vision_missing",
                f"配置里选的看图模型「{fk.clip(got['missing'], 30)}」找不到了（删了 / 改了名），"
                + (f"先用{got.get('how')}" if got["ok"] else "也没有别的能看图的模型")
                + f"：重选（{vis}；面板「体检明细」里也能直接选）",
                3600,
            )
        if not got["ok"]:
            self._want(e)
            self.host.warn_once(
                "nopid",
                f"没有能看图的模型，认不了表情包（{got.get('how')}）：选一个能看图的（{vis}），"
                f"或者配 AstrBot 的「图片转述模型」（{self.host.where('astrbot:provider_settings.default_image_caption_provider_id')}），"
                f"或者给真能看图的对话模型勾上「模型能力」里的图像（{self.host.where('astrbot:provider.modalities')}）",
                3600,
            )
            return "没有能看图的模型"
        pid, chat = got["id"], got["chat_model"]
        if chat:
            self.host.warn_once(
                "chat_route" + self.lib.day_key(),
                f"没配看图模型、也没配 AstrBot 的「图片转述模型」：在用对话模型认表情包（往往最贵），自动认每天最多 {self.cap(True)} 张；"
                f"选一个便宜的看图模型（{vis}；面板「体检明细」里也能直接选）",
                86400,
            )
        path = self.host.file_path(e)
        if not path or not path.is_file():
            self.lib.set_file(eid, "")
            return "图没了（下次有人发的时候再存）"
        if self._sem is None:
            self._sem = asyncio.Semaphore(1)
        async with self._sem:
            t = self._reserve(eid, admin, pid, chat)  # 查名额 → 占账本 → 扣库里的名额：同步的一段，中间没有 await
            if isinstance(t, str):
                return t
            resp, why = await self._call(eid, t, path)
        if resp is None:
            return why
        raw = getattr(resp, "completion_text", "") or ""
        ent = E.parse_entry(raw)
        if not ent:  # 模型回了、只是拆不出：名额照扣（钱已经花了）
            self.lib.fail(eid)
            self.host.warn_once("parse", f"看图模型的回复拆不出词条（这张过一会儿再认）：「{fk.clip(raw, 40)}」", 600)
            return "看图模型的回复拆不出来"
        return self._done(eid, ent, "model", pid)

    def _hold_why(self, e, now, chat=False, reserve_failed=""):
        """自动认这一次不调的原因（同时标「排着」、日志按天 / 按小时说一次）；能调 → ''"""
        until = self.breaker_until(now)
        if until:
            self._want(e)
            self.host.warn_once(
                "breaker_hold", f"看图模型连续 {BREAK_FAILS} 次没成，{self.hm(until)} 之前先不认：够格的排着，到时候接着认", BREAK_SEC
            )
            return f"看图模型连续出错，先歇一会儿（到 {self.hm(until)}）"
        cap = self.cap(chat)
        if self.lib.daily <= 0:
            self._want(e)
            self.host.warn_once("daily0", "「每天最多认几张」填的 0：只用看图懂梗认过的，不调看图模型", 86400)
            return "每天最多认 0 张（只用看图懂梗认过的）"
        if self.lib.quota_left(now) <= 0 or (reserve_failed and self.ledger.used(FEATURE, now=now) >= cap):
            self._want(e)
            if chat and self.lib.quota_left(now) > 0:
                self.host.warn_once(
                    "chat_cap" + self.lib.day_key(now),
                    f"在用对话模型认表情包（没配看图模型和图片转述模型），自动认每天最多 {cap} 张，今天到了：够格的排着，明天接着认",
                    86400,
                )
            else:
                self.host.warn_once(
                    "quota" + self.lib.day_key(now),
                    f"今天认表情包的名额用完了（每天 {self.lib.daily} 张），够格的先排着，明天接着认"
                    f"（嫌少就调大：{self.host.where('plugin:learn.daily')}）",
                    86400,
                )
            return "今天的名额用完了"
        if reserve_failed:  # 每天的没到、是这一小时的到了
            self._want(e)
            self.host.warn_once("hourly", f"认表情包这一小时已经调了 {hourly_of(cap)} 次（上限），够格的排着，过一会儿接着认", 3600)
            return "这一小时认得太多了，过一会儿再认"
        return ""

    def _reserve(self, eid, admin, pid, chat):
        """拿到锁以后：查名额 → 占账本 → 扣库里当天的名额。整段同步、中间没有 await（几张同时够格也不会超额）。
        → 占好的票 {feature, t, day, scope, pid}；占不上 → 原因（自动认的已经标了「排着」）"""
        e = self.lib.get(eid)
        now = self.now()
        scope = self._scope()
        if admin:
            if self.lib.daily <= 0:  # 「每天最多认几张」填 0 = 不调看图模型：面板上单张点的也不调（跟批量重认同一句；统一做法一.3 的开关）
                return self.manual_off()
            cap = self.manual_cap(chat)
            ok, _why = self.ledger.reserve(FEATURE_MANUAL, daily_max=cap, hourly_max=0, scope=scope, now=now)
            if not ok:
                self.host.warn_once("manual_cap" + self.lib.day_key(now), f"今天在面板上点「重新认」到上限了（每天 {cap} 次），明天再点", 86400)
                return f"今天在面板上点「重新认」到上限了（每天 {cap} 次），明天再点"
            feature = FEATURE_MANUAL
        else:
            why = self._hold_why(e, now, chat)
            if why:
                return why
            cap = self.cap(chat)
            ok, _why = self.ledger.reserve(FEATURE, daily_max=cap, hourly_max=hourly_of(cap), scope=scope, now=now)
            if not ok:
                return self._hold_why(e, now, chat, reserve_failed=_why or "账本")
            feature = FEATURE
        day = self.lib.charge(now)
        return {"feature": feature, "t": now, "day": day, "scope": scope, "pid": str(pid)}

    def _refund(self, t):
        """请求没成：库里的名额、账本的次数都退回扣的那天（失败不扣）。每小时的窗口也退一格（fishkit 1.1.1 的 refund 不退时间窗：
        不退的话连续失败 BREAK_FAILS 次正好占满默认每小时的上限，熔断 10 分钟到了还要再等将近一小时 —— 这里先包一层，已请 fishkit 加上）"""
        self.lib.uncharge(t["day"])
        self.ledger.refund(t["feature"], now=t["t"], scope=t["scope"])
        self._refund_window(t)

    def _refund_window(self, t):
        """账本里这个用途（+ scope）每小时窗口里 reserve 那一刻记的那一格拿掉（只拿一格；找不到 / 结构变了就不动）"""
        try:
            win = self.ledger.d.get("win")
            wk = f"{t['feature']}|{t['scope']}"
            rows = win.get(wk) if isinstance(win, dict) else None
            if isinstance(rows, list):
                for i in range(len(rows) - 1, -1, -1):
                    if float(rows[i]) == float(t["t"]):
                        del rows[i]
                        self.host.state.mark()
                        break
        except Exception:  # noqa: BLE001
            pass

    def _bad_call(self, why, eid=None):
        """调看图模型没成（超时 / 出错 / role=err）：连续失败 +1，攒够 BREAK_FAILS 次熔断 BREAK_SEC 秒。
        同一张图最多算 STREAK_PER_IMAGE 次（eid 给了才分）：一张被提供商拒收的图自己攒不满，熔断只在好几张都没成时才开"""
        now = self.now()
        k = str(eid or "")
        if k:
            n = int(self.streak_by.get(k, 0))
            self.streak_by.pop(k, None)
            self.streak_by[k] = n + 1  # 挪到最后（只留最近 STREAK_IDS 张）
            while len(self.streak_by) > STREAK_IDS:
                self.streak_by.pop(next(iter(self.streak_by)))
            if n < STREAK_PER_IMAGE:
                self.streak += 1
        else:
            self.streak += 1
        if self.streak >= BREAK_FAILS:
            self.brk.put("open", str(why)[:40], ttl=BREAK_SEC, now=now)
            self.host.warn_once(
                "breaker",
                f"看图模型连续 {self.streak} 次没成（最近一次：{fk.clip(why, 30)}）：{BREAK_SEC // 60} 分钟内先不认，"
                f"够格的排着，{self.hm(now + BREAK_SEC)} 以后接着认",
                BREAK_SEC,
            )
        self._persist()

    def _good_call(self):
        if self.streak or self.brk.until("open") or self.streak_by:
            self.streak = 0
            self.streak_by = {}
            self.brk.drop("open")
            self._persist()

    def _failed(self, t, prompt, why, eid=None):
        """请求没成：退名额（_refund）、账本只记一次失败 —— 不按提示的字数估 token（请求多半没真发出去，估了会把花费页的
        「今天 token」「估算花费」算多）；按模型那一格照旧记一次（那一格数的是「调了几次」，花费页不显示它）"""
        self._refund(t)
        self.ledger.record(t["feature"], model=t["pid"], prompt_text=None, ok=False, scope=t["scope"], now=t["t"])
        self._bad_call(why, eid)

    async def _call(self, eid, t, path):
        """准备图 → 调看图模型 → (resp, '') / (None, 原因)。没成的都退回名额（finally 兜底：中途被取消、意外出错也退）"""
        settled = False
        junk = []
        try:
            img, anim, junk = await self._prepare(path)
            if not img:
                self.lib.fail(eid)  # 存着的图打不开：多半一直打不开（hard）
                return None, "图准备不了"
            e = self.lib.get(eid) or {}
            prompt = E.learn_prompt(
                self.host.collect.bot_names(),
                str(self.host.sub("learn").get("bot_look") or "").strip()[:120],
                self.lib.usage_lines(eid) if self.host.flag("learn", "send_usage", True) else [],
                e.get("mface") or "",
                anim,
                extra=str(self.host.sub("learn").get("extra_rules") or ""),
                taken=bool(e.get("taken")) and self.lib.people(eid) < self.lib.need(e),  # 管理员收的、群里还没凑够人：照实说
            )
            try:
                resp = await asyncio.wait_for(
                    self.host.context.llm_generate(chat_provider_id=t["pid"], prompt=prompt, image_urls=[img]),
                    TIMEOUT,
                )
            except asyncio.TimeoutError:
                self._failed(t, prompt, "超时", eid)
                settled = True
                self.lib.fail(eid, "超时", hard=False)  # 暂时的：不加这张的失败次数
                self.host.warn_once("timeout", f"认表情包超时（{int(TIMEOUT)} 秒）：这次不扣名额，过一会儿再试")
                return None, "看图超时"
            except asyncio.CancelledError:
                raise
            except Exception as ex:
                self._failed(t, prompt, type(ex).__name__, eid)
                settled = True
                kind = fail_kind(ex)
                self.lib.fail(eid, type(ex).__name__, hard=kind == "hard")
                self.host.warn_once(
                    "call",
                    f"调看图模型没成（这次不扣名额，过一会儿再试{'' if kind == 'hard' else '；像是暂时的：限流 / 超时 / 服务器出错'}）：{ex!r}"[:200],
                    300,
                )
                return None, "调看图模型没成（看日志：WebUI 左侧「数据与日志」→「日志」）"
            if str(getattr(resp, "role", "") or "") == "err":
                self._failed(t, prompt, "模型报错", eid)
                settled = True
                text = str(getattr(resp, "completion_text", "") or "")
                self.lib.fail(eid, "模型报错", hard=fail_kind(None, text) == "hard")
                self.host.warn_once(
                    "err", f"看图模型报错了（这次不扣名额，过一会儿再试）：「{fk.clip(text, 40)}」", 300
                )
                return None, "看图模型报错了"
            self.ledger.record(t["feature"], model=t["pid"], resp=resp, prompt_text=prompt, ok=True, scope=t["scope"], now=t["t"])
            settled = True
            self._good_call()
            return resp, ""
        finally:
            for j in junk or []:
                try:
                    os.remove(j)
                except OSError:
                    pass
            if not settled:
                self._refund(t)

    def _done(self, eid, ent, src, model=""):
        # 批次 9（sticker-09）：管理员在面板上改过的那几项照旧用人写的（重新认、看图懂梗复用都一样）；第二道不收的规矩只看
        # 没被人改过的那几项（人写的字里有「真人」「截图」这类词、字多，不算看图模型认出了问题）—— 看图模型说不收、有坑照样不收
        ent = self.lib.keep_manual(eid, ent)
        hand = self.lib.manual_fields(ent)
        why = judge_entry(dict(ent, **{k: "" for k in hand}) if hand else ent)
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
        rv = self.review_why(e, ent)  # 先审后发（批次 7）：要审的先进待审，不进索引、不发
        if rv:
            self.lib.set_pending(eid, rv)
            logger.info(f"{TAG} 认好了 {tag}，先进待审（{rv}）：面板「表情包库」→「待审」里点通过才发")
            return f"认好了，先进待审（{rv}）"
        how = "用了看图懂梗词典里的" if src == "seememe" else f"看图模型 {model}"
        logger.info(f"{TAG} 认好了 {tag}：{(ent.get('meaning') or '')[:30]}（{how}，把握 {ent.get('conf')}）")
        return "认好了"
