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
  等待调模型（sys.maxsize-40）   批次 6（sticker-C2）：只记下这一轮是不是别的插件 / 定时任务发起的，不拦（插件请求默认不给候选）
  等待调模型（-sys.maxsize+60）  复查：这一轮会走流式 → 现在给 send_streaming 包一层（4.30 的回话请求在后台跑，到那一步再包就晚了；
                                 排在表情包管理器 99999 后面：包在最外面）
  这一轮开始（1_000_000）        复查：记下对话记录里已经有哪几条（「这一轮跑完」只擦本轮新加的 assistant）
  回话请求（-sys.maxsize+50）    给：候选列在临时段里。排在看图懂梗 / 活人感 / 法庭的防伪造（-sys.maxsize+100）后面：
                                 看图懂梗会把别的段落里的「[表情包：」当成用户手打的标记改掉
  模型回完（1_000_000）          标记 → 占位符。比表情包管理器（99999）早：它开了「过滤所有标签」会删掉方括号
  发送前（1_000_000）            占位符 → 图。在活人感 / 法庭 / 认 AI（sys.maxsize 附近）之后、表情包管理器（99999）之前
  调工具前 / 后（1_000_000）     send_message_to_user 要发的字去掉标记；它往当前会话发了图 → 这一轮不再配（sticker-11）
  这一轮跑完（1_000_000）        AstrBot 存对话记录之前：本轮最后一条 assistant 里的标记擦掉（sticker-C1）
  消息发出去以后（1_000_000）   回复里有字的那一轮：字先发，这里单独补那一张（sticker-02，批次 5；排在表情包管理器之前，
                                 看得见它这一轮还要不要发图）
  有插件加载 / 卸载              让路表（core/yields）重新算一遍
  平台加载完                     过 20 秒（等协议端连上）再体检一次，日志只写问题行（批次 8）
流式输出那一轮（sticker-04）：回话请求里给这个事件的 send_streaming 包一层（modules/serve_mod.wrap_stream）——
字过 core/stream_filter 去掉标记，说完以后单独补一张图。
QQ 上发成表情包样式（sticker-02，批次 5）：发的时候给这个事件的 event.send 包一层（modules/qqface），只剩我们那张图时换成
sub_type=1 的小表情；做不到（不是 aiocqhttp、能力检测没过、serve.qq_sticker 关了）就跟以前一样发普通图。
「/表情包 禁 / 解禁」（sticker-07，批次 5）：不挂框架级的 ADMIN，身份在 modules/ban_mod 里判 —— AstrBot 管理员全局禁，
QQ 群主 / 群管理员只让本群不发；不写编号 = 回复的那张 / 本群最近一张。
除了收群消息，别的钩子开头先问 fishkit.hook_allows：AstrBot 4.29.4 在「会话管理」里按会话关掉插件时只挡消息 handler，
钩子照样来（4.30 自己就不派发了，直接放行）。
隐私：日志、面板、指令回复、导出里不出现群号、QQ 号、操作者的名字 —— 群写「群#xxxx」（fishkit 的 Masker；盐只存本插件自己的
数据目录 fishkit_mask_salt.txt（v0.2.1 起，插件市场规则：插件只读写自己的 data/plugin_data/<插件名>/），同一个群在各插件里编号不一样；
写不了就只在内存里），日志另装 fishkit 的兜底过滤（5 位以上的数字换成 [号]）。
只读写本插件的数据目录（v0.2.1）：不碰 data/plugin_data/ 下别的目录（老的 fatfish_common/ 不读、不删）、别的插件的目录和配置文件、
AstrBot 的 data/config；兄弟插件的东西走它的公开方法（看图懂梗的 sticker_entry、认 AI 的 is_bot）。导入的包要用户先复制进本插件的 import_packs/；
消息里带的本机图片只读 AstrBot 的数据目录、系统临时目录、本插件数据目录里的（modules/collect_mod.local_ok）。
存档（统一做法一.5）：
  library.json  库。分块编码、在线程里写、脏了攒 5 秒写一次、关插件时马上写一次（都照旧）；写盘换成 fishkit 的原子写
                （临时文件 + fsync + os.replace），每天第一次写之前把盘上那份留一份 backups/library.bak-年月日.json（留 3 份）。
                迁移之前（-v1）、内容认不出时（-odd）留的那份带标记，不进每天的轮转，另外按个数留 TAG_KEEP 份（prune_backups）。
                读的时候按条容错（lib.load）：认不出的那一条跳过、别的照常，原文件留一份 -odd。
                读：fishkit.load_json —— 坏了改名 .broken 留着、用最新的好备份并马上写回；备份也坏 → 从空的开始；
                读不了（被杀毒 / 同步盘占着）→ 这次运行只读、不写盘（别拿空库盖掉好存档）。老版本（schema 1）先留 .bak 再迁移。
  state.json    账本（认图每天调了几次、token、失败）、熔断、下载计数：fishkit.JsonStore，5 秒合并写（线程里），关插件时马上写。
  老条目（批次 3 以前存的）没有第二道指纹（配字区，sticker-15）：后台每 DH2_SEC 秒按存着的原图补一批（线程里、一批最多 DH2_BATCH 张），
  没存原图的照老规矩比，下次存图时补。群友撤回（sticker-C4）在 modules/collect_mod 里处理：通知不进聊天缓存，撤回的那次用法 / 那句话不再算数。
「今天」一律按 AstrBot 设置的时区（fishkit.Clock(context)）：库的名额、账本、备份文件名都用同一个钟。
批次 7：
  冷启动导入（sticker-03，modules/intake_mod）：面板一键导入表情包管理器格式的包（v0.2.1 起只读用户复制进本插件数据目录 import_packs/ 的，
  不再去读它的目录；预览 + 60 秒确认码），
  「/表情包 收」（AstrBot 管理员、QQ 群主 / 群管理员）：回复一张图收进库，不用凑人数，照样扣认图名额、过两道过滤。
  先审后发（sticker-C5，learn.review，默认不审）：「/表情包 待审 / 通过 / 不收」只给 AstrBot 管理员。
  别记我（sticker-C7）：「/表情包 别记我 / 可以记我」谁都能用、只管自己；collect.skip_users；收和发的群名单分开设
  （collect.groups / serve.groups，空 = 跟 basic.groups 一样，两边都填取交集：collect_on / serve_on）。
  导出（sticker-23）：面板两个按钮 —— 一张一个分类（老样子）/ 按意思归类；导出文件名带时间戳（下载的文件名不变）。
批次 8（sticker-10，统一做法三）：
  「/表情包 体检」（modules/doctor_mod 收集事实 → core/checkup 的规则）：AstrBot 管理员哪里都能用，群主 / 群管理员只在本群、只看全局项和本群的项，
  别人回固定的一句；同一个群 30 秒内只回一次，结果缓存 60 秒；只读（不调模型、不连外网、不改设置）。开机、热重载（initialize）、
  on_platform_loaded 之后（等 20 秒协议端连上）各跑一次，日志里只写错误和警告 + 一行汇总。「/表情包 统计」第一行加体检汇总。
  「/表情包 试 <一句话>」：权限同体检，按当前群的冷却、限频、范围和最近的聊天算一遍会给哪几张、别的为什么没给（lib.explain），不调模型、不发图。
  每一轮为什么没发：serve_mod 在每个决策点记一笔（core/turnlog，只在内存里，每个群 20 轮）。面板 doctor 接口、state 里的醒目提示。
批次 9（sticker-09 + 统一做法四，modules/panel_mod + views/panel/index.html）：
  面板换成九个插件一样的骨架（顶栏版本 / 总开关 /「显示完整号码」5 分钟自动关、体检条、今天的数字、本插件内容、体检页、花费页、哪里不对、页脚），
  不用浏览器存储、不引外网资源。面板接口（state / doctor / spend / action / export）只在 find_spec("astrbot.api.web") 找得到时注册（_register_web）。
  面板管理：改词条（名字 / 图上的字 / 意思 / 一般用来，改过的字段重新认和看图懂梗复用时都保留）、清掉人改的、搜索（q）、按来源 / 子状态筛、
  批量禁用 / 解禁、把握不够的批量重认（先预览、再用 60 秒确认码执行，做完记一条打码的审计）。「把握不够」和「原图没存着」分开显示（state_of 不变）。
v0.3.0（统一做法十）：体检分四级（要处理 / 建议 / 提示 / 正常，fishkit 1.2.0 的 check_* 出话术）；面板换成九个插件共用的外壳
  （views/panel/fishkit_panel.js：一句话状态、两三个数、「最近学到的」，表情包库、最近几轮照旧是自己的页签）；配置最外层的「显示全部分组」
  换成「还要调别的」下拉框、「开启」收进高级项、价格三项不在配置页显示；新加给别的插件用的 sticker_entry（看图懂梗认表情包前先问这里），
  读看图懂梗也改走它的 sticker_entry。每个钩子、指令的说明（docstring）只留一句给人看的话（AstrBot 插件详情页会原样显示），开发备注写成注释。
v0.3.0（统一做法十一，fishkit 1.3.0）：
  去哪改：体检、日志、指令回复、面板里写的位置一律用 fishkit 的位置表（where / CK.WHERE → fk.where_text），不再自己抄一份；
  体检每一项带「去改」（doctor 接口出去前 fk.check_attach），群里的「/表情包 体检」多列 2 条提示、最后一行写面板在哪；
  面板改配置（action op=set_conf / conf_ack，fk.ConfEdit：只认 CONF_PANEL 白名单，按 schema 校验，save_config 不重载插件）；
  「这一阵」（fk.Holds，存在 state.json 的 holds 一节，到点自己恢复）：某个群 / 所有群 / 私聊「先别发表情包」（serve_mod 给候选、
  放图之前拦）、某个群 / 所有群「先别学新的」（collect_mod 记用法之前、「/表情包 收」拦）；选群下拉用 fk.SeenGroups（见过的群，重启不空）。
这个文件只注册钩子、读配置、存档；逻辑在 modules/（AstrBot 这一层）和 core/（不依赖 AstrBot）。
"""

import asyncio
import importlib.util
import os
import re
import sys
import time
from pathlib import Path

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import LLMResponse, ProviderRequest
from astrbot.api.star import Context, Star, StarTools

from . import fishkit as fk
from .core import checkup as CK
from .core import entry as E
from .core import imgfeat
from .core import yields as Y
from .core.conf import Sub, as_list, in_lists, num, truthy
from .core.lib import SCHEMA, Library, Writer, schema_of
from .modules import qqface
from .modules.ban_mod import BanMod
from .modules.collect_mod import CollectMod
from .modules.doctor_mod import DoctorMod
from .modules.intake_mod import IntakeMod
from .modules.learn_mod import LearnMod
from .modules.panel_mod import HOLD_KINDS, PanelMod, astrbot_version
from .modules.serve_mod import ServeMod

PLUGIN_NAME = "astrbot_plugin_fatfish_sticker"
VERSION = "0.3.0"  # 不带 v（显示时前面加 v）；跟 metadata.yaml 的 version、CHANGELOG 第一节一样（契约检查、tests/test_docs.py 对）
TAG = "[表情包懂你]"
DISPLAY = "鱼力max · 表情包懂你"
# 去哪改（统一做法十一.1）：体检、README「常见问题」那张表里的位置用 fishkit 1.3.0 的位置表（core/checkup 不 import fishkit：这里挂上）
CK.WHERE = lambda ref, schema=None, astrbot="": fk.where_text(ref, schema=schema, plugin=PLUGIN_NAME, name=DISPLAY, astrbot=astrbot)
# 面板能就地改的配置（统一做法十一.3，Mario 12-01）：选模型、体检 error / warn 指着的单个开关、每日上限这类数字（带范围，跟代码里夹的一样）。
# fishkit ConfEdit 按 schema 校验，改完 save_config()（两版都不重载插件）。号码 / 群号名单、AstrBot 自己的设置、价格（藏着的）不在这改；
# 本插件没有「默认关、打开就多调模型」的开关（只有认图调模型，它的量由「每天最多认几张」管）
CONF_PANEL = {
    "learn.vision_provider_id": {},  # 看图用哪个模型（select_provider）
    "learn.daily": {"min": 0, "max": 500},  # 每天最多认几张（learn_mod / lib 夹 0～500）
    "serve.rate_max": {"min": 0, "max": 50},  # 每个群一段时间里最多发几张（serve_mod.conf 夹 0～50）
    "basic.enabled": {},  # 体检「插件的「开启」关着」（建议）
    "serve.streaming": {},  # 体检「「流式输出」开着」：「开着流式输出时也发」关着（要处理）
    "serve.qq_sticker": {},  # 体检「语音回复 / 文本转图像 / 长回复转合并转发开着」（建议）
    "learn.use_seememe": {},  # 体检「装了看图懂梗、没用它认过的」（建议：打开是省钱）
    "serve.yield_images": {},  # 体检「装了 xx」：选了「两张都发」（建议）
    "serve.plugin_turns": {},  # 体检「装了群聊增强」：它接管的回复一张都不配（建议；只是那几轮也列候选，不多调模型）
}
# 「这一阵」的两种（HOLD_KINDS，在 modules/panel_mod）：nosend 先别发表情包、nolearn 先别学新的 —— 只做收紧的，到点自己恢复
LISTEN_PRIORITY = sys.maxsize - 30
REQ_PRIORITY = -sys.maxsize + 50
RESP_PRIORITY = 1_000_000
DECO_PRIORITY = 1_000_000
# 批次 4 加的三个钩子（名字跟上面四个分开：单测 [13] 只读上面四行）。都排得早：别的插件看到的已经是去掉标记的字
SEND_TOOL_PRIORITY = 1_000_000  # 模型调工具之前 / 之后（send_message_to_user）
AGENT_END_PRIORITY = 1_000_000  # 这一轮跑完、AstrBot 存对话记录之前
SENT_PRIORITY = 1_000_000  # 批次 5：消息发出去以后单独补那一张（表情包管理器的在默认 0：我们先看、它这一轮要发图就让）
WAIT_PRIORITY = sys.maxsize - 40  # 批次 6：等待调模型（排在前面：在别的插件改事件之前看 provider_request；只记、不拦）
# 复查（sticker-04 / 4.30）：等待调模型的第二个钩子 —— 流式那一轮在这里给 send_streaming 包一层（4.30 的回话请求在后台跑，到那一步再包就晚了）。
# 排得很晚（表情包管理器在它的等待钩子 99999 里包）：我们包在最外面，流先过我们的过滤
WAIT_STREAM_PRIORITY = -sys.maxsize + 60
AGENT_BEGIN_PRIORITY = 1_000_000  # 复查（sticker-C1 / 4.30）：这一轮开始时记下对话记录里已经有哪几条（on_agent_done 只擦本轮新加的 assistant）
YIELD_TTL = 60  # 让路表（装了哪些同类插件）最多多久重新算一次（插件加载 / 卸载时马上算）
RETRY_SEC = 300  # 排着等名额的，多久试一次
DH2_SEC = 60  # 老条目补第二道指纹（配字区）：多久补一批
DH2_BATCH = 20  # 一批最多补几张（读原图、在线程里算）
SAVE_DELAY = 5.0  # 库脏了满几秒才写一次盘（中间再怎么变也只写这一次；关的时候马上写）
MAX_FILES = 1000  # 最多存多少张原图（超了清掉最没用的那些的原图，记录留着；下次有人发时存回来，不用再认）
ADMIN_WHO = "AstrBot 管理员"  # 全局禁用 / 解禁（AstrBot 管理员）写进动态记录的身份；群主 / 群管理员的只管本群（modules/ban_mod）
BAK_KEEP = 3  # library.json 每天留一份 .bak（data 目录下的 backups/），一共留几份
TAG_KEEP = 5  # 迁移之前留的（-v1）、内容认不出时留的（-odd）这种带标记的备份：不进每天的轮转，只按个数留这么多份
TRASH_DIR = "trash"  # 审了不收的原图先挪到这里（data 目录下），TRASH_SEC 秒以后自动删
TRASH_SEC = 24 * 3600
# 能力检测（统一做法一.5）：两版都有这几个钩子；万一拿不到就不挂（拿不到 after_message_sent：有字的那一轮图照旧夹在字里）
_AFTER_SENT = getattr(filter, "after_message_sent", None)
HAS_AFTER_SENT = callable(_AFTER_SENT)
_ON_LOADED = getattr(filter, "on_plugin_loaded", None)
_ON_UNLOADED = getattr(filter, "on_plugin_unloaded", None)
_ON_WAITING = getattr(filter, "on_waiting_llm_request", None)  # 两版都有（4.29.4 internal.py / 4.30 agent_input.py 里调）
HAS_WAITING = callable(_ON_WAITING)  # 拿不到：只靠回话请求那一步的 event_origin 认插件请求（认不出 provider_request 那一路）
_ON_PLATFORM = getattr(filter, "on_platform_loaded", None)  # 批次 8：平台加载完再体检一次（两版 platform/manager.py:248 调）
HAS_AGENT_DONE = callable(getattr(filter, "on_agent_done", None))  # 给体检（两版都有；下面直接挂着用）
_ON_BEGIN = getattr(filter, "on_agent_begin", None)  # 两版都有（4.29.4 astr_agent_hooks.py:14 | 4.30 astr_agent_runtime/hooks.py:33）；拿不到就只擦最后一条


def make_masker(data_dir):
    """打码用的 Masker：盐只存本插件自己的数据目录（fishkit_mask_salt.txt；插件市场规则：插件只读写自己的 data/plugin_data/<插件名>/）。
    同一个群在各鱼力max 插件里的「群#xxxx」不一样（只影响显示）；老的 data/plugin_data/fatfish_common/ 不读、不删。写不了 → 只在内存里"""
    return fk.Masker.from_dir(Path(data_dir))


_NO_PRUNE = 10 ** 4  # 交给 fishkit.backup_now 的 keep：它自己不裁（它按个数裁整个 backups/，会把带标记的那几份也挤掉），裁剪在 prune_backups 里分开算


def _daily_name(name, p):
    """是不是每天那份「library.bak-年月日.json」（没带标记）"""
    return re.fullmatch(re.escape(p.stem) + r"\.bak-\d{8}" + re.escape(p.suffix), str(name or "")) is not None


def prune_backups(path, daily_keep=BAK_KEEP, tagged_keep=TAG_KEEP):
    """backups/ 里分两份裁：每天那份（没带标记的）只留 daily_keep 份；带标记的（-v1 迁移之前、-odd 内容认不出时留的）
    不进每天的轮转、另外只留 tagged_keep 份 —— 不然每天第一次写盘都会把它们挤掉，三天以后用户的原库就只剩空的了 → 删了几份"""
    p = Path(path)
    bd = p.parent / "backups"
    rows = fk.list_backups(p)
    daily = [b for b in rows if _daily_name(b.get("name"), p)]
    tagged = [b for b in rows if not _daily_name(b.get("name"), p)]
    n = 0
    for b in daily[max(0, int(daily_keep)):] + tagged[max(0, int(tagged_keep)):]:
        try:
            (bd / b["name"]).unlink()
            n += 1
        except OSError:
            pass
    return n


def keep_backup(path, tag, clock=None):
    """留一份带标记的备份（backups/library.bak-年月日-tag.json；不进每天的轮转，按个数留 TAG_KEEP 份）→ 文件名 / ''"""
    name = fk.backup_now(path, tag=tag, keep=_NO_PRUNE, clock=clock)
    prune_backups(path)
    return name


class DailyBackup:
    """library.json 每次写盘之前（Writer.before_write，在写盘线程里、Writer 的锁里）：今天第一次写之前，
    把盘上现在那份复制成 backups/library.bak-年月日.json（每天那份留 keep 份；带标记的那几份另算：prune_backups）。
    「今天」按 clock（AstrBot 的时区）。盘上没有 / 是坏的 → fishkit 不备份（坏文件不进备份轮转，不会把好备份挤掉）。
    今天已经有那份了（比如重启过）→ 不覆盖"""

    def __init__(self, clock=None, keep=BAK_KEEP):
        self.clock = clock if clock is not None else fk.Clock()
        self.keep = int(keep)
        self.day = ""  # 这次运行里已经看过的那天（同一天不再去翻 backups/）

    def __call__(self, path):
        day = self.clock.now().strftime("%Y%m%d")
        if day == self.day:
            return ""
        self.day = day
        p = Path(path)
        if any(b.get("name") == f"{p.stem}.bak-{day}{p.suffix}" for b in fk.list_backups(p)):
            return ""
        name = fk.backup_now(p, keep=_NO_PRUNE, clock=self.clock)
        prune_backups(p, self.keep)
        return name


def library_writer(path, clock=None):
    """library.json 的 Writer：fishkit 的原子写（临时文件 + fsync + os.replace；Windows 上被占着会等一下再试）
    + 每天第一次写之前留一份 .bak。序号的规矩不变（旧快照不盖新的）"""
    return Writer(path, write_text=fk.atomic_write_text, before_write=DailyBackup(clock))


def open_library(lib, writer, path, clock=None, loader=None):
    """读 library.json 进 lib → (怎么来的, 给体检 / 日志的一句话；正常 = '')。loader 默认 fishkit.load_json（单测给假的）：
      ok / missing   照常（missing = 新装）
      backup:<名>    存档坏了：fishkit 已经把坏的改名成 .broken 留着，用最新的好备份，马上写回
      broken         坏了、备份也读不了：从空的开始（坏的那份照样改名成 .broken 留着）
      unreadable     读不了（被别的程序独占）：writer 只读 —— 这次运行不写盘，免得拿空库盖掉盘上的好存档
    存档版本跟现在的不一样（schema 1 → 2）：先留一份 .bak（backups/library.bak-年月日-v1.json）再读（读的时候迁移）"""
    data, how = (loader or fk.load_json)(path, None)
    how = str(how or "")
    if how == "unreadable":
        writer.readonly = True
        return how, "存档读不了（多半被杀毒 / 同步盘 / 备份软件占着）：这次运行不写盘，占用解除后重载插件（插件卡片底部的刷新图标）"
    if how == "broken":
        return how, "存档坏了、备份也读不了：从空的开始（坏的那份改名成 .broken 留着）"
    if data is None:
        return how, ""
    if not isinstance(data, dict):
        keep_backup(path, "odd", clock)  # 带标记的备份不进每天的轮转（TAG_KEEP 份），几天以后照样在
        return how, "存档不是表情包库的格式：从空的开始（原文件留了一份 .bak）"
    v = schema_of(data)
    if v != SCHEMA:
        keep_backup(path, f"v{v}", clock)
    try:
        lib.load(data)
    except Exception as e:  # 是 JSON、结构整个认不出（手改坏了）：原文件留一份，从空的开始（插件照样加载）
        keep_backup(path, "odd", clock)
        lib.load({"schema": SCHEMA, "items": {}, "alias": {}, "days": {}, "sent": {}, "stats": {}, "log": []})
        return how, f"存档里有认不出的内容（{type(e).__name__}）：从空的开始（原文件留了一份 .bak）"
    skipped = int(getattr(lib, "load_skipped", 0) or 0)
    skip_msg = ""
    if skipped:  # 按条容错（lib.load）：认不出的那几条跳过、别的照常；原文件留一份（下次写盘就没有那几条了）
        keep_backup(path, "odd", clock)
        lib.mark()
        skip_msg = f"存档里有 {fk.fmt_count(skipped)} 条认不出的内容：跳过了，别的照常（原文件留了一份 .bak）"
    if how.startswith("backup:"):
        try:
            if writer.write("".join(lib.dump_pieces()), writer.ticket()):
                lib.saved()
        except Exception:
            lib.mark()  # 写不回去：存档循环过几秒再写
        return how, f"存档坏了，已用备份恢复（{dash_dates(how[7:])}），坏的那份改名成 .broken 留着" + (f"；{skip_msg}" if skip_msg else "")
    return how, skip_msg


def dash_dates(s):
    """备份文件名里的「年月日」写成「年-月-日」：给人看的话里不出现 5 位以上的连续数字（隐私检查按这个认号码）"""
    return re.sub(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)", r"\1-\2-\3", str(s or ""))


def _group_name(event):
    """这条群消息带的群名（AstrBot 的 message_obj.group.group_name；aiocqhttp 多半没有）→ 字 / ''"""
    try:
        return str(getattr(getattr(getattr(event, "message_obj", None), "group", None), "group_name", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def _ww(where, what):
    """「所有群先别发表情包」「群#k3fa 先别发表情包」：编号（字母数字结尾）后面空一格（跟 fishkit Holds 的写法一样）"""
    w, t = str(where or ""), str(what or "")
    return (w + " " + t) if w and w[-1:].isascii() else (w + t)


def _to(t):
    """「到 21:00」/「到明天 08:00」"""
    t = str(t or "")
    return "到" + (" " if t[:1].isascii() else "") + t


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
        self.masker = make_masker(self.data_dir)  # 日志、面板里的「群#xxxx」
        self.caps = {}  # 开机探的 AstrBot 能力（initialize 里填，给体检用）
        self._scrub = None
        # 给体检（批次 8）：插件什么时候起来的、最近一次收到 QQ 群消息、OneBot 接口这次运行里调没调通、最近一次写库出没出错
        self.t0 = time.time()
        self.heard_t = 0.0
        self.api_seen = {}
        self.save_error = ""
        self.max_files = MAX_FILES
        self.has_agent_done = HAS_AGENT_DONE
        self.web_ok = False  # 面板接口注册上了没有
        for old in self.tmp_dir.glob("*"):  # 上次没删掉的临时图
            try:
                old.unlink()
            except OSError:
                pass
        self.clock = fk.Clock(context)  # 跟 AstrBot 设置的时区走：库的名额、账本、备份文件名的「今天」都按它
        # 账本（认图调了几次、token、失败）、熔断、下载计数：重启不丢（坏了用备份、读不了只读，fishkit 管）
        self.state = fk.JsonStore(self.data_dir / "state.json", clock=self.clock)
        self.ledger = fk.CostLedger(self.state, clock=self.clock)
        self.file = self.data_dir / "library.json"
        self._writer = library_writer(self.file, self.clock)  # 后台写和关的时候那次写别撞上、旧的别盖掉新的
        self.lib = Library(day=self.clock.day)
        self._configure_lib()
        self.lib_from, self.lib_health = open_library(self.lib, self._writer, self.file, self.clock)
        if self.lib_health:
            logger.warning(f"{TAG} {self.lib_health}")
        self._dh2_skip = set()  # 这次运行里补不出第二道指纹的（原图读不了）：别每轮都去读
        for eid in self.lib.restored_on_load:  # 上次重新认到一半关了插件、放回去的是「不收」：原图不留（跟判不收时一样）
            if (self.lib.get(eid) or {}).get("reject"):
                self.drop_files(eid)
        if self.state.health():
            logger.warning(f"{TAG} 状态存档（state.json）：{dash_dates(self.state.health())}")
        self.after_sent_ok = HAS_AFTER_SENT  # 有 after_message_sent：有字的那一轮先发字、再单独补图（sticker-02）
        self.has_waiting = HAS_WAITING  # 有等待调模型的钩子：流式那一轮的包装在那里装（serve.early_wrap_ok）
        self.trash_dir = self.data_dir / TRASH_DIR  # 审了不收的原图先挪到这里，TRASH_SEC 秒以后删（后台循环里清）
        self.yield_ids = []  # 让路表里装了并启用的（core/yields 的 id；refresh_yields 算）
        self._yield_t = 0.0
        self.collect = CollectMod(self)
        self.learn = LearnMod(self)
        self.serve = ServeMod(self)
        self.bans = BanMod(self)
        self.intake = IntakeMod(self)  # 批次 7：导入表情包管理器的包、「/表情包 收」、按来源整批禁用、补回导入的原图
        self.doctor = DoctorMod(self)  # 批次 8：体检、「/表情包 试」
        # 「这一阵」（v0.3.0，统一做法十一.4）：面板设的临时设置存在 state.json 的 holds 一节（fishkit Holds：到点懒失效，重启照算）；
        # 见过的群存在 seen_groups 一节（选群下拉，重启不空；原号只在本插件的数据目录里）；面板改过的配置记在 panel_conf 一节
        self.holds = fk.Holds(self.state, kinds=HOLD_KINDS, clock=self.clock, on_change=self._hold_log)
        self.seen = fk.SeenGroups(self.state, self.masker)
        self._conf = None  # fk.ConfEdit（面板改配置）：要 _conf_schema.json，用的时候再建
        self.panel = PanelMod(self)
        self._tasks = set()
        self._warned = {}
        self._writing = False
        self._loop_task = None
        self._closed = False
        self._register_web()

    async def initialize(self):
        try:  # 日志兜底：本插件的日志里 5 位以上的数字一律换成 [号]（逐处打码之外再挡一道）
            self._scrub = fk.install_log_scrubber(PLUGIN_NAME, logger=self._own_logger())
        except Exception:
            self._scrub = None
        try:
            self.caps = fk.host_caps(self.context)
        except Exception:
            self.caps = {}
        try:  # 给体检：这一版发不发得成表情包样式、有没有 after_message_sent（批次 5）、等待调模型的钩子（批次 6）
            self.caps.update({"after_message_sent": HAS_AFTER_SENT, "qq_sticker": qqface.caps(), "on_waiting_llm_request": HAS_WAITING})
        except Exception:
            pass
        self.refresh_yields()
        self._ensure_loop()
        c = self.lib.counts()
        logger.info(
            f"{TAG} v{VERSION} 已启用" + ("" if self.on() else f"（「开启 {DISPLAY}」关着：{self.where('plugin:basic.enabled')}）")
            + f"：库里能发的 {fk.fmt_count(c['ok'])} 张、一共跟踪 {fk.fmt_count(c['total'])} 张；"
            + f"{self.lib.min_people} 个人用过才认、每天最多认 {self.lib.daily} 张（按{self.clock.label()}分天）"
        )
        try:  # 体检（批次 8）：开机 / 热重载各跑一次，日志里只写错误、警告 + 一行汇总（AstrBot 开机时平台、模型还没加载：那两项先不查）
            await self.doctor.boot("加载插件")
        except Exception as e:
            self.warn_once("doctor_boot", f"开机体检出错（不影响使用）：{e!r}"[:200], 600)

    def _own_logger(self):
        """本插件专属的 logger（名字是 astrbot.plugin.<插件名>）；拿到的是全局的 astrbot logger → None
        （交给 fishkit 按插件名取，不往全局 logger 上装过滤，别的插件的日志不受影响）"""
        lg = getattr(self, "logger", None)
        return lg if str(getattr(lg, "name", "") or "").startswith("astrbot.plugin.") else None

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
        """总开关的「只在这些群里开」（basic.groups；空 = 所有群）：收、发两边的外边界"""
        gs = self.conf_list("basic", "groups")
        return not gs or str(gid) in gs

    def collect_on(self, gid):
        """这个群收不收（批次 7）：basic.groups 和 collect.groups 两边都过（空的那边不限；都填了取交集）"""
        return in_lists(gid, self.conf_list("basic", "groups"), self.conf_list("collect", "groups"))

    def serve_on(self, gid):
        """这个群给不给候选、发不发（批次 7）：basic.groups 和 serve.groups 两边都过（空的那边不限；都填了取交集）"""
        return in_lists(gid, self.conf_list("basic", "groups"), self.conf_list("serve", "groups"))

    # ───────── 去哪改、面板在哪（统一做法十一.1：一律用 fishkit 的位置表，不自己写死 WebUI 的叫法）─────────
    def astrbot_ver(self):
        """这一版 AstrBot 的版本号（位置表只写这一版的点法）；读不到 → ''（两版都写）"""
        try:
            return astrbot_version()
        except Exception:  # noqa: BLE001
            return ""

    def where(self, ref):
        """ref（plugin:组.键 / astrbot:键 / card:reload …）→ 去哪改那一句；日志、指令回复、面板里手写的位置都用它。出错 → ''"""
        try:
            return fk.where_text(ref, schema=self.doctor.load_schema(), plugin=PLUGIN_NAME, name=DISPLAY, astrbot=self.astrbot_ver())
        except Exception:  # noqa: BLE001
            return ""

    def panel_at(self):
        """面板在哪：「WebUI 左侧「扩展功能」→「表情包懂你面板」」（指令回复、群里的体检最后一行用）"""
        return fk.panel_where(DISPLAY, plugin=PLUGIN_NAME)["text"]

    # ───────── 面板改配置（统一做法十一.3）─────────
    def confedit(self):
        """面板改本插件配置（fk.ConfEdit：只认 CONF_PANEL 里的键，按 schema 校验，save_config 不重载插件，记下面板改过的）"""
        if self._conf is None:
            self._conf = fk.ConfEdit(self.config, self.doctor.load_schema(), CONF_PANEL, store=self.state, context=self.context,
                                     on_change=self._conf_log)
        return self._conf

    def _conf_log(self, r):
        """面板改了配置：记一行审计（哪一项、原来 → 现在；长数字打码）+「最近动静」一笔；体检缓存作废；库的名额马上按新的算"""
        text = fk.scrub_digits(f"面板里改了配置「{r.get('label')}」：{r.get('old_text')} → {r.get('new_text')}（save_config，不用重载插件）")
        logger.info(f"{TAG} {text}")
        self.lib.note("conf", text)
        self.save()
        self.doctor.cache.clear()
        self._configure_lib()

    # ───────── 「这一阵」（统一做法十一.4：面板设的临时设置，到点自己恢复，只做收紧的）─────────
    def hold_key(self, gid=""):
        """群 → Holds 的群键（masker.key：12 个字母，存档里不放原号；跟 SeenGroups 给面板的 ref 一样）；私聊 →「p」"""
        return self.masker.key("g", str(gid)) if gid else "p"

    def hold_why(self, kind, gid="", now=None):
        """这个群（gid 空 = 私聊）现在有没有这一种临时设置 → 拦截原因（「面板设了先别发表情包（到 16:00）」）/ ''。
        群里顺带认「所有群」（*）；私聊只认「私聊」（p）：「所有群」不管私聊"""
        try:
            if gid:
                return self.holds.why(kind, self.hold_key(gid), now=now)
            return self.holds.why(kind, "p", star=False, now=now)
        except Exception:  # noqa: BLE001  读不出：当没有（从轻，跟以前一样）
            return ""

    def holds_text(self, event=None, now=None):
        """看状态的指令第一行下面那句（十一.6）：「临时 1 条：所有群 先别发表情包（到 21:00）」；没有 → ''。
        群里只说「所有群」和本群的；私聊里 AstrBot 管理员看全部，别人只看「私聊」那条（统一做法一.2：群里不点别的群）"""
        rows = self.holds.rows(now)
        if event is not None:
            gid = fk.group_id_of(event)
            if gid:
                rows = [r for r in rows if r.get("gk") in ("*", self.hold_key(gid))]
            elif not fk.is_astrbot_admin(event, self.context):
                rows = [r for r in rows if r.get("gk") == "p"]
        if not rows:
            return ""
        bits = [f"{_ww(r.get('where'), r.get('what'))}（{_to(r.get('until_text'))}）" for r in rows[:3]]
        return f"临时 {len(rows)} 条：" + "；".join(bits) + ("……" if len(rows) > 3 else "")

    def _hold_log(self, event, h):
        """「这一阵」设 / 撤 / 到点恢复：一行日志 +「最近动静」一笔（只有「所有群」「私聊」和群#编号，没有原号）；体检缓存作废"""
        what, till = _ww(h.get("where"), h.get("what")), _to(h.get("until_text"))
        if event == "add":
            text = f"面板设了「{what}」，{till} 自己恢复（面板「这一阵」里能撤销）"
        elif event == "undo":
            text = f"面板撤销了「{what}」（原来{till}）"
        else:
            text = f"面板设的「{what}」到点了，恢复（原来{till}）"
        try:
            logger.info(f"{TAG} {text}")
            self.lib.note("hold", text)
            self.save()
            self.doctor.cache.clear()
        except Exception as e:  # noqa: BLE001  记日志出错不影响设 / 撤
            self.warn_once("hold_log", f"「这一阵」记日志出错：{e!r}"[:200], 600)

    def _configure_lib(self):
        self.lib.configure(
            self.num("collect", "min_people", 2, 1, 50),
            self.num("learn", "daily", 10, 0, 500),
            min_people_mface=self.num("collect", "min_people_mface", 0, 0, 50),
        )
        col = getattr(self, "collect", None)
        if col is not None:
            col.skip_hids()  # collect.skip_users 新加了人：库里他已有的用法马上清掉（没变就什么都不做）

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
        """原图存进插件数据目录 → 存好了 True；不是图片 / 存不了 → False。
        这一条还没有第二道指纹（配字区，批次 3 以前的老条目）：拿这份原图补上（也在线程里算）"""
        try:
            name = await asyncio.to_thread(self._store_files, eid, data)
        except Exception as e:
            self.warn_once("store", f"存图失败：{e!r}"[:200], 300)
            return False
        if name:
            self.lib.set_file(eid, name)
            if not imgfeat.dh2_ok((self.lib.get(eid) or {}).get("dh2")):
                try:
                    self.lib.set_dh2(eid, await asyncio.to_thread(imgfeat.dh2_of, data))
                except Exception:
                    pass  # 补不上：后台按原图再补
            self.save()
        return bool(name)

    async def backfill_dh2(self, n=DH2_BATCH):
        """老条目补第二道指纹（sticker-15）：存着原图的、还没有的，一批最多 n 张（读图、算指纹都在线程里）→ 补了几张。
        没存原图的老条目照老规矩比（只看 64 位指纹），等下次存图时再补"""
        todo = self.lib.dh2_todo(n, skip=self._dh2_skip)
        if not todo:
            return 0
        paths = [self.file_path(self.lib.get(eid)) for eid in todo]
        got = await asyncio.to_thread(imgfeat.dh2_files, [p for p in paths if p is not None])
        it = iter(got)
        done = 0
        for eid, p in zip(todo, paths):
            v = next(it, "") if p is not None else ""
            if v and self.lib.set_dh2(eid, v):
                done += 1
            else:
                self._dh2_skip.add(eid)  # 原图读不了 / 不是图：这次运行不再试（重启再说）
        if done:
            self.save()
        return done

    def drop_files(self, eid):
        e = self.lib.get(eid)
        for p in (self.file_path(e), self.thumb_path(e)):
            try:
                if p is not None:
                    p.unlink()
            except OSError:
                pass
        self.lib.set_file(eid, "")

    # ───────── 回收站（审了不收的原图：TRASH_SEC 内能找回来）─────────
    def trash_hours(self):
        return TRASH_SEC // 3600

    def trash_files(self, eid):
        """审了不收（「/表情包 不收」、面板「不收」）：原图和缩略图先挪进 trash/（编号打错了也救得回：面板上点它的「重新认」就挪回来），
        TRASH_SEC 秒以后后台删掉；库里照旧记成没存着原图 → 挪进去了没有（没存着原图 / 挪不动 → 照老样子直接删）"""
        e = self.lib.get(eid)
        src = self.file_path(e)
        if src is None or not src.is_file():
            self.drop_files(eid)
            return False
        try:
            self.trash_dir.mkdir(parents=True, exist_ok=True)
            os.replace(src, self.trash_dir / src.name)
            os.utime(self.trash_dir / src.name)  # 挪进来的时刻：按它算多久以后删
            th = self.thumb_path(e)
            if th is not None and th.is_file():
                os.replace(th, self.trash_dir / f"{e['id']}.thumb.jpg")
        except OSError:
            self.drop_files(eid)
            return False
        self.lib.set_file(eid, "")
        return True

    def untrash(self, eid):
        """回收站里有这一张的原图（审了不收、还没到 TRASH_SEC）→ 挪回来、记上文件名 → 找回来了没有"""
        e = self.lib.get(eid)
        if not e or not self.trash_dir.is_dir():
            return False
        hits = [p for p in self.trash_dir.glob(f"{e['id']}.*") if p.is_file() and not p.name.endswith(".thumb.jpg")]
        if not hits:
            return False
        p = hits[0]
        try:
            os.replace(p, self.img_dir / p.name)
            th = self.trash_dir / f"{e['id']}.thumb.jpg"
            if th.is_file():
                os.replace(th, self.thumb_dir / f"{e['id']}.jpg")
        except OSError:
            return False
        self.lib.set_file(eid, p.name)
        self.save()
        return True

    def trash_sweep(self, now=None):
        """回收站里超过 TRASH_SEC 的删掉 → 删了几个文件"""
        if not self.trash_dir.is_dir():
            return 0
        now = time.time() if now is None else float(now)
        n = 0
        for p in list(self.trash_dir.glob("*")):
            try:
                if p.is_file() and now - p.stat().st_mtime > TRASH_SEC:
                    p.unlink()
                    n += 1
            except OSError:
                pass
        return n

    # ───────── 别的插件（duck typing：没装 / 没开 → None）─────────
    def peer(self, name):
        try:
            md = self.context.get_registered_star(name)
        except Exception:
            return None
        if md is None or getattr(md, "activated", True) is False:
            return None
        return getattr(md, "star_cls", None)

    def refresh_yields(self, log=True):
        """让路表（core/yields）里哪些装了并启用（fishkit.find_installed：get_all_stars 里 activated 的，自家的不算）→ id 列表。
        新认出来的每个说一句（只说一次：没变就不说）"""
        try:
            names = fk.find_installed(self.context, Y.KEYWORDS)
        except Exception:
            names = []
        ids = Y.match(names)
        new = [i for i in ids if i not in self.yield_ids]
        self.yield_ids, self._yield_t = ids, time.time()
        if log:
            for pid in new:
                e = Y.by_id(pid) or {}
                logger.info(f"{TAG} 装了{e.get('label', pid)}：{e.get('what', '')}")
        return ids

    def yields_now(self):
        """现在装了哪些要让路的（最多 YIELD_TTL 秒重新算一次；插件加载 / 卸载时马上算）"""
        if time.time() - self._yield_t > YIELD_TTL:
            self.refresh_yields()
        return self.yield_ids

    # ───────── 存档 / 后台 ─────────
    def save(self):
        """记一笔「库变了」。不在这里写盘：收消息、给候选、发图的时候同步写一整份（几 MB）会卡住事件循环；
        后台看到脏了满 5 秒才写一次（关的时候马上写）"""
        self.lib.mark()

    async def _flush(self):
        """写一次盘：分块编码（块和块之间让出事件循环）→ 线程里写"""
        if self._writing:
            return
        if self._writer.readonly:  # 存档读不了：这次运行不写（别拿手里这份空库盖掉盘上的好存档）
            self.lib.saved()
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
            self.save_error = ""
        except Exception as e:
            self.lib.mark()
            self.save_error = f"写盘出错：{type(e).__name__}"  # 给体检（只写异常的类名，不写路径）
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

    async def save_state(self):
        """state.json（账本、熔断、下载计数）：脏了才写、最快 5 秒一次（JsonStore 管），写盘在线程里"""
        try:
            await self.state.save_async()
        except Exception as e:
            self.warn_once("state", f"状态存档没写成（过一会儿再试）：{e!r}"[:200], 300)

    def store_health(self):
        """两份存档现在怎样（给体检 / 面板）：{"library": 一句话, "state": 一句话}；正常 = ''"""
        return {"library": self.lib_health, "state": dash_dates(self.state.health())}

    def note_api(self, name, ok):
        """OneBot 接口这次运行里调没调通（get_msg / delete_msg；体检「能力」那两项看）：只记次数，不记号码"""
        d = self.api_seen.setdefault(str(name), {"ok": 0, "fail": 0})
        d["ok" if ok else "fail"] += 1

    async def _loop(self):
        last_retry = last_dh2 = 0.0
        while not self._closed:
            await asyncio.sleep(1)
            try:
                self._configure_lib()
                self.holds.sweep()  # 「这一阵」到点的：清掉、记一笔「到点了，恢复」（读的时候本来就按到点时间算）
                if self.lib.save_due(SAVE_DELAY):
                    await self._flush()
                await self.save_state()
                if self.on() and time.time() - last_retry >= RETRY_SEC:
                    last_retry = time.time()
                    self.learn.retry()
                    self.trim_files()
                    await self.intake.refill(MAX_FILES - self.lib.file_count())  # 导入的原图被清掉了：有空位时从原包补回来
                    await asyncio.to_thread(self.trash_sweep)  # 审了不收、在回收站里放了 TRASH_SEC 的原图删掉
                if time.time() - last_dh2 >= DH2_SEC:
                    last_dh2 = time.time()
                    await self.backfill_dh2()
            except Exception as e:
                self.warn_once("loop", f"后台出错：{e!r}"[:200], 600)

    async def terminate(self):
        self._closed = True
        for t in list(self._tasks):
            t.cancel()
        if self._loop_task:
            self._loop_task.cancel()
        try:  # 关的时候：剩下没写的马上写（不管脏了几秒；只读的时候 Writer 不写）
            self._writer.write("".join(self.lib.dump_pieces()), self._writer.ticket())
            self.lib.saved()
        except Exception as e:
            logger.warning(f"{TAG} 关的时候存档失败：{e!r}"[:200])
        try:
            self.state.save(force=True)
        except Exception as e:
            logger.warning(f"{TAG} 关的时候状态存档失败：{e!r}"[:200])
        try:  # 热重载会新建实例：旧的兜底过滤摘掉（不然越装越多）
            fk.remove_log_scrubber(PLUGIN_NAME, logger=self._own_logger())
        except Exception:
            pass

    # ───────── 钩子（每个都兜住：出错只记日志，不让异常冒到 AstrBot 主流程）─────────
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE, priority=LISTEN_PRIORITY)
    async def on_group(self, event: AstrMessageEvent):
        """记下群里真人发的表情包（不拦消息、不回话）。"""
        self.heard_t = time.time()  # 体检「QQ 连没连上」：最近收到过群消息
        try:  # 见过的群（面板「这一阵」的选群下拉，重启不空）：原号、群名只存本插件数据目录的 state.json
            gid = fk.group_id_of(event)
            if gid and fk.notice_of(event) is None:
                self.seen.saw(gid, _group_name(event))
        except Exception:  # noqa: BLE001
            pass
        try:
            self._configure_lib()
            await self.collect.on_group(event)
        except Exception as e:
            self.warn_once("collect", f"收表情包出错（这条不收，不影响别的）：{e!r}"[:200], 60)

    # 批次 6（sticker-C2）：等待调模型 —— 这一轮是不是别的插件（request_llm）/ 定时任务 / run_turn 唤醒发起的，只记、不拦
    async def on_waiting(self, event: AstrMessageEvent):
        """记下这一轮是不是别的插件或定时任务让模型回话（不拦）。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_waiting(event)
        except Exception as e:
            self.warn_once("waiting", f"看这一轮是谁发起的出错（当成群友，照常给候选）：{e!r}"[:200], 60)

    if HAS_WAITING:
        on_waiting = _ON_WAITING(priority=WAIT_PRIORITY)(on_waiting)

    # 复查（sticker-04 / 4.30）：等待调模型的第二个钩子 —— 这一轮会走流式就现在给 send_streaming 包一层（排在最后：包在最外面）
    async def on_waiting_stream(self, event: AstrMessageEvent):
        """开着流式输出的那一轮，提前装好「字里的标记边发边去掉、说完补一张」那一层。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_waiting_stream(event)
        except Exception as e:
            self.warn_once("waiting_stream", f"流式那一轮装过滤出错（这一轮不给表情包候选）：{e!r}"[:200], 60)

    if HAS_WAITING:
        on_waiting_stream = _ON_WAITING(priority=WAIT_STREAM_PRIORITY)(on_waiting_stream)

    # 4.29.4：WebUI「会话管理」里按会话关掉本插件只挡消息 handler，下面这些钩子照样来 → 先问 hook_allows（4.30 直接放行）
    @filter.on_llm_request(priority=REQ_PRIORITY)
    async def on_llm_req(self, event: AstrMessageEvent, req: ProviderRequest):
        """回话前按最近的聊天挑几张表情包，只告诉模型这一轮。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_req(event, req)
        except Exception as e:
            self.warn_once("req", f"挑候选出错（这一轮不给）：{e!r}"[:200], 60)

    @filter.on_llm_response(priority=RESP_PRIORITY)
    async def on_llm_resp(self, event: AstrMessageEvent, resp: LLMResponse):
        """认出模型回复里写的「[表情包:编号]」。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_resp(event, resp)
        except Exception as e:
            self.warn_once("resp", f"认标记出错（发送前再试一次）：{e!r}"[:200], 60)

    @filter.on_decorating_result(priority=DECO_PRIORITY)
    async def on_decorate(self, event: AstrMessageEvent):
        """发出去之前把标记换成那张表情包。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_deco(event)
        except Exception as e:
            self.warn_once("deco", f"换图出错（这一轮不发表情包）：{e!r}"[:200], 60)

    # 批次 4（sticker-11）：模型用 send_message_to_user 发话 —— 两版都有这两个钩子，钩子拿到的 dict 就是随后执行用的那一个
    @filter.on_using_llm_tool(priority=SEND_TOOL_PRIORITY)
    async def on_tool_use(self, event: AstrMessageEvent, tool, tool_args):
        """模型用工具发消息时，去掉字里的表情包标记。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_tool(event, tool, tool_args)
        except Exception as e:
            self.warn_once("tool", f"去掉工具消息里的表情包标记出错（这一次不管）：{e!r}"[:200], 60)

    @filter.on_llm_tool_respond(priority=SEND_TOOL_PRIORITY)
    async def on_tool_result(self, event: AstrMessageEvent, tool, tool_args, tool_result):
        """模型这一轮用工具发过图，就不再另外配表情包。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_tool_done(event, tool, tool_args, tool_result)
        except Exception as e:
            self.warn_once("tool_done", f"看模型用工具发了什么出错（这一次不管）：{e!r}"[:200], 60)

    # 复查（sticker-C1 / 4.30）：这一轮开始时记下对话记录里已经有哪几条（4.30 一轮里可能有好几条 assistant：都要擦）
    async def on_agent_start(self, event: AstrMessageEvent, run_context):
        """记下这一轮开始时对话记录里已经有哪几条。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_begin(event, run_context)
        except Exception as e:
            self.warn_once("agent_begin", f"记这一轮开始时的对话记录出错（这一轮只擦最后一条）：{e!r}"[:200], 60)

    if callable(_ON_BEGIN):
        on_agent_start = _ON_BEGIN(priority=AGENT_BEGIN_PRIORITY)(on_agent_start)

    # 批次 4（sticker-C1）：AstrBot 存这一轮之前，本轮新加的 assistant 里的标记擦掉（两版都有 on_agent_done）
    @filter.on_agent_done(priority=AGENT_END_PRIORITY)
    async def on_agent_end(self, event: AstrMessageEvent, run_context, response):
        """存对话记录之前，擦掉这一轮回复里的表情包标记。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            self.serve.on_done(event, run_context, response)
        except Exception as e:
            self.warn_once("agent_done", f"擦对话记录里的表情包标记出错（这一轮不管）：{e!r}"[:200], 60)

    # 批次 5（sticker-02）：回复里有字的那一轮，字发出去以后单独补那一张（发送前那一步记进事件的；流式那一轮不来，在包装里补）
    async def on_sent(self, event: AstrMessageEvent):
        """有字的那一轮，字发完再单独补那一张表情包。"""
        try:
            if not await fk.hook_allows(self.context, event, PLUGIN_NAME):
                return
            await self.serve.after_sent(event)
        except Exception as e:
            self.warn_once("sent", f"单独补发表情包出错（这一张不发了）：{e!r}"[:200], 60)

    if HAS_AFTER_SENT:
        on_sent = _AFTER_SENT(priority=SENT_PRIORITY)(on_sent)

    # 批次 5（一.6）：有插件加载 / 卸载 → 让路表重新算（只认装了并启用的）
    async def on_peer_loaded(self, metadata=None):
        """别的插件装上时，重新认一遍装了哪些同类插件。"""
        try:
            self.refresh_yields()
        except Exception:
            pass

    async def on_peer_unloaded(self, metadata=None):
        """别的插件卸掉时，重新认一遍装了哪些同类插件。"""
        try:
            self.refresh_yields()
        except Exception:
            pass

    if callable(_ON_LOADED):
        on_peer_loaded = _ON_LOADED()(on_peer_loaded)
    if callable(_ON_UNLOADED):
        on_peer_unloaded = _ON_UNLOADED()(on_peer_unloaded)

    # 批次 8（三.1）：平台加载完（AstrBot 开机时插件比模型、平台先加载）→ 过 20 秒（等协议端连上）再体检一次，日志只写问题行
    async def on_platform_ready(self):
        """QQ 平台加载好以后再体检一次（只把要处理的、建议写进日志）。"""
        try:
            self.doctor.platform_loaded()
        except Exception:
            pass

    if callable(_ON_PLATFORM):
        on_platform_ready = _ON_PLATFORM()(on_platform_ready)

    # ───────── 指令 ─────────
    @filter.command_group("表情包")
    def sticker_cmd(self):
        """表情包懂你的指令：统计、体检、试、禁、解禁、收、待审、通过、不收、别记我、可以记我。"""
        pass

    @sticker_cmd.command("统计")
    async def cmd_stats(self, event: AstrMessageEvent):
        """看库里有多少能发的、今天认了几张、机器人发了几张。"""
        # 第一行带体检汇总（fishkit.check_status_line：「体检：正常」/「体检：有 1 件事要处理（发 /表情包 体检 看）」）
        try:
            head = await self.doctor.summary_line(event)
        except Exception:
            head = ""
        try:
            text = self.panel.stats_text(doctor=head, event=event)
        except Exception as e:
            text = f"（系统提示）表情包懂你：读统计出错了（{type(e).__name__}）"
        yield event.plain_result(text)

    # 批次 8（sticker-10）：体检 / 试 —— 身份在 modules/doctor_mod 里判（AstrBot 管理员哪里都行；群主、群管理员只在本群）
    @sticker_cmd.command("体检")
    async def cmd_doctor(self, event: AstrMessageEvent):
        """只读体检：哪里没配好、为什么不发（群主、群管理员和 AstrBot 管理员能看）。"""
        # 不调模型、不改设置；同一个群 30 秒内只回一次（这次不回就把事件停掉：_quiet）
        text = await self._cmd(self.doctor.cmd(event), "doctor", "体检")
        if text:
            yield event.plain_result(text)
        else:
            self._quiet(event)

    @sticker_cmd.command("试")
    async def cmd_try(self, event: AstrMessageEvent, text: str = ""):
        """发「/表情包 试 一句话」：看这句话会挑哪几张、别的为什么没挑（不调模型、不发图）。"""
        # 按本群现在的冷却、限频、范围算（serve.explain）；权限同体检
        reply = await self._cmd(self.doctor.try_cmd(event, text), "try", "试")
        if reply:
            yield event.plain_result(reply)
        else:
            self._quiet(event)

    def _quiet(self, event):
        """这条指令这次不回（30 秒内刚回过）：把事件停掉。不停的话 AstrBot 看这条消息「@ 了机器人、没人回过」，会把「表情包 体检」
        当成普通聊天交给默认模型（两版 pipeline/process_stage/stage.py：4.29.4 :64-73 | 4.30 :143-152）—— 多花一次钱、回什么不可控"""
        try:
            event.stop_event()
        except Exception:  # noqa: BLE001
            try:
                event.should_call_llm(True)  # 停不了：至少别走默认模型（名字反直觉：True = 不叫默认模型）
            except Exception:  # noqa: BLE001
                pass

    # 批次 5（sticker-07）：不挂框架级的 ADMIN —— 身份在 modules/ban_mod 里判（AstrBot 管理员全局；群主 / 群管理员只管本群）
    @sticker_cmd.command("禁")
    async def cmd_ban(self, event: AstrMessageEvent, no: str = "", more: str = ""):
        """不再发某一张：回复那张或写编号，后面加「撤回」顺便撤回机器人那条。"""
        # 不写编号 = 你回复的那张，或本群最近发的一张；AstrBot 管理员：所有群都不发；群主、群管理员：只让本群不发
        yield event.plain_result(await self._ban_cmd(event, True, no, more))

    @sticker_cmd.command("解禁")
    async def cmd_unban(self, event: AstrMessageEvent, no: str = "", more: str = ""):
        """把禁了的那张解禁。"""
        # /表情包 解禁 [编号]：群主、群管理员解的是本群的「不发」
        yield event.plain_result(await self._ban_cmd(event, False, no, more))

    async def _ban_cmd(self, event, on, *args):
        try:
            return await self.bans.run(event, on, args)
        except Exception as e:
            self.warn_once("ban", f"禁用 / 解禁出错：{e!r}"[:200], 60)
            return f"（系统提示）表情包懂你：{'禁' if on else '解禁'}出错了（{type(e).__name__}）"

    # 批次 7（sticker-03）：收一张 —— 身份在 modules/intake_mod 里判（AstrBot 管理员、QQ 群主 / 群管理员；名片冒充的不算）
    @sticker_cmd.command("收")
    async def cmd_take(self, event: AstrMessageEvent):
        """回复一张图发它（或者跟图一起发），直接收进表情包库。"""
        # 不用凑人数，照样扣认图的名额、过两道过滤；AstrBot 管理员、群主、群管理员能用，私聊里只认 AstrBot 管理员
        yield event.plain_result(await self._cmd(self.intake.take(event), "收", "收表情包"))

    # 批次 7（sticker-C5）：先审后发 —— 先只给 AstrBot 管理员
    @sticker_cmd.command("待审")
    async def cmd_pending(self, event: AstrMessageEvent):
        """列出等着审的表情包（AstrBot 管理员）。"""
        # 最多列 10 张；只有打开了「认好的图先审再发」才会有
        yield event.plain_result(await self._cmd(self.learn.pending_cmd(event), "pending", "列待审"))

    @sticker_cmd.command("通过")
    async def cmd_pass(self, event: AstrMessageEvent, no: str = ""):
        """待审的这张能发了（AstrBot 管理员）。"""
        yield event.plain_result(await self._cmd(self.learn.review_cmd(event, no, True), "pass", "审核"))

    @sticker_cmd.command("不收")
    async def cmd_decline(self, event: AstrMessageEvent, no: str = ""):
        """待审的这张不收（AstrBot 管理员）。"""
        # 原图先进回收站（trash/），24 小时内在面板点「重新认」能找回来
        yield event.plain_result(await self._cmd(self.learn.review_cmd(event, no, False), "decline", "审核"))

    # 批次 7（sticker-C7）：谁都能用，只管自己（按 QQ 给的发送者号算，名单里只存加盐的哈希）
    @sticker_cmd.command("别记我")
    async def cmd_optout(self, event: AstrMessageEvent):
        """以后不记你发的表情包和说的话，你以前的用法也清掉（只管你自己）。"""
        yield event.plain_result(await self._cmd(self.collect.opt_out_cmd(event, True), "optout", "别记我"))

    @sticker_cmd.command("可以记我")
    async def cmd_optin(self, event: AstrMessageEvent):
        """撤销「别记我」，以后照常记。"""
        # 以前清掉的不会回来
        yield event.plain_result(await self._cmd(self.collect.opt_out_cmd(event, False), "optin", "可以记我"))

    async def _cmd(self, coro, key, what):
        """跑一条指令 → 回执；出错只回一句（系统口吻，不带名字、号码），原因进日志"""
        try:
            return await coro
        except Exception as e:
            self.warn_once("cmd_" + key, f"「{what}」出错：{e!r}"[:200], 60)
            return f"（系统提示）表情包懂你：{what}出错了（{type(e).__name__}）"

    def _ban_text(self, no, on, event, eid=None, show_name=True):
        """AstrBot 管理员的全局禁用 / 解禁（身份在 modules/ban_mod 里判过了）→ 回执。eid 给了就禁这一条（回复一张群友的图禁的那种：
        还在跟踪、没编号的条目 no 都是 0，不能再按编号绕一圈 —— 会对上库里随便哪一条没编号的）；不给 = 按编号找。
        show_name：回执里写不写名字（群里禁别的群专属的那张：不点名，统一做法一.2）"""
        if eid is None:
            eid = self.lib.by_no(no)
        e = self.lib.get(eid) if eid else None
        if not e:
            return f"（系统提示）没有编号 {fk.clip(str(no or ''), 8) or '（没写）'} 这一张。用法：/表情包 {'禁' if on else '解禁'} <编号>"
        self.lib.ban(eid, on, ADMIN_WHO)  # 动态记录只写身份，不写昵称、QQ 号
        self.save()
        name = (e.get("learned") or {}).get("name") or e.get("mface") or ""
        n = int(e.get("no") or 0)
        head = (f"#{n}" if n else "这一张") + (f"「{name}」" if show_name and name else "")
        tail = "" if show_name else "（这张不是本群的，名字不在群里显示）"
        return f"（系统提示）{head}" + ("禁用了：所有群都不发、不给模型看。" if on else "解禁了（所有群都不发的那一条撤了）。") + tail

    # ───────── 给别的插件用的接口（统一做法一.6：公开、不抛异常、出错返回保守值；签名写在 docs/详细说明.md「给别的插件用的接口」）─────────
    STICKER_FIELDS = ("name", "text", "scene", "meme", "meaning", "usage", "you", "trap")

    def sticker_entry(self, key):
        """库里认好的那张（把握够的）→ 词条的拷贝 {name, text, scene, meme, meaning, usage, you, trap（有的才给，都是字）,
        conf（把握 0～100）}。key：凭据（「f:」+ QQ 给的文件名 / 商城表情 id，「m:」+ 图片内容的 md5），也可以给一组（list / tuple：
        按顺序第一个认好的，最多看 10 个）。没有、把握不够、判了不收、还在待审、本插件关着、出错 → None（不抛异常）。"""
        # 统一做法十.7：签名、返回照看图懂梗的 sticker_entry 写（两边认过的表情包双向共用）。兄弟插件「看图懂梗」认表情包之前先问这里，
        # 认到了就不另外调看图模型；库的内部结构（lib.items / learned 的字段）以后可能改，别直接读。被禁用的照样给（禁的是「不发」，意思没错）
        try:
            if not self.on():
                return None
            keys = [key] if isinstance(key, str) else list(key or ())[:10]
            for k in keys:
                if not isinstance(k, str) or not k:
                    continue
                eid = self.lib.by_key(k)
                e = self.lib.get(eid) if eid else None
                if not e or e.get("reject") or self.lib.is_pending(e):
                    continue
                L = e.get("learned")
                if not isinstance(L, dict) or not E.usable(L):
                    continue
                out = {f: str(L.get(f)) for f in self.STICKER_FIELDS
                       if isinstance(L.get(f), (str, int, float)) and not isinstance(L.get(f), bool) and str(L.get(f))}
                try:
                    out["conf"] = max(0, min(100, int(L.get("conf") or 0)))
                except (TypeError, ValueError):
                    out["conf"] = 0
                return out
        except Exception:  # noqa: BLE001  给别人用的口子：一律不往外抛
            return None
        return None

    # ───────── 面板（WebUI 左侧「扩展功能」→「表情包懂你面板」）─────────
    def _register_web(self):
        try:
            if importlib.util.find_spec("astrbot.api.web") is None:  # 4.29 以后才有：老版本就不开面板
                return
        except Exception:
            return
        self.context.register_web_api(f"/{PLUGIN_NAME}/state", self.panel.web_state, ["GET"], "表情包懂你：状态")
        self.context.register_web_api(f"/{PLUGIN_NAME}/doctor", self.panel.web_doctor, ["GET"], "表情包懂你：体检（只读）")
        self.context.register_web_api(f"/{PLUGIN_NAME}/spend", self.panel.web_spend, ["GET"], "表情包懂你：花费（认图调了几次、token）")
        self.context.register_web_api(
            f"/{PLUGIN_NAME}/action", self.panel.web_action, ["POST"],
            "表情包懂你：禁用 / 解禁 / 重新认 / 改词条 / 审核 / 导入 / 批量禁用、重认（先预览再确认）/ 显示完整号码 / "
            "改白名单里的配置 / 这一阵（先别发、先别学，到点自己恢复）"
        )
        self.context.register_web_api(f"/{PLUGIN_NAME}/export", self.panel.web_export, ["GET"], "表情包懂你：导出成表情包管理器的包")
        self.web_ok = True
