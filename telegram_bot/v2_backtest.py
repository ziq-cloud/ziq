"""Backtest V2 guna peraturan yang sama dengan runner (v2/core.py). Hasil dijejak pada candle M1, kos ditolak."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from bisect import bisect_right
from pathlib import Path

import auto_signal as A
from engine import drop_closed_market
from v2 import core

COST = 0.35 + 0.10 + 0.07  # spread + slippage + komisen (harga), sama dengan engine_backtest
STOP_SLIP = 0.10


def outcome(m1: list, ts: list, d: core.Decision, hours: int = 8) -> dict | None:
    t0 = dt.datetime.strptime(d.time, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
    rec = {"side": d.side, "entry": d.entry, "sl": d.sl, "tp1": d.tps[0], "tp2": d.tps[1], "tp3": d.tps[2],
           "stage": 0, "time": d.time, "checked": d.time, "expire_h": hours}
    end = bisect_right(ts, t0 + dt.timedelta(hours=hours, minutes=1))
    bars = m1[bisect_right(ts, t0) : end]
    if not bars or end >= len(m1):
        return None
    ev = A.track(rec, bars, t0 + dt.timedelta(hours=hours, minutes=2))
    risk, gross = abs(d.entry - d.sl), A.outcome_r(d.side, d.entry, d.sl, ev)
    left = 1 - 0.25 * sum(k.startswith("TP") for k, _ in ev)
    stopped = ev[-1][0] in ("SL", "BE", "LOCK", "LOCK2")
    return {"time": d.time, "side": d.side, "risk": round(risk, 2), "gross": gross,
            "r": gross - (COST + STOP_SLIP * left * stopped) / risk, "events": [k for k, _ in ev]}


def run(m1: list, m5: list, cfg: core.V2Config, skip: tuple = ()) -> list[dict]:
    mk = core.build({"M1": m1, "M5": m5, "M15": drop_closed_market(A.resample(m5, 15))})
    ts = core.times(mk)
    mem, out = core.Memory(), []
    for i1, c in enumerate(m1):
        if not cfg.session[0] <= c.t.hour < cfg.session[1]:
            continue
        close = c.t + dt.timedelta(minutes=1)
        d = core.evaluate(mk, i1, core.closed_index(ts["M5"], 5, close), core.closed_index(ts["M15"], 15, close), cfg)
        if d is None or not d.entry or any(k not in skip for k in d.missing) or not mem.accept(d, cfg):
            continue
        res = outcome(m1, ts["M1"], d)
        if res:
            out.append(res)
    return out


def stats(rows: list[dict]) -> str:
    if not rows:
        return "0 signal"
    eq = peak = dd = 0.0
    for r in rows:
        eq += r["r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    n = len(rows)
    return (f"{n} signal, win {100 * sum(r['r'] > 0 for r in rows) / n:.0f}%, {eq:+.1f}R ({eq / n:+.2f}R setiap satu), "
            f"sebelum kos {sum(r['gross'] for r in rows):+.1f}R, kejatuhan terbesar {dd:.1f}R")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--m1", required=True)
    p.add_argument("--m5", required=True)
    p.add_argument("--oos-from", default="2026-10-01")
    a = p.parse_args(argv)
    m1, m5 = (drop_closed_market(A.parse_candles(json.loads(Path(x).read_text()))) for x in (a.m1, a.m5))
    print(f"M1 {m1[0].t:%Y-%m-%d} hingga {m1[-1].t:%Y-%m-%d}, {len(m1)} candle")
    rows = run(m1, m5, core.V2Config())
    print("Semua      :", stats(rows))
    print(f"Sebelum {a.oos_from}:", stats([r for r in rows if r["time"] < a.oos_from]))
    print(f"Dari {a.oos_from}   :", stats([r for r in rows if r["time"] >= a.oos_from]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
