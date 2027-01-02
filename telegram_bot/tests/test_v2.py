"""Ujian V2: candle dari tick, lubang data, tiada look-ahead, dan runner penuh dengan server WebSocket tempatan."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import random
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_signal as A  # noqa: E402
from v2 import core, feed, runner  # noqa: E402

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 15, 10, 0, tzinfo=UTC)  # Selasa
M = feed.MIN


def walk(end: dt.datetime, n: int, seed=1) -> list[A.Candle]:
    """Candle M1 rawak hingga (tak termasuk) `end`, waktu market buka sahaja."""
    rnd, px, out, t = random.Random(seed), 3500.0, [], end - n * M
    while t < end:
        o = px
        px += rnd.gauss(0, 1.2)
        out.append(A.Candle(t, o, max(o, px) + abs(rnd.gauss(0, 0.5)), min(o, px) - abs(rnd.gauss(0, 0.5)), px))
        t += M
    return [c for c in out if feed.market_open(c.t)]


def book_of(m1, now) -> feed.Book:
    b = feed.Book()
    b.seed_m5(A.resample(m1, 5), now)
    b.merge_m1(m1, now)
    return b


def test_builder_marks_partial_and_thin_candles():
    b = feed.CandleBuilder()
    assert b.tick(T0, 1) is None
    b.tick(T0, 3), b.tick(T0, 2), b.tick(T0, 2.5)
    c, ok = b.tick(T0 + M, 5)
    assert (c.o, c.h, c.l, c.c) == (1, 3, 1, 2.5) and not ok  # mula di tengah minit
    b.tick(T0 + M, 6), b.tick(T0 + M, 4)
    assert b.flush(T0 + 2 * M) is None
    c, ok = b.flush(T0 + 2 * M + dt.timedelta(seconds=3))
    assert ok and (c.o, c.h, c.l, c.c) == (5, 6, 4, 4)
    assert b.tick(T0 + M, 99) is None and b.cur is None  # tick lewat tak ubah candle yang dah tutup
    b.tick(T0 + 2 * M, 7)
    assert b.tick(T0 + 3 * M, 7)[1] is False  # satu tick sahaja


def test_book_blocks_on_gap_until_filled():
    m1 = walk(T0, 400)
    b = book_of(m1, T0)
    assert not b.gap() and b.m5[-1].t == T0 - 5 * M
    extra = walk(T0 + 10 * M, 10, seed=2)
    for c in extra[:3] + extra[4:]:
        b.add(c)
    assert b.gap() and b.m5[-1].t == T0 - 5 * M  # M5 tak dibina dari candle yang tak lengkap
    b.merge_m1([extra[3]], T0 + 10 * M)
    assert not b.gap() and b.m5[-1].t == T0 + 5 * M
    last = b.m5[-1]
    assert last.h == max(c.h for c in extra[5:]) and last.c == extra[-1].c


def test_weekend_is_not_a_gap():
    mon = dt.datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
    m1 = walk(mon, 3200)
    assert not book_of(m1, mon).gap()


def test_streamed_decision_equals_backtest_and_has_no_lookahead():
    m1 = walk(T0 + 400 * M, 5800, seed=5)
    mk = core.build({"M1": m1, "M5": A.resample(m1, 5), "M15": A.resample(m1, 15)})
    ts = core.times(mk)
    cfg, seen = core.V2Config(min_bars=100), 0
    for k in range(len(m1) - 300, len(m1), 7):
        close = m1[k].t + M
        full = core.evaluate(mk, k, core.closed_index(ts["M5"], 5, close), core.closed_index(ts["M15"], 15, close), cfg)
        b = book_of(m1[: k + 1], close)
        _, live = feed.evaluate_latest(b, cfg)
        assert (full is None) == (live is None)
        if full:
            seen += 1
            assert (live.side, live.time, live.missing, live.location) == (full.side, full.time, full.missing, full.location)
            assert live.sl == pytest.approx(full.sl, abs=0.05) if full.sl else live.sl is None
    assert seen > 10


def decision(t: dt.datetime, loc="D@1") -> core.Decision:
    return core.Decision("BUY", t.strftime("%Y-%m-%d %H:%M"), 3500, {"a": [True, "ok"]}, {"M15": "BUY"}, loc,
                         3500.0, 3494.0, [3506.0, 3512.0, 3518.0], 3.0)


def test_memory_one_signal_per_location_and_cooldown():
    m, cfg = core.Memory(), core.V2Config()
    assert m.accept(decision(T0), cfg)
    assert not m.accept(decision(T0 + 60 * M), cfg)  # zon sama
    assert not m.accept(decision(T0 + 5 * M, "D@2"), cfg)  # cooldown
    assert m.accept(decision(T0 + 31 * M, "D@2"), cfg)


def test_rest_budget():
    st = {}
    b = feed.Budget(st, per_day=5, per_min=2)
    t = T0.timestamp()
    assert [b.take(t), b.take(t), b.take(t)] == [True, True, False]
    assert b.take(t + 61)
    b.limited(t + 61)
    assert not b.take(t + 130) and b.take(t + 200) and b.take(t + 300) and not b.take(t + 400)
    assert b.take(t + 86400)


def rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in (path / "events.jsonl").read_text().splitlines()]


def test_stale_and_incomplete_data_never_confirm(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "evaluate_latest", lambda b, c: (None, decision(b.m1[-1].t)))
    clock = [T0.timestamp() + 40]

    async def go():
        r = runner.Runner(tmp_path, "k", clock=lambda: clock[0])
        r.book = book_of(walk(T0, 400), T0)
        await r.on_close("ws")  # need_sync masih True
        assert not (tmp_path / "events.jsonl").exists() and r.need_sync
        r.need_sync = False
        await r.on_close("ws")  # 40 saat selepas tutup
        assert [x["status"] for x in rows(tmp_path)] == ["STALE"]
        clock[0] = T0.timestamp() + 2
        await r.on_close("ws")
        await r.on_close("ws")  # pendua ditapis
        assert [x["status"] for x in rows(tmp_path)] == ["STALE", "CONFIRMED"]

    asyncio.run(go())


def test_runner_end_to_end_with_reconnect(tmp_path, monkeypatch, capfd):
    """Masa dipercepat 60x: 1 saat sebenar = 1 minit. Server putuskan sambungan sekali di tengah."""
    import websockets

    real0, base = time.monotonic(), T0.timestamp()
    clock = lambda: base + (time.monotonic() - real0) * 60  # noqa: E731
    hist = walk(T0 + 60 * M, 2000, seed=9)
    fetched, conns = [], []

    def fetch(interval, size):
        fetched.append(interval)
        now = dt.datetime.fromtimestamp(clock(), UTC)
        src = hist if interval == "1min" else A.resample(hist, 5)
        return [c for c in src if c.t + (M if interval == "1min" else 5 * M) <= now]

    async def serve(ws):
        conns.append(ws.request.path)
        assert json.loads(await ws.recv())["action"] == "subscribe"
        await ws.send(json.dumps({"event": "subscribe-status", "status": "ok", "fails": None}))
        for n in range(1000):
            if len(conns) == 1 and n > 50:
                return  # putus
            t = clock()
            await ws.send(json.dumps({"event": "price", "symbol": "XAU/USD", "timestamp": int(t // 60 * 60),
                                      "price": 3500 + n % 5}))
            await asyncio.sleep(0.04)

    monkeypatch.setattr(runner, "evaluate_latest", lambda b, c: (None, decision(b.m1[-1].t, str(b.m1[-1].t))))
    monkeypatch.setattr(runner, "snapshot", lambda mk, d: {})
    monkeypatch.setattr(runner, "STALE_S", 90)
    monkeypatch.setattr(runner, "MAX_AGE", {"ws": 45, "rest": 60})

    def claude(_):
        time.sleep(0.2)
        return {"setuju": True, "risiko": "x"}

    async def go():
        async with websockets.serve(serve, "127.0.0.1", 0) as srv:
            port = srv.sockets[0].getsockname()[1]
            r = runner.Runner(tmp_path, "RAHSIA", url=f"ws://127.0.0.1:{port}/?apikey=", clock=clock, fetch=fetch,
                              claude=claude)
            await r.run(9)

    asyncio.run(go())
    out = rows(tmp_path)
    kinds = [x["status"] for x in out]
    assert len(conns) >= 2 and out[-1]["status"] == "RUN" and out[-1]["sambung"] >= 2
    assert kinds.index("CONFIRMED") < kinds.index("REVIEW")
    assert kinds.count("CONFIRMED") == 1  # cooldown 30 minit
    assert "1min" in fetched and "5min" in fetched
    cap = capfd.readouterr()
    assert "RAHSIA" not in cap.out + cap.err and "RAHSIA" not in (tmp_path / "events.jsonl").read_text()
    opened = [x["key"] for x in json.loads((tmp_path / "state.json").read_text())["open"]]
    sid = next(x["id"] for x in out if x["status"] == "CONFIRMED")
    assert (sid in opened) != any(x["status"] == "RESULT" and x["id"] == sid for x in out)
