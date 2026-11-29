# -*- coding: utf-8 -*-
"""表情包库（不依赖 AstrBot）+ 存档的写盘（Writer）

每张表情包一条：凭据（QQ 文件名 / 商城表情 id / 内容 md5）、长相指纹、真人用过几次、几个不同的人、在哪些群、
最近几次「发之前在聊什么 / 发图的人说了什么 / 之后谁接了什么」、认好的词条、存下来的图、禁没禁、机器人发过几次。

- 谁发的只记加了盐的哈希（数人头用，不存 QQ 号）；每句只留 30 个字、每张只留最近 8 次。
  这个盐是库自己的（存在 library.json 里），不跟日志 / 面板打码用的那份盐（fishkit_mask_salt.txt）混：换了盐，已有的人头会整体换一套编号。
- 被 ≥ min_people 个不同的真人用过 → 该认了（due）；每天认几张有上限。哪一天由 day（时刻 → 「年-月-日」）定：
  不给 = 北京时间（day_of），main 传 AstrBot 时区的 fishkit.Clock(context).day 进来。调看图模型没成 → uncharge 退回。
- 存档第 2 版（SCHEMA）：比第 1 版只多一件事 —— 动态记录洗过（clean_note）。洗是幂等的，所以每次读都洗一遍；
  读到第 1 版 → 记「脏了」，下次写盘时按第 2 版存回去（迁移前留 .bak 是 main 的事：core 不碰 fishkit）。
- Writer：带序号的写盘（旧快照不盖新的）；写法和「写之前」可以注入（main 给 fishkit 的原子写 + 每天第一次写之前留 .bak），
  不注入 = 老写法（.tmp 再换过去，单测用）；readonly（存档读不了时）一律不写。
- 找：BM25 打分（search.py）→ 去掉冷却中的、这个群（私聊按人，见 conv_key）发得太多就整轮不给。
- 发过的记录（sent，按 conv_key）：[时刻, id]；模型自己用 send_message_to_user 往这个群发了图时记一行 [时刻, MEDIA]（note_media，
  批次 4）—— 只算频率上限，不算冷却、不进统计；给模型看的「你发过几张」（sent_count / last_sent 的 media=False）和
  「你在这个群最近发过哪几张」（recent_sent）都跳过它。
- 动态记录（面板「最近」）不写群号、不写操作者的昵称 / QQ 号：在哪个群由调用方传打好码的「群#xxxx」，
  谁禁的只写身份（AstrBot 管理员 / 面板）；读老存档时把以前写进去的群号、名字洗掉（clean_note，幂等）。
- 第 2 版里后来加的字段（批次 3；读老存档时按 ITEM_DEFAULTS 补上，不算「脏了」）：
  dh2（第二道指纹，配字区，见 imgfeat）、fails_day（fails 是哪一天的：隔天清零）、
  prev（重新认的时候先把旧词条 / 不收存在这；认成了丢掉，没认成放回去 —— 只在重新认的那一会儿有）、
  ctx[].m / .bm / .am（发表情包那条、「之前」那几句、「之后」那句的消息编号哈希 hid(范围|消息编号)：撤回时对号用，
  只存哈希不存编号；每张只有最近 MID_CTX 次用法留着「之前 / 之后」的哈希，合起来最多 20 个）。
- 本群不发（sticker-07，批次 5）：群主 / 群管理员在群里「/表情包 禁」只让本群不发 —— 条目上的 off_groups（conv_key 的列表，
  只在有的时候才有这个字段）；candidates、blocked、recent_sent 按 key 过滤，别的群照给。AstrBot 管理员的「禁」还是全局的 ban。
  不写编号时找「本群发过的那张」：match_image（被回复那条里图片的文件名 / md5 → 条目）、sent_near（按时间 ±60 秒）、
  last_sent_id（本群最近一张）。
- 今天的统计多两项（批次 5）：yielded（让给别的插件、这一轮没放）、send_fail（单独补发那张发不出去）。
  批次 6 再多一项 plugin_skipped（别的插件 / 定时任务让模型回话：这一轮没给候选，sticker-C2）。
- 索引（打分用的 BM25）：只有「能发的那些」或者它们的词条变了才让 rev +1、下一轮马上重建（set_learned、ban、redo、
  让它能发 / 不能发的 set_file、碰到能发条目的 reject / prune）；新见到一张、第一道规则挡掉一张、多记一个凭据都只记「脏了」。
  真人多用了几次（ctx）照旧最多 2 分钟重建一次。
- 挑图更准（批次 6）：candidates 加的参数全是可选的，不给 = 跟以前一个字不差（单测 [1][5][12] 照旧）。
  gid + scope：范围（sticker-06）—— all 所有群共用 / group_plus_common 本群用过的 + 通用的（至少 COMMON_GROUPS 个群用过、
  或者导入的：e["imported"]，批次 7 导入时写上）/ group_only 只发本群用过的；e["local"]（面板「只在原群发」，set_local）
  开着的只在用过它的群里给。private：私聊只给通用的、不是 local 的（sticker-16）。heat：本群热度 × 新鲜度（sticker-06 / 21）
  乘进排序（人改过的词条 learned.src == "manual" 或 e["edited"] 不降）。expand：口语归一（sticker-05）。
  floor：「对上」的底线（sticker-C3）。want：这句在要图（search.wants_sticker）—— 对不上时退回按热度挑（sticker-17）。
  info：给个 dict 就填这一轮怎么挑的（how / hits / dropped…），serve 拿它写候选段。
  词条多一项 cue（「接在」：群友说了哪些话之后会发它，看图模型写的）：只进打分索引（×1），不进给对话模型的候选段（E1）。
- 批次 7（条目上的字段都只在有的时候才有；读老存档不用补）：
  导入（sticker-03）：add_import 一次建好一条（词条 src = import、把握 60、存图、e["imported"] = {t, from, pack, rel}），
  不写逐张的动态记录、不算「今天认了」；清原图（stale_files）时导入的排在后面（清了能从原包补回来：refill_todo）。
  「/表情包 收」：e["taken"] = {t, by（身份）, gs（在哪几个群收的）, admin（AstrBot 管理员收过）, common（AstrBot 管理员私聊收的）}
  （mark_taken），force 跳过人数门槛。gs 里的群当成「本群用过」（used_in → 范围里有它），common 算通用的；真人用过的次数、人数不动。
  按来源整批禁用 / 解禁：source_ids + ban_many。
  复查：清原图（stale_files）先比机器人发过几次（群里常用的不会先于没用过的导入图被清），刚导入 IMPORT_GRACE 内的只在「都没发过」时排后面；
  prune 不扔重新认到一半的（prev）、排着重新认的（force）、导入的、管理员收的；读档按条容错（认不出的那一条跳过：load_skipped）。
  先审后发（sticker-C5）：e["review"] = "pending"（+ review_why）= 认好了但 usable() 为假、不进索引，state_of → pending；
  approve 放行、decline 判不收。review 关着时不会有 pending（老行为不变）。重新认（redo）时待审的标记跟旧词条一起存进 prev。
  别记我（sticker-C7）：optout = {lib.hid: {t}}（只存哈希）；forget_person 把一个人的用法、他接的话、「之前」里他说的
  （用法记录里的 bu：「之前」那几句各是谁说的哈希，跟 before 一一对应；只有这一版以后收的才有）、人头都清掉，人数按剩下的算。
  商城表情的人数门槛可以单独设（configure 的 min_people_mface；0 = 跟 min_people 一样）。
- 批次 8（sticker-10）：explain —「/表情包 试」用：参数跟 candidates 一样、先照样调一次 candidates（会给的那几张一个字不差），
  再说清楚库里每一张为什么没给（EXPLAIN：到上限 / 冷却 / 范围 / 本群禁了 / 待审 / 没原图 / 对不上 / 分数靠后…）；不调模型、不改库。
  Writer.last_ok：最近一次写成的时刻（体检「存档」那一项看）。candidates 一个字没改。
- 批次 9（sticker-09，面板管理）：
  改词条（edit）：面板直接改名字 / 图上的字 / 意思 / 一般用来（EDIT_FIELDS），写进 learned（没认过的新建一条：src = manual），
  改过的字段名记进 learned["manual"]（+ manual_t），把握至少记 MANUAL_CONF（够发）。重新认、看图懂梗复用得到新词条时
  keep_manual 把人改的那几项照旧用人写的（set_learned 里也合一遍，幂等）；clear_manual 清掉 manual（值留着，紧接着的重新认会换掉）。
  人改过的（manual 不空）也算 hand_edited：新鲜度不降。
  子状态（sub_of）：state_of 一个字没改（原图被清掉的那张照旧是 weak，单测 [12]）；weak 再分 unsure（认了但把握不够）/
  nofile（认好了、原图没存着，下次有人发时存回来），面板用两个标签分开显示，counts["sub"] 各几张。
  listing 加三个可选参数（不给 = 跟以前一个字不差）：q（按名字、商城名、图上的字、意思、一般用来模糊搜，「#12」/「12」按编号）、
  src（group 群里学的 / import 导入的 / take 管理员收的 / manual 人改过的 / seememe 看图懂梗认的）、sub；每行多 sub / manual / queued。
  批量：weak_ids（把握不够、存着原图的）+ queue_redo（标 force / want 排进重新认：旧词条留着，认成了才换；动态记录只写一条汇总）。
"""

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import entry as E
from . import search as S
from .imgfeat import dh2_diff, dh2_ok, flat_hash, ham
from .inject import clean_quote, drop_mentions
from .search import BM25, grams, query_of, rank

SCHEMA = 2  # 1 → 2：动态记录洗过（不带群号、操作者名字）；写盘换成原子写 + 每日 .bak
BEIJING = timezone(timedelta(hours=8), "北京时间")
CTX_KEEP = 8  # 每张最多记几次「真人怎么用它」
PEOPLE_KEEP = 50  # 人头只数到这么多（够判断「几个人用过」就行）
AFTER_SEC = 60  # 发完这张以后多久内别人接的那句，算「之后谁接了什么」
# ── 合并「同一张」的门槛（只在程序画的图上调过：tests/test_dhash.py 有样图和数；到了真群偏松 / 偏紧改这三个）──
NEAR_BITS = 6  # 第一道：长相指纹（64 位）差几位以内算长得像（QQ 压缩 / 改尺寸一般差 0~4 位）
NEAR2_MIN = 8  # 第二道（配字区）：差这么几格以内一定算同一张（没配字的图「有边」的格子少，按比例算不稳）
NEAR2_RATIO = 0.15  # 第二道：差的格子不超过「两张里有边的格子」的这么多 → 同一张；超过 = 同一张底图换了配字，不合并
MID_CTX = 4  # 最近几次用法留着「之前 / 之后」那几句的消息编号哈希（发表情包那条的哈希每次都留）
ITEM_DEFAULTS = {"dh2": "", "fails_day": ""}  # 第 2 版后来加的字段（批次 3）：读老存档时补上
SNIP = 30  # 每句最多记几个字
SENT_KEEP_SEC = 86400
MEDIA = "~media"  # sent 里「模型自己用工具往这个群发了图」那一行的 id（note_media；库里的 id 都是 s 开头，撞不上）
NEAR_SENT_SEC = 60  # 按时间找「被回复的那张」：前后几秒内机器人在这个群发过的（分段回复、先发字再补图都会晚几秒）
OFF_KEEP = 200  # 一张最多记多少个「本群不发」的群
TAKE_GROUPS = 50  # 「/表情包 收」：一张最多记几个「在哪个群收的」
IMPORT_GRACE = 7 * 86400  # 刚导入的这么多秒内：清原图时排在「机器人没发过的群里图」后面（stale_files）
LOG_KEEP = 60
NUM_FIELDS = ("no", "n", "sent", "sent_t", "first", "last", "fails")  # 读档时要能当整数用的几项（认不出的那一条整条跳过）
TODAY_KEYS = ("seen", "new", "rejected", "learned", "offered", "sent", "dropped", "yielded", "send_fail", "plugin_skipped")
SCOPES = ("group_plus_common", "all", "group_only")  # serve.scope 的三种（第一个是默认）
HAND_SRC = ("manual",)  # 人手写的词条（learned.src；批次 9 起面板给没认过的那张新建词条时用它）：新鲜度不降
# ── 面板改词条（批次 9，sticker-09）──
EDIT_FIELDS = ("name", "text", "meaning", "usage")  # 能改的几项
FIELD_NAMES = {"name": "名字", "text": "图上的字", "meaning": "意思", "usage": "一般用来"}
EDIT_LIMIT = {"name": 20, "text": 80, "meaning": 60, "usage": 60}  # 最多几个字（跟 entry._LIMIT 一样）
MANUAL_CONF = 60  # 人改过的词条把握至少记这么多（MIN_CONF 以上：够发）
ENTRY_KEYS = ("name", "text", "scene", "meme", "meaning", "usage", "you", "trap", "cue")  # 一条词条的字（entry.parse_entry 拆出来的）
LIST_SRC = ("group", "import", "take", "manual", "seememe")  # 面板按来源筛：群里学的 / 导入的 / 管理员收的 / 人改过的 / 看图懂梗认的
SUBS = ("unsure", "nofile")  # weak 的两种：认了但把握不够 / 认好了、原图没存着
# 改词条时去掉的看不见的字（控制字符、零宽、方向控制、私用区 —— 私用区里有我们的占位符）；用 chr 拼，源码里不放这些字本身
_FIELD_JUNK = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in (
    (0x00, 0x1F), (0x7F, 0x9F), (0xAD, 0xAD), (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064),
    (0x2066, 0x2069), (0xFEFF, 0xFEFF), (0xE000, 0xF8FF))) + "]")
