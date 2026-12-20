"""Modul confirmation. Setiap fungsi pulangkan Confirmation untuk satu candle (tutup) dan satu arah.

`score` ialah pecahan 0-1 daripada wajaran modul. `passed` = syarat utama modul dipenuhi.
Teks `detail` dipaparkan dalam signal dan direkod dalam log (lulus atau gagal).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .market import BUY, SELL, Market


@dataclass
class Confirmation:
    name: str
    passed: bool
    score: float
    detail: str
    info: dict = field(default_factory=dict)


def _opp(side: str) -> str:
    return SELL if side == BUY else BUY


# ---------------------------------------------------------------- 1. EMA


def ema_trend(mk: Market, i: int, side: str) -> Confirmation:
    cfg = mk.cfg
    f, m, s, a = mk.e_fast[i], mk.e_mid[i], mk.e_slow[i], mk.atr[i]
    if None in (f, m, s, a) or i < cfg.slope_bars or mk.e_mid[i - cfg.slope_bars] is None:
        return Confirmation("ema", False, 0.0, "EMA belum cukup data")
    price = mk.candles[i].c
    slope = (m - mk.e_mid[i - cfg.slope_bars]) / a
    compressed = abs(f - m) < cfg.compression_atr * a
    buy = side == BUY
    stack = (f > m > s) if buy else (f < m < s)
    beyond = (price > s) if buy else (price < s)
    sloped = (slope >= cfg.slope_min_atr) if buy else (slope <= -cfg.slope_min_atr)
    score = 0.5 * stack + 0.25 * beyond + 0.25 * sloped
    if compressed:
        score *= 0.5
    sign = ">" if buy else "<"
    parts = [f"EMA{cfg.ema_fast}{sign}{cfg.ema_mid}{sign}{cfg.ema_slow}" if stack else "EMA tak tersusun"]
    parts.append(("harga atas" if buy else "harga bawah") + f" EMA{cfg.ema_slow}" if beyond
                 else ("harga bawah" if buy else "harga atas") + f" EMA{cfg.ema_slow}")
    parts.append("slope " + ("naik" if slope > 0 else "turun") + (" kuat" if sloped else " lemah"))
    if compressed:
        parts.append("EMA mampat (sideways)")
    return Confirmation("ema", stack and not compressed, round(score, 3), ", ".join(parts),
                        {"slope_atr": round(slope, 3), "compressed": compressed})


# ---------------------------------------------------------------- 2. market structure


def structure(mk: Market, i: int, side: str) -> Confirmation:
    cfg = mk.cfg
    st = mk.structure[i]
    labels = "/".join(x[2] for x in (st.high, st.low) if x) or "-"
    b = st.brk
    recent = b is not None and b["side"] == side and not b["false"] and i - b["idx"] <= cfg.break_recent_bars
    seq = st.high and st.low and ((st.high[2], st.low[2]) == ("HH", "HL") if side == BUY
                                  else (st.high[2], st.low[2]) == ("LH", "LL"))
    word = "bullish" if side == BUY else "bearish"
    if st.state != side:
        why = "struktur " + ("bearish" if side == BUY else "bullish") if st.state else "struktur belum jelas"
        if b and b["false"] and b["side"] == side:
            why += f", false breakout {b['kind']} {word}"
        return Confirmation("structure", False, 0.0, f"{why} ({labels})", {"state": st.state})
    score = 0.6 + 0.4 * bool(recent or seq)
    detail = f"{b['kind']} {word}" if recent else f"struktur {word}"
    return Confirmation("structure", True, score, f"{detail} ({labels})",
                        {"state": st.state, "break": b["kind"] if recent else None})


# ---------------------------------------------------------------- 3. supply & demand / OB


def zones(mk: Market, i: int, side: str) -> Confirmation:
    z = mk.zone_hits[i][side]
    if z is None:
        near = mk.zone_near[i][side]
        msg = f"tiada zon (terdekat: {near[0]} {near[1]:.2f} jauh)" if near else "harga bukan di zon S&D/OB"
        return Confirmation("zones", False, 0.0, msg)
    fresh = z.tests == 0
    score = (0.5 + 0.5 * z.strength) * (1.0 if fresh else 0.7)
    state = "fresh" if fresh else f"diuji {z.tests}x"
    power = "kuat" if z.strength >= 0.8 else "sederhana" if z.strength >= 0.5 else "lemah"
    return Confirmation("zones", True, round(score, 3), f"{z.kind} {state} ({power})",
                        {"zone": z.zid, "proximal": z.proximal, "distal": z.distal, "kind": z.kind})


# ---------------------------------------------------------------- 4. liquidity


def liquidity(mk: Market, i: int, side: str) -> Confirmation:
    sw = mk.sweeps[i][side]
    against = mk.sweeps[i][_opp(side)]
    pool = "SSL" if side == BUY else "BSL"
    if sw is None:
        msg = "tiada sweep " + pool
        if against is not None and against.idx == i:
            msg += f"; candle ini sweep {against.name} lawan arah"
        return Confirmation("liquidity", False, 0.0, msg)
    c = mk.candles
    # structure shift selepas sweep: close lepas high/low candle sweep, atau BOS/CHOCH sehala
    shift = any((c[k].c > sw.trigger_high) if side == BUY else (c[k].c < sw.trigger_high)
                for k in range(sw.idx + 1, i + 1))
    b = mk.structure[i].brk
    shift = shift or (b is not None and b["side"] == side and not b["false"] and b["idx"] >= sw.idx)
    big = sw.name in ("PDH", "PDL", "EQUAL HIGHS", "EQUAL LOWS") or sw.name.startswith(("HIGH SESI", "LOW SESI"))
    score = 0.5 + 0.3 * shift + 0.2 * big
    detail = f"sweep {sw.name} + rejection" + (" + structure shift" if shift else ", belum ada structure shift")
    return Confirmation("liquidity", True, score, detail,
                        {"sweep": sw.sid, "level": sw.level, "extreme": sw.extreme, "shift": shift})


# ---------------------------------------------------------------- 5. candlestick


def candle_patterns(mk: Market, i: int, side: str) -> list[tuple[str, float]]:
    cfg = mk.cfg
    c, p, a = mk.candles[i], mk.candles[i - 1], mk.atr[i]
    rng = c.h - c.l
    if not a or rng <= 0:
        return []
    body = abs(c.c - c.o)
    upper, lower = c.h - max(c.o, c.c), min(c.o, c.c) - c.l
    pbody = abs(p.c - p.o)
    out = []
    if side == BUY:
        if p.c < p.o and c.c > c.o and c.c >= p.o and c.o <= p.c and body >= pbody:
            out.append(("Bullish Engulfing", 1.0))
        if lower >= cfg.pin_wick * rng and c.c >= c.l + rng * 2 / 3:
            out.append(("Bullish Pin Bar", 1.0))
        if lower >= 2 * body and upper <= max(body, 0.15 * rng) and body >= 0.1 * rng:
            out.append(("Hammer", 0.85))
        if lower >= 0.4 * rng and c.c > c.o and c.c >= c.l + 0.75 * rng:
            out.append(("Strong Bullish Rejection", 0.8))
        if c.c > c.o and body >= cfg.strong_body * rng and rng >= a:
            out.append(("Strong Bullish Candle", 0.7))
    else:
        if p.c > p.o and c.c < c.o and c.c <= p.o and c.o >= p.c and body >= pbody:
            out.append(("Bearish Engulfing", 1.0))
        if upper >= cfg.pin_wick * rng and c.c <= c.h - rng * 2 / 3:
            out.append(("Bearish Pin Bar", 1.0))
        if upper >= 2 * body and lower <= max(body, 0.15 * rng) and body >= 0.1 * rng:
            out.append(("Shooting Star", 0.85))
        if upper >= 0.4 * rng and c.c < c.o and c.c <= c.h - 0.75 * rng:
            out.append(("Strong Bearish Rejection", 0.8))
        if c.c < c.o and body >= cfg.strong_body * rng and rng >= a:
            out.append(("Strong Bearish Candle", 0.7))
    return sorted(out, key=lambda x: -x[1])


def candle(mk: Market, i: int, side: str) -> Confirmation:
    cfg = mk.cfg
    c, a = mk.candles[i], mk.atr[i]
    rng = c.h - c.l
    if not a or rng < cfg.candle_min_range_atr * a:
        return Confirmation("candle", False, 0.0, f"candle lemah/kecil ({rng / a if a else 0:.1f} ATR)")
    if abs(c.c - c.o) <= 0.1 * rng and not candle_patterns(mk, i, side):
        return Confirmation("candle", False, 0.0, "candle doji / tak decisive")
    pats = candle_patterns(mk, i, side)
    if not pats:
        return Confirmation("candle", False, 0.0, "tiada pattern confirmation")
    name, base = pats[0]
    score = base * (1.0 if rng >= a else 0.85)
    power = "kuat" if score >= 0.9 else "sederhana"
    return Confirmation("candle", True, round(score, 3), f"{name} ({power}, {rng / a:.1f} ATR)",
                        {"pattern": name, "all": [x[0] for x in pats]})


def directional(mk: Market, i: int, side: str) -> bool:
    """Trigger asas: candle tutup ke arah side (untuk ujian tanpa modul candle)."""
    c, a = mk.candles[i], mk.atr[i]
    rng = c.h - c.l
    if not a or rng < 0.3 * a:
        return False
    if side == BUY:
        return c.c > c.o and c.c >= c.l + 0.6 * rng
    return c.c < c.o and c.c <= c.h - 0.6 * rng


# ---------------------------------------------------------------- 6. RSI


def rsi_momentum(mk: Market, i: int, side: str) -> Confirmation:
    cfg = mk.cfg
    r, r1 = mk.rsi[i], mk.rsi[i - 1]
    if r is None or r1 is None:
        return Confirmation("rsi", False, 0.0, "RSI belum cukup data")
    buy = side == BUY
    div = _divergence(mk, i, side)
    if div:
        return Confirmation("rsi", True, 1.0, f"RSI {r:.0f}, {'bullish' if buy else 'bearish'} divergence",
                            {"rsi": r, "divergence": True})
    if (r >= cfg.rsi_ob) if buy else (r <= cfg.rsi_os):
        return Confirmation("rsi", False, 0.0, f"RSI {r:.0f} {'overbought' if buy else 'oversold'}, jangan kejar",
                            {"rsi": r})
    rising = r > r1 if buy else r < r1
    if (r <= cfg.rsi_os) if buy else (r >= cfg.rsi_ob):
        return Confirmation("rsi", rising, 0.6 if rising else 0.0,
                            f"RSI {r:.0f} {'oversold' if buy else 'overbought'}" + (", mula berpusing" if rising else ""),
                            {"rsi": r})
    strong = (r >= 50) if buy else (r <= 50)
    if rising and strong:
        return Confirmation("rsi", True, 1.0, f"RSI {r:.0f} momentum {'naik' if buy else 'turun'}", {"rsi": r})
    if rising:
        return Confirmation("rsi", True, 0.5, f"RSI {r:.0f} mula {'naik' if buy else 'turun'}", {"rsi": r})
    return Confirmation("rsi", False, 0.0, f"RSI {r:.0f} momentum lawan arah", {"rsi": r})


def _divergence(mk: Market, i: int, side: str) -> bool:
    cfg = mk.cfg
    n = cfg.swing_n
    swings = mk.swing_lows if side == BUY else mk.swing_highs
    known = [s for s in swings if s[0] + n <= i - 1 and i - s[0] <= cfg.div_lookback]
    if not known:
        return False
    p, price, _ = known[-1]
    rp = mk.rsi[p]
    win = range(max(0, i - 2), i + 1)
    if side == BUY:
        k = min(win, key=lambda j: mk.candles[j].l)
        return rp is not None and mk.rsi[k] is not None and mk.candles[k].l < price and mk.rsi[k] > rp + 2
    k = max(win, key=lambda j: mk.candles[j].h)
    return rp is not None and mk.rsi[k] is not None and mk.candles[k].h > price and mk.rsi[k] < rp - 2


# ---------------------------------------------------------------- 7. ATR (penapis)


def volatility(mk: Market, i: int) -> dict:
    cfg = mk.cfg
    pct = mk.atr_pct[i]
    if pct is None:
        regime = "NORMAL"
    elif pct >= cfg.extreme_vol_pct:
        regime = "EXTREME"
    elif pct >= cfg.high_vol_pct:
        regime = "HIGH"
    elif pct <= cfg.low_vol_pct:
        regime = "LOW"
    else:
        regime = "NORMAL"
    return {"atr": mk.atr[i], "pct": pct, "regime": regime}


# ---------------------------------------------------------------- 8. volume


def volume(mk: Market, i: int, side: str) -> Confirmation:
    """Tick volume broker (bukan volume emas global berpusat). Tiada data -> tidak dinilai."""
    cfg = mk.cfg
    vols = mk.volumes
    if not vols or vols[i] is None:
        return Confirmation("volume", False, 0.0, "tiada data tick volume (broker-dependent)", {"na": True})
    hist = [v for v in vols[max(0, i - cfg.vol_avg) : i] if v]
    if len(hist) < 5:
        return Confirmation("volume", False, 0.0, "volume belum cukup data", {"na": True})
    avg = sum(hist) / len(hist)
    v = vols[i]
    c = mk.candles[i]
    with_side = (c.c > c.o) if side == BUY else (c.c < c.o)
    recent = [x for x in vols[max(0, i - 2) : i + 1] if x]
    momentum = sum(recent) / len(recent) > avg
    if v < cfg.vol_weak * avg:
        return Confirmation("volume", False, 0.0, f"volume lemah ({v / avg:.1f}x purata)")
    if v >= cfg.vol_spike * avg and with_side:
        return Confirmation("volume", True, 1.0, f"volume spike {v / avg:.1f}x purata")
    if momentum and with_side:
        return Confirmation("volume", True, 0.6, f"volume meningkat ({v / avg:.1f}x purata)")
    return Confirmation("volume", False, 0.2, f"volume biasa ({v / avg:.1f}x purata)")
