#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档和发版材料（统一做法六、七、五.1；只读文件，不用装 AstrBot）：python tests/test_docs.py [插件目录 默认上一层]

  A 版本号三处一致：metadata.yaml（vX.Y.Z）= main.py 的 VERSION（不带 v）= CHANGELOG 第一节；README 不写「x.y.z 试用版」
  B metadata.yaml（六.2）：category 是分类 ID（entertainment）、tags 3～6 个且第一个是「鱼力max」、不挂还没做的「斗图」、
    short_desc ≤ 30 字、desc 第一句讲效果、写了跟鱼力max 其他插件一起装（不用「让路」这个词）、不写「细节和配置见 README」；
    astrbot_version 不收紧、不带 v；没声明 views / pages
  C README 第一屏（六.1）：标题 → 一句话（≤ 40 字）→「没装 / 装了」对比表 → 3 步上手 → 常见问题；第一屏不写版本号、试用版、系列介绍；
    「常见问题」就是 core/checkup.faq_md() 那张表（跟体检里每一项下面那条常见问题同一份），第一行「装了没反应」、最后一行指向体检、4～8 行；
    体检里带的每个 faq.q 在这张表里都有；对比表、「填」那一步写的数跟配置的默认值对得上
  D README 瘦身（十.5）：只有 3 步上手、常见问题、常用配置、反馈四节（AstrBot 的插件详情页把 README 全文显示出来），留一行完整地址
    指向 docs/详细说明.md；常用配置列的就是默认露出来的那几项。docs/详细说明.md：章节按模板的顺序、每节有 <a id>；
    「和别的插件一起装」里有 core/yields.md() 那张同类插件表；配置表列全了每个键（中文名一字不差，常用 / 高级照 core/conf.CONF_TIERS 分）；
    指令表列全了 main.py 里的子命令；「给别的插件用的接口」写了 sticker_entry 的签名（跟 main.py 一样）；
    6 位以上的数字只在 README「反馈」一节；链接只有作者自己的 GitHub；系列旧名只在 docs「鱼力max 系列」那一节；不再让人「自己把 QQ 号抹掉」；
    README 里没有词表里要换掉的自造词（十.4）
  E i18n（六.3、四.1）：zh-CN / en-US / ja-JP / ru-RU 四个文件、合法 JSON、没有点号键、面板标题 views. 和 pages. 两套都有；
    zh-CN 只写面板标题；en-US 写了 metadata、默认露出来的配置项和每个 show_advanced，键都在 schema 里；ja-JP / ru-RU 只写面板标题
  F CHANGELOG（七.2、十.5、十.8）：只留最近 3 个版本，末尾一行完整地址指向 docs/CHANGELOG_更早.md；第一节「## vX.Y.Z（YYYY-MM-DD）」、
    先一句话再「升级须知」（v0.3.0：面板改版、配置页、体检分级、看图懂梗）；统一做法那一轮的大版本那一节（第一个带「修了」的，v0.2.0）
    几块按顺序、「修了」每条带差距编号且不重复、这一轮没做的（sticker-22、sticker-C8）不写进「修了」；没有 6 位以上的数字、没有没填的占位符
  G 打包（五.1、五.4）：.gitattributes 留着 text=auto、加了 tests/ .github/ docs/ 的 export-ignore；.github/workflows/test.yml 在，
    有四个任务；旁边有 _fishkit 主副本时跟 ci_test.yml 逐字节一样