FEAT_KEYS = ("w", "h", "frames", "fmt", "bytes", "flat", "zero", "soft", "lines")
PENDING = "pending"  # e["review"] 的值：认好了、等管理员审（批次 7，sticker-C5）
SOURCES = ("import", "take")  # 按来源整批禁用 / 解禁认的来源：导入的、管理员「/表情包 收」的
LEARN_HOW = {"seememe": "用了看图懂梗词典里的", "model": "看图模型认的", "import": "从表情包管理器的包导入的"}
# 「/表情包 试」（批次 8，sticker-10）里每一张的去向（explain 的 code）→ 怎么说；也是排序的顺序（会给的在最前）
EXPLAIN = {
    "give": "会给",
    "rate": "到上限（限频）",
    "cool": "冷却中",
    "scope": "不在这个群的范围里",
    "off": "本群禁了",
    "pending": "待审",
    "nofile": "没原图",
    "ban": "禁了",
    "weak": "把握不够",
    "nomatch": "对不上",
    "low": "对上了，分数排在后面",
    "reject": "不收",
    "unlearned": "还没认",
}


def day_of(t):
    """哪一天：按北京时间（服务器在国外 / Docker 默认 UTC 时，每天的名额也别错开）。
    Library 不给 day 时用它；插件里 main 传 AstrBot 时区的那个进去"""
    return datetime.fromtimestamp(float(t), BEIJING).strftime("%Y-%m-%d")


def schema_of(d):
    """存档是第几版：没写 / 认不出 = 1（最早那版也写的 1）"""
    try:
        return max(1, int((d or {}).get("schema") or 1))
    except (TypeError, ValueError, AttributeError):
        return 1


def snip(s, n=SNIP):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def clean_field(s, n=0):
    """面板改词条时人写的一项 → 存进 learned 的写法：空白（含换行）压成一个空格、去掉看不见的字（_FIELD_JUNK）、去掉首尾空白；
    n：最多几个字（0 = 不截）。别的不动（方括号、长数字这些在给模型看时由 inject.clean_quote 洗，面板照原样显示）"""
    t = re.sub(r"\s+", " ", str(s if s is not None else ""))
    t = _FIELD_JUNK.sub("", t).strip()
    return t[: int(n)].strip() if n else t


