"""Peraturan V2. Fungsi tulen: kod yang sama dipakai oleh runner live dan backtest.

CONFIRMED hanya dari candle M1 yang dah TUTUP; semua bacaan M5/M15 pun guna candle tutup terakhir.
"""

from __future__ import annotations

import datetime as dt
from bisect import bisect_right
from dataclasses import asdict, dataclass, field

from engine import modules as M
from engine.config import EngineConfig
from engine.market import BUY, SELL, Market, market_open

MINUTES = {"M1": 1, "M5": 5, "M15": 15}


@dataclass
class V2Config:
    session: tuple = (7, 20)  # jam UTC, sama dengan M5/M15 sistem live
    location_bars: int = 3  # zon disentuh dalam n candle M5 terakhir
    shift_bars: int = 10  # BOS/CHOCH M1 sehala dalam n candle M1 terakhir
    max_chase_atr: float = 1.0  # jarak maksimum dari zon/level (ATR M5)
    sl_buffer_atr: float = 0.3
    sl_min_atr: float = 1.2  # ATR M5, bukan M1: SL M1 terlalu kecil berbanding kos
    sl_max_atr: float = 2.5
    min_risk_price: float = 4.0
    tp_r: tuple = (1.0, 2.0, 3.0)
    cooldown_min: int = 30
    min_bars: int = 250  # candle minimum setiap TF


@dataclass
class Decision:
    side: str
    time: str  # waktu buka candle M1 (UTC)
    price: float
    checks: dict = field(default_factory=dict)  # nama -> [lulus, butiran]
    trend: dict = field(default_factory=dict)
    location: str | None = None  # id zon/sweep (elak guna dua kali)
    entry: float | None = None
    sl: float | None = None
    tps: list = field(default_factory=list)
    atr_m5: float = 0.0

    @property
    def confirmed(self) -> bool:
        return bool(self.checks) and all(c[0] for c in self.checks.values())

    @property
    def missing(self) -> list[str]:
        return [k for k, c in self.checks.items() if not c[0]]

    def to_json(self, status: str, **extra) -> dict:
        d = asdict(self)
        return {"v": 2, "symbol": "XAU/USD", "status": status, "side": self.side, "time": self.time,
                "entry": _r(self.entry), "sl": _r(self.sl), "tp": [_r(x) for x in self.tps], "trend": self.trend,
                "checks": {k: v[1] for k, v in d["checks"].items()}, "missing": self.missing,
                "location": self.location, **extra}


def _r(x):
    return None if x is None else round(x, 2)


def build(frames: dict[str, list], cfg: EngineConfig | None = None) -> dict[str, Market]:
    cfg = cfg or EngineConfig()
    return {tf: Market(cs, MINUTES[tf], cfg) for tf, cs in frames.items()}


def times(markets: dict[str, Market]) -> dict[str, list]:
    return {tf: [c.t for c in mk.candles] for tf, mk in markets.items()}


def closed_index(ts: list, minutes: int, close: dt.datetime) -> int:
    """Indeks candle terakhir yang dah tutup pada masa `close`."""
    return bisect_right(ts, close - dt.timedelta(minutes=minutes)) - 1


def trend(mk: Market, i: int) -> str | None:
    f, m = mk.e_fast[i], mk.e_mid[i]
    if f is None or m is None:
        return None
    c = mk.candles[i].c
    if c > m and f > m:
        return BUY
    if c < m and f < m:
        return SELL
    return None


def location(mk: Market, i: int, side: str, bars: int) -> tuple[str, float, float, str] | None:
    """Zon S&D/OB yang disentuh baru-baru ini, atau liquidity sweep: (id, level, hujung untuk SL, teks)."""
    for k in range(i, max(-1, i - bars), -1):
        z = mk.zone_hits[k][side]
        if z and all((c.c > z.distal) if side == BUY else (c.c < z.distal) for c in mk.candles[k : i + 1]):
            return z.zid, z.proximal, z.distal, f"{z.kind} M5"
    sw = mk.sweeps[i][side]
    return (sw.sid, sw.level, sw.extreme, f"sweep {sw.name} M5") if sw else None