"""

import importlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(ROOT))
CK = importlib.import_module("core.checkup")
YT = importlib.import_module("core.yields")
CF = importlib.import_module("core.conf")
RES = []

NAME = "astrbot_plugin_fatfish_sticker"


def _load_fishkit():
    """插件自带的 fishkit.py（v0.3.0 起「去哪改」用它的位置表）。载入时不让它 import astrbot（装了 AstrBot 的环境里一 import
    就会在当前目录建 data/ —— 统一做法五.1）：先把 astrbot 占成 None，载完再拿掉（照群管说了算）"""
    import importlib.util  # noqa: PLC0415

    block = [k for k in ("astrbot", "astrbot.api") if k not in sys.modules]
    for k in block:
        sys.modules[k] = None
    try:
        spec = importlib.util.spec_from_file_location("fishkit_docs", ROOT / "fishkit.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for k in block:
            sys.modules.pop(k, None)
    return mod


FK = _load_fishkit()
# 跟 main.py 导入时挂的一样（README 的「常见问题」、docs 的同类插件表不知道用户是哪版 AstrBot：两版不一样的地方两版都写）
CK.WHERE = lambda ref, schema=None, astrbot="": FK.where_text(ref, schema=schema, plugin=NAME, name="鱼力max · 表情包懂你", astrbot=astrbot)
CMD = "表情包"
NOT_DONE = ("sticker-22", "sticker-C8")  # 这一轮没做的（跟队形、相册里的普通图片）：不许写进「修了」


def check(cond, msg, why=""):
    RES.append((bool(cond), msg))
    print(("  [过]   " if cond else "  [没过] ") + msg + ("" if cond or not why else f"\n           {str(why)[:900]}"))
    return bool(cond)


def read(rel):
    p = ROOT / rel
    return p.read_text(encoding="utf-8") if p.is_file() else ""


def load_meta(text):
    """metadata.yaml → dict。有 PyYAML 就用它（AstrBot 也是 yaml.safe_load）；单测环境不一定装了：退回只认「键: 值」和「  - 项」的读法"""
    try:
        import yaml  # noqa: PLC0415

        d = yaml.safe_load(text)
        return d if isinstance(d, dict) else {}
    except ImportError:
        pass
    d, key = {}, None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*?)\s*$", raw)
        if m:
            key, val = m.group(1), m.group(2)
            d[key] = val.strip("\"'") if val else []
            continue
        m = re.match(r"^\s+-\s*(.*?)\s*$", raw)
        if m and key and isinstance(d.get(key), list):
            d[key].append(m.group(1).strip("\"'"))
    return d


SCHEMA = json.loads(read("_conf_schema.json"))
MAIN = read("main.py")
META = load_meta(read("metadata.yaml"))
README = read("README.md")
CHANGELOG = read("CHANGELOG.md")
LINES = README.splitlines()


def sections(text):
    """README → [(标题, 起始行号, 这一节的字)]（只认「## 」开头的二级标题）"""
    out, cur, start, buf = [], None, 0, []
    for i, line in enumerate(text.splitlines()):
        if line.startswith("## "):
            if cur is not None:
                out.append((cur, start, "\n".join(buf)))
            cur, start, buf = line[3:].strip(), i, []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.append((cur, start, "\n".join(buf)))
    return out


SECS = sections(README)


def sec(prefix):
    """标题以 prefix 开头的那一节的字（没有 → ""）"""
    return next((body for title, _, body in SECS if title.startswith(prefix)), "")


def desc_of(key):
    """「learn.daily」→ _conf_schema.json 里它的 description；最外层的键直接写"""
    g, _, k = key.partition(".")
    node = (SCHEMA.get(g) or {}) if not k else ((SCHEMA.get(g) or {}).get("items") or {}).get(k) or {}
    return str(node.get("description") or "")


def default_of(key):
    g, _, k = key.partition(".")
    node = (SCHEMA.get(g) or {}) if not k else ((SCHEMA.get(g) or {}).get("items") or {}).get(k) or {}
    return node.get("default")


# ═══════════════════════════════ A 版本号 ═══════════════════════════════
print("[A 版本号三处一致]")
ver = str(META.get("version") or "")
check(re.fullmatch(r"v\d+\.\d+\.\d+", ver), "metadata.yaml 的 version 写成 vX.Y.Z", ver)
mv = re.search(r'^VERSION\s*=\s*"([^"]+)"', MAIN, re.M)
check(mv and "v" + mv.group(1) == ver, "main.py 的 VERSION（不带 v，显示时前面加 v）= metadata.yaml 的 version", (mv and mv.group(1), ver))
cl = re.search(r"^##\s+(v\d+\.\d+\.\d+)（(\d{4}-\d{2}-\d{2})）", CHANGELOG, re.M)
first_h2 = next((ln for ln in CHANGELOG.splitlines() if ln.startswith("## ")), "")
check(cl and cl.group(1) == ver and first_h2.startswith(f"## {ver}（"), "CHANGELOG 第一节就是这个版本：「## vX.Y.Z（YYYY-MM-DD）」", first_h2)
check(not re.search(r"\d+\.\d+\.\d+\s*试用版", README) and "试用版" not in README, "README 不写「x.y.z 试用版」（版本号只在 metadata / main.py / CHANGELOG 三处）")