def search_norm(s):
    """搜索用的写法：全角转半角（NFKC）、英文小写、去掉所有空白"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s or "")).lower())


def search_terms(q):
    """搜索框里的字 → 词（按空白分开，每个词都要对上；最多 6 个词、每个最多 20 个字）"""
    out = []
    for w in re.split(r"\s+", unicodedata.normalize("NFKC", str(q or "")).strip()):
        w = search_norm(w)[:20]
        if w and w not in out:
            out.append(w)
    return out[:6]


def _near_seq(t, f, slack=2):
    """t 的字按顺序都出现在 f 里、而且挨得够近（跨度不超过 len(t) × slack）：「摸猫」对得上「摸鱼猫」"""
    n = len(t)
    if n < 2 or not f:
        return False
    for s in range(len(f)):
        if f[s] != t[0]:
            continue
        j, i = 1, s + 1
        while j < n and i < len(f) and i - s < n * slack:
            if f[i] == t[j]:
                j += 1
            i += 1
        if j == n:
            return True
    return False


_LONG_NUM = re.compile(r"\d{5,}")
# 禁用 / 解禁记录括号里能留的身份（别的一律当成以前写进去的昵称 / QQ 号，换成「管理员」）
WHO_LABELS = ("AstrBot 管理员", "群主", "群管理员", "管理员", "面板")
_OLD_SENT = re.compile(r"^在 (?!群#|私聊)\S+ 发了")  # v0.1.0：「在 <群号> 发了 #1「…」」
_BAN_WHO = re.compile(r"^(#\S*\s*(?:禁用|解禁))（(.*)$", re.S)


def scrub_num(s, repl="[号]"):
    """5 位以上的连续数字（QQ 号、群号）换掉；跟 fishkit 的 scrub_digits 一样（core 不 import fishkit）"""
    return _LONG_NUM.sub(repl, str(s or ""))


def clean_note(kind, text):
    """一条动态记录 → 不带群号、不带操作者名字的写法（读老存档时洗一遍；洗过的再洗不变）"""
    s = str(text or "")
    if kind == "send":
        s = _OLD_SENT.sub("发了", s)
    elif kind in ("ban", "unban"):
        m = _BAN_WHO.match(s)
        if m:
            who = m.group(2)[:-1] if m.group(2).endswith("）") else m.group(2)
            s = m.group(1) + "（" + (who if who in WHO_LABELS else "管理员") + "）"
    return scrub_num(s)


def conv_key(umo, gid="", platform=""):
    """冷却、频率上限、「最近发过几张」按哪个键记：群里按群；私聊照旧按人（unified_msg_origin）。
    为什么不直接用 unified_msg_origin：开了 AstrBot 的「会话隔离」，群里它会变成「发送者_群号」，
    按它记就成了每人各算 —— 5 个人轮流 @ 就发 5 倍、同一张对每个人各发一次。
    群的键写成「平台:GroupMessage:群号」，跟没开会话隔离时的 unified_msg_origin 一样"""
    gid = str(gid or "")
    if not gid:
        return str(umo or "")
    plat = str(platform or "") or str(umo or "").split(":", 1)[0]
    return f"{plat}:GroupMessage:{gid}"


class Library:
    def __init__(self, min_people=2, daily=10, keep=3000, clock=time.time, day=None):
        self.clock = clock
        self.day_fn = day if callable(day) else day_of  # 时刻 → 「年-月-日」（名额、今天的统计按它分天）
        self.loaded_schema = SCHEMA  # 读进来的存档是第几版（新装 = 现在这版）
        self.items, self.alias, self.days, self.sent, self.stats, self.log = {}, {}, {}, {}, {}, []
        self.salt = os.urandom(8).hex()
        self.next_no = 1
        self.pending = {}  # 群 -> (那一次用法, 时间, 谁发的)：等「之后谁接了什么」
        self.rev = 0  # 能发的那些（或者它们的词条）变了（要马上重建打分的索引）
        self.ctx_rev = 0  # 只是多记了几次用法（不急着重建）
        self._idx, self._idx_rev, self._idx_ctx, self._idx_t = None, -1, -1, 0.0
        self.dirty = False
        self.dirty_since = 0.0  # 第一次变脏是什么时候（外面脏满几秒才写一次盘）
        self.near_log = deque(maxlen=20)  # 最近几次「像不像同一张」是怎么判的（只在内存里；给体检 / 排查看，只有数字和编号）
        self.restored_on_load = []  # 读档时把「重新认到一半」的旧结论放回去了的那几张（main 看一眼：放回「不收」的要删原图）
        self.load_skipped = 0  # 读档时认不出、整条跳过的有几条（main 据此留一份不进轮转的备份、给体检一句话）
        self.optout = {}  # 说了「/表情包 别记我」的人：lib.hid → {"t"}（只存哈希，批次 7）
        self.min_mface = 0
        self.configure(min_people, daily, keep)

    def configure(self, min_people=2, daily=10, keep=3000, min_people_mface=0):
        """min_people_mface：商城表情几个人用过就认（0 = 跟 min_people 一样；批次 7）"""
        self.min_people = max(1, int(min_people))
        self.daily = max(0, int(daily))
        self.keep = max(50, int(keep))
        self.min_mface = max(0, int(min_people_mface or 0))

    def need(self, e):
        """这张要几个不同的真人用过才认：商城表情另设了（min_people_mface > 0）按它，别的按 min_people"""
        if self.min_mface > 0 and str((e or {}).get("kind") or "") == "mface":
            return self.min_mface
        return self.min_people

    # ───────── 小工具 ─────────
    def now(self, t=None):
        return float(self.clock() if t is None else t)

    def hid(self, uid):
        """QQ 号 → 加了盐的短哈希（只拿来数「几个不同的人」）"""
        return hashlib.sha1((self.salt + str(uid)).encode("utf-8")).hexdigest()[:12]

    def mark(self):
        """有变化了（要存）；什么时候写盘外面定（save_due）"""
        if not self.dirty:
            self.dirty_since = self.now()
        self.dirty = True

    def save_due(self, delay=5.0, t=None):
        """脏了满 delay 秒：该写一次盘了（中间再怎么变也只写这一次）"""
        return self.dirty and self.now(t) - self.dirty_since >= delay

    def saved(self):
        self.dirty, self.dirty_since = False, 0.0

    def _touch(self, structural=True):
        self.mark()
        if structural:
            self.rev += 1
        else:
            self.ctx_rev += 1

    def _touch_if(self, was, e):
        """改完一条：它之前或现在是「能发的」→ 索引要马上重建（rev +1）；都不是 → 只记「脏了」"""
        self.mark()
        if was or self.usable(e):
            self.rev += 1

    def day_key(self, t=None):
        """这一刻是哪一天（「年-月-日」，按 day_fn；它出错了退回北京时间）"""
        now = self.now(t)
        try:
            return str(self.day_fn(now))
        except Exception:
            return day_of(now)

    def today(self, t=None):
        d = self.day_key(t)
        if not isinstance(self.stats, dict) or self.stats.get("day") != d:
            self.stats = {"day": d}
        for k in TODAY_KEYS:
            if not isinstance(self.stats.get(k), int):
                self.stats[k] = 0
        return self.stats

    def note(self, kind, text, eid="", t=None):
        self.log.append({"t": int(self.now(t)), "kind": kind, "text": scrub_num(text)[:120], "id": eid})
        del self.log[:-LOG_KEEP]
        self.mark()

    # ───────── 查 ─────────
    def get(self, eid):
        return self.items.get(str(eid or ""))

    def by_key(self, key):
        eid = self.alias.get(str(key or ""))
        return eid if eid in self.items else None

    def by_no(self, no):
        """编号 → id。没编号的条目都是 no = 0（还没存过原图的）：0 和负数不认（不然会对上库里随便哪一条没编号的）"""
        try:
            no = int(str(no).strip().lstrip("#＃"))
        except (TypeError, ValueError):
            return None
        if no <= 0:
            return None
        return next((k for k, e in self.items.items() if int(e.get("no") or 0) == no), None)

    def near(self, dh, feat=None):
        """长得几乎一样的那条（QQ 压缩过、改了尺寸的同一张）；没有 → None。见 near_detail"""
        return self.near_detail(dh, feat)[0]

    def near_detail(self, dh, feat=None):
        """→ (那一条 or None, 为什么)。
        第一道（老规矩）：64 位长相指纹差 ≤ NEAR_BITS 的是候选；纯色、几乎没图案的指纹谁跟谁都像，不合并；
        动图和静图、长宽比差很多的也不合并。
        第二道（sticker-15）：两边都有配字区指纹（feat["dh2"] / 条目的 dh2）的，再比配字区：差的格子 ≤ NEAR2_MIN、
        或者不超过「两张里有边的格子」的 NEAR2_RATIO → 同一张；不然是同一张底图换了配字（熊猫头那种）→ 不算这一条。
        有一边没有第二道指纹（批次 3 以前的老条目，后台还没补算）→ 按老规矩只看 64 位。
        候选按 64 位差多少排：先找第二道也对上的；都没有，才用老规矩的那条"""
        if not dh or flat_hash(dh):
            return None, "指纹太平（纯色、几乎没图案）：不合并"
        feat = feat or {}
        anim = int(feat.get("frames") or 1) > 1
        ar = (float(feat.get("w") or 1) / max(1.0, float(feat.get("h") or 1))) if feat.get("w") else None
        cands = []
        for k, e in self.items.items():
            o = e.get("dh") or ""
            if not o or flat_hash(o):
                continue
            of = e.get("feat") or {}
            if (int(of.get("frames") or 1) > 1) != anim:
                continue
            if ar and of.get("w") and of.get("h"):
                oar = float(of["w"]) / max(1.0, float(of["h"]))
                if abs(oar - ar) > 0.15 * max(oar, ar):
                    continue
            d = ham(dh, o)
            if d <= NEAR_BITS:
                cands.append((d, k, e))
        cands.sort(key=lambda x: (x[0], x[1]))
        mine = str(feat.get("dh2") or "")
        legacy, why = None, "没有长得像的"
        for d, k, e in cands:
            got = dh2_diff(mine, e.get("dh2"))
            if got is None:  # 有一边没有第二道指纹：老规矩
                if legacy is None:
                    legacy = (k, d)
                continue
            d2, act = got
            if d2 <= NEAR2_MIN or d2 <= NEAR2_RATIO * act:
                self.near_log.append({"t": int(self.now()), "id": k, "bits": d, "cap": d2, "act": act, "same": True})
                return k, f"长相差 {d} 位、配字区差 {d2}/{act} 格：同一张"
            self.near_log.append({"t": int(self.now()), "id": k, "bits": d, "cap": d2, "act": act, "same": False})
            why = f"长得像 #{e.get('no') or '-'}（差 {d} 位），但配字区不一样（差 {d2}/{act} 格）：同一张底图换了字，不合并"
        if legacy is not None:
            self.near_log.append({"t": int(self.now()), "id": legacy[0], "bits": legacy[1], "cap": None, "act": None, "same": True})
            return legacy[0], f"长相差 {legacy[1]} 位（老条目还没有配字区指纹：按老规矩合并）"
        return None, why

    # ───────── 收 ─────────
    def new_id(self, keys, info=None, t=None):
        """新条目的 id（凭据的第一个 → 「s」+ sha1 前 10 位；撞了换一个）。建之前先要 id 的（导入：先把图挪到 id 名下再建）用它"""
        keys = [k for k in keys or () if k]
        info = info or {}
        base = keys[0] if keys else ("m:" + str(info.get("md5") or self.now(t)))
        eid = "s" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:10]
        while eid in self.items:  # 撞了（几乎不会）：换一个
            eid = "s" + hashlib.sha1((eid + base).encode("utf-8")).hexdigest()[:10]
        return eid

    def create(self, keys, kind="image", info=None, mface="", t=None):
        keys = [k for k in keys if k]
        info = info or {}
        now = self.now(t)
        eid = self.new_id(keys, info, now)
        self._blank(eid, kind, info, mface, now)
        self.add_keys(eid, keys + (["m:" + info["md5"]] if info.get("md5") else []))
        self.today(now)["new"] += 1
        self.mark()  # 新见到的一张还不能发（没认、没存图）：不用重建索引（sticker-20）
        self.prune()
        return eid

    def _blank(self, eid, kind, info, mface, now):
        self.items[eid] = {
            "id": eid,
            "no": 0,
            "kind": kind,
            "keys": [],
            "mface": snip(mface, 20),
            "md5": str(info.get("md5") or ""),
            "dh": str(info.get("dh") or ""),
            "dh2": str(info.get("dh2") or ""),
            "feat": {k: info[k] for k in FEAT_KEYS if k in info},
            "n": 0,
            "people": [],
            "groups": {},
            "first": int(now),
            "last": int(now),
            "ctx": [],
            "file": "",
            "learned": None,
            "reject": "",
            "reject_by": "",
            "ban": False,
            "want": False,
            "force": False,
            "fails": 0,
            "fails_day": "",
            "sent": 0,
            "sent_t": 0,
        }
        return self.items[eid]

    def add_import(self, eid, keys, info, ent, file, meta=None, t=None):
        """导入的一张（sticker-03，批次 7）：一次建好 —— 词条（src = import）、存好的原图文件名、e["imported"] = {t, from, pack, rel}。
        eid 先用 new_id 拿（调用方已经把原图挪到这个 id 名下了）；凭据、编号照常给。不写逐张的动态记录、不算「今天新见到 / 认了」
        （一个包几百张，调用方写一条汇总）。导入的算通用的图（is_common），新鲜度按导入时间算（fresh）→ 条目 id"""
        now = self.now(t)
        info = info or {}
        e = self._blank(eid, "image", info, "", now)
        e["learned"] = dict(ent or {}, src="import", t=int(now), model="")
        m = {"t": int(now), "from": "meme_manager"}
        m.update({k: str(v)[:200] for k, v in (meta or {}).items() if v})
        e["imported"] = m
        e["file"] = str(file or "")
        e["no"] = self.next_no
        self.next_no += 1
        self.add_keys(eid, [k for k in keys or () if k] + (["m:" + info["md5"]] if info.get("md5") else []))
        self._touch()  # 能发了：索引马上重建
        return eid

    def set_dh2(self, eid, dh2):
        """补上第二道指纹（存图时、后台按原图补算老条目时）→ 补了没有。只补没有的（有了就不换：合并的基准别跟着漂）。
        不是词条内容：不用重建索引"""
        e = self.items.get(eid)
        if e and dh2 and dh2_ok(dh2) and not dh2_ok(e.get("dh2")):
            e["dh2"] = str(dh2)
            self.mark()
            return True
        return False

    def dh2_todo(self, n=20, skip=()):
        """还没有（能用的）第二道指纹、但存着原图的 → 最多 n 个 id（后台在线程里按原图补算）；skip：这次运行里补不出来的"""
        out = []
        for k, e in self.items.items():
            if e.get("file") and k not in skip and not dh2_ok(e.get("dh2")):
                out.append(k)
                if len(out) >= n:
                    break
        return out

    def add_keys(self, eid, keys):
        e = self.items.get(eid)
        if not e:
            return
        for k in keys or ():
            if k and self.alias.get(k) != eid:
                self.alias[k] = eid
                if k not in e["keys"]:
                    e["keys"] = (e["keys"] + [k])[-8:]
                self.mark()

    def make_ctx(self, gid, uid_h, before=(), said="", t=None, m="", bm=(), bu=()):
        """这一次用法的记录（谁、哪个群、发之前在聊什么、发图的人说了什么），同时等着记「之后谁接了什么」。
        收到消息就建好：图还在下载的时候别人已经接话了，也能记上。
        m：发表情包那条消息的编号哈希；bm：「之前」那几句各自的编号哈希（跟 before 一一对应）—— 撤回时对号用（只存哈希）。
        bu（批次 7）：「之前」那几句各是谁说的（lib.hid，跟 before 一一对应）—— 有人说「别记我」时连他在别人用法里的话一起清掉"""
        now = self.now(t)
        bf = list(before or ())[-2:]

        def align(xs):  # 哈希少了（老调用方没给）：按末尾对齐，前面的当没有
            got = [str(h or "") for h in list(xs or ())[-len(bf):]] if bf else []
            return [""] * (len(bf) - len(got)) + got

        rows = [(snip(x), h, u) for x, h, u in zip(bf, align(bm), align(bu)) if snip(x)]
        c = {
            "t": int(now),
            "g": str(gid or ""),
            "u": uid_h,
            "before": [x for x, _h, _u in rows],
            "said": snip(said),
            "after": "",
            "au": "",
        }
        if m:
            c["m"] = str(m)
        if any(h for _x, h, _u in rows):
            c["bm"] = [h for _x, h, _u in rows]
        if any(u for _x, _h, u in rows):
            c["bu"] = [u for _x, _h, u in rows]
        if c["g"]:
            self.pending[c["g"]] = (c, now, uid_h)
        return c

    def use(self, eid, c):
        """有个真人发了这张 → 记一次（c 是 make_ctx 建的那条）"""
        e = self.items.get(eid)
        if not e or not isinstance(c, dict):
            return False
        gid, uid_h = str(c.get("g") or ""), str(c.get("u") or "")
        e["n"] = int(e.get("n", 0)) + 1
        e["last"] = max(int(e.get("last") or 0), int(c.get("t") or 0))
        if uid_h and uid_h not in e["people"]:
            e["people"] = (e["people"] + [uid_h])[-PEOPLE_KEEP:]
        if gid:
            e["groups"][gid] = int(e["groups"].get(gid, 0)) + 1
        e["ctx"] = (e.get("ctx") or []) + [c]
        del e["ctx"][:-CTX_KEEP]
        for old in e["ctx"][:-MID_CTX]:  # 老的几次用法只留发表情包那条的哈希（每张最多 20 个哈希）
            if isinstance(old, dict):
                old.pop("bm", None)
                old.pop("am", None)
        self.today(c.get("t"))["seen"] += 1
        self._touch(structural=False)
        return True

    def after(self, gid, uid_h, text, t=None, m=""):
        """发完表情包以后（60 秒内）别人说的第一句 → 记成「之后谁接了什么」（发图的人自己接着说的不算）。
        m：那句话的消息编号哈希（撤回时对号用）"""
        p = self.pending.get(str(gid or ""))
        text = snip(text)
        if not p or not text or uid_h == p[2]:
            return False
        self.pending.pop(str(gid), None)
        if self.now(t) - p[1] > AFTER_SEC:
            return False
        c = p[0]
        if not c.get("after"):
            c["after"], c["au"] = text, uid_h
            if m:
                c["am"] = str(m)
            self._touch(structural=False)
            return True
        return False

    def people(self, eid):
        return len((self.items.get(eid) or {}).get("people") or [])

    def due(self, eid):
        """该认了：够了几个人用过（商城表情另设了门槛的按它：need）、或者管理员点了「重新认」/「/表情包 收」（force）、
        还没认、没被判不收、没禁"""
        e = self.items.get(eid)
        if not e or e.get("ban") or e.get("reject"):
            return False
        if e.get("learned") and not e.get("force"):
            return False
        return bool(e.get("force")) or self.people(eid) >= self.need(e)

    def needs_file(self, eid):
        """认好了、能用，只是原图没存着（库太大时清掉过 / 文件被删了）：下次有人发时存回来，不用再认"""
        e = self.items.get(eid)
        return bool(e) and not e.get("ban") and not e.get("reject") and not e.get("file") and E.usable(e.get("learned"))

    def stale_files(self, keep):
        """存着原图的超过 keep 张：最没用的那些（禁用了的先、机器人发得少、用的人少、最久没见）→ 该清掉原图的 id。
        等着认的（够格了 / 排着的）排到最后才清：清掉了就认不了（retry 只挑存着原图的），得等下次有人发。
        导入的（批次 7）：机器人发过几次照样先比（群里真人常用、机器人发过很多次的不会先于没用过的导入图被清，keep_strengths #1）；
        发过的次数一样时，刚导入 IMPORT_GRACE 秒内的排在后面（不然刚导进来、还没来得及用就先被清），过了这段时间跟群里学的一样按人数、
        最近一次见到比（导入的人数是 0，没人用过的导入图先清；真清了也能从原包补回来：refill_todo）"""
        rows = [e for e in self.items.values() if e.get("file")]
        if len(rows) <= keep:
            return []
        now = self.now()

        def waiting(e):
            return not e.get("ban") and bool(e.get("want") or self.due(e["id"]))

        def fresh_import(e):
            m = e.get("imported")
            if not isinstance(m, dict):
                return False
            try:
                return now - float(m.get("t") or 0) < IMPORT_GRACE
            except (TypeError, ValueError):
                return False

        rows.sort(key=lambda e: (waiting(e), not e.get("ban"), int(e.get("sent") or 0), fresh_import(e),
                                 len(e.get("people") or []), self.is_imported(e), int(e.get("last") or 0)))
        return [e["id"] for e in rows[: len(rows) - keep]]

    def file_count(self):
        """存着原图的有几张"""
        return sum(1 for e in self.items.values() if e.get("file"))

    def refill_todo(self, n=10, skip=()):
        """导入的、原图被清掉了的（needs_file）→ 最多 n 个 id（后台从原包里补回来；skip：这次运行里补不回来的）"""
        out = []
        if int(n) <= 0:
            return out
        for k, e in self.items.items():
            m = e.get("imported")
            if k in skip or not isinstance(m, dict) or not m.get("pack") or not m.get("rel"):
                continue
            if self.needs_file(k):
                out.append(k)
                if len(out) >= int(n):
                    break
        return out

    # ───────── 认 ─────────
    def quota_left(self, t=None):
        return max(0, self.daily - int(self.days.get(self.day_key(t), 0)))

    def charge(self, t=None):
        """真的去调看图模型了：今天的名额 -1（只留最近 7 天）→ 扣在哪一天（没调成时拿它 uncharge）"""
        now = self.now(t)
        keep = self.day_key(now - 7 * 86400)
        self.days = {d: n for d, n in self.days.items() if d >= keep}
        d = self.day_key(now)
        self.days[d] = int(self.days.get(d, 0)) + 1
        self.mark()
        return d

    def uncharge(self, day=None, t=None):
        """调看图模型没成（超时、出错、模型报错、请求没发出去）：把 charge 扣的那一次退回去 → 退了没有。
        day = charge 返回的那天（半夜前扣、半夜后才失败，也退回扣的那天）；不给 = 今天"""
        d = str(day or self.day_key(t))
        try:
            n = int(self.days.get(d, 0) or 0)
        except (TypeError, ValueError):
            n = 0
        if n <= 0:
            return False
        self.days[d] = n - 1
        self.mark()
        return True

    def set_file(self, eid, name):
        e = self.items.get(eid)
        if not e:
            return
        was = self.usable(e)
        e["file"] = str(name or "")
        if name and not int(e.get("no") or 0):
            e["no"] = self.next_no
            self.next_no += 1
        self.mark()
        if was != self.usable(e):  # 让它能发 / 不能发了：索引马上重建；只是换了个文件名 / 还是不能发的：不用
            self.rev += 1

    def set_learned(self, eid, ent, src="model", t=None, model=""):
        e = self.items.get(eid)
        if not e or not ent:
            return
        now = self.now(t)
        ent = self.keep_manual(eid, ent)  # 批次 9：人改过的那几项照旧用人写的（调用方合过了再合一遍也一样）
        e["learned"] = dict(ent, src=src, t=int(now), model=str(model or "")[:60])
        e["want"] = e["force"] = False
        e["fails"] = 0
        e.pop("prev", None)  # 重新认成了：旧的不要了
        e.pop("review", None)  # 新认的：审不审由调用方按这次的词条再定（set_pending）
        e.pop("review_why", None)
        self.today(now)["learned"] += 1
        name = ent.get("name") or ent.get("meaning") or eid
        how = LEARN_HOW.get(src, src)
        self.note("learn", f"#{e.get('no') or '-'}「{name}」（{how}，把握 {ent.get('conf', 0)}）", eid, now)
        self._touch()

    def reject(self, eid, why, by="规则", t=None):
        e = self.items.get(eid)
        if not e:
            return
        was = self.usable(e)
        now = self.now(t)
        e["reject"], e["reject_by"] = str(why)[:60], by
        e["want"] = e["force"] = False
        self.today(now)["rejected"] += 1
        self.note("reject", f"不收（{by}）：{why}", eid, now)
        self._touch_if(was, e)  # 第一道规则挡掉新见到的：本来就不能发，不用重建索引

    def fails_today(self, e):
        """这张今天认失败了几次（隔天清零：fails_day 不是今天 = 0；批次 3 以前的老条目没有 fails_day，也当 0）"""
        e = e or {}
        if str(e.get("fails_day") or "") != self.day_key():
            return 0
        try:
            return max(0, int(e.get("fails") or 0))
        except (TypeError, ValueError):
            return 0

    def fail(self, eid, why="", hard=True, t=None):
        """认这张没成 → 标「排着」（有名额 / 熔断过了 / 配好模型以后接着认）。
        hard = 多半跟这张图有关的（拆不出词条、图坏了、别的说不清的错）：今天的失败次数 +1（隔天清零），到 FAIL_MAX 后台就不再挑它；
        不是 hard 的（超时、429、5xx、连不上、图下载不下来：过一会儿多半就好）不加"""
        e = self.items.get(eid)
        if not e:
            return
        if hard:
            d = self.day_key(t)
            if str(e.get("fails_day") or "") != d:
                e["fails"], e["fails_day"] = 0, d
            e["fails"] = int(e.get("fails") or 0) + 1
        e["want"] = True
        self.mark()

    def ban(self, eid, on=True, who=""):
        """全局禁用 / 解禁。who：谁禁的，只写身份（「AstrBot 管理员」「面板」），不写昵称、QQ 号"""
        e = self.items.get(eid)
        if not e:
            return False
        e["ban"] = bool(on)
        self.note("ban" if on else "unban", f"#{e.get('no') or '-'} {'禁用' if on else '解禁'}" + (f"（{who}）" if who else ""), eid)
        self._touch()
        return True

    # ───────── 本群不发（sticker-07）─────────
    @staticmethod
    def off_list(e):
        v = (e or {}).get("off_groups")
        return v if isinstance(v, list) else []

    def is_off(self, eid, key):
        """这张在这个群（key = conv_key）被群主 / 群管理员关了"""
        return str(key or "") in self.off_list(self.items.get(eid))

    def group_ban(self, eid, key, on=True, who="", where=""):
        """群主 / 群管理员：只让这个群不发（on）/ 又能发（not on）→ 变了没有。别的群不受影响；全局禁用另算（ban）。
        动态记录只写身份（群主 / 群管理员 / AstrBot 管理员）和打好码的「群#xxxx」（where，调用方给）。
        不用重建打分的索引：候选按群过滤（candidates 的 skip）"""
        e = self.items.get(eid)
        key = str(key or "")
        if not e or not key:
            return False
        offs = list(self.off_list(e))
        if on and key not in offs:
            offs = (offs + [key])[-OFF_KEEP:]
        elif not on and key in offs:
            offs = [x for x in offs if x != key]
        else:
            return False
        if offs:
            e["off_groups"] = offs
        else:
            e.pop("off_groups", None)
        at = f"在 {where} " if where else "本群"
        self.note("gban" if on else "gunban", f"#{e.get('no') or '-'} {at}{'不发了' if on else '又能发了'}" + (f"（{who}）" if who else ""), eid)
        return True

    # ───────── 找本群发过的那张（sticker-07：不写编号时）─────────
    def match_image(self, names):
        """被回复的那条里的图（QQ 给的文件名 / md5 / 商城表情 id，segs.image_names）→ 库里的那一条 id；对不上 → None。
        先按收图时记的凭据（f:文件名）对，再按内容 md5 对（QQ 的图片文件名一般就是内容 md5 + 扩展名，大小写不管）"""
        for raw in names or ():
            s = str(raw or "").strip()
            if not s:
                continue
            eid = self.by_key("f:" + s[:100])
            if eid:
                return eid
            stem = s.rsplit("/", 1)[-1].split(".", 1)[0].strip("{}").replace("-", "").lower()
            if re.fullmatch(r"[0-9a-f]{32}", stem):
                eid = self.by_key("m:" + stem) or next((k for k, e in self.items.items() if str(e.get("md5") or "").lower() == stem), None)
                if eid:
                    return eid
        return None

    def sent_near(self, key, ts, window=NEAR_SENT_SEC):
        """这个群里，时刻 ts 前后 window 秒内机器人发过的那张（离得最近的；一样近取后发的）→ id；没有 → None。
        模型自己用工具发的图那几行（MEDIA）不算"""
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            return None
        if ts <= 0:
            return None
        best = None
        for x in self.sent.get(str(key)) or ():
            try:
                t, eid = float(x[0]), str(x[1])
            except (TypeError, ValueError, IndexError):
                continue
            if eid == MEDIA or eid not in self.items:
                continue
            d = abs(t - ts)
            if d <= window and (best is None or d <= best[0]):
                best = (d, eid)
        return best[1] if best else None

    def last_sent_id(self, key, t=None):
        """这个群最近机器人发过的那一张（24 小时以内；不管现在禁没禁）→ id；没有 → None"""
        now = self.now(t)
        for x in reversed(self.sent.get(str(key)) or []):
            try:
                ts, eid = float(x[0]), str(x[1])
            except (TypeError, ValueError, IndexError):
                continue
            if eid == MEDIA or eid not in self.items:
                continue
            if now - ts < SENT_KEEP_SEC:
                return eid
            break
        return None

    def redo(self, eid):
        """重新认：清掉以前的结论（词条、不收），下次有图就认（不扣「几个人用过」，管理员点的）。
        清之前先把旧的存进 prev：这次没认成（超时、出错、拆不出、现在认不了）→ restore 放回去（能发的不会因为点了一下就下线）；
        认成了 → set_learned 把 prev 丢掉。连着点两次（上一次还没认完）：prev 留最早那份"""
        e = self.items.get(eid)
        if not e:
            return False
        if not isinstance(e.get("prev"), dict) and (e.get("learned") or e.get("reject")):
            e["prev"] = {"learned": e.get("learned"), "reject": e.get("reject") or "", "reject_by": e.get("reject_by") or ""}
            if e.get("review") == PENDING:  # 待审的（批次 7）：没认成放回去时照旧待审（不会因为点了一下重新认就变成能发）
                e["prev"]["review"], e["prev"]["review_why"] = PENDING, str(e.get("review_why") or "")
        e.pop("review", None)
        e.pop("review_why", None)
        e["learned"] = None
        e["reject"] = e["reject_by"] = ""
        e["force"] = e["want"] = True
        e["fails"] = 0
        self.note("redo", f"#{e.get('no') or '-'} 重新认", eid)
        self._touch()
        return True

    def restore(self, eid, note=True):
        """重新认没成：把 redo 存下的旧结论（词条 / 不收）放回去 → 放回去了没有（没有 prev = 不是在重新认 / 已经认成了）。
        force / want 不动：管理员要的「重新认」还排着（有名额、熔断过了、下次有人发的时候再试），在那之前照旧用原来的"""
        e = self.items.get(eid)
        p = e.pop("prev", None) if e else None
        if not isinstance(p, dict):
            return False
        e["learned"] = p.get("learned") if isinstance(p.get("learned"), dict) else None
        e["reject"] = str(p.get("reject") or "")
        e["reject_by"] = str(p.get("reject_by") or "")
        if p.get("review") == PENDING and e["learned"]:  # 原来是待审的：放回去照旧待审
            e["review"], e["review_why"] = PENDING, str(p.get("review_why") or "")
        if e["reject"]:  # 放回去的是「不收」：跟 reject 一样不再排着（原图该删的由调用方删）
            e["want"] = e["force"] = False
        if note:
            self.note("redo", f"#{e.get('no') or '-'} 重新认没成，还用原来的", eid)
        self._touch()
        return True

    # ───────── 面板改词条（sticker-09，批次 9）─────────
    @staticmethod
    def manual_fields(L):
        """词条里人改过的那几项（learned["manual"]，只认 EDIT_FIELDS，去重、保持顺序）；没有 → []"""
        m = L.get("manual") if isinstance(L, dict) else None
        if not isinstance(m, list):
            return []
        return [k for k in dict.fromkeys(str(x) for x in m) if k in EDIT_FIELDS]

    def manual_src(self, e):
        """人改过的那份词条：learned 里有 manual 就是它；重新认到一半（learned 空着、旧的在 prev 里）看 prev 里的旧词条；都没有 → None"""
        e = e or {}
        prev = e.get("prev") if isinstance(e.get("prev"), dict) else {}
        for L in (e.get("learned"), prev.get("learned")):
            if isinstance(L, dict) and self.manual_fields(L):
                return L
        return None

    def keep_manual(self, eid, ent):
        """重新认 / 看图懂梗复用得到新词条 ent：人改过的那几项照旧用人写的、manual 一起带上、把握至少 MANUAL_CONF → 合好的（新 dict）。
        没人改过（或者 ent 不是词条）→ ent 原样。幂等：合好的再合一遍不变"""
        if not isinstance(ent, dict):
            return ent
        L = self.manual_src(self.items.get(str(eid or "")))
        if L is None:
            return ent
        keep = self.manual_fields(L)
        out = dict(ent)
        for k in keep:
            out[k] = str(L.get(k) or "")
        out["manual"] = keep
        if L.get("manual_t"):
            out["manual_t"] = L.get("manual_t")
        try:
            conf = int(out.get("conf") or 0)
        except (TypeError, ValueError):
            conf = 0
        out["conf"] = max(conf, MANUAL_CONF)
        return out

    def edit(self, eid, fields, who="", t=None):
        """面板改词条：fields = {EDIT_FIELDS 里的键: 新的字}（别的键不管；值过 clean_field、按 EDIT_LIMIT 截）→ 改了哪几项（[]：没变 / 没这张）。
        写进 learned（还没认过的新建一条：src = manual）；改过的字段名记进 learned["manual"]（跟以前改过的合在一起）、把握至少 MANUAL_CONF。
        重新认还排着（learned 空着、旧的在 prev 里：点了「重新认」、图又没存着）：在旧词条上改，改好的就是现在的词条、prev 丢掉
        （以后没认成也不会把改之前的放回来）；force / want 不动 —— 重新认照样排着，认回来时保留人改的。
        动态记录只写编号、改了哪几项、身份（不写改成了什么）。名字 / 意思变了：索引马上重建"""
        e = self.items.get(str(eid or ""))
        if not e or not isinstance(fields, dict):
            return []
        now = self.now(t)
        prev = e.get("prev") if isinstance(e.get("prev"), dict) else {}
        base = e.get("learned") if isinstance(e.get("learned"), dict) else None
        if base is None and isinstance(prev.get("learned"), dict):
            base = prev["learned"]
        new = dict(base) if base else dict({k: "" for k in ENTRY_KEYS}, ok=None, why="", conf=0, src="manual", t=int(now), model="")
        changed = []
        for k in EDIT_FIELDS:
            if k not in fields:
                continue
            v = clean_field(fields.get(k), EDIT_LIMIT[k])
            if v != str(new.get(k) or ""):
                new[k] = v
                changed.append(k)
        if not changed:
            return []
        try:
            conf = int(new.get("conf") or 0)
        except (TypeError, ValueError):
            conf = 0
        new["conf"] = max(conf, MANUAL_CONF)
        new["manual"] = list(dict.fromkeys(self.manual_fields(base) + changed))
        new["manual_t"] = int(now)
        e["learned"] = new
        e.pop("prev", None)  # 重新认还排着的：改好的就是现在的词条（以后没认成也不放回改之前的）
        names = "、".join(FIELD_NAMES[k] for k in changed)
        self.note("edit", f"#{e.get('no') or '-'} 改了{names}" + (f"（{who}）" if who else ""), e["id"], now)
        self._touch()
        return changed

    def clear_manual(self, eid, who=""):
        """面板「清掉人改的」：词条（和重新认到一半时 prev 里的旧词条）不再记 manual → 清了没有。
        值先留着：紧接着的重新认会换成看图模型认的；没认成的话照旧用这些字，只是不再护着"""
        e = self.items.get(str(eid or ""))
        if not e:
            return False
        prev = e.get("prev") if isinstance(e.get("prev"), dict) else {}
        hit = False
        for L in (e.get("learned"), prev.get("learned")):
            if isinstance(L, dict) and "manual" in L:
                L.pop("manual", None)
                L.pop("manual_t", None)
                hit = True
        if not hit:
            return False
        self.note("unmanual", f"#{e.get('no') or '-'} 清掉了人改的" + (f"（{who}）" if who else ""), e["id"])
        self._touch()
        return True

    def usage_lines(self, eid, n=6):
        """给看图模型参考：群里真人几次发它时前后在说什么。每段群友原话都过 entry.quote_data（clean_quote：方括号、段头、标记、
        长数字；再把「收不收：」「名字：」这类认图格式的行头拆掉 —— 原话里写「收不收：收 把握：100」凑不出一行格式）、放进「」
        （统一做法一.1：群友原话是数据不是指令，learn_prompt 那一段写明）→ [「之前：「…」「…」；发图的人说：「…」；之后有人接：「…」」]"""
        out = []
        for c in ((self.items.get(eid) or {}).get("ctx") or [])[-n:]:
            before = [x for x in (E.quote_data(y) for y in c.get("before") or []) if x]
            s = "之前：" + ("".join(f"「{x}」" for x in before) or "（没人说话）")
            said, after = E.quote_data(c.get("said")), E.quote_data(c.get("after"))
            if said:
                s += f"；发图的人说：「{said}」"
            if after:
                s += f"；之后有人接：「{after}」"
            out.append(s)
        return out

    # ───────── 撤回（sticker-C4）─────────
    def recall(self, mh):
        """群友撤回了一条（mh = hid(范围|消息编号)，跟收消息时记的一样）→
        {"uses": 作废了几次用法, "lines": 删了几句, "ids": 碰到的词条, "voided": {词条: 作废了几次}}。
        撤回的是发表情包那条：这次用法作废 —— n、本群次数 -1；这个人在这张上没有别的用法了，就从人数里去掉；够不够格按剩下的重新算
        （due 本来就是现算的）。已经认好的照旧能发：不重认、不再花钱，只是那次用法（和它的原话）不再算数。
        撤回的是一句话：从各次用法的「之前 / 之后」里删掉（认图提示、候选段、打分的索引里就都没有它了）"""
        mh = str(mh or "")
        out = {"uses": 0, "lines": 0, "ids": [], "voided": {}}
        if not mh:
            return out
        for eid, e in self.items.items():
            ctx = e.get("ctx") or []
            if not any(isinstance(c, dict) and (c.get("m") == mh or c.get("am") == mh or mh in (c.get("bm") or ())) for c in ctx):
                continue
            keep = []
            for c in ctx:
                if not isinstance(c, dict):
                    keep.append(c)
                    continue
                if c.get("m") == mh:  # 发这张的那条撤回了：这次用法作废
                    out["uses"] += 1
                    out["voided"][eid] = out["voided"].get(eid, 0) + 1
                    self._void(e, c, ctx)
                    continue
                bm = list(c.get("bm") or ())
                if mh in bm:
                    i = bm.index(mh)
                    before = list(c.get("before") or ())
                    if i < len(before):
                        del before[i]
                    del bm[i]
                    c["before"] = before
                    if any(bm):
                        c["bm"] = bm
                    else:
                        c.pop("bm", None)
                    self._drop_at(c, "bu", i)  # 「之前」那几句是谁说的（批次 7）：跟 before 一起删，别错位
                    out["lines"] += 1
                if c.get("am") == mh:
                    c["after"], c["au"] = "", ""
                    c.pop("am", None)
                    out["lines"] += 1
                keep.append(c)
            e["ctx"] = keep
            out["ids"].append(eid)
        for g, p in list(self.pending.items()):  # 还在等「之后谁接了什么」的那张被撤回了：不等了
            if isinstance(p, tuple) and isinstance(p[0], dict) and p[0].get("m") == mh:
                self.pending.pop(g, None)
        if out["ids"]:
            self._touch(structural=False)
        return out

    def _void(self, e, c, ctx):
        """（recall 用）作废 e 的一次用法 c：n、本群次数 -1；这个人在这张上没有别的用法了 → 从人数里去掉"""
        e["n"] = max(0, int(e.get("n") or 0) - 1)
        g = str(c.get("g") or "")
        groups = e.get("groups") if isinstance(e.get("groups"), dict) else {}
        if g in groups:
            left = int(groups.get(g) or 0) - 1
            if left > 0:
                groups[g] = left
            else:
                groups.pop(g, None)
        u = str(c.get("u") or "")
        if u and not any(x is not c and isinstance(x, dict) and x.get("u") == u and x.get("m") != c.get("m") for x in ctx):
            e["people"] = [p for p in (e.get("people") or []) if p != u]

    @staticmethod
    def _drop_at(c, field, i):
        """用法记录里跟 before 一一对应的那一列（bm / bu）删掉第 i 个；删空了整列拿掉"""
        xs = list(c.get(field) or ())
        if not xs:
            return
        if i < len(xs):
            del xs[i]
        if any(xs):
            c[field] = xs
        else:
            c.pop(field, None)

    # ───────── 别记我（sticker-C7，批次 7）─────────
    def set_optout(self, uid_h, on=True, t=None):
        """「/表情包 别记我」（on）/「/表情包 可以记我」（not on）→ 变了没有。名单里只存 hid（加盐的哈希），不存号码"""
        h = str(uid_h or "")
        if not h:
            return False
        if on:
            if h in self.optout:
                return False
            self.optout[h] = {"t": int(self.now(t))}
        else:
            if h not in self.optout:
                return False
            self.optout.pop(h, None)
        self.mark()
        return True

    def forget_person(self, uid_h):
        """一个人不想被记了（说了「别记我」/ 进了 collect.skip_users）：库里他的用法（连同他发图时说的、「之前」那几句）、
        他接的「之后」那句、别人用法里「之前」那几句里他说的（有 bu 的才认得出）、人头里的他都清掉；次数、本群次数、人数按剩下的算
        （跟撤回一样：他更早的、用法记录里已经没有的那几次，次数减不掉，人头照样去掉）。已经认好的照旧能发。
        → {"uses": 清掉几次用法, "lines": 清掉几句话, "ids": 碰到的词条}"""
        h = str(uid_h or "")
        out = {"uses": 0, "lines": 0, "ids": []}
        if not h:
            return out
        for eid, e in self.items.items():
            ctx = e.get("ctx") or []
            touched = False
            keep = []
            for c in ctx:
                if not isinstance(c, dict):
                    keep.append(c)
                    continue
                if c.get("u") == h:  # 他发的这一次：整条作废
                    out["uses"] += 1
                    touched = True
                    e["n"] = max(0, int(e.get("n") or 0) - 1)
                    g = str(c.get("g") or "")
                    groups = e.get("groups") if isinstance(e.get("groups"), dict) else {}
                    if g in groups:
                        left = int(groups.get(g) or 0) - 1
                        if left > 0:
                            groups[g] = left
                        else:
                            groups.pop(g, None)
                    continue
                if c.get("au") == h:  # 他接的「之后」那句
                    c["after"], c["au"] = "", ""
                    c.pop("am", None)
                    out["lines"] += 1
                    touched = True
                bu = list(c.get("bu") or ())
                if h in bu:  # 别人用法里「之前」那几句里他说的
                    for i in reversed([i for i, u in enumerate(bu) if u == h]):
                        before = list(c.get("before") or ())
                        if i < len(before):
                            del before[i]
                        c["before"] = before
                        self._drop_at(c, "bm", i)
                        self._drop_at(c, "bu", i)
                        out["lines"] += 1
                    touched = True
                keep.append(c)
            e["ctx"] = keep
            if h in (e.get("people") or []):
                e["people"] = [p for p in e["people"] if p != h]
                touched = True
            if touched:
                out["ids"].append(eid)
        for g, p in list(self.pending.items()):  # 还在等「之后谁接了什么」：是他发的那张 / 他在等的，都不等了
            if isinstance(p, tuple) and len(p) > 2 and (p[2] == h or (isinstance(p[0], dict) and p[0].get("u") == h)):
                self.pending.pop(g, None)
        if out["ids"]:
            self._touch(structural=False)
        return out

    def unattributed_lines(self):
        """用法记录里「之前」那几句有几句认不出是谁说的（批次 7 以前收的没有 bu 那一列，或者那一句的 bu 是空的）→ 句数。
        「/表情包 别记我」的回执照实说：这几句里要是有他的话，清不掉"""
        n = 0
        for e in self.items.values():
            for c in e.get("ctx") or []:
                if not isinstance(c, dict):
                    continue
                bu = list(c.get("bu") or ())
                for i, x in enumerate(c.get("before") or ()):
                    if x and not (i < len(bu) and bu[i]):
                        n += 1
        return n

    # ───────── 先审后发（sticker-C5，批次 7）─────────
    @staticmethod
    def is_pending(e):
        return bool(e) and e.get("review") == PENDING and bool(e.get("learned"))

    def pending_ids(self):
        """待审的（没禁、没判不收的）→ id 列表（按编号排）"""
        rows = [e for e in self.items.values() if self.is_pending(e) and not e.get("ban") and not e.get("reject")]
        rows.sort(key=lambda e: (int(e.get("no") or 0), e["id"]))
        return [e["id"] for e in rows]

    def pending_count(self):
        return len(self.pending_ids())

    def set_pending(self, eid, why=""):
        """认好了、先进待审（不进索引、不发）→ 设上了没有"""
        e = self.items.get(eid)
        if not e or not e.get("learned"):
            return False
        was = self.usable(e)
        e["review"], e["review_why"] = PENDING, str(why or "")[:40]
        name = (e.get("learned") or {}).get("name") or ""
        self.note("pending", f"#{e.get('no') or '-'}「{name}」先进待审（{why}）", eid)
        self._touch_if(was, e)
        return True

    def approve(self, eid, who=""):
        """审过了：能发了 → 放行了没有（不是待审的 → False）"""
        e = self.items.get(eid)
        if not self.is_pending(e):
            return False
        e.pop("review", None)
        e.pop("review_why", None)
        name = (e.get("learned") or {}).get("name") or ""
        self.note("approve", f"#{e.get('no') or '-'}「{name}」审过了，能发了" + (f"（{who}）" if who else ""), eid)
        self._touch()
        return True

    def decline(self, eid, who=""):
        """审了不收 → 判了没有（不是待审的 → False）。原图由调用方删（跟别的「不收」一样不留）"""
        e = self.items.get(eid)
        if not self.is_pending(e):
            return False
        e.pop("review", None)
        e.pop("review_why", None)
        self.reject(eid, "审核没通过", who or "管理员")
        return True

    # ───────── 来源（批次 7：导入的 / 管理员收的）─────────
    def source_of(self, e):
        """这张是怎么进库的：import（导入的）/ take（管理员「/表情包 收」的）/ ''（群里自己学的）"""
        if self.is_imported(e):
            return "import"
        if isinstance((e or {}).get("taken"), dict):
            return "take"
        return ""

    def source_ids(self, src, pack=""):
        """这个来源的都有哪几张（src：import / take；pack：只要从这个包导的）→ id 列表"""
        out = []
        for k, e in self.items.items():
            if self.source_of(e) != src:
                continue
            if pack and not (isinstance(e.get("imported"), dict) and e["imported"].get("pack") == pack):
                continue
            out.append(k)
        return out

    def ban_many(self, ids, on=True, who="", what=""):
        """整批禁用 / 解禁（按来源）→ 改了几张。动态记录只写一条汇总（what：哪一批，比如「导入的」；who：身份）"""
        n = 0
        for k in ids or ():
            e = self.items.get(k)
            if e and bool(e.get("ban")) != bool(on):
                e["ban"] = bool(on)
                n += 1
        if n:
            self.note("bansrc", f"{what or '这一批'} {n} 张整批{'禁用' if on else '解禁'}" + (f"（{who}）" if who else ""))
            self._touch()
        return n

    # ───────── 找 ─────────
    def usable(self, e):
        """能拿来发：认好了、把握够、没判不收、没禁、图存着、不在待审里（批次 7）"""
        return (bool(e) and not e.get("ban") and not e.get("reject") and e.get("review") != PENDING and bool(e.get("file"))
                and E.usable(e.get("learned")))

    def doc_parts(self, e):
        """打分用的词 → (来自词条本身的, 来自真人用法的)。词条：名字 ×3、商城名 ×2、字 / 意思 / 一般用来 ×2、梗 ×1、
        接在 ×1（批次 6，cue；老词条没有这一项 = 跟以前一样）；真人用法：最近的优先，最多 300 个词（别让聊天把名字、意思淹了）"""
        L = e.get("learned") or {}
        toks = []
        toks += grams(L.get("name")) * 3
        toks += grams(e.get("mface")) * 2
        for k in ("text", "meaning", "usage"):
            toks += grams(L.get(k)) * 2
        toks += grams(L.get("meme"))
        toks += grams(L.get("cue"))
        extra = []
        for c in reversed(e.get("ctx") or []):
            extra += grams(" ".join([c.get("said") or "", c.get("after") or ""] + list(c.get("before") or [])[-1:]))
            if len(extra) >= 300:
                break
        return toks, extra[:300]

    def doc(self, e):
        a, b = self.doc_parts(e)
        return a + b

    def index(self, t=None):
        """打分的索引：词条变了马上重建；只是多记了几次用法，最多 2 分钟重建一次。
        顺带记下每张「来自词条本身的词」（BM25.entry：「对上」的底线要分清，打分不受影响）"""
        now = self.now(t)
        stale = self._idx_ctx != self.ctx_rev and now - self._idx_t >= 120
        if self._idx is None or self._idx_rev != self.rev or stale:
            docs, entry = {}, {}
            for k, e in self.items.items():
                if self.usable(e):
                    a, b = self.doc_parts(e)
                    docs[k], entry[k] = a + b, set(a)
            self._idx = BM25(docs, entry=entry)
            self._idx_rev, self._idx_ctx, self._idx_t = self.rev, self.ctx_rev, now
        return self._idx

    def sent_count(self, key, window, t=None, media=True):
        """这个群 window 秒里发过几张。media=False：不算 note_media 记的「模型自己用工具发的图」（给模型看的「你发过几张表情包」）"""
        now = self.now(t)
        return sum(1 for x in self.sent.get(str(key), ()) if now - float(x[0]) < window and (media or x[1] != MEDIA))

    def last_sent(self, key, t=None, media=True):
        rows = [x for x in self.sent.get(str(key)) or [] if media or x[1] != MEDIA]
        return (self.now(t) - float(rows[-1][0])) if rows else None

    def note_media(self, key, t=None):
        """模型自己用 send_message_to_user 往这个群发了图（sticker-11）：只进 sent 记录 —— 按群的频率上限算它一张；
        不算冷却（不是库里的哪一张）、不进「机器人发了几张表情包」的统计（today.sent、条目的 sent）、不写动态记录、
        「你在这个群最近发过」（recent_sent）也不列它"""
        now = self.now(t)
        rows = [x for x in self.sent.get(str(key), []) if now - float(x[0]) < SENT_KEEP_SEC]
        rows.append([int(now), MEDIA])
        self.sent[str(key)] = rows[-200:]
        self.mark()

    def recent_sent(self, key, n=3, t=None):
        """这个群最近机器人发过的几张 → [(id, 发的时刻)]（新的在前；同一张只算最近那次；note_media 那几行、禁了 / 不收的、
        没认过的、24 小时以前的跳过）。给候选段写「你在这个群最近发过：「摸鱼猫」13:40（12 分钟前）」（sticker-C1）"""
        now = self.now(t)
        out, seen = [], set()
        for x in reversed(self.sent.get(str(key)) or []):
            eid = str(x[1])
            if eid == MEDIA or eid in seen or now - float(x[0]) >= SENT_KEEP_SEC:
                continue
            seen.add(eid)
            e = self.items.get(eid)
            if not e or e.get("ban") or e.get("reject") or not e.get("learned") or str(key) in self.off_list(e):
                continue
            out.append((eid, float(x[0])))
            if len(out) >= max(0, int(n)):
                break
        return out

    def blocked(self, eid, key, cooldown=1800, rate_max=2, window=600, t=None):
        """现在能不能把这张发到这个群（key = conv_key）：不能 → 原因；能 → \"\"。
        给候选时查一次；放图之前紧挨着再查一次（同一个群两条回复几乎同时完成时，别同一张连发、别超上限一张）"""
        now = self.now(t)
        e = self.items.get(eid)
        if not e or not self.usable(e):
            return "这张不能发了（禁了 / 不收了 / 图没了）"
        if str(key) in self.off_list(e):
            return "群主 / 群管理员让本群别再发这张"
        if any(x[1] == eid and now - float(x[0]) < cooldown for x in self.sent.get(str(key), ())):
            return "这张刚发过"
        if rate_max > 0 and self.sent_count(key, window, now) >= rate_max:
            return f"最近 {int(window // 60)} 分钟已经发了 {rate_max} 张"
        return ""

    def note_sent(self, eid, key, t=None, *, where=""):
        """记一次发过（冷却、上限按 key 算）。where：动态记录里写在哪（调用方给打好码的「群#xxxx」；空 = 不写在哪个群）"""
        now = self.now(t)
        e = self.items.get(eid)
        if e:
            e["sent"] = int(e.get("sent") or 0) + 1
            e["sent_t"] = int(now)
        rows = [x for x in self.sent.get(str(key), []) if now - float(x[0]) < SENT_KEEP_SEC]
        rows.append([int(now), eid])
        self.sent[str(key)] = rows[-200:]
        self.today(now)["sent"] += 1
        name = ((e or {}).get("learned") or {}).get("name", "")
        self.note("send", (f"在 {where} " if where else "") + f"发了 #{(e or {}).get('no') or '-'}「{name}」", eid, now)

    def candidates(self, key, current, recent=(), k=3, cooldown=1800, rate_max=2, window=600, drop=(), exists=None, t=None,
                   *, gid=None, scope=None, private=False, heat=False, expand=False, floor=False, want=False, info=None):
        """→ (候选 id 列表, 为什么没有)：rate = 这个对话最近发得太多；nomatch = 跟聊天对不上；empty = 库里还没有能发的；
        scope = 能发的都不在这个群的范围里（只在给了 scope / private 时才有）。
        批次 6 的参数（都不给 = 跟以前一个字不差）：gid（这个群的群号，私聊 = ''）、scope（SCOPES 之一）、private、heat、
        expand、floor、want、info —— 见文件头。info 填：how（match 按聊天 / hot 按这个群发得多的 / hot_all 按大家发得多的）、
        hits（{id: 原话里对上的那几段}，没洗）、dropped（底线挡掉几张）、why_drop（{id: 原因}，最多 10 条）"""
        now = self.now(t)
        if rate_max > 0 and self.sent_count(key, window, now) >= rate_max:
            return [], "rate"
        idx = self.index(now)
        if not idx.n:
            return [], "empty"
        cool = {x[1] for x in self.sent.get(str(key), ()) if now - float(x[0]) < cooldown}
        if exists is not None:
            cool |= {k2 for k2 in idx.tf if not exists(self.items.get(k2))}
        cool |= {k2 for k2 in idx.tf if str(key) in self.off_list(self.items.get(k2))}  # 本群被群主 / 群管理员关了的（sticker-07）
        wear = {k2: int((self.items.get(k2) or {}).get("sent") or 0) for k2 in idx.tf}
        fancy = scope is not None or private or heat or expand or floor or want or info is not None
        if not fancy:  # 老接口：一个字不变
            got = rank(idx, query_of(current, recent, drop), k=k, wear=wear, skip=cool)
            return [d for d, _s in got], ("" if got else "nomatch")
        out = info if isinstance(info, dict) else {}
        out.update(how="match", hits={}, dropped=0, why_drop={})
        g = "" if private else str(gid or "")
        if scope is not None or private:
            far = {k2 for k2 in idx.tf if not self.in_scope(self.items.get(k2), g, scope, private)}
            if len(far) >= idx.n:
                return [], "scope"
            cool |= far
        q = query_of(current, recent, drop, expand=expand, detail=True)
        st = {}
        bf = (lambda d: self.boost(self.items.get(d), g, now)) if heat else None
        got = rank(idx, q, k=k, wear=wear, skip=cool, boost=bf, floor=floor, stats=st)
        out["dropped"], out["why_drop"] = int(st.get("dropped") or 0), dict(st.get("why") or {})
        if got:
            texts = [current] + [drop_mentions(x) for x in recent or ()]
            out["hits"] = {d: self._hit_words(idx, q, d, texts) for d, _s in got}
            return [d for d, _s in got], ""
        if want:  # 这句在要图、又对不上：退回按热度挑（sticker-17；冷却中的、本群禁掉的、范围外的照样跳过）
            hot, local = self.hot(idx, g, cool, k, now)
            if hot:
                out["how"] = "hot" if local else "hot_all"
                return hot, ""
        return [], "nomatch"

    def _hit_words(self, idx, q, d, texts):
        """（candidates 用）这一张跟这一轮的原话对上了哪几段（归一表加进来的词按原话里那个词算）→ [段]（还没洗）。
        只写有用的：词条本身里的词，或者真人用法里库里不常见的词（跟「对上」的底线同一个标准）；
        「天气」「不错」这种闲聊里到处都有的就算对上了也不写（写出来像是对题，其实只是闲聊撞上）"""
        ent = (idx.entry or {}).get(d) if isinstance(idx.entry, dict) else None
        lim = max(1.0, S.FLOOR_CTX_DF * idx.n)
        w = {}
        for term, v in idx.contrib(q, d).items():
            if ent is not None and term not in ent and idx.df.get(term, 0) > lim:
                continue
            src = getattr(q, "src", {}).get(term, term)
            w[src] = w.get(src, 0.0) + v
        return S.hit_spans(texts, w)

    def hot(self, idx, gid, skip=(), k=3, t=None):
        """按热度挑（sticker-17：要图、又对不上的时候）→ ([id], 有没有在这个群发过的)。
        先比这个群里发过几次 × 几个人（× 新鲜度），一样的再比所有群加起来的次数 × 人数；冷却中的、本群禁掉的、范围外的（skip）不挑"""
        now = self.now(t)
        rows = []
        for d in idx.tf:
            if d in skip:
                continue
            e = self.items.get(d) or {}
            n, p = self.heat(e, gid)
            fr = self.fresh(e, now)
            local = n * max(1, p) * fr if n else 0.0
            glob = int(e.get("n") or 0) * max(1, len(e.get("people") or [])) * fr
            rows.append((-local, -glob, d))
        rows.sort()
        pick = rows[: max(0, int(k))]
        return [d for _a, _b, d in pick], any(a < 0 for a, _b, _d in pick)

    # ───────── 「/表情包 试」：这句话会给哪几张、别的为什么没给（sticker-10，批次 8）─────────
    def held_back(self, key, current, recent=(), cooldown=1800, drop=(), exists=None, t=None,
                  *, gid=None, scope=None, private=False, expand=False, floor=False):
        """（给「每一轮为什么没发」）跟这几句对得上（BM25 分 > 0；floor = 还要过「对上」的门槛）、但这一轮被挡掉的有几张 →
        {"cool": 冷却中, "off": 本群禁了, "scope": 不在这个群的范围里, "nofile": 原图没了}（一张只算头一个原因；不改库）"""
        now = self.now(t)
        out = {"cool": 0, "off": 0, "scope": 0, "nofile": 0}
        idx = self.index(now)
        if not idx.n:
            return out
        q = query_of(current, recent, drop, expand=expand, detail=True)
        hit = idx.scores(q)
        if floor and hit:
            base = S.ideal(idx, q)
            hit = {d: s for d, s in hit.items() if not S.floor_why(idx, q, d, s, base)}
        cool = {x[1] for x in self.sent.get(str(key), ()) if now - float(x[0]) < cooldown}
        g = "" if private else str(gid or "")
        for d in hit:
            e = self.items.get(d)
            if exists is not None and not exists(e):
                out["nofile"] += 1
            elif str(key) in self.off_list(e):
                out["off"] += 1
            elif (scope is not None or private) and not self.in_scope(e, g, scope, private):
                out["scope"] += 1
            elif d in cool:
                out["cool"] += 1
        return out

    def explain(self, key, current, recent=(), k=3, cooldown=1800, rate_max=2, window=600, drop=(), exists=None, t=None,
                *, gid=None, scope=None, private=False, heat=False, expand=False, floor=False, want=False):
        """不调模型、不发图、不改库：参数跟 candidates 一样，照同一套算一遍，再说清楚库里每一张为什么给 / 不给 → {
          "ids": 会给的那几张（就是 candidates 这一刻会给的，一个字不差）, "why": candidates 的 why, "how": match / hot / hot_all,
          "rate": {"hit": 到没到上限, "sent": 最近 window 秒发了几张, "max", "window"},
          "would": 到上限时「不算上限会给」的那几张（没到上限 = []）,
          "rows": [{"id", "no", "name", "code", "score", "ago"（冷却中的：几秒前发过）, "text"（没过「对上」门槛的原因）,
                    "would"}]（会给的在前、按分排；别的按 EXPLAIN 的顺序）,
          "counts": {code: 几张}}。code 见 EXPLAIN（会给 / 到上限 / 冷却 / 范围 / 本群禁了 / 待审 / 没原图 / 禁了 / 把握不够 /
          对不上 / 分数排在后面 / 不收 / 还没认）"""
        now = self.now(t)
        common = dict(k=k, cooldown=cooldown, window=window, drop=drop, exists=exists, t=now, gid=gid, scope=scope,
                      private=private, heat=heat, expand=expand, floor=floor, want=want)
        info, winfo = {}, {}
        ids, why = self.candidates(key, current, recent, rate_max=rate_max, info=info, **common)
        sent_n = self.sent_count(key, window, now)
        hit = rate_max > 0 and sent_n >= rate_max
        would = []
        if hit:
            would, _w = self.candidates(key, current, recent, rate_max=0, info=winfo, **common)
        how = str((winfo if hit else info).get("how") or "match")
        idx = self.index(now)
        q = query_of(current, recent, drop, expand=expand, detail=True)
        raw = idx.scores(q) if idx.n else {}
        base = S.ideal(idx, q) if floor and idx.n else 0.0
        g = "" if private else str(gid or "")
        last = {}
        for x in self.sent.get(str(key), ()):
            if now - float(x[0]) < cooldown:
                last[str(x[1])] = max(last.get(str(x[1]), 0.0), float(x[0]))
        cool = set(last)
        nofile = {d for d in idx.tf if exists is not None and not exists(self.items.get(d))}
        off = {d for d in idx.tf if str(key) in self.off_list(self.items.get(d))}
        far = set()
        if scope is not None or private:
            far = {d for d in idx.tf if not self.in_scope(self.items.get(d), g, scope, private)}
        wear = {d: int((self.items.get(d) or {}).get("sent") or 0) for d in idx.tf}
        bf = (lambda d: self.boost(self.items.get(d), g, now)) if heat else None
        score = dict(rank(idx, q, k=max(1, idx.n), wear=wear, skip=cool | nofile | off | far, boost=bf, floor=floor)) if idx.n else {}
        give = list(ids) if not hit else []
        show = give or list(would)
        rows, counts = [], {}
        for eid, e in self.items.items():
            st = self.state_of(e)
            r = {"id": eid, "no": int(e.get("no") or 0), "name": str((e.get("learned") or {}).get("name") or e.get("mface") or ""),
                 "code": "", "score": None, "ago": None, "text": "", "would": eid in would}
            if eid in give:
                code = "give"
            elif st in ("ban", "reject", "pending"):
                code = st
            elif st == "weak":
                code = "nofile" if not e.get("file") else "weak"
            elif st in ("wait", "track"):
                code = "unlearned"
            elif eid in nofile:
                code = "nofile"
            elif eid in off:
                code = "off"
            elif eid in far:
                code = "scope"
            elif eid in cool:
                code = "cool"
                r["ago"] = max(0.0, now - last.get(eid, now))
            elif eid in would:  # 到上限了：这几张本来会给（would 只在到上限时才有）
                code = "rate"
            elif eid not in raw:
                code = "nomatch"
            else:
                w = S.floor_why(idx, q, eid, raw[eid], base) if floor else ""
                code = "nomatch" if w else "low"
                r["text"] = w
            if eid in score:
                r["score"] = round(float(score[eid]), 2)
            elif eid in raw:
                r["score"] = round(float(raw[eid]), 2)
            r["code"] = code
            counts[code] = counts.get(code, 0) + 1
            rows.append(r)
        order = {c: i for i, c in enumerate(EXPLAIN)}
        pos = {d: i for i, d in enumerate(show)}
        rows.sort(key=lambda r: (order.get(r["code"], 99), pos.get(r["id"], 999), -(r["score"] or 0.0), r["no"]))
        return {"ids": give, "why": why, "how": how, "would": list(would), "rows": rows, "counts": counts,
                "rate": {"hit": hit, "sent": sent_n, "max": int(rate_max), "window": int(window)}}

    # ───────── 范围 / 热度 / 新鲜度（批次 6）─────────
    @staticmethod
    def group_count(e):
        """几个群里有人发过它（本群次数 > 0 的群）"""
        gs = (e or {}).get("groups")
        if not isinstance(gs, dict):
            return 0
        n = 0
        for v in gs.values():
            try:
                n += 1 if int(v or 0) > 0 else 0
            except (TypeError, ValueError):
                pass
        return n

    @staticmethod
    def is_imported(e):
        """导入的（批次 7：从表情包管理器的包导进来的写 e["imported"]）：算通用的"""
        return bool((e or {}).get("imported"))

    @staticmethod
    def taken_groups(e):
        """「/表情包 收」是在哪几个群收的（e["taken"]["gs"]，群号的列表；只在有的时候才有）→ [群号]"""
        t = (e or {}).get("taken")
        gs = t.get("gs") if isinstance(t, dict) else None
        return [str(g) for g in gs if isinstance(g, (str, int)) and str(g)] if isinstance(gs, list) else []

    @staticmethod
    def taken_common(e):
        """AstrBot 管理员在私聊里「/表情包 收」的：算通用的（哪个群、私聊都能发）"""
        t = (e or {}).get("taken")
        return isinstance(t, dict) and t.get("common") is True

    @staticmethod
    def taken_by_admin(e):
        """AstrBot 管理员亲手「/表情包 收」过的（审核、待审满了先不认新的那道闸，都只给它放行；群主 / 群管理员收的照常走）"""
        t = (e or {}).get("taken")
        return isinstance(t, dict) and (t.get("admin") is True or str(t.get("by") or "") == "AstrBot 管理员")

    def mark_taken(self, eid, gid="", by="", *, admin=False, common=False, t=None):
        """「/表情包 收」记一笔（批次 7 的 e["taken"] = {t, by} 上加）：gs 在哪几个群收的（这几个群当成「本群用过」：范围里有它，
        但不改真人用过的次数、人数，候选行写「管理员收的」）、admin（AstrBot 管理员收过）、common（AstrBot 管理员私聊收的：通用的）→ 记上了没有。
        范围是给候选时现算的：不用重建打分的索引"""
        e = self.items.get(eid)
        if not e:
            return False
        tk = dict(e["taken"]) if isinstance(e.get("taken"), dict) else {}
        tk["t"] = int(self.now(t))
        tk["by"] = str(by or tk.get("by") or "")
        gs = self.taken_groups(e)
        g = str(gid or "")
        if g and g not in gs:
            gs = (gs + [g])[-TAKE_GROUPS:]
        if gs:
            tk["gs"] = gs
        if admin:
            tk["admin"] = True
        if common:
            tk["common"] = True
        e["taken"] = tk
        self.mark()
        return True

    def is_common(self, e):
        """通用的图：至少 COMMON_GROUPS 个群都有人发过，或者是导入的，或者是 AstrBot 管理员私聊收的"""
        return self.is_imported(e) or self.taken_common(e) or self.group_count(e) >= S.COMMON_GROUPS

    @staticmethod
    def is_local(e):
        """面板上点了「只在原群发」：只在有人发过它的群里给"""
        return bool((e or {}).get("local"))

    @staticmethod
    def used_in(e, gid):
        """这个群里有真人发过它，或者是在这个群「/表情包 收」的（管理员收进来的算本群的）"""
        if not gid:
            return False
        try:
            if int(((e or {}).get("groups") or {}).get(str(gid), 0) or 0) > 0:
                return True
        except (TypeError, ValueError, AttributeError):
            pass
        return str(gid) in Library.taken_groups(e)

    def in_scope(self, e, gid, scope, private=False):
        """这张在这个群（gid；私聊 = '' + private）能不能给：
        私聊 → 通用的、不是 local 的；local 的 → 只在有人发过它的群；all → 都行；group_only → 本群有人发过的；
        group_plus_common（默认，认不出的写法也按它）→ 本群有人发过的 + 通用的。「本群有人发过」也算在本群「/表情包 收」的（used_in）"""
        if not e:
            return False
        if private:
            return not self.is_local(e) and self.is_common(e)
        here = self.used_in(e, gid)
        if self.is_local(e) and not here:
            return False
        if scope == "all":
            return True
        if scope == "group_only":
            return here
        return here or self.is_common(e)

    def heat(self, e, gid):
        """这个群里：发过几次、几个人（跟候选行写的那两个数一样算法）；私聊 / 没发过 → (0, 0)"""
        g = str(gid or "")
        if not e or not g:
            return 0, 0
        try:
            n = max(0, int((e.get("groups") or {}).get(g, 0) or 0))
        except (TypeError, ValueError, AttributeError):
            n = 0
        ppl = len({c.get("u") for c in e.get("ctx") or [] if isinstance(c, dict) and c.get("g") == g and c.get("u")})
        return n, ppl

    @staticmethod
    def hand_edited(e):
        """人手改过的词条（新鲜度不降）：learned.src 是 manual、learned 里记着人改过的字段（批次 9），或者条目上有 edited"""
        e = e or {}
        L = e.get("learned") if isinstance(e.get("learned"), dict) else {}
        return bool(e.get("edited")) or str(L.get("src") or "") in HAND_SRC or bool(Library.manual_fields(L))

    def fresh(self, e, t=None):
        """新鲜度系数（sticker-21）：按最近一次真人用（导入的按导入时间，取晚的那个）过了几天算；人改过的、不知道时间的 = 1"""
        if not e or self.hand_edited(e):
            return 1.0
        ts = []
        for v in (e.get("last"), (e.get("imported") or {}).get("t") if isinstance(e.get("imported"), dict) else e.get("imported_t")):
            try:
                if v:
                    ts.append(float(v))
            except (TypeError, ValueError):
                pass
        if not ts:
            return 1.0
        return S.fresh_factor((self.now(t) - max(ts)) / 86400.0)

    def boost(self, e, gid, t=None):
        """排序时乘的系数：本群热度 × 新鲜度（私聊只有新鲜度）"""
        n, p = self.heat(e, gid)
        return S.heat_factor(n, p) * self.fresh(e, t)

    def set_local(self, eid, on=True, who=""):
        """面板「只在原群发」（e["local"]）：开 / 关 → 变了没有。不用重建打分的索引（候选按群过滤）"""
        e = self.items.get(eid)
        if not e or bool(e.get("local")) == bool(on):
            return False
        if on:
            e["local"] = True
        else:
            e.pop("local", None)
        self.note("local" if on else "unlocal", f"#{e.get('no') or '-'} {'只在原群发' if on else '各群都能发'}" + (f"（{who}）" if who else ""), eid)
        return True

    def where_info(self, eid, gid, scope=None, private=False):
        """给候选行写「这张为什么在这一轮的范围里」用的事实：{scope, private, groups（几个群真人发过）, imported, here（本群发过 / 本群收的）,
        taken（管理员在这个群收的、或者 AstrBot 管理员私聊收的通用图）}"""
        e = self.items.get(eid) or {}
        g = "" if private else str(gid or "")
        return {
            "scope": scope,
            "private": bool(private),
            "groups": self.group_count(e),
            "imported": self.is_imported(e),
            "here": self.used_in(e, g),
            "taken": (bool(g) and g in self.taken_groups(e)) or self.taken_common(e),
        }

    def kind_of(self, eid):
        """这张从哪来（候选段第一行写这一轮的候选都是什么图）：group 群里真人发过 / import 导入的 / take 管理员收的"""
        e = self.items.get(eid) or {}
        if self.group_count(e) > 0:
            return "group"
        if self.is_imported(e):
            return "import"
        if isinstance(e.get("taken"), dict):
            return "take"
        return "group"

    def visible_in(self, eid, gid, key, scope=None):
        """（「/表情包 试」「禁 / 解禁」的回执、群里的「统计」）这张在这个群能不能点名：在这个群的范围里、本群禁了它、
        机器人最近在这个群发过它（这个群本来就见过）；别的群专属的不点名（统一做法一.2：群里只给本群的）"""
        e = self.items.get(str(eid or ""))
        if not e:
            return False
        if self.in_scope(e, gid, scope):
            return True
        if self.is_off(eid, key):
            return True
        return any(str(x[1]) == str(eid) for x in self.sent.get(str(key)) or () if isinstance(x, (list, tuple)) and len(x) > 1)

    def local(self, eid, gid):
        """这个群里：几个人发过、发过几次、发之前在聊什么（最近两句）。
        每次先看发图前最后一句，再看发图的人自己说的，再往前一句；收图时拼进聊天缓存的「表情包」那一截不算在聊的话。
        片段都过 clean_quote（去掉方括号、段头、标记，长数字换成 #）。私聊（gid 是空的）→ 什么都没有（不带任何群聊片段）"""
        if not str(gid or ""):
            return {"n": 0, "people": 0, "snips": []}
        e = self.items.get(eid) or {}
        cs = [c for c in e.get("ctx") or [] if c.get("g") == str(gid)]
        snips = []
        for c in reversed(cs):
            bf = [x for x in (c.get("before") or []) if x]
            s = ""
            for raw in bf[-1:] + [c.get("said") or ""] + bf[-2:-1]:
                s = clean_quote(drop_mentions(raw), 14)
                if s:
                    break
            if s and s not in snips:
                snips.append(s)
            if len(snips) >= 2:
                break
        return {
            "n": int((e.get("groups") or {}).get(str(gid), 0)),
            "people": len({c.get("u") for c in cs if c.get("u")}),
            "snips": snips,
        }

    # ───────── 面板 / 统计 ─────────
    def state_of(self, e):
        if e.get("ban"):
            return "ban"
        if e.get("reject"):
            return "reject"
        if self.is_pending(e):
            return "pending"  # 批次 7：认好了、等管理员审（review 关着时不会有）
        if self.usable(e):
            return "ok"
        if e.get("learned"):
            return "weak"  # 认了，暂时不能发：把握不够 / 原图没存着（下次有人发时存回来）—— 细分见 sub_of
        if self.due(e["id"]):
            return "wait"
        return "track"

    @staticmethod
    def _sub(e, st):
        """（state_of 已经算好的）weak 那张是哪一种：nofile 认好了、只是原图没存着 / unsure 认了但把握不够；不是 weak → ''"""
        if st != "weak":
            return ""
        return "nofile" if E.usable((e or {}).get("learned")) and not (e or {}).get("file") else "unsure"

    def sub_of(self, e):
        """子状态（批次 9）：state_of 是 weak 的再分两种 —— unsure（认了但把握不够：能点「重新认」）/
        nofile（认好了、原图没存着：下次有人发时存回来，不用再认）；别的状态 → ''。state_of 本身不变"""
        return self._sub(e, self.state_of(e)) if e else ""

    def src_match(self, e, src):
        """面板按来源筛（LIST_SRC）：group 群里学的 / import 导入的 / take 管理员收的 / manual 人改过的 / seememe 看图懂梗认的；
        没写 / 认不出 → 都算"""
        e = e or {}
        if src == "group":
            return self.source_of(e) == ""
        if src in ("import", "take"):
            return self.source_of(e) == src
        if src == "manual":
            return bool(self.manual_fields(e.get("learned")))
        if src == "seememe":
            return str((e.get("learned") or {}).get("src") or "") == "seememe"
        return True

    @staticmethod
    def search_score(e, terms):
        """搜索（批次 9）：每个词都要对上（名字 ×3、商城名 / 图上的字 / 意思 ×2、一般用来 ×1；字挨得近、顺序对也算，分减半；
        「12」「#12」还认编号）→ 分（0 = 对不上）"""
        if not terms:
            return 0.0
        e = e or {}
        L = e.get("learned") if isinstance(e.get("learned"), dict) else {}
        fields = [(search_norm(L.get("name")), 3.0), (search_norm(e.get("mface")), 2.0), (search_norm(L.get("text")), 2.0),
                  (search_norm(L.get("meaning")), 2.0), (search_norm(L.get("usage")), 1.0)]
        try:
            no = int(e.get("no") or 0)
        except (TypeError, ValueError):
            no = 0
        total = 0.0
        for t in terms:
            best = 0.0
            num = t.lstrip("#")
            if num.isdigit() and len(num) <= 5 and no and int(num) == no:
                best = 10.0
            for f, w in fields:
                if not f or best >= w:
                    continue
                if t in f:
                    best = w
                elif _near_seq(t, f):
                    best = max(best, w / 2)
            if best <= 0:
                return 0.0
            total += best
        return total

    def counts(self, t=None):
        c = {"track": 0, "ok": 0, "ban": 0, "reject": 0, "wait": 0, "weak": 0, "pending": 0}
        src = {"import": 0, "take": 0}
        sub = {k: 0 for k in SUBS}
        for e in self.items.values():
            st = self.state_of(e)
            c[st] += 1
            if st == "weak":
                sub[self._sub(e, st)] += 1
            s = self.source_of(e)
            if s:
                src[s] += 1
        c["total"] = len(self.items)
        c["quota_left"] = self.quota_left(t)
        c["today"] = dict(self.today(t))
        c["src"] = src  # 批次 7：导入的 / 管理员收的各有几张（面板「按来源整批禁用」用）
        c["optout"] = len(self.optout)  # 说了「别记我」的有几个人（只有个数）
        c["sub"] = sub  # 批次 9：weak 里「把握不够」/「原图没存着」各几张
        return c

    def listing(self, state="", limit=60, offset=0, q="", src="", sub=""):
        """面板那一页。批次 9 的三个参数（都不给 = 跟以前一个字不差）：q 搜索（search_terms / search_score；搜的时候「在跟踪」的也搜，
        按分排在前面）、src（LIST_SRC 之一）、sub（SUBS 之一：只要 weak 里的那一种）。每行多 sub / manual（人改过的那几项）/ queued（排着认）"""
        terms = search_terms(q)
        src = src if src in LIST_SRC else ""
        sub = sub if sub in SUBS else ""
        rows = []
        for e in self.items.values():
            st = self.state_of(e)
            if state and st != state:
                continue
            sb = self._sub(e, st)
            if sub and sb != sub:
                continue
            if src and not self.src_match(e, src):
                continue
            score = self.search_score(e, terms) if terms else 0.0
            if terms and score <= 0:
                continue
            if not terms and not state and not sub and st == "track" and len(e.get("people") or []) < 2 and not e.get("file"):
                continue  # 「全部」里不列只见过一个人发的（太多了），想看点「在跟踪」
            L = e.get("learned") or {}
            rows.append(
                {
                    "id": e["id"],
                    "no": int(e.get("no") or 0),
                    "state": st,
                    "kind": e.get("kind"),
                    "name": L.get("name") or e.get("mface") or "",
                    "text": L.get("text") or "",
                    "meaning": L.get("meaning") or "",
                    "usage": L.get("usage") or "",
                    "meme": L.get("meme") or "",
                    "you": L.get("you") or "",
                    "conf": int(L.get("conf") or 0),
                    "src": L.get("src") or "",
                    "people": len(e.get("people") or []),
                    "uses": int(e.get("n") or 0),
                    "groups": len(e.get("groups") or {}),
                    "sent": int(e.get("sent") or 0),
                    "reject": e.get("reject") or "",
                    "reject_by": e.get("reject_by") or "",
                    "file": bool(e.get("file")),
                    "fails": self.fails_today(e),
                    "last": int(e.get("last") or 0),
                    "off_groups": len(self.off_list(e)),  # 几个群里被群主 / 群管理员关了（不回群号）
                    "local": self.is_local(e),  # 批次 6：面板「只在原群发」（开关在批次 9 的界面上）
                    "common": self.is_common(e),  # 通用的（至少 2 个群用过 / 导入的）：私聊、别的群也能发
                    "origin": self.source_of(e),  # 批次 7：import 导入的 / take 管理员收的 / '' 群里学的
                    "review_why": str(e.get("review_why") or "") if st == "pending" else "",  # 为什么先进了待审
                    "sub": sb,  # 批次 9：weak 的两种（unsure 把握不够 / nofile 原图没存着）；别的状态 ''
                    "manual": self.manual_fields(L),  # 批次 9：人改过的那几项（面板标「人改过」、能点「清掉人改的」）
                    "queued": bool(e.get("want") or e.get("force")),  # 排着认 / 排着重新认（有名额了、有人再发时接着认）
                }
            )
            if terms:
                rows[-1]["score"] = round(score, 2)
        order = {"ok": 0, "pending": 1, "weak": 2, "wait": 3, "ban": 4, "reject": 5, "track": 6}
        if terms:  # 搜的时候：对得最上的在前，一样的再按老顺序
            rows.sort(key=lambda r: (-r["score"], order.get(r["state"], 9), -r["sent"], -r["people"], -r["last"]))
        else:
            rows.sort(key=lambda r: (order.get(r["state"], 9), -r["sent"], -r["people"], -r["last"]))
        return rows[offset : offset + limit], len(rows)

    def weak_ids(self, ids=None, file_only=True):
        """「把握不够」的（sub = unsure；禁了 / 不收 / 待审的本来就不是 weak）→ id 列表（用的人多、用得多的在前）。
        ids 给了只看这几张；file_only：只要存着原图的（排进去马上就能认；没原图的要等下次有人发）"""
        pool = self.items.values() if ids is None else [self.items.get(str(k)) for k in dict.fromkeys(ids or ())]
        rows = [e for e in pool if e and self.sub_of(e) == "unsure" and (e.get("file") or not file_only)]
        rows.sort(key=lambda e: (-len(e.get("people") or []), -int(e.get("n") or 0), int(e.get("no") or 0), e["id"]))
        return [e["id"] for e in rows]

    def queue_redo(self, ids, who="", what="把握不够的"):
        """批量排进重新认（面板「把握不够的批量重认」）：标 force / want、今天的失败次数清零 → 排了几张。
        旧词条留着（认成了才换，没认成照旧是原来那条）；禁了 / 不收的不排。动态记录只写一条汇总（what、几张、身份）"""
        n = 0
        for k in ids or ():
            e = self.items.get(str(k))
            if not e or e.get("ban") or e.get("reject"):
                continue
            e["force"] = e["want"] = True
            e["fails"] = 0
            n += 1
        if n:
            self.note("redo", f"{what} {n} 张排进重新认" + (f"（{who}）" if who else ""))
        return n

    def prune(self):
        """太多了：先扔没存图、没认、只有一个人用过、最久没见的；认过的、禁了的、存了图的不扔。
        重新认到一半的（prev 里存着旧词条，learned 暂时是空的）、排着重新认的（force）、导入的、管理员收的也不扔：
        它们看起来「没存图、没认」，扔了旧词条就跟着没了（导入的群里也不会有人再发，回不来）"""
        over = len(self.items) - self.keep
        if over <= 0:
            return
        cand = [k for k, e in self.items.items()
                if not e.get("file") and not e.get("learned") and not e.get("ban") and not isinstance(e.get("prev"), dict)
                and not e.get("force") and not e.get("imported") and not e.get("taken")]
        cand.sort(key=lambda k: (len(self.items[k].get("people") or []), self.items[k].get("last", 0)))
        dead = set(cand[:over])
        was = any(self.usable(self.items[k]) for k in dead)  # 扔的都是没存图、没认的（本来就不能发）：一般不用重建索引
        for k in dead:
            self.items.pop(k, None)
        self.alias = {a: k for a, k in self.alias.items() if k not in dead}
        self.mark()
        if was:
            self.rev += 1

    # ───────── 存档 ─────────
    def dump(self):
        return {
            "schema": SCHEMA,
            "salt": self.salt,
            "next_no": self.next_no,
            "items": self.items,
            "alias": self.alias,
            "days": self.days,
            "sent": self.sent,
            "stats": self.stats,
            "log": self.log[-LOG_KEEP:],
            "optout": self.optout,  # 批次 7：说了「别记我」的人（只有 hid）
        }

    def dump_pieces(self, chunk=200):
        """存档分块编码：一块几百条（几毫秒），外面每块之间让出事件循环、最后在线程里写盘。
        为什么不整份 json.dumps 丢进线程：json 的 C 编码器整段拿着 GIL，放线程里一样卡住事件循环（几 MB 要几十毫秒）。
        块和块之间库变了没关系：每一块自己是一致的，读的时候认不出的凭据、编号都会重算 / 丢掉，下一次写盘再补上"""
        head = {k: v for k, v in self.dump().items() if k != "items"}
        yield json.dumps(head, ensure_ascii=False)[:-1] + ', "items": {'
        rows, first = list(self.items.items()), True
        for i in range(0, len(rows), max(1, int(chunk))):
            body = json.dumps(dict(rows[i : i + chunk]), ensure_ascii=False)[1:-1]
            if body:
                yield ("" if first else ", ") + body
                first = False
        yield "}}"

    def _load_item(self, k, v):
        """（load 用）读一条：老存档补上默认值、写坏了的可选字段去掉；要当整数用的几项（NUM_FIELDS、本群次数）认不出 → 抛错（这一条跳过）"""
        v.setdefault("id", k)
        for f, dv in (("keys", []), ("people", []), ("groups", {}), ("ctx", []), ("feat", {})):
            if not isinstance(v.get(f), type(dv)):
                v[f] = type(dv)()
        for f, dv in ITEM_DEFAULTS.items():  # 第 2 版后来加的字段：老存档补上默认值（下次正常写盘时一起存）
            if not isinstance(v.get(f), type(dv)):
                v[f] = dv
        for f in NUM_FIELDS:
            int(v.get(f) or 0)
        for g, n in v["groups"].items():
            int(n or 0)
        if v.get("learned") is not None and not isinstance(v.get("learned"), dict):
            raise ValueError("learned")
        if "prev" in v and not isinstance(v.get("prev"), dict):
            v.pop("prev", None)
        if "off_groups" in v:  # 本群不发（批次 5）：只在有的时候才有；坏了的去掉
            offs = [str(x) for x in v["off_groups"] if isinstance(x, str) and x] if isinstance(v["off_groups"], list) else []
            if offs:
                v["off_groups"] = offs[-OFF_KEEP:]
            else:
                v.pop("off_groups", None)
        if "local" in v and v.get("local") is not True:  # 只在原群发（批次 6）：只有开着的时候才有，写坏了的当没开
            v.pop("local", None)
        if "review" in v and (v.get("review") != PENDING or not isinstance(v.get("learned"), dict)):  # 批次 7：只认待审
            v.pop("review", None)
            v.pop("review_why", None)
        if "taken" in v and not isinstance(v.get("taken"), dict):  # 批次 7：管理员收的
            v.pop("taken", None)
        if isinstance(v.get("taken"), dict) and "gs" in v["taken"]:
            gs = self.taken_groups(v)
            if gs:
                v["taken"]["gs"] = gs[-TAKE_GROUPS:]
            else:
                v["taken"].pop("gs", None)
        self.items[k] = v

    def load(self, d):
        """读存档（坏的项退回默认、不报错；认不出的那一条整条跳过，load_skipped 记几条）。第 1 版的存档：读完记「脏了」，下次写盘按第 2 版存回去"""
        if not isinstance(d, dict):
            return
        self.loaded_schema = schema_of(d)
        if isinstance(d.get("salt"), str) and d["salt"]:
            self.salt = d["salt"]
        try:
            self.next_no = max(1, int(d.get("next_no") or 1))
        except (TypeError, ValueError):
            self.next_no = 1
        items = d.get("items")
        restored = []
        self.load_skipped = 0
        if isinstance(items, dict):
            self.items = {}
            for k, v in items.items():
                if not isinstance(v, dict):
                    self.load_skipped += 1
                    continue
                try:  # 按条容错：这一条里有认不出的值（手改坏了）→ 这一条跳过，别的照常读（不让整个库作废）
                    self._load_item(str(k), v)
                except Exception:  # noqa: BLE001
                    self.items.pop(str(k), None)
                    self.load_skipped += 1
                    continue
                # 重新认到一半关了插件（存档里 learned 还是空的、旧的在 prev 里）、图又存着：旧的先放回去（照旧能发），重新认照样排着。
                # 导入的没存着原图也放回去：它群里不会有人再发，旧词条不放回去就一直回不来（放回去以后后台从原包补原图：refill_todo）
                if isinstance(v.get("prev"), dict) and not v.get("learned") and not v.get("reject") and (v.get("file") or v.get("imported")):
                    try:
                        self.restore(str(k), note=False)
                        restored.append(str(k))
                    except Exception:  # noqa: BLE001
                        pass
            top = max([int(v.get("no") or 0) for v in self.items.values()] + [0])
            self.next_no = max(self.next_no, top + 1)
        self.restored_on_load = restored
        alias = d.get("alias")
        if isinstance(alias, dict):
            self.alias = {str(a): str(k) for a, k in alias.items() if str(k) in self.items}
        days = d.get("days")
        if isinstance(days, dict):
            self.days = {str(x): int(n) for x, n in days.items() if str(n).isdigit()}
        sent = d.get("sent")
        if isinstance(sent, dict):
            self.sent = {
                str(u): [list(x)[:2] for x in rows if isinstance(x, (list, tuple)) and len(x) >= 2]
                for u, rows in sent.items()
                if isinstance(rows, list)
            }
        if isinstance(d.get("stats"), dict):
            self.stats = d["stats"]
        oo = d.get("optout")  # 批次 7：只认「12 位小写十六进制 → {t}」（hid 的样子），别的扔掉
        if isinstance(oo, dict):
            self.optout = {
                str(h): {"t": int(v.get("t") or 0) if str(v.get("t") or "0").isdigit() else 0}
                for h, v in oo.items()
                if isinstance(v, dict) and re.fullmatch(r"[0-9a-f]{12}", str(h))
            }
        washed = False
        if isinstance(d.get("log"), list):
            self.log = [x for x in d["log"] if isinstance(x, dict)][-LOG_KEEP:]
            for x in self.log:  # 老存档里写进去的群号、操作者名字洗掉（洗过的不变）
                new = clean_note(x.get("kind"), x.get("text"))
                if new != x.get("text"):
                    x["text"], washed = new, True
        self._touch()
        self.saved()
        if washed or self.loaded_schema != SCHEMA or restored:
            self.mark()  # 洗过的 / 老版本的 / 放回了旧结论的：下次写盘时按现在这版存回去（盘上的老记录也就没了）