def evaluate(mk: dict[str, Market], i1: int, i5: int, i15: int, cfg: V2Config) -> Decision | None:
    """Nilai candle M1 ke-i1. None = tiada arah utama (M15) atau data tak cukup."""
    if min(i1, i5, i15) < cfg.min_bars:
        return None
    side = trend(mk["M15"], i15)
    a5 = mk["M5"].atr[i5]
    if side is None or not a5:
        return None
    m1, m5, m15 = mk["M1"], mk["M5"], mk["M15"]
    c = m1.candles[i1]
    buy, sign = side == BUY, 1 if side == BUY else -1
    d = Decision(side, c.t.strftime("%Y-%m-%d %H:%M"), c.c, atr_m5=a5,
                 trend={"M15": side, "M5": m5.structure[i5].state, "M1": trend(m1, i1)})
    st15 = m15.structure[i15].state
    d.checks["trend_m15"] = [st15 == side, f"EMA {side}, struktur {st15}"]
    s5 = m5.structure[i5]
    d.checks["struktur_m5"] = [s5.state == side, f"{s5.brk['kind'] if s5.brk else '-'} {s5.state}"]
    loc = location(m5, i5, side, cfg.location_bars)
    d.checks["lokasi_m5"] = [loc is not None, loc[3] if loc else "tiada zon / sweep"]
    b = m1.structure[i1].brk
    ok = b is not None and b["side"] == side and not b["false"] and i1 - b["idx"] <= cfg.shift_bars
    d.checks["shift_m1"] = [ok, f"{b['kind']} {b['side']} M1" if ok else "tiada BOS/CHOCH M1"]
    cn = M.candle(m1, i1, side)
    d.checks["candle_m1"] = [cn.passed, cn.detail]
    r = m5.rsi[i5]
    d.checks["rsi_m5"] = [r is not None and ((r < 70) if buy else (r > 30)), f"RSI {r:.0f}" if r else "-"]
    vol = M.volatility(m5, i5)["regime"]
    d.checks["volatiliti"] = [vol not in ("EXTREME", "LOW"), vol]
    d.checks["sesi"] = [cfg.session[0] <= c.t.hour < cfg.session[1] and market_open(c.t), f"{c.t:%H:%M} UTC"]
    if loc:
        zid, level, edge, _ = loc
        d.location = zid
        chase = sign * (c.c - level) / a5
        d.checks["jarak"] = [chase <= cfg.max_chase_atr, f"{chase:.1f} ATR dari level"]
        need = sign * (c.c - edge) + cfg.sl_buffer_atr * a5
        risk = max(need, cfg.sl_min_atr * a5, cfg.min_risk_price)
        cap = max(cfg.sl_max_atr * a5, cfg.min_risk_price)
        d.checks["sl"] = [0 < need and risk <= cap, f"SL {risk:.1f} ({risk / a5:.1f} ATR M5)"]
        d.entry, d.sl = c.c, c.c - sign * risk
        d.tps = [c.c + sign * k * risk for k in cfg.tp_r]
    return d


class Memory:
    """Elak signal berulang: satu signal setiap zon/sweep, dan rehat `cooldown_min` minit bagi arah sama."""

    def __init__(self, data: dict | None = None):
        self.data = data if data is not None else {}

    def accept(self, d: Decision, cfg: V2Config) -> bool:
        used, last = self.data.setdefault("used", []), self.data.setdefault("last", {})
        t = dt.datetime.strptime(d.time, "%Y-%m-%d %H:%M")
        prev = last.get(d.side)
        if d.location in used:
            return False
        if prev and t - dt.datetime.strptime(prev, "%Y-%m-%d %H:%M") < dt.timedelta(minutes=cfg.cooldown_min):
            return False
        used.append(d.location)
        del used[:-300]
        last[d.side] = d.time
        return True