# ═══════════════════════════════ B metadata.yaml ═══════════════════════════════
print("\n[B metadata.yaml（市场卡片）]")
check(META.get("name") == NAME and META.get("display_name") == "鱼力max · 表情包懂你", "name、display_name 没变", (META.get("name"), META.get("display_name")))
check(META.get("category") == "entertainment", "category 是分类 ID：entertainment（中文分类 4.30 的市场认不出）", META.get("category"))
tags = META.get("tags") if isinstance(META.get("tags"), list) else []
check(3 <= len(tags) <= 6 and tags[0] == "鱼力max" and len(set(tags)) == len(tags), "tags 3～6 个、不重复、第一个是「鱼力max」", tags)
check(not {"插件", "AI", "ai", "机器人"} & set(tags) and "表情包" in tags, "tags 没有「插件」「AI」这种空词，有用户会搜的「表情包」", tags)
check("斗图" not in tags, "tags 不挂还没做的「斗图」（跟队形 sticker-22 做了再挂回去）", tags)
sd, desc = str(META.get("short_desc") or ""), str(META.get("desc") or "")
check(0 < len(sd) <= 30 and not re.search(r"v?\d+\.\d+", sd), f"short_desc {len(sd)} 个字（≤ 30），不写版本号", sd)
first = re.split(r"[。！]", desc, maxsplit=1)[0]
check("表情包" in first and "细节和配置见 README" not in desc and "一起装" in desc and "让路" not in desc and not re.search(r"v\d+\.\d+", desc),
      "desc：第一句讲效果、写了跟鱼力max 其他插件一起装（不用「让路」这个词）、不写「细节和配置见 README」、不写版本号", desc[:120])
check(str(META.get("astrbot_version")) == ">=4.29,<5", "astrbot_version 还是 >=4.29,<5（不收紧：范围不满足 AstrBot 直接不加载）", META.get("astrbot_version"))
check(META.get("support_platforms") == ["aiocqhttp"] and "views" not in META and "pages" not in META,
      "只支持 aiocqhttp；没声明 views / pages（4.30 严格校验，写错整份作废）")
check(META.get("license") == "MIT" and str(META.get("repo", "")) == f"https://github.com/Vegra85/{NAME}", "license、repo 照旧")

# ═══════════════════════════════ C README 第一屏 ═══════════════════════════════
print("\n[C README 第一屏：一句话 → 对比 → 3 步上手 → 常见问题]")
check(LINES and LINES[0] == "# 鱼力max · 表情包懂你", "第一行是标题", LINES[:1])
body = [ln for ln in LINES[1:] if ln.strip()]
one = body[0] if body else ""
m1 = re.fullmatch(r"\*\*(.+)\*\*", one.strip())
check(m1 and len(m1.group(1)) <= 40, f"标题下面第一句是加粗的一句话（{len(m1.group(1)) if m1 else '?'} 个字，≤ 40）", one)
h2 = [t for t, _, _ in SECS]
check(h2[:2] == ["3 步上手", "常见问题（症状 → 先看什么 → 改哪项）"], "前两个二级标题：3 步上手、常见问题", h2[:3])
cut = next((s for t, s, _ in SECS if t.startswith("3 步上手")), 0)
head_part = "\n".join(LINES[:cut])
rows = [ln for ln in head_part.splitlines() if ln.startswith("|")]
check(rows[:2] == ["| 没装 | 装了 |", "|---|---|"] and 3 <= len(rows) - 2 <= 4, f"一句话下面是「没装 / 装了」对比表（{len(rows) - 2} 行）", rows[:2])
cd, win, rmax = default_of("serve.cooldown_min"), default_of("serve.rate_window_min"), default_of("serve.rate_max")
check(f"{cd} 分钟内不再发" in head_part and f"{win} 分钟最多 {rmax} 张" in head_part,
      f"对比表里的数跟配置的默认值一样（同一张 {cd} 分钟、每个群 {win} 分钟最多 {rmax} 张）", rows[-1:])
start = sec("3 步上手")
steps = re.findall(r"^(\d)\. \*\*(.+?)\*\*", start, re.M)
check([s[0] for s in steps] == ["1", "2", "3"] and [s[1] for s in steps] == ["装", "填", "体检"], "3 步：装、填、体检", steps)
check(f"「{desc_of('learn.vision_provider_id')}」" in start and f"/{CMD} 体检" in start and "「显示高级项」" in start and "「还要调别的」" in start
      and "显示全部分组" not in start and "显示这一组的高级项" not in start and "「正常」" in start and "提示" in start,
      "「填」那一步写的是配置里的原名「看图用哪个模型…」；「体检」那一步写了 /表情包 体检、看最上面那句「正常」、灰色的提示；"
      "其余收在「显示高级项」和「还要调别的」里（v0.3.0 的叫法）")
