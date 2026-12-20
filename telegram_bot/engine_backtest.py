"""Backtest enjin confirmation: Test A/B/C/D + sistem lama, dengan kos, walk-forward dan out-of-sample.

Contoh:
  python telegram_bot/engine_backtest.py --json data/XAU_5min_long.json --tf M5,M15,H1 --out reports/

Pengurusan trade SAMA dengan bot live (auto_signal.track): TP1 -> SL ke entry, TP2 -> SL ke TP1,
TP3 -> SL ke TP2, baki TP4 lari sampai kena SL atau tamat tempoh. Andaian posisi dibahagi 4 sama:
25% tutup di TP1, 25% di TP2, 25% di TP3, baki di exit terakhir. Jejak guna candle M5.
Entry = close candle confirmation. SL & TP dalam candle sama = SL dulu (andaian paling teruk).

Kos (boleh ubah): spread 0.35, slippage 0.10 setiap entry dan setiap exit stop, komisen $7/lot
pergi-balik (= 0.07 harga untuk 100 oz). Semua kos ditolak dalam unit R.
"""

from __future__ import annotations

import argparse
import bisect
import datetime as dt
import json
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auto_signal as A  # noqa: E402
from engine import Engine, EngineConfig, build_markets, drop_closed_market  # noqa: E402

TESTS = {
    "A": ("EMA 20/50/200 sahaja", {"ema"}, (), False),
    "B": (
        "EMA + Structure + Candle",
        {"ema", "structure", "candle"},
        (("candle",),),
        False,
    ),
    "C": (
        "EMA + Structure + S&D + Liquidity",
        {"ema", "structure", "zones", "liquidity"},
        (("zones", "liquidity"),),
        False,
    ),
    "D": ("Enjin penuh (semua modul, volume OFF)", None, None, True),
}
GRID = [55, 60, 65, 70, 75, 80, 85]
SESSIONS = (
    ("ASIA", 0, 7),
    ("LONDON", 7, 12),
    ("NEW YORK", 12, 21),
    ("TUTUP/ROLLOVER", 21, 24),
)


def config_for(test: str, base: EngineConfig | None = None) -> EngineConfig:
    base = base or EngineConfig()
    _, mods, required, cond = TESTS[test]
    cfg = base if mods is None else base.with_modules(mods)
    if required is not None:
        cfg = replace(cfg, required=required)
    return replace(cfg, use_condition=cond)


# ---------------------------------------------------------------- simulasi


class Simulator:
    def __init__(self, m5: list, spread=0.35, slippage=0.10, commission=0.07):
        self.m5 = m5
        self.times = [c.t for c in m5]
        self.spread, self.slip, self.comm = spread, slippage, commission

    def run(
        self,
        tf: str,
        side: str,
        time: str,
        entry: float,
        sl: float,
        tps: list,
        expire_h: int,
    ) -> dict | None:
        t0 = dt.datetime.strptime(time, "%Y-%m-%d %H:%M").replace(
            tzinfo=dt.timezone.utc
        )
        mins = A.TIMEFRAMES[tf].minutes
        checked = t0 + dt.timedelta(minutes=mins - 1)
        rec = {
            "side": side,
            "entry": entry,
            "sl": sl,
            "tp1": tps[0],
            "tp2": tps[1],
            "tp3": tps[2],
            "stage": 0,
            "time": time,
            "checked": checked.strftime("%Y-%m-%d %H:%M"),
            "expire_h": expire_h,
        }
        start = bisect.bisect_right(self.times, checked)
        end = bisect.bisect_right(
            self.times, t0 + dt.timedelta(hours=expire_h, minutes=mins)
        )
        candles = self.m5[start:end]
        if not candles or end >= len(self.m5):
            return None  # data tak cukup untuk tamat trade
        events = A.track(rec, candles, candles[-1].t + dt.timedelta(minutes=5))
        risk = abs(entry - sl)
        if left_open(events):  # tiada event penutup (tak sepatutnya berlaku)
            events = events + [("EXPIRE", candles[-1].c)]
        r = A.outcome_r(side, entry, sl, events)
        stop_exits = stop_fraction(events)
        cost = (self.spread + self.slip + self.comm + self.slip * stop_exits) / risk
        first = events[0][0] if events else "EXPIRE"
        return {
            "tf": tf,
            "side": side,
            "time": time,
            "r": r - cost,
            "gross_r": r,
            "cost_r": cost,
            "risk": risk,
            "first": first,
            "planned_rr": abs(tps[-1] - entry) / risk,
            "events": [k for k, _ in events],
        }