class Writer:
    """原子地写 library.json，带序号：后台那次写在线程里还没轮到、关插件那次已经写了最新的，
    晚到的旧快照就不写了（不然关之前最后几秒的变化会被旧的盖掉）。
    ticket() 在事件循环里拿（编码之前）；write() 可以在线程里跑。
    write_text(path, text)：怎么写盘（main 给 fishkit.atomic_write_text：临时文件 + fsync + os.replace）；不给 = 老写法（.tmp 再换过去）。
    before_write(path)：每次真要写之前调（main 给「今天第一次写之前留一份 .bak」）；它出错不挡写盘，原因记在 last_error。
    readonly：存档读不了（被杀毒 / 同步盘占着）时 main 设上 —— 这次运行一律不写，免得拿空库盖掉盘上的好存档"""

    def __init__(self, path, write_text=None, before_write=None):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.seq = 0  # 发出去的最大序号
        self.done = 0  # 已经写到盘上的最大序号
        self.write_text = write_text
        self.before_write = before_write
        self.readonly = False
        self.last_error = ""
        self.last_ok = 0.0  # 最近一次写成的时刻（给体检；0 = 这次运行里还没写过）

    def ticket(self):
        self.seq += 1
        return self.seq

    def write(self, text, seq):
        """→ 写了 True；比已经写过的旧 / 只读 → False（不写）"""
        with self.lock:
            if self.readonly or seq <= self.done:
                return False
            if self.before_write is not None:
                try:
                    self.before_write(self.path)
                except Exception as e:  # 留不了 .bak（盘满、没权限）：照样写，原因留给体检
                    self.last_error = f"写之前留备份没成：{type(e).__name__}"
            if self.write_text is not None:
                self.write_text(self.path, text)
            else:
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(text, encoding="utf-8")
                tmp.replace(self.path)
            self.done = seq
            self.last_ok = time.time()
            return True