check(f"每天最多认 {CK.CHAT_DAILY} 张" in start and f"/{CMD} 收" in start and f"/{CMD} 试" in start,
      f"「填」那一步写了退到对话模型时每天最多认 {CK.CHAT_DAILY} 张；不想等的写了导入和「/表情包 收」，当场看效果写了「/表情包 试」")
faq_sec = sec("常见问题")
fm = CK.faq_md(SCHEMA)
check(fm in faq_sec, "「常见问题」那张表就是 core/checkup.faq_md()（跟体检里的常见问题同一份数据；改了 FAQ 要重新生成 README）",
      "README 里的表跟 faq_md() 对不上")
qs = [e["symptom"] for e in CK.FAQ]
mapped = {fid for _, fid in CK.FAQ_OF}
check(mapped <= {e["id"] for e in CK.FAQ} and all(f"| {q} |" in faq_sec for q in qs),
      "体检里带的常见问题（faq.q）都在 README「常见问题」那张表里、一字不差", [q for q in qs if f"| {q} |" not in faq_sec])
frows = [ln for ln in faq_sec.splitlines() if ln.startswith("| ") and not ln.startswith("| 症状")]
check(frows and frows[0].startswith("| 装了没反应") and f"/{CMD} 体检" in frows[-1] and 4 <= len(frows) <= 8,
      f"常见问题 {len(frows)} 行（4～8）：第一行「装了没反应」，最后一行指向体检")
check(all(e["symptom"] in faq_sec for e in CK.faq_rows(SCHEMA)), "常见问题的每个症状 README 里都有")
fs_end = next((s for t, s, _ in SECS if t.startswith("常见问题")), 0)
nxt = next((s for t, s, _ in SECS if s > fs_end), len(LINES))
screen = "\n".join(LINES[:nxt])
check(not re.search(r"\d+\.\d+\.\d+", screen) and "试用版" not in screen and "九个插件" not in screen and "系列" not in screen,
      "第一屏不写版本号、试用版、系列介绍（系列放文末）")

# ═══════════════════════════════ D README 瘦身；挪到 docs/详细说明.md 的那些 ═══════════════════════════════
print("\n[D README 瘦身（十.5）；docs/详细说明.md：章节顺序、锚点、同类插件表、配置表、指令表、接口、号码、链接]")
REPO = f"https://github.com/Vegra85/{NAME}"
check(h2 == ["3 步上手", "常见问题（症状 → 先看什么 → 改哪项）", "常用配置", "反馈"],
      "README 只有四节：3 步上手、常见问题、常用配置、反馈（AstrBot 的插件详情页会把 README 全文显示出来）", h2)
check(len(LINES) <= 80, f"README {len(LINES)} 行（≤ 80：以前 280 多行，详情页里要翻二十几屏）")
no_anchor = [t for t, s_, _ in SECS if s_ == 0 or not re.fullmatch(r'<a id="[a-z0-9-]+"></a>', LINES[s_ - 1].strip())]
check(not no_anchor, "README 每个二级标题前一行都有 <a id>（市场页的标题没有锚点）", no_anchor)
check(f"{REPO}/blob/main/docs/详细说明.md" in README, "README 留一行完整的 GitHub 地址指向 docs/详细说明.md（docs/ 不进下载包，WebUI 里看不到相对链接）")
cfg_sec = sec("常用配置")
shown = [k for k, t in CF.CONF_TIERS.items() if t == CF.BASIC]
rows_ = re.findall(r"^\| (.+?)（`([a-z_.]+)`） \|", cfg_sec, re.M)
check(sorted(k for _, k in rows_) == sorted(shown) and all(desc_of(k) == d for d, k in rows_),
      f"「常用配置」列的就是默认露出来的 {len(shown)} 项（中文名一字不差）", rows_)
check("显示高级项" in cfg_sec and "还要调别的" in cfg_sec and desc_of("basic.enabled") in cfg_sec and "价格" in cfg_sec and "照样生效" in cfg_sec
      and "停用" in cfg_sec,
      "「常用配置」写了：其余收在各组的「显示高级项」和「还要调别的」里（「开启」也在里面，也能在插件列表里停用）、价格三项不在配置页显示了，改过的照样生效")
check("WebUI 左侧「插件」→「鱼力max · 表情包懂你」卡片底部的齿轮" in start and "WebUI 左侧「扩展功能」→「表情包懂你面板」" in start and "「去改」" in start
      and "卡片右上的开关" in start and "卡片右上的开关" in cfg_sec and "「体检明细」里能直接改" in cfg_sec and "会把面板改的盖回去" in cfg_sec,
      "README 照模板 v4（统一做法十一）：配置在哪写「WebUI 左侧「插件」→ 卡片底部的齿轮」、面板在哪写「WebUI 左侧「扩展功能」→「表情包懂你面板」」、"
      "停用写「卡片右上的开关」；体检明细每一条有「去改」、面板能直接改几项（配置弹窗开着时别点保存）")