def left_open(events) -> bool:
    return not events or events[-1][0] in ("TP1", "TP2", "TP3")


def stop_fraction(events) -> float:
    """Bahagian posisi yang ditutup oleh stop order (kena slippage tambahan)."""
    left = 1.0
    for kind, _ in events:
        if kind in ("TP1", "TP2", "TP3"):
            left -= 0.25
        else:
            return left if kind != "EXPIRE" else 0.0
    return 0.0


# ---------------------------------------------------------------- metrik


def session_of(time: str) -> str:
    h = int(time[11:13])
    return next(n for n, a, b in SESSIONS if a <= h < b)


def metrics(trades: list[dict], risk_usd: float = 100.0) -> dict:
    n = len(trades)
    if not n:
        return {"trades": 0}
    rs = [t["r"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    eq = peak = dd = 0.0
    for r in rs:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    gl = -sum(losses)
    return {
        "trades": n,
        "win_rate": round(100 * len(wins) / n, 1),
        "profit_factor": round(sum(wins) / gl, 2) if gl > 0 else None,
        "max_drawdown_R": round(dd, 2),
        "avg_rr_realised": round((sum(wins) / len(wins)) / (gl / len(losses)), 2)
        if wins and losses and gl
        else None,
        "avg_rr_planned": round(sum(t["planned_rr"] for t in trades) / n, 2),
        "expectancy_R": round(sum(rs) / n, 3),
        "net_R": round(sum(rs), 2),
        "net_usd": round(sum(rs) * risk_usd),
        "avg_cost_R": round(sum(t["cost_r"] for t in trades) / n, 3),
        "false_signal_rate": round(
            100 * sum(1 for t in trades if t["first"] == "SL") / n, 1
        ),
    }


def breakdown(trades: list[dict]) -> dict:
    out = {
        "long": metrics([t for t in trades if t["side"] == "BUY"]),
        "short": metrics([t for t in trades if t["side"] == "SELL"]),
        "session": {},
        "month": {},
    }
    for s, *_ in SESSIONS:
        ts = [t for t in trades if session_of(t["time"]) == s]
        if ts:
            out["session"][s] = metrics(ts)
    months = defaultdict(list)
    for t in trades:
        months[t["time"][:7]].append(t)
    out["month"] = {m: metrics(ts) for m, ts in sorted(months.items())}
    return out


# ---------------------------------------------------------------- jalankan


def raw_evaluations(eng: Engine, tf: str) -> list:
    """Semua penilaian calon (tanpa threshold skor & dedup) supaya threshold boleh diuji tanpa kira semula."""
    out = []
    mk = eng.markets[tf]
    for i in range(2, len(mk)):
        for side in eng.triggers(tf, i):
            out.append(eng.evaluate(tf, i, side))
    return out


def select(eng: Engine, evs: list, threshold: float, months: set | None = None) -> list:
    """Guna threshold + dedup (logik sama dengan Engine.scan)."""
    mem: dict = {}
    out = []
    for ev in evs:
        if months is not None and ev.time[:7] not in months:
            continue
        if ev.reasons or ev.score < threshold:
            continue
        ev = replace(ev, reasons=[], decision="SIGNAL")
        if eng.accept(ev, mem):
            out.append(ev)
    return out


def simulate_all(sim: Simulator, evs: list) -> list[dict]:
    out = []
    for ev in evs:
        res = sim.run(
            ev.tf,
            ev.side,
            ev.time,
            ev.entry,
            ev.sl,
            ev.tps,
            A.TIMEFRAMES[ev.tf].expire_h,
        )
        if res:
            res["score"] = ev.score
            res["condition"] = ev.condition
            out.append(res)
    return out


def walk_forward(
    eng: Engine, evs: list, sim: Simulator, train_months: int = 3, min_trades: int = 8
) -> dict:
    months = sorted({e.time[:7] for e in evs})
    cache = {
        thr: {
            t["time"] + t["side"]: t for t in simulate_all(sim, select(eng, evs, thr))
        }
        for thr in GRID
    }
    oos, picks = [], {}
    for k in range(train_months, len(months)):
        train, test = set(months[k - train_months : k]), months[k]
        best, best_r = None, None
        for thr in GRID:
            ts = [t for t in cache[thr].values() if t["time"][:7] in train]
            if len(ts) < min_trades:
                continue
            r = sum(t["r"] for t in ts)
            if best_r is None or r > best_r:
                best, best_r = thr, r
        thr = best if best is not None else 70
        picks[test] = thr
        oos.extend(t for t in cache[thr].values() if t["time"][:7] == test)
    oos.sort(key=lambda t: t["time"])
    by_thr = {
        thr: metrics(sorted(cache[thr].values(), key=lambda t: t["time"]))
        for thr in GRID
    }
    return {
        "picks": picks,
        "oos": metrics(oos),
        "oos_month": breakdown(oos)["month"],
        "by_threshold": by_thr,
    }


def old_system(tf: str, candles: list, sim: Simulator) -> list[dict]:
    sigs = A.scan(candles, "XAU/USD", tf)
    out = []
    for s in sigs:
        res = sim.run(
            tf, s.side, s.time, s.entry, s.sl, [s.tp1, s.tp2, s.tp3], A.expire_hours(s)
        )
        if res:
            out.append(res)
    return out


def run(
    src: list,
    tfs: list[str],
    tests: list[str],
    wf: bool = True,
    base: EngineConfig | None = None,
    oos_from: str | None = None,
) -> dict:
    base = base or EngineConfig()
    m5 = drop_closed_market(src)
    frames = {"M5": m5}
    for name, mins in (("M15", 15), ("H1", 60), ("H4", 240), ("D1", 1440)):
        frames[name] = drop_closed_market(A.resample(m5, mins))
    sim = Simulator(m5)
    report = {
        "from": str(m5[0].t),
        "to": str(m5[-1].t),
        "bars_m5": len(m5),
        "days": len({c.t.date() for c in m5}),
        "tf": {},
    }
    for tf in tfs:
        res = {"old_system": {}}
        old = old_system(tf, frames[tf], sim)
        res["old_system"] = {
            "all": metrics(old),
            **(
                {"oos": metrics([t for t in old if t["time"] >= oos_from])}
                if oos_from
                else {}
            ),
        }
        for test in tests:
            cfg = replace(config_for(test, base), min_score=0.0, weak=0.0)
            eng = Engine(build_markets(frames, cfg), cfg)
            evs = raw_evaluations(eng, tf)
            fixed = simulate_all(sim, select(eng, evs, base.min_score))
            entry = {
                "name": TESTS[test][0],
                "threshold": base.min_score,
                "all": metrics(fixed),
                "breakdown": breakdown(fixed),
                "candidates": len(evs),
                "passed_gates": sum(1 for e in evs if not e.reasons),
            }
            if oos_from:
                entry["oos"] = metrics([t for t in fixed if t["time"] >= oos_from])
            if wf:
                entry["walk_forward"] = walk_forward(eng, evs, sim)
            res[test] = entry
            print(f"{tf} {test}: {entry['all']}", file=sys.stderr, flush=True)
        report["tf"][tf] = res
    return report


def to_markdown(rep: dict) -> str:
    L = [
        "# Backtest ZIQFX AI Confirmation Engine — XAUUSD",
        "",
        f"Data: {rep['from'][:16]} → {rep['to'][:16]} UTC ({rep['days']} hari dagangan, {rep['bars_m5']} candle M5). "
        "Kos: spread 0.35 + slippage 0.10 (entry & exit stop) + komisen $7/lot. Pengurusan trade = bot live (TP1→BE, TP2→SL TP1, TP3→SL TP2, TP4 lari; 25% setiap TP).",
        "",
    ]
    cols = [
        "trades",
        "win_rate",
        "profit_factor",
        "max_drawdown_R",
        "expectancy_R",
        "net_R",
        "net_usd",
        "avg_rr_realised",
        "false_signal_rate",
    ]
    head = "| Ujian | Trades | Win % | PF | Max DD (R) | Expectancy (R) | Net R | Net $ (risk $100) | Avg win/loss | False signal % |"
    for tf, res in rep["tf"].items():
        L += [
            f"## {tf}",
            "",
            "### Keseluruhan (threshold tetap)",
            "",
            head,
            "|" + "---|" * 10,
        ]
        rows = [("Sistem lama (live)", res["old_system"]["all"])] + [
            (f"{k}: {v['name']}", v["all"]) for k, v in res.items() if k != "old_system"
        ]
        for name, m in rows:
            L.append(
                "| "
                + name
                + " | "
                + " | ".join(str(m.get(c, "-")) for c in cols)
                + " |"
            )
        if any("oos" in v for v in res.values()):
            L += [
                "",
                "### Out-of-sample (tempoh yang tak digunakan semasa membina enjin)",
                "",
                head,
                "|" + "---|" * 10,
            ]
            rows = [("Sistem lama (live)", res["old_system"].get("oos", {}))] + [
                (f"{k}", v.get("oos", {})) for k, v in res.items() if k != "old_system"
            ]
            for name, m in rows:
                L.append(
                    "| "
                    + name
                    + " | "
                    + " | ".join(str(m.get(c, "-")) for c in cols)
                    + " |"
                )
        wfs = {
            k: v["walk_forward"]
            for k, v in res.items()
            if k != "old_system" and "walk_forward" in v
        }
        if wfs:
            L += [
                "",
                "### Walk-forward (threshold dipilih dari 3 bulan lepas, diuji bulan seterusnya)",
                "",
                head,
                "|" + "---|" * 10,
            ]
            for k, w in wfs.items():
                L.append(
                    f"| {k} (OOS) | "
                    + " | ".join(str(w["oos"].get(c, "-")) for c in cols)
                    + " |"
                )
            for k, w in wfs.items():
                L.append("")
                L.append(
                    f"Threshold dipilih {k}: "
                    + ", ".join(f"{m}={t}" for m, t in w["picks"].items())
                )
            if "D" in wfs:
                L += [
                    "",
                    "Enjin penuh (D) mengikut threshold skor (seluruh tempoh):",
                    "",
                    "| Threshold | Trades | Win % | PF | Expectancy (R) | Net R | Max DD (R) |",
                    "|---|---|---|---|---|---|---|",
                ]
                for thr, m in wfs["D"]["by_threshold"].items():
                    L.append(
                        f"| {thr} | {m.get('trades')} | {m.get('win_rate', '-')} | {m.get('profit_factor', '-')} | "
                        f"{m.get('expectancy_R', '-')} | {m.get('net_R', '-')} | {m.get('max_drawdown_R', '-')} |"
                    )
        if "D" in res:
            b = res["D"]["breakdown"]
            L += [
                "",
                "### Enjin penuh (D): long vs short, sesi, bulan",
                "",
                "| Kumpulan | Trades | Win % | PF | Net R |",
                "|---|---|---|---|---|",
            ]
            for name, m in (
                [("Long", b["long"]), ("Short", b["short"])]
                + list(b["session"].items())
                + list(b["month"].items())
            ):
                L.append(
                    f"| {name} | {m.get('trades')} | {m.get('win_rate', '-')} | {m.get('profit_factor', '-')} | {m.get('net_R', '-')} |"
                )
        L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--json",
        required=True,
        help="fail time_series Twelve Data 5min (boleh panjang)",
    )
    p.add_argument("--tf", default="M5,M15,H1")
    p.add_argument("--tests", default="A,B,C,D")
    p.add_argument("--threshold", type=float, default=None)
    p.add_argument(
        "--oos-from",
        default=None,
        help="cth 2026-10-01: laporkan juga keputusan selepas tarikh ini",
    )
    p.add_argument("--no-wf", action="store_true")
    p.add_argument("--out", default="reports")
    args = p.parse_args(argv)
    try:
        src = A.parse_candles(json.loads(Path(args.json).read_text()))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error baca data: {exc}", file=sys.stderr)
        return 1
    base = (
        EngineConfig()
        if args.threshold is None
        else replace(EngineConfig(), min_score=args.threshold)
    )
    rep = run(
        src,
        [x.strip().upper() for x in args.tf.split(",")],
        [x.strip().upper() for x in args.tests.split(",")],
        wf=not args.no_wf,
        base=base,
        oos_from=args.oos_from,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    (out / f"engine_backtest_{stamp}.json").write_text(
        json.dumps(rep, indent=1, default=str)
    )
    (out / f"engine_backtest_{stamp}.md").write_text(to_markdown(rep))
    print(out / f"engine_backtest_{stamp}.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
