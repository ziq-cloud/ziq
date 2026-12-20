"""Indikator asas (satu sumber untuk auto_signal dan enjin)."""

from __future__ import annotations

from bisect import bisect_left, insort


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2 / (period + 1)
    prev = sum(values[:period]) / period
    out[period - 1] = prev
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / period, losses / period
    out[period] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (period - 1) + max(d, 0)) / period
        al = (al * (period - 1) + max(-d, 0)) / period
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr(candles, period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(candles)
    if len(candles) <= period:
        return out
    trs = [candles[0].h - candles[0].l]
    for i in range(1, len(candles)):
        p = candles[i - 1].c
        c = candles[i]
        trs.append(max(c.h - c.l, abs(c.h - p), abs(c.l - p)))
    prev = sum(trs[1 : period + 1]) / period
    out[period] = prev
    for i in range(period + 1, len(candles)):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i] = prev
    return out


def rolling_percentile(values: list[float | None], lookback: int) -> list[float | None]:
    """Kedudukan nilai semasa (0-1) berbanding `lookback` nilai sebelumnya, termasuk dirinya."""
    out: list[float | None] = [None] * len(values)
    window: list[float] = []
    hist: list[float] = []
    for i, v in enumerate(values):
        if v is None:
            continue
        hist.append(v)
        insort(window, v)
        if len(hist) > lookback:
            old = hist[-lookback - 1]
            del window[bisect_left(window, old)]
        if len(hist) >= min(lookback, 50):
            out[i] = bisect_left(window, v) / max(1, len(window) - 1)
    return out
