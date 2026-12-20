"""Backtest strategi auto_signal pada data Twelve Data (multi-timeframe).

Contoh:
  python telegram_bot/backtest_signal.py --tf M15
  python telegram_bot/backtest_signal.py --tf H1 --json data/XAU_1h.json   # fail time_series sumber TF itu

Andaian: entry pada close candle confirmation, SL/TP diperiksa pada candle berikutnya.
Kalau SL dan TP kena dalam candle yang sama, dikira SL (andaian paling teruk).
TP1 dicapai -> SL dianjak ke breakeven, baki ke TP2.
Spread/komisen TIDAK dikira.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auto_signal as A


def simulate(candles: list[A.Candle], s: A.Signal) -> dict:
    """Pulangkan hasil dalam R untuk 2 cara urus: fixed TP2 dan TP1+BE."""
    hold = A.expire_hours(s) * 60 // A.TIMEFRAMES[s.tf].minutes
    buy = s.side == "BUY"
    risk = abs(s.entry - s.sl)
    r1, r2 = abs(s.tp1 - s.entry) / risk, abs(s.tp2 - s.entry) / risk
    fixed = None
    split = None
    tp1_hit = False
    for c in candles[s.index + 1 : s.index + 1 + hold]:
        hit_sl = c.l <= s.sl if buy else c.h >= s.sl
        hit_tp1 = c.h >= s.tp1 if buy else c.l <= s.tp1
        hit_tp2 = c.h >= s.tp2 if buy else c.l <= s.tp2
        be = c.l <= s.entry if buy else c.h >= s.entry
        if fixed is None:
            if hit_sl:
                fixed = -1.0
            elif hit_tp2:
                fixed = r2
        if split is None:
            if not tp1_hit:
                if hit_sl:
                    split = -1.0
                elif hit_tp2:
                    split = 0.5 * r1 + 0.5 * r2
                elif hit_tp1:
                    tp1_hit = True
            else:
                if be:
                    split = 0.5 * r1
                elif hit_tp2:
                    split = 0.5 * r1 + 0.5 * r2
        if fixed is not None and split is not None:
            break
    last = candles[min(len(candles) - 1, s.index + hold)].c
    open_r = ((last - s.entry) if buy else (s.entry - last)) / risk
    if fixed is None:
        fixed = open_r
    if split is None:
        split = 0.5 * r1 + 0.5 * open_r if tp1_hit else open_r
    return {"fixed_2r": fixed, "tp1_be": split}


def report(symbol: str, candles: list[A.Candle], tf: str = "M15") -> dict:
    sigs = [s for s in A.scan(candles, symbol, tf) if s.index < len(candles) - 1]
    res = [simulate(candles, s) for s in sigs]
    days = max(1, len({c.t.date() for c in candles}))
    out = {
        "symbol": symbol,
        "tf": tf,
        "bars": len(candles),
        "signals_per_day": round(len(sigs) / days, 2),
        "from": str(candles[0].t),
        "to": str(candles[-1].t),
        "signals": len(sigs),
    }
    for k in ("fixed_2r", "tp1_be"):
        rs = [r[k] for r in res]
        wins = sum(1 for r in rs if r > 0)
        out[k] = {
            "win_rate": round(wins / len(rs) * 100, 1) if rs else 0,
            "total_R": round(sum(rs), 2),
            "avg_R": round(sum(rs) / len(rs), 3) if rs else 0,
        }
    out["by_strategy"] = {}
    for name in A.STRATEGIES:
        rs = [r["fixed_2r"] for s, r in zip(sigs, res) if s.strategy == name]
        if rs:
            wins = sum(1 for r in rs if r > 0)
            out["by_strategy"][name] = {
                "n": len(rs),
                "win_rate": round(wins / len(rs) * 100, 1),
                "total_R": round(sum(rs), 2),
            }
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--symbols", default="XAU/USD")
    p.add_argument("--tf", default="M15", choices=list(A.TIMEFRAMES))
    p.add_argument("--json", nargs="*", help="fail JSON time_series (ganti fetch)")
    args = p.parse_args(argv)
    results = []
    try:
        if args.json:
            for f in args.json:
                payload = json.loads(Path(f).read_text())
                src = A.parse_candles(payload)
                step = int((src[1].t - src[0].t).total_seconds() // 60)
                results.append(
                    report(
                        payload.get("meta", {}).get("symbol", f),
                        A.tf_candles(src, step, args.tf),
                        args.tf,
                    )
                )
        else:
            cfg = A.TIMEFRAMES[args.tf]
            for sym in args.symbols.split(","):
                src = A.fetch_candles(sym.strip(), cfg.source, 5000)
                results.append(
                    report(
                        sym.strip(),
                        A.tf_candles(src, A.SOURCE_MIN[cfg.source], args.tf),
                        args.tf,
                    )
                )
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
