#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载表情包要读完整（sticker-01）的单测：python tests/test_fetch.py [插件目录 默认上一层]
不用装 AstrBot（modules/collect_mod 走 tests/astrbot_stub.py 的假包）、不连网：响应是假的（分块慢慢给、半路断流、比 Content-Length 少）。
要 Pillow（fakeimg 画图）。
v0.2.1：消息里给的本机路径只读本插件数据目录、系统临时目录、AstrBot 的数据目录里的（指到别处的不读，日志说一次；软链接按真实路径算）。
"""

import asyncio
import base64
import contextlib
import sys
import tempfile
from pathlib import Path

D = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(Path(__file__).resolve().parent))

import astrbot_stub as stub  # noqa: E402
import fakeimg as I  # noqa: E402

stub.PLUGIN_DIR = D
C = stub.load("modules.collect_mod")
F = stub.load("core.imgfeat")
RES = []


def check(c, m, why=""):
    RES.append((bool(c), m))
    print(("  [过]   " if c else "  [没过] ") + m + ("" if c or not why else f"\n           {str(why)[:600]}"))


class Content:
    """假的 aiohttp StreamReader：分块给，块和块之间让出事件循环（真网络上后面的块是慢慢到的）"""

    def __init__(self, chunks, boom_at=None):
        self.chunks, self.boom_at = list(chunks), boom_at
        self.given = 0  # 给出去几块了
        self.iterated = False

    async def iter_chunked(self, n):
        self.iterated = True
        for i, c in enumerate(self.chunks):
            if self.boom_at is not None and i == self.boom_at:
                raise ConnectionResetError("对面断了")  # 真的是 aiohttp.ClientPayloadError
            await asyncio.sleep(0)
            self.given += 1
            yield c

    async def read(self, n=-1):
        """aiohttp 的 read(n)：缓冲区里有数据就马上把已经到了的给你（最多 n 字节），不等后面的"""
        self.iterated = True
        return self.chunks[0][:n] if self.chunks else b""


class Resp:
    def __init__(self, chunks, status=200, length="auto", boom_at=None, headers=None):
        self.status = status
        self.content = Content(chunks, boom_at)
        self.content_length = sum(len(c) for c in chunks) if length == "auto" else length
        self.headers = headers or {}


def opener_of(*resps):
    """依次给出这些响应（是异常就在打开时抛出）；calls 记打开了几次"""
    calls = []

    @contextlib.asynccontextmanager
    async def op(url):
        calls.append(url)
        r = resps[min(len(calls), len(resps)) - 1]
        if isinstance(r, BaseException):
            raise r
        yield r

    op.calls = calls
    return op


IMG = I.sticker_png(7, size=240, caption=2)
PIECES = [IMG[: len(IMG) // 3], IMG[len(IMG) // 3 : 2 * len(IMG) // 3], IMG[2 * len(IMG) // 3 :]]


async def main(tmp):
    print("[1 分块慢慢到：读完整]")
    r = Resp(PIECES)
    data, why = await C.read_full(r)
    check(data == IMG and why == "" and r.content.given == 3, f"三块、块之间 await 一下：拿到完整的 {len(IMG)} 字节", (len(data or b""), why))
    check(F.analyze(data) is not None, "读完整的那份是一张好图（analyze 认得出）")
    old = await Resp(PIECES).content.read(F.MAX_BYTES + 1)
    check(len(old) == len(PIECES[0]) and F.analyze(old) is None, "回退检查：老写法只 read(上限+1) 一次 → 只拿到第一块，半张图 analyze 认不出（库一直空着）", len(old))
    op = opener_of(Resp(PIECES))
    data, why = await C.fetch_http("http://x/a.png", opener=op)
    check(data == IMG and len(op.calls) == 1, "fetch_http：一次就拿到完整的", (len(data or b""), why, op.calls))

    print("\n[2 太大：不读 / 读到一半超了立刻停]")
    big = Resp([b"x" * 10], length=F.MAX_BYTES + 1)
    data, why = await C.read_full(big)
    check(data is None and why == "big" and not big.content.iterated, "Content-Length 超过 6MB：一个字节都不读，返回 None", (why, big.content.iterated))
    op = opener_of(Resp([b"x" * 10], length=F.MAX_BYTES + 1), Resp(PIECES))
    data, why = await C.fetch_http("http://x/big.png", opener=op)
    check(data is None and why == "big" and len(op.calls) == 1, "太大的不再试第二次", (why, op.calls))
    mid = Resp([b"y" * 60] * 5, length=None)
    data, why = await C.read_full(mid, cap=100)
    check(data is None and why == "big" and mid.content.given == 2, "没写 Content-Length、读到一半超了上限：立刻停（第 2 块就停，后面 3 块不读）", (why, mid.content.given))

    print("\n[3 比 Content-Length 少：当没下完]")
    short = Resp(PIECES[:2], length=len(IMG))
    data, why = await C.read_full(short)
    check(data is None and why == "short", "实际字节比 Content-Length 少：没下完，返回 None（不存半张）", why)
    op = opener_of(Resp(PIECES[:2], length=len(IMG)), Resp(PIECES[:1], length=len(IMG)))
    data, why = await C.fetch_http("http://x/s.png", opener=op)
    check(data is None and len(op.calls) == 2, "两次都没下完：重试过一次，还是 None", (why, op.calls))
    op = opener_of(Resp(PIECES[:2], length=len(IMG)), Resp(PIECES))
    data, _ = await C.fetch_http("http://x/s2.png", opener=op)
    check(data == IMG and len(op.calls) == 2, "第一次没下完、第二次完整：重试一次拿到")
    gz = Resp([b"z" * 50], length=80, headers={"Content-Encoding": "gzip"})
    data, why = await C.read_full(gz)
    check(data == b"z" * 50, "压缩过的响应（Content-Length 是压缩后的大小，跟解压出来的对不上）：不拿它比", why)

    print("\n[4 断流 / 超时：重试一次]")
    op = opener_of(Resp(PIECES, boom_at=1), Resp(PIECES))
    data, why = await C.fetch_http("http://x/b.png", opener=op)
    check(data == IMG and len(op.calls) == 2, "第一次读到一半断流、第二次成功：拿到完整的", (len(data or b""), why, op.calls))
    op = opener_of(asyncio.TimeoutError(), Resp(PIECES))
    data, why = await C.fetch_http("http://x/t.png", opener=op)
    check(data == IMG and len(op.calls) == 2, "第一次超时、第二次成功：拿到", (why, op.calls))
    op = opener_of(Resp(PIECES, boom_at=0), Resp(PIECES, boom_at=2), Resp(PIECES))
    data, why = await C.fetch_http("http://x/c.png", opener=op)
    check(data is None and len(op.calls) == 2 and why == "ConnectionResetError", "只重试一次：两次都断 → None（第三次不试）", (why, op.calls))
    op = opener_of(Resp([b"<html>gone</html>"], status=404), Resp(PIECES))
    data, why = await C.fetch_http("http://x/404.png", opener=op)
    check(data is None and why == "HTTP 404" and len(op.calls) == 1, "不是 200（链接过期）：不重试", (why, op.calls))
    check(C.HTTP_TIMEOUT == 20 and C.TRIES == 2, "每次最多 20 秒（整段读完都算在里面），一共试 2 次")

    print("\n[5 插件里的 fetch：老路照旧、新路走读完整]")
    pl, _m = stub.plugin(tmp)
    col = pl.collect
    got = await col.fetch("base64://" + base64.b64encode(IMG).decode())
    check(got == IMG, "base64:// 照旧")
    p = Path(tmp) / "local.png"
    p.write_bytes(IMG)
    check(await col.fetch(str(p)) == IMG and await col.fetch("file://" + str(p)) == IMG, "本地文件（带不带 file://）照旧（单测的临时目录在系统临时目录里）")
    roots = col.local_roots()
    check(str(pl.data_dir) in roots and tempfile.gettempdir() in roots, "本机图片只认这几个目录：本插件数据目录、系统临时目录（还有 AstrBot 的数据目录，拿得到时）", roots)
    away = Path(tmp) / "elsewhere"
    away.mkdir()
    (away / "x.png").write_bytes(IMG)
    col.local_roots = lambda: [str(pl.data_dir)]  # 假装 away 不在允许的目录里（单测的临时目录本来就在系统临时目录下面）
    stub.LOGGER.clear()
    got_out = [await col.fetch(str(away / "x.png")), await col.fetch("file://" + str(away / "x.png"))]
    warn_out = [t for lv, t in stub.LOGGER.lines if lv == "WARNING" and "本机别的目录" in t]
    check(got_out == [None, None] and len(warn_out) == 1, "本机路径指到这几个目录外面：不读，日志说一次（一小时内不重复）", (got_out, stub.LOGGER.lines[-3:]))
    own = pl.data_dir / "tmp" / "own.png"
    own.write_bytes(IMG)
    check(await col.fetch(str(own)) == IMG, "本插件数据目录里的照读")
    link = pl.data_dir / "tmp" / "link.png"
    try:
        link.symlink_to(away / "x.png")
        check(await col.fetch(str(link)) is None, "数据目录里的软链接指到外面：按真实路径算，不读")
    except (OSError, NotImplementedError):
        print("  [没测] 这台机器建不了软链接（Windows 没开开发者模式）")
    del col.local_roots
    col.opener = opener_of(Resp(PIECES, boom_at=1), Resp(PIECES))
    check(await col.fetch("http://x/d.png") == IMG, "http：走读完整 + 重试（_create 和 ready 都调这一个）")
    stub.LOGGER.clear()
    col.opener = opener_of(ConnectionResetError("x"), ConnectionResetError("y"))
    got1 = await col.fetch("http://x/e.png")
    col.opener = opener_of(ConnectionResetError("x"))
    got2 = await col.fetch("http://x/f.png")
    warns = [t for lv, t in stub.LOGGER.lines if lv == "WARNING" and "下载表情包没成" in t]
    check(got1 is None and got2 is None and len(warns) == 1, "下载没成：返回 None，日志说一次（一会儿内不重复说）", stub.LOGGER.lines[-3:])
    col.opener = opener_of(Resp([b"x" * 10], length=F.MAX_BYTES + 1))
    stub.LOGGER.clear()
    check(await col.fetch("http://x/g.png") is None and not [1 for lv, _t in stub.LOGGER.lines if lv == "WARNING"], "太大的：本来就不收，不报警告")

    print("\n[6 下下来的认不出是图片：打一次警告（以前一声不吭，库就一直空着）]")
    stub.LOGGER.clear()

    async def html(ref):
        return b"<html>expired</html>"

    col.fetch = html
    st = {"key": "", "url": "http://x/h.png", "file": "", "kind": "image", "name": ""}
    r1 = await col._create(st)
    r2 = await col._create(dict(st, url="http://x/i.png"))
    warns = [t for lv, t in stub.LOGGER.lines if lv == "WARNING" and "认不出是图片" in t]
    check(r1 == (None, None) and r2 == (None, None) and len(warns) == 1, "不收、日志里说一次（十分钟内不重复）", stub.LOGGER.lines)
    check(not pl.lib.items, "库里没多一条")
    await pl.terminate()


with tempfile.TemporaryDirectory() as tmp:
    asyncio.run(main(tmp))

ok = sum(1 for c, _ in RES if c)
bad = [m for c, m in RES if not c]
print("\n" + "=" * 50 + f"\n  结果：{ok} 项过了" + (f"，{len(bad)} 项没过" if bad else "，全过"))
for m in bad:
    print("    -", m)
sys.exit(1 if bad else 0)