OLD_WORDS = ("本插件配置 →", "AstrBot 配置 →", "其他配置", "系统配置 →", "会话管理", "点「停用」", "重启插件", "AstrBot 面板 →", "打开页面", "插件列表里")
_both = README + read("docs/详细说明.md")
check(not [w for w in OLD_WORDS if w in _both], "README、docs 里没有 WebUI 上没有的老叫法（统一做法十一.1）", [w for w in OLD_WORDS if w in _both])
bad_words = [w for w in ("让路", "兜底", "熔断", "攒一攒", "尾巴含糊", "观望", "收尾冷却") if w in README]
check(not bad_words, "README 里没有词表里要换掉的自造词（十.4：让路、兜底、熔断……）", bad_words)

DOC = read("docs/详细说明.md")
DLINES = DOC.splitlines()
DSECS = sections(DOC)
dh2 = [t for t, _, _ in DSECS]


def dsec(prefix):
    return next((body for title, _, body in DSECS if title.startswith(prefix)), "")


ORDER = ["它具体做什么", "花多少钱", "和别的插件一起装", "配置", "指令", "面板", "隐私", "已知限制", "给别的插件用的接口", "测试", "鱼力max 系列"]
got = [next((i_ for i_, p_ in enumerate(ORDER) if t.startswith(p_)), -1) for t in dh2]
check(DOC and -1 not in got and got == sorted(got) and len(set(got)) == len(ORDER), "docs/详细说明.md 的二级标题按模板的顺序、一个不少（v0.3.0 有了「给别的插件用的接口」）", dh2)
no_anchor = [t for t, s_, _ in DSECS if s_ == 0 or not re.fullmatch(r'<a id="[a-z0-9-]+"></a>', DLINES[s_ - 1].strip())]
check(not no_anchor, "docs/详细说明.md 每个二级标题前一行都有 <a id>", no_anchor)
ids, dids = re.findall(r'<a id="([a-z0-9-]+)"></a>', README), re.findall(r'<a id="([a-z0-9-]+)"></a>', DOC)
check(len(ids) == len(set(ids)) and len(dids) == len(set(dids)), "锚点不重名（README、docs 各自算）", (ids, dids))
co = dsec("和别的插件一起装")
check(YT.md(lambda ref: CK.where_of(ref, SCHEMA)) in co,
      "「和别的插件一起装」里有 core/yields.md() 那张同类插件表（跟体检、发图那一步同一份；去哪关由 fishkit 的位置表拼，两版都写；改了表要重新生成）")
check(all(f"鱼力max · {x}" in co for x in ("看图懂梗", "认 AI", "活人感")) and all(x in co for x in ("天使之心", "主动回复", "隔离对话")) and "sticker_entry" in co,
      "兄弟插件（看图懂梗：两边共用、走 sticker_entry；认 AI、活人感）、天使之心和 AstrBot 自带的主动回复、隔离对话各有一行")
check("1_000_000" in co and "99999" in co and not re.search(r"\d{6,}", co), "钩子先后那张表：优先级写成 1_000_000 这种（没有 6 位以上的连续数字）")
how = dsec("它具体做什么")
check(all(f"**{x}**" in how for x in ("收", "认", "找", "给", "发", "管")), "「它具体做什么」按 收 → 认 → 找 → 给 → 发 → 管 写")

cfg = dsec("配置")
common, _, adv = cfg.partition("### 高级")
miss, wrong = [], []
for key, tier in CF.CONF_TIERS.items():
    cell = f"{desc_of(key)}（`{key}`）"
    if not desc_of(key) or cell not in cfg:
        miss.append(key)
    elif (tier == CF.ADVANCED) != (cell in adv and cell not in common) or (tier != CF.ADVANCED) != (cell in common and cell not in adv):
        wrong.append(key)
keys = [f"{g}.{k}" for g, v in SCHEMA.items() if v.get("type") == "object" for k in v.get("items") or {}] + \
       [g for g, v in SCHEMA.items() if v.get("type") != "object"]
