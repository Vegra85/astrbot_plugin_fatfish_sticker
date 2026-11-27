#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""存档落盘（统一做法一.5）的单测：python tests/test_store.py [插件目录 默认上一层]
不用装 AstrBot（main.py 走 tests/astrbot_stub.py 的假包）；要 Pillow（fakeimg）。
- library.json 的 Writer 换成 fishkit 的写法：原子写（fsync + os.replace）、写完没有 .tmp 残留、当天第一次写之前留一份 .bak；
  带序号的规矩不变（单测 [15]：晚到的旧快照不写）
- 读：坏了 → 改名 .broken 留着、从最新的好备份读回来并马上写回；备份也没有 → 从空的开始；读不了（被占着）→ 只读、不写盘
- 存档第 1 版 → 第 2 版：迁移之前留一份 .bak（-v1），迁移是幂等的
- state.json（账本、熔断、下载计数）：JsonStore 5 秒合并写，关插件时马上写
- 按 AstrBot 设置的时区分天：UTC+0 和 UTC+8 跨天那一刻，名额不一样
号码只用编的 5 位以内的数；源码里不写 6 位以上的数字（日期都用 datetime 拼）。
"""

import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
main = stub.load("main")
LIB = stub.load("core.lib")
fk = main.fk
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


G1, U1, U2 = "7001", "10001", "20002"


class DayClock:
    """假钟（只给 DailyBackup / fishkit 的备份文件名用）：now() 永远是 self.d"""

    def __init__(self, d):
        self.d = d

    def now(self, ts=None):
        return self.d


class Ctx:
    """只有 get_config 的假 Context（fishkit.Clock 读 timezone）"""

    def __init__(self, tz):
        self.cfg = {"timezone": tz, "provider_settings": {}}

    def get_config(self, umo=None):
        return self.cfg


def ymd(d):
    return d.strftime("%Y%m%d")


def lib_dump(name="摸鱼猫"):
    """一个有一张认好的表情包的库 → 存档文字"""
    lib = LIB.Library()
    e = lib.create(["f:" + "K" * 30 + ".png"], "image", {"md5": "ab" * 16, "dh": ""})
    lib.use(e, lib.make_ctx(G1, lib.hid(U1), ["好累"], ""))
    lib.set_file(e, e + ".png")
    lib.set_learned(e, {"name": name, "meaning": "偷懒", "conf": 80}, "model")
    return "".join(lib.dump_pieces()), e


def tmps(d):
    return [p.name for p in Path(d).iterdir() if p.name.endswith(".tmp")]


DAY1 = datetime(2025, 11, 8, 12, 0, tzinfo=timezone(timedelta(hours=8)))
DAY2 = DAY1 + timedelta(days=1)

# ═════════════════════════════════════════════════════════════════════════
print("[1 Writer 换成 fishkit 的写法：原子写、没有 .tmp 残留、当天第一次写之前留 .bak、旧快照不写]")
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "library.json"
    dc = DayClock(DAY1)
    w = main.library_writer(p, dc)
    seen = []
    real_fsync = os.fsync

    def spy(fd):
        seen.append(fd)
        return real_fsync(fd)

    os.fsync = spy
    try:
        ok1 = w.write('{"v": 1}', w.ticket())
    finally:
        os.fsync = real_fsync
    check(ok1 and json.loads(p.read_text(encoding="utf-8"))["v"] == 1, "写上了")
    check(seen, "写盘时 fsync 过（临时文件刷到盘上再换过去：断电也不会只剩半截）", seen)
    check(not tmps(td), "写完没有 .tmp 残留", tmps(td))
    check(not fk.list_backups(p), "第一次写之前盘上还没有存档：没东西可备份")
    dc.d = DAY2
    w.write('{"v": 2}', w.ticket())
    baks = fk.list_backups(p)
    name = f"library.bak-{ymd(DAY2)}.json"
    check([b["name"] for b in baks] == [name], f"第二天第一次写之前：backups/ 里多了一份 {name.replace(ymd(DAY2), '<年月日>')}", baks)
    bak = Path(td) / "backups" / name
    check(json.loads(bak.read_text(encoding="utf-8"))["v"] == 1, "备份里是写之前盘上那份（旧的）")
    w.write('{"v": 3}', w.ticket())
    check(len(fk.list_backups(p)) == 1 and json.loads(bak.read_text(encoding="utf-8"))["v"] == 1, "同一天再写：不再备份（今天那份不被盖掉）")
    w2 = main.library_writer(p, DayClock(DAY2))  # 重启了：新的 Writer
    w2.write('{"v": 4}', w2.ticket())
    check(len(fk.list_backups(p)) == 1 and json.loads(bak.read_text(encoding="utf-8"))["v"] == 1, "当天重启过：今天已经有那份了，不覆盖")
    s_bg, s_end = w.ticket(), w.ticket()  # 后台那次先拿号（还在线程里排队），关插件那次后拿号、先写完
    ok_end = w.write('{"v": "关的时候的"}', s_end)
    ok_bg = w.write('{"v": "后台的旧快照"}', s_bg)
    check(ok_end and not ok_bg and json.loads(p.read_text(encoding="utf-8"))["v"] == "关的时候的", "序号的规矩不变：晚到的后台旧快照不写（单测 [15] 的语义）")
    check(not tmps(td), "还是没有 .tmp 残留", tmps(td))
    for i in range(5):  # 一天一份，只留 3 份
        dc.d = DAY2 + timedelta(days=i + 1)
        w.write(json.dumps({"v": f"第 {i} 天"}), w.ticket())
    check(len(fk.list_backups(p)) == main.BAK_KEEP, f"每天一份、只留 {main.BAK_KEEP} 份", fk.list_backups(p))
    w.readonly = True
    before = p.read_text(encoding="utf-8")
    check(not w.write('{"v": "只读时"}', w.ticket()) and p.read_text(encoding="utf-8") == before, "readonly：一律不写")
    old = LIB.Writer(Path(td) / "old.json")
    check(old.write('{"v": 1}', old.ticket()) and not (Path(td) / "old.tmp").exists(), "不注入写法：还是老写法（.tmp 再换过去），单测 [15] 照旧")

# ═════════════════════════════════════════════════════════════════════════
print("\n[2 读：坏了 → 隔离成 .broken、从备份读回来并马上写回；备份也没有 → 从空的开始]")
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "library.json"
    dc = DayClock(DAY1)
    w = main.library_writer(p, dc)
    good, eid = lib_dump("摸鱼猫")
    w.write(good, w.ticket())
    dc.d = DAY2
    later, _ = lib_dump("改过的")
    w.write(later, w.ticket())  # 第二天写之前：第一天那份进了备份
    p.write_text('{"schema": 2, "items": {坏了', encoding="utf-8")  # 写到一半被别的程序弄坏了
    lib = LIB.Library()
    w2 = main.library_writer(p, dc)
    how, msg = main.open_library(lib, w2, p, dc)
    check(how.startswith("backup:") and eid in lib.items and lib.items[eid]["learned"]["name"] == "摸鱼猫", "坏了：用最新的好备份（第一天那份）", (how, list(lib.items)))
    broken = fk.list_broken(p)
    check(len(broken) == 1 and "坏了" in broken[0].read_text(encoding="utf-8"), "坏的那份改名成 .broken 留着（不删）", [b.name for b in broken])
    check(p.is_file() and eid in json.loads(p.read_text(encoding="utf-8"))["items"] and not lib.dirty, "马上写回了主文件（不等下一次存档）", p.exists())
    check("已用备份恢复" in msg and not fk.find_raw_ids(msg), "给体检的那句话：写明用备份恢复了，日期写成「年-月-日」（没有 5 位以上的连续数字）", msg)
    for b in broken:
        b.unlink()
    for b in (Path(td) / "backups").iterdir():
        b.unlink()
    p.write_text("坏了坏了", encoding="utf-8")
    lib = LIB.Library()
    how, msg = main.open_library(lib, main.library_writer(p, dc), p, dc)
    check(how == "broken" and not lib.items and "从空的开始" in msg and fk.list_broken(p), "备份也没有：从空的开始，坏的照样改名留着", (how, msg))
    p.write_text("[1, 2]", encoding="utf-8")  # 是 JSON、但不是库的格式（手改坏了）
    lib = LIB.Library()
    how, msg = main.open_library(lib, main.library_writer(p, dc), p, dc)
    check(how == "ok" and not lib.items and "不是表情包库的格式" in msg and any("odd" in b["name"] for b in fk.list_backups(p)), "不是库的格式：从空的开始，原文件先留一份 .bak", (how, msg, fk.list_backups(p)))
    for b in (Path(td) / "backups").iterdir():
        b.unlink()
    p.write_text(json.dumps({"schema": 2, "items": {"s1": {"no": "第一张"}}}, ensure_ascii=False), encoding="utf-8")  # 编号被手改成了字
    lib = LIB.Library()
    how, msg = main.open_library(lib, main.library_writer(p, dc), p, dc)
    check(how == "ok" and not lib.items and "认不出的内容" in msg and any("odd" in b["name"] for b in fk.list_backups(p)),
          "里面有认不出的值（读的时候会抛错）：插件照样加载，从空的开始，原文件留一份 .bak（以前也是从空的开始）", (how, msg))

# ═════════════════════════════════════════════════════════════════════════
print("\n[3 读不了（被杀毒 / 同步盘占着）：只读，不写盘（别拿空库盖掉好存档）]")
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "library.json"
    good, eid = lib_dump()
    p.write_text(good, encoding="utf-8")
    lib = LIB.Library()
    w = main.library_writer(p, DayClock(DAY1))
    how, msg = main.open_library(lib, w, p, loader=lambda path, default: (default, "unreadable"))
    check(how == "unreadable" and w.readonly and "不写盘" in msg, "loader 说读不了：Writer 进只读，给体检一句话", (how, msg))
    check(not w.write("{}", w.ticket()) and p.read_text(encoding="utf-8") == good, "只读时写盘：不写，盘上的好存档没被盖掉")
    real_read = Path.read_text

    def locked(self, *a, **k):
        if self.name == "library.json":
            raise PermissionError(13, "被别的程序占着")
        return real_read(self, *a, **k)

    tmp = Path(td) / "plug"
    pdir = tmp / "plugin_data" / main.PLUGIN_NAME
    pdir.mkdir(parents=True)
    (pdir / "library.json").write_text(good, encoding="utf-8")
    Path.read_text = locked  # 真的走一遍 fishkit.load_json：重试几次还读不了 → unreadable
    try:
        pl, _m = stub.plugin(tmp)
    finally:
        Path.read_text = real_read
    pl._closed = True
    check(pl.lib_from == "unreadable" and pl._writer.readonly and not pl.lib.items, "插件开机读不了存档：只读、手里是空库", (pl.lib_from, pl.lib_health))
    check(pl.store_health()["library"] and "不写盘" in pl.store_health()["library"], "store_health 给体检 / 面板一句话", pl.store_health())
    pl.lib.create(["f:" + "Z" * 30 + ".png"], "image", {"md5": "cd" * 16, "dh": ""})

    async def flush_and_close():
        await pl._flush()
        await pl.terminate()

    asyncio.run(flush_and_close())
    check((pdir / "library.json").read_text(encoding="utf-8") == good, "后台存档、关插件那次写：都没写（盘上还是原来那份好的）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[4 存档第 1 版 → 第 2 版：迁移之前留一份 .bak（-v1），迁移幂等]")
with tempfile.TemporaryDirectory() as td:
    p = Path(td) / "library.json"
    good, eid = lib_dump()
    v1 = json.loads(good)
    v1["schema"] = 1
    v1["log"].append({"t": 1, "kind": "send", "text": "在 7001 发了 #1「摸鱼猫」", "id": eid})
    p.write_text(json.dumps(v1, ensure_ascii=False), encoding="utf-8")
    dc = DayClock(DAY1)
    lib = LIB.Library()
    w = main.library_writer(p, dc)
    how, msg = main.open_library(lib, w, p, dc)
    baks = fk.list_backups(p)
    v1bak = [b for b in baks if b["name"].endswith("-v1.json")]
    check(how == "ok" and len(v1bak) == 1, "读到第 1 版：先留了一份 library.bak-<年月日>-v1.json", baks)
    check(json.loads((Path(td) / "backups" / v1bak[0]["name"]).read_text(encoding="utf-8"))["schema"] == 1, "备份里是迁移之前的原样（第 1 版）")
    check(lib.loaded_schema == 1 and lib.dirty and eid in lib.items, "读进来了，记了「脏了」（下次写盘按第 2 版存回去）")
    check(lib.log[-1]["text"] == "发了 #1「摸鱼猫」", "迁移时动态记录里的群号洗掉了", lib.log[-1])
    w.write("".join(lib.dump_pieces()), w.ticket())
    d2 = json.loads(p.read_text(encoding="utf-8"))
    check(d2["schema"] == LIB.SCHEMA == 2 and eid in d2["items"], "写回去的是第 2 版")
    lib2 = LIB.Library()
    how2, _ = main.open_library(lib2, main.library_writer(p, dc), p, dc)
    check(lib2.loaded_schema == 2 and not lib2.dirty and len([b for b in fk.list_backups(p) if "-v" in b["name"]]) == 1,
          "再读一次：已经是第 2 版，不再留 -v1 备份、也不用再写（幂等）", fk.list_backups(p))
    check(lib2.salt == lib.salt and lib2.hid(U1) == lib.hid(U1), "人头计数的盐没换（迁移不动 lib.salt）")

# ═════════════════════════════════════════════════════════════════════════
print("\n[5 按 AstrBot 设置的时区分天：UTC+0 和 UTC+8 跨天那一刻名额不一样]")
utc_clock, cn_clock = fk.Clock(Ctx("UTC")), fk.Clock(Ctx("Asia/Shanghai"))
T_BEFORE = datetime(2025, 11, 9, 15, 50, tzinfo=timezone.utc).timestamp()  # 北京时间 23:50
T_AFTER = datetime(2025, 11, 9, 16, 10, tzinfo=timezone.utc).timestamp()  # 北京时间第二天 00:10


class T:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


tick = T(T_BEFORE)
lu = LIB.Library(daily=2, clock=tick, day=utc_clock.day)
lc = LIB.Library(daily=2, clock=tick, day=cn_clock.day)
for lb in (lu, lc):
    lb.charge()
    lb.charge()
check(lu.quota_left() == 0 and lc.quota_left() == 0, "北京时间 23:50（UTC 15:50）：两边都认了 2 张，名额都用完了")
tick.t = T_AFTER
check(lu.quota_left() == 0 and lc.quota_left() == 2, "过了 20 分钟（北京时间第二天 00:10）：按 UTC 还是同一天（0），按 UTC+8 名额回来了（2）", (lu.quota_left(), lc.quota_left()))
check(lu.day_key() == "2025-11-09" and lc.day_key() == "2025-11-10", "「今天」各按各的时区", (lu.day_key(), lc.day_key()))
check(LIB.Library(clock=tick).day_key() == "2025-11-10", "不给 day：照旧按北京时间（day_of，单测 [7] 的老规矩）")
lu.today()["seen"] += 1
check(lu.stats["day"] == "2025-11-09", "今天的统计也按同一个时区分天")
led_u, led_c = fk.CostLedger(None, clock=utc_clock), fk.CostLedger(None, clock=cn_clock)
for led in (led_u, led_c):
    led.reserve("learn", daily_max=1, now=T_BEFORE)
check(not led_u.reserve("learn", daily_max=1, now=T_AFTER)[0] and led_c.reserve("learn", daily_max=1, now=T_AFTER)[0], "账本用同一个钟：UTC 那本今天的 1 次还占着，UTC+8 那本是新的一天")
check(lu.uncharge(t=T_AFTER) and lu.quota_left() == 1 and not lc.uncharge(day="2025-11-10"), "uncharge：退回扣的那天；那天没扣过的不退（不会退成负的）")


async def plugin_part(tmp):
    print("\n[6 插件里：时区跟 AstrBot 走；state.json 5 秒合并写、关插件时马上写；坏了的库开机就用备份恢复]")
    ctx = stub.FakeContext(config={"timezone": "UTC", "provider_settings": {}})
    pl, _m = stub.plugin(tmp / "a", context=ctx)
    pl._closed = True
    check(pl.lib.day_key(T_AFTER) == "2025-11-09" and pl.ledger.day(T_AFTER) == "2025-11-09", "AstrBot 时区是 UTC：库和账本都按 UTC 分天")
    check(pl.ledger.clock is pl.clock and pl.state.clock is pl.clock, "库、账本、state.json 的备份用同一个钟")
    pl2, _m = stub.plugin(tmp / "b")
    pl2._closed = True
    check(pl2.lib.day_key(T_AFTER) == "2025-11-10", "AstrBot 没配时区：按北京时间")
    sj = pl.data_dir / "state.json"
    pl.state.data["probe"] = 1
    pl.state.mark()
    await pl.save_state()
    check(sj.is_file() and json.loads(sj.read_text(encoding="utf-8")).get("probe") == 1, "state.json 脏了：后台写一次（线程里写）")
    pl.state.data["probe"] = 2
    pl.state.mark()
    await pl.save_state()
    check(json.loads(sj.read_text(encoding="utf-8")).get("probe") == 1 and pl.state.dirty, "5 秒内又脏了：先攒着不写")
    await pl.terminate()
    check(json.loads(sj.read_text(encoding="utf-8")).get("probe") == 2, "关插件：马上写（攒着的那次没丢）")
    await pl2.terminate()

    pdir = tmp / "c" / "plugin_data" / main.PLUGIN_NAME
    (pdir / "backups").mkdir(parents=True)
    good, eid = lib_dump("摸鱼猫")
    (pdir / "backups" / f"library.bak-{ymd(DAY1)}.json").write_text(good, encoding="utf-8")
    (pdir / "library.json").write_text("{坏了", encoding="utf-8")
    stub.LOGGER.clear()
    pl3, _m = stub.plugin(tmp / "c")
    pl3._closed = True
    warns = [t for lv, t in stub.LOGGER.lines if lv == "WARNING"]
    check(pl3.lib_from.startswith("backup:") and eid in pl3.lib.items and json.loads((pdir / "library.json").read_text(encoding="utf-8"))["items"],
          "开机读到坏的库：从备份恢复、马上写回主文件", (pl3.lib_from, pl3.lib_health))
    check(any("已用备份恢复" in x for x in warns) and not fk.find_raw_ids("\n".join(warns)), "日志说了一句（日期写成年-月-日，没有长数字）", warns)
    check(pl3.panel.snapshot()["store"]["library"] == pl3.lib_health, "面板 state 里带着这句（给体检、面板用）")
    e = pl3.lib.get(eid)
    (pl3.img_dir / e["file"]).write_bytes(I.sticker_png(3))
    pl3.lib.mark()
    await pl3._flush()
    check(json.loads((pdir / "library.json").read_text(encoding="utf-8"))["schema"] == 2 and not tmps(pdir), "后台存档走 fishkit 的原子写：第 2 版、没有 .tmp 残留")
    await pl3.terminate()


with tempfile.TemporaryDirectory() as td:
    asyncio.run(plugin_part(Path(td)))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
