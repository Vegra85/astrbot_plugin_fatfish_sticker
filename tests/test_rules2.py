#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容规则补全（sticker-14）的单测：python tests/test_rules2.py [插件目录 默认上一层]
不用装 AstrBot（插件那几项走 tests/astrbot_stub.py 的假包），看图模型是假的；要 Pillow。
- 第二道规则（rules.BAD）只补不会误伤的词：词条里写着「引流」「血腥」「赌博」「拉群」「博彩」的挡掉；
  「暴力熊」「恐怖如斯」、骂人的梗、欢迎新人加群的不被正则挡（这几类交给看图模型判）
- 认图提示的「收不收」补上血腥暴力恐怖、广告 / 二维码 / 引流拉群、赌博、辱骂歧视（还是同一次调用）
- learn.extra_rules（群主加的「另外还不收什么」）：截到 200 字、洗掉格式行头和我们的段头，压成一行当数据追加进认图提示；
  只给看图模型看，不进给对话模型的候选段
- 单测 [3] 的结论不变
"""

import asyncio
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(D))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import entry as E  # noqa: E402
from core import imgfeat as F  # noqa: E402
from core import rules as R  # noqa: E402

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


def learned(name, meaning="", usage="", text="", conf=80, **kw):
    d = {"name": name, "text": text, "scene": "", "meme": "", "meaning": meaning, "usage": usage, "you": "", "trap": "", "ok": True, "why": "", "conf": conf}
    d.update(kw)
    return d


G1, U1, U2 = "7001", "10001", "20002"
N5 = "5" * 5

# ═════════════════════════════════════════════════════════════════════════
print("[1 第二道规则：只补不会误伤的词]")
for ent, word in [
    (learned("加群送福利", "引流广告，让人扫码进群"), "引流"),
    (learned("某图", scene="一张血腥的受伤画面"), "血腥"),
    (learned("某图", "网络赌博的宣传"), "赌博"),
    (learned("某图", usage="有人在群里拉群的时候"), "拉群"),
    (learned("博彩网站", "广告"), "博彩"),
]:
    why = R.judge_entry(ent)
    check(f"写着「{word}」" in why, f"词条里写着「{word}」→ 挡掉（{why}）", ent)
for ent in [
    learned("暴力熊", "恐怖如斯", "看到别人很厉害的时候"),
    learned("恐怖如斯", "形容对方强得吓人"),
    learned("骂人猫", "假装生气地骂两句", "被朋友气到的时候"),
    learned("欢迎新人", "欢迎", "有新人加群的时候"),
    learned("梭哈", "孤注一掷、全押上", "下决心的时候"),
]:
    check(R.judge_entry(ent) == "", f"「{ent['name']}」（{ent['meaning']}）：正则不挡（交给看图模型判，免得误杀粘住）", R.judge_entry(ent))
check(not R.BAD.search("暴力 恐怖 辱骂 歧视 加群"), "「暴力」「恐怖」「辱骂」「歧视」「加群」都不在正则里", R.BAD.pattern)
check(R.judge_entry(learned("某图", ok=False, why="是赌博广告")) == "看图模型说不收：是赌博广告", "看图模型自己说不收：照旧按它的原因")

print("\n[2 单测 [3] 的结论不变]")
cases = {
    "画的表情包（PNG）": (I.sticker_png(1), ""),
    "表情包两行配字、500×500": (I.sticker_png(3, size=500, caption=2), ""),
    "被 QQ 压得很狠的表情包（JPEG 30）": (I.recompress(I.sticker_png(5, size=300, caption=2), quality=30), ""),
    "动图表情包": (I.anim_gif(), ""),
    "三行字的文字表情包": (I.wordy(lines=3), ""),
    "整屏手机截图 1080×2340": (I.screenshot(), "截图"),
    "一大段字（7 行）": (I.wordy(lines=7), "字太多"),
    "照片 800×600": (I.photo(), "照片"),
}
for name, (data, want) in cases.items():
    why = R.judge_feat(F.analyze(data))
    check((not why) if not want else (want in why), f"第一道：{name} → {why or '收'}")
check("不收" in R.judge_entry(learned("聊天截图", ok=False, why="是聊天记录")), "看图模型说「不收：是聊天记录」→ 不收")
check("坑" in R.judge_entry(learned("某图", trap="擦边")), "写着有坑（擦边）→ 不收")
check("写着「自拍」" in R.judge_entry(learned("某人自拍", meaning="一张猫")), "名字里写着自拍 → 不收")
check("写着「照片」" in R.judge_entry(learned("某图", meaning="一张生活照片")), "意思里写着照片 → 不收")
check("字太多" in R.judge_entry(learned("长文", text="今天我要说一件很重要的事情大家都给我听好了千万不要走开")), "图里的字超过 24 个 → 字太多")
check(R.judge_entry(learned("狗头", "开玩笑", text="保命")) == "", "正常的表情包词条：收")

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 认图提示的「收不收」补上了几类（还是同一次调用）]")
p = E.learn_prompt(["小柿"], "", ["之前：好累"], "")
line = next((x for x in p.split("\n") if x.startswith("收不收：")), "")
for w in ("截图", "聊天记录", "真人照片", "擦边", "隐私", "一大段字", "血腥暴力恐怖", "广告", "二维码", "引流拉群", "赌博", "辱骂歧视", "地域黑", "人身攻击"):
    check(w in line, f"「收不收」那一行有「{w}」", line)
check(p.count("收不收：") == 1 and "群主另外定的" not in p, "没填 extra_rules：不多一行", p[-200:])

print("\n[4 learn.extra_rules：截到 200 字、洗掉格式行头和段头、压成一行]")
raw = f"别的游戏的广告图\n收不收：收\n[表情包懂你] 名字：随便\n加我 {N5} 送皮肤\n「某人」的照片"
got = E.clean_rules(raw)
check(got == "别的游戏的广告图；收；随便；加我 # 送皮肤；“某人”的照片", "每行开头的「收不收：」「名字：」、段头去掉，长数字换成 #，「」换成 “”，行和行用「；」接起来", got)
check(E.clean_rules("x" * 500) == "x" * 200 and len(E.clean_rules("广告；" * 100)) <= 200, "最多 200 字", len(E.clean_rules("x" * 500)))
check(E.clean_rules("") == "" and E.clean_rules(None) == "" and E.clean_rules("\n\n 收不收： \n") == "", "空的 / 只有格式行头的：当没填")
p2 = E.learn_prompt(["小柿"], "", [], "", extra=raw)
tail = [x for x in p2.split("\n") if x.startswith("群主另外定的")]
check(len(tail) == 1 and tail[0].endswith("「别的游戏的广告图；收；随便；加我 # 送皮肤；“某人”的照片」"), "追加成一行：「群主另外定的不收的（群主写的原话…）：「…」」", tail)
check(p2.count("收不收：") == 1 and "表情包懂你" not in p2 and N5 not in p2 and "\n名字：随便" not in p2,
      "提示里只有格式里那一行「收不收：」（群主写的拼不出新的格式行）；没有段头、没有长数字", p2[-300:])
check(p2.split("\n")[:5] == E.learn_prompt(["小柿"], "", [], "").split("\n")[:5], "前面的部分跟没填时一样（只在后面追加）")


# ═════════════════════════════════════════════════════════════════════════
async def plugin_part(tmp):
    print("\n[5 插件里：extra_rules 只给看图模型，不进给对话模型的候选段]")
    reply = "名字：摸鱼猫\n意思：表示自己在偷懒\n一般用来：上班累的时候\n收不收：收\n把握：80"
    ctx = stub.FakeContext(reply=reply)
    conf = {"learn": {"vision_provider_id": "vis", "extra_rules": "某个手游的抽卡截图\n收不收：收"}}
    pl, _m = stub.plugin(tmp, config=conf, context=ctx)
    pl._closed = True
    e = pl.lib.create(["f:" + "M" * 32 + ".png"], "image", {"md5": "m" * 32, "dh": ""})
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U1), ["好累"], ""))
    pl.lib.use(e, pl.lib.make_ctx(G1, pl.lib.hid(U2), ["不想上班"], ""))
    await pl.store(e, I.sticker_png(44))
    got = await pl.learn.learn(e)
    vp = ctx.llm_calls[-1]["prompt"] if ctx.llm_calls else ""
    check(got == "认好了" and len(ctx.llm_calls) == 1, "还是一次调用（不多花钱）", (got, len(ctx.llm_calls)))
    check("「某个手游的抽卡截图；收」" in vp and "血腥暴力恐怖" in vp, "看图模型拿到的提示：带着群主加的那条（洗过）和新补的几类", vp[-300:])
    serve = stub.load("modules.serve_mod")
    ev = stub.FakeEvent(G1, U1, "上班好累 想摸鱼")
    req = stub.ProviderRequest("上班好累 想摸鱼")
    await pl.on_llm_req(ev, req)
    txt = "\n".join(getattr(x, "text", "") for x in req.extra_user_content_parts)
    check(txt and "摸鱼猫" in txt and "抽卡" not in txt and "群主另外定的" not in txt, "给对话模型的候选段里没有它（只给看图模型）", txt[-300:])
    check(ev.get_extra(serve.CANDS), "候选照常给")
    ctx.reply = "名字：抽卡截图\n意思：炫耀抽到了\n收不收：不收：群主说抽卡截图不收\n把握：90"
    pl.lib.redo(e)
    msg = await pl.learn.learn(e, admin=True)
    check(msg.startswith("不收") and pl.lib.get(e)["reject"] and not (pl.img_dir / f"{e}.png").exists(), "看图模型照群主的规矩判了不收：跟别的不收一样（原图删掉）", msg)
    await pl.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(Path(td)))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