check(not miss and set(keys) == set(CF.CONF_TIERS), f"配置表列全了 _conf_schema.json 的 {len(keys)} 个键，写成「中文名（`键`）」、中文名一字不差", miss)
check(not wrong and "### 常用" in common, "常用 / 高级照 core/conf.CONF_TIERS 分：basic 和开关在「常用」表，advanced 在「高级」表（「开启」也在高级里）", wrong)
check("不在配置页显示" in cfg and "还要调别的" in cfg, "配置一节写明价格三项不在配置页显示（改过的照样生效）、「还要调别的」下拉框")
subs = re.findall(r'@sticker_cmd\.command\("([^"]+)"\)', MAIN)
cs = dsec("指令")
check(subs and not [s_ for s_ in subs if f"| /{CMD} {s_}" not in cs], f"指令表列全了 main.py 里的 {len(subs)} 个子命令", [s_ for s_ in subs if f"| /{CMD} {s_}" not in cs])
check("名片" in cs and "admins_id" in cs, "指令一节写了身份只认 QQ 给的群身份（名片冒充的不算）、AstrBot 管理员要填 admins_id")
api = dsec("给别的插件用的接口")
m = re.search(r"^    def sticker_entry\(self, (.*?)\):", MAIN, re.M)
check(m and f"sticker_entry({m.group(1)})" in api and f'"{NAME}"' in api and "不抛异常" in api and "None" in api,
      "接口：sticker_entry 的签名跟 main.py 一样；写了怎么拿到它、没有 / 出错返回 None、不抛异常", m and m.group(1))
pn = dsec("面板")
check("体检明细" in pn and "最近学到的" in pn and "花了多少" in pn and "fishkit_panel.js" in pn and "哪里不对" not in pn and "表情包库" in pn and "最近几轮" in pn,
      "面板一节写的是新面板（体检明细、最近学到的、花了多少；共用的外壳；表情包库、最近几轮两个页签），不再有「哪里不对」页签")

long_bad, fb_nums = [], set()
for title, s_, body_ in SECS:
    for i_, line in enumerate(body_.splitlines(), s_ + 2):
        for m_ in re.finditer(r"\d{6,}", line):
            (fb_nums.add(m_.group(0)) if title.startswith("反馈") else long_bad.append(f"README 第 {i_} 行（{len(m_.group(0))} 位）"))
long_bad += [f"docs 第 {i_} 行" for i_, line in enumerate(DLINES, 1) if re.search(r"\d{6,}", line)]
check(not long_bad and len(fb_nums) <= 1 and not re.search(r"\d{6,}", "\n".join(LINES[:SECS[0][1]] if SECS else LINES)),
      "6 位以上的数字只在 README「反馈」一节（作者定的公开反馈群号，最多一个）；docs 里一个都没有", long_bad[:5])
check(h2 and h2[-1] == "反馈", "「反馈」是 README 最后一节（全文唯一能写号码的地方）", h2[-1:])
links = re.findall(r"https?://[^\s)>\]」，。]+", README + "\n" + DOC)
check(links and all(u.startswith("https://github.com/Vegra85/") for u in links), "链接只有作者自己的 GitHub（README、docs 都是）",
      [u for u in links if not u.startswith("https://github.com/Vegra85/")][:5])
check(not re.search(r"!\[[^\]]*\]\((?!https://github\.com/Vegra85/)[^)]+\)", README + DOC),
      "图片（如果有）写 https://github.com/Vegra85/<仓库>/raw/main/docs/… 的完整地址（WebUI 显示不了相对路径的图）")
check("抹掉" not in README + DOC and "不用自己抹" in README, "不再让人报问题前自己把 QQ 号抹掉（日志、面板、体检默认打码）")
old = "大肥" + "鱼"
check(old not in README and all(old not in body_ for title, _, body_ in DSECS if not title.startswith("鱼力max 系列")) and old in dsec("鱼力max 系列"),
      "系列旧名只在 docs 文末「鱼力max 系列」那一节（README 里没有）")
lim, tst = dsec("已知限制"), dsec("测试")
check("4.29.4" in lim and "4.30.0b2" in lim and "4.29.4 / 4.30.0b2" in tst and "3.10～3.12" in tst,
      "已知限制写了测过的 AstrBot 版本；测试一节写了 CI 跑 4.29.4 / 4.30.0b2、Python 3.10～3.12")
check("5.3" not in README + DOC and "5.5" in DOC, "表情包管理器的版本说明更新到 5.5（以前写的 5.3.x）")

# ═══════════════════════════════ E i18n ═══════════════════════════════
print("\n[E i18n：四个语言文件]")
I18N = ROOT / ".astrbot-plugin" / "i18n"
LOC = {}
for loc in ("zh-CN", "en-US", "ja-JP", "ru-RU"):
    p = I18N / f"{loc}.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        d = e
    LOC[loc] = d if isinstance(d, dict) else {}
    check(isinstance(d, dict), f"{loc}.json 在、是合法 JSON（最外层是对象）", d if not isinstance(d, dict) else "")


def dotted(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if "." in str(k):
                yield path + str(k)
            yield from dotted(v, f"{path}{k}.")


for loc, d in LOC.items():
    titles = [((d.get(pre) or {}).get("panel") or {}).get("title") for pre in ("views", "pages")]
    check(all(titles) and titles[0] == titles[1] and not list(dotted(d)),
          f"{loc}：views.panel.title 和 pages.panel.title 都有、一样（4.29.4 读 pages.，4.30 先读 views.）；没有点号键", titles)
zh, en = LOC["zh-CN"], LOC["en-US"]
check(set(zh) == {"views", "pages"} and "表情包懂你" in zh["views"]["panel"]["title"],
      "zh-CN 只写面板标题（配置的中文以 _conf_schema.json 为准，不重复写）", sorted(zh))
md_ = en.get("metadata") or {}
check(all(md_.get(k) for k in ("display_name", "short_desc", "desc")) and md_.get("display_name", "").startswith("FatFish · "),
      "en-US 写了 metadata：display_name（FatFish · …）、short_desc、desc", sorted(md_))
ec = en.get("config") or {}
extra = []


def walk(o, sch, path):
    for k, v in (o or {}).items():
        if k in ("description", "hint", "labels", "subtitles"):
            continue
        if not isinstance(sch, dict) or k not in sch:
            extra.append(path + k)
        elif isinstance(v, dict) and sch[k].get("type") == "object":
            walk(v, sch[k].get("items") or {}, f"{path}{k}.")


walk(ec, SCHEMA, "")
check(not extra, "en-US 的 config 键都在 _conf_schema.json 里（改了键名忘了改翻译会在这里红）", extra)


def en_desc(key):
    g, _, k = key.partition(".")
    node = (ec.get(g) or {}) if not k else ((ec.get(g) or {}).get(k) or {})
    return (node or {}).get("description")


shown = [k for k, t in CF.CONF_TIERS.items() if t in (CF.BASIC, CF.SWITCH)]
groups_shown = [g for g, v in SCHEMA.items() if v.get("type") == "object" and not v.get("condition")]
check(all(en_desc(k) for k in shown) and all((ec.get(g) or {}).get("description") for g in groups_shown),
      f"en-US 翻了默认露出来的 {len(shown)} 项（含 {sum(1 for k in shown if k.endswith('show_advanced'))} 个 show_advanced）和看得到的 {len(groups_shown)} 个分组名",
      [k for k in shown if not en_desc(k)] + [g for g in groups_shown if not (ec.get(g) or {}).get("description")])
check(all(set(LOC[x]) == {"views", "pages"} for x in ("ja-JP", "ru-RU")), "ja-JP、ru-RU 只写面板标题")

# ═══════════════════════════════ F CHANGELOG ═══════════════════════════════
print("\n[F CHANGELOG 第一节]")
parts = re.split(r"^## ", CHANGELOG, flags=re.M)
top = parts[1] if len(parts) > 1 else ""
paras = [p.strip() for p in top.split("\n\n")[1:] if p.strip()]
check(paras and paras[0].startswith("一句话：") and len(paras) > 1 and paras[1].startswith("**升级须知**"),
      "先一句话，紧跟着「升级须知」", [p[:20] for p in paras[:2]])
up = paras[1] if len(paras) > 1 else ""
check(all(w in up for w in ("面板改版", "「体检」「花费」「哪里不对」三个页签没了", "体检明细", "花了多少", "还要调别的", "显示高级项", "价格", "sticker_entry"))
      if top.startswith("v0.3") else True,
      "v0.3.0 的升级须知写清（十.8）：面板改版（三个页签没了、在哪看）、配置页（还要调别的、「开启」收进高级项、价格不显示）、看图懂梗改走 sticker_entry", up[:200])
top_blocks = re.findall(r"^- \*\*([^*]+)\*\*：", top, re.M)
check(top_blocks and "测试" in top_blocks, "第一节有「测试」那一块", top_blocks)
# 七.2 那几块（新手 … 测试）、「修了」带差距编号：只对这一轮改造的大版本那一节（第一个带「修了」的节，v0.2.0）查。
# 之后的小版本（v0.2.1 起：修小问题、照市场规则改）只要一句话 + 升级须知（统一做法六.5：单测别写死第一节就是那一轮的大版本）
big = next((p for p in parts[1:] if re.search(r"^- \*\*修了\*\*：", p, re.M)), "")
check(big, "找得到这一轮改造的大版本那一节（带「修了」）", [p[:20] for p in parts[1:4]])
blocks = re.findall(r"^- \*\*([^*]+)\*\*：", big, re.M)
order = ["新手", "体检", "面板", "隐私", "花费", "AstrBot 4.30", "修了", "测试"]
pos = [blocks.index(b) for b in order if b in blocks]
check(all(b in blocks for b in order) and pos == sorted(pos), "几块都在、按七.2 的顺序：新手、体检、面板、隐私、花费、AstrBot 4.30、修了、测试", blocks)
fixed = big.split("**修了**", 1)[-1].split("**测试**", 1)[0]
fix_lines = [ln.strip() for ln in fixed.splitlines() if ln.strip().startswith("- ")]
ids_ = [m.group(1) for ln in fix_lines for m in [re.search(r"（(sticker-(?:\d{2}|C\d))）$", ln)] if m]
no_id = [ln[:30] for ln in fix_lines if not re.search(r"（sticker-(?:\d{2}|C\d)）$", ln)]
check(fix_lines and not no_id and len(set(ids_)) == len(ids_) == len(fix_lines),
      f"「修了」{len(fix_lines)} 条，每条末尾带差距编号（sticker-xx），编号不重复", no_id[:3] or ids_)
check(not [x for x in NOT_DONE if x in fixed], "这一轮没做的（跟队形、相册里的普通图片）不写进「修了」", [x for x in NOT_DONE if x in fixed])
tst_block = big.split("**测试**", 1)[-1]
check("4.29.4" in tst_block and "4.30.0b2" in tst_block and "GitHub Actions" in tst_block, "「测试」写了两个 AstrBot 版本的 e2e 和 GitHub Actions")
top_tst = top.split("**测试**", 1)[-1]
check("4.29.4" in top_tst and "4.30.0b2" in top_tst, "第一节的「测试」也写了两个 AstrBot 版本的 e2e")
check(not re.search(r"\d{6,}", CHANGELOG), "CHANGELOG 里没有 6 位以上的数字（不贴真实号码）")
vers = re.findall(r"^## (v\d+\.\d+\.\d+)", CHANGELOG, re.M)
OLDER = read("docs/CHANGELOG_更早.md")
check(len(vers) <= 3 and CHANGELOG.rstrip().splitlines()[-1].endswith(f"https://github.com/Vegra85/{NAME}/blob/main/docs/CHANGELOG_更早.md"),
      f"CHANGELOG 只留最近 3 个版本（{len(vers)} 个），末尾一行完整地址指向 docs/CHANGELOG_更早.md（十.5）", vers)
check(OLDER and re.search(r"^## v0\.1\.0（", OLDER, re.M) and not set(vers) & set(re.findall(r"^## (v\d+\.\d+\.\d+)", OLDER, re.M))
      and not re.search(r"\d{6,}", OLDER), "更早的版本都在 docs/CHANGELOG_更早.md（不重复、没有 6 位以上的数字）")
check("{{" not in CHANGELOG and "{{" not in README, "没有没填的占位符")

# ═══════════════════════════════ G 打包、CI ═══════════════════════════════
print("\n[G .gitattributes、CI]")
ga = read(".gitattributes")
check(re.search(r"(?m)^\* text=auto\s*$", ga), ".gitattributes 原来的 text=auto 留着")
check(all(re.search(rf"(?m)^{re.escape(d)}\s+export-ignore\s*$", ga) for d in ("tests/", ".github/", "docs/")),
      "tests/ .github/ docs/ 都 export-ignore（市场下载包不带测试、CI、截图）")
ci = read(".github/workflows/test.yml")
check(ci and all(re.search(rf"(?m)^  {j}:\s*$", ci) for j in ("contract", "unit", "e2e", "family")),
      ".github/workflows/test.yml 在，有 contract / unit / e2e / family 四个任务")
master = ROOT.parent / "_fishkit" / "ci_test.yml"
if master.is_file():
    check(master.read_bytes() == (ROOT / ".github" / "workflows" / "test.yml").read_bytes(), "跟 _fishkit/ci_test.yml 逐字节一样（9 个仓库同一份）")
else:
    print("  [没测] 旁边没有 _fishkit 主副本（单独的插件仓库里正常）：不比对 ci_test.yml")

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 60 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
print("=" * 60)
sys.exit(1 if bad else 0)
