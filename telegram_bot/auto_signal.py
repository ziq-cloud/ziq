"""Auto signal: cari setup confirmation kuat pada chart dan hantar ke group Telegram.

Scan multi-timeframe: M5, M15, H1, H4. Setiap TF entry ikut bias 2 TF lebih besar:
  M5 -> M15 + H1 | M15 -> H1 + H4 | H1 -> H4 + D1 | H4 -> D1 + W1
Strategi: TRENDLINE, SR (support & resistance), RBS/SBR (level flip), DOJI, RBR/DBR (demand),
DBD/RBD (supply), PULLBACK (EMA), BREAKOUT. Bila trend TF kecil (M5/M15) lawan TF besar,
setup jadi SCALPING ikut TF kecil (TP 1R/1.5R/2R, tempoh pendek). Strategi aktif setiap TF: DEFAULT_PLAN / SIGNAL_PLAN.
Semua strategi wajib sehala dengan trend TF bias, candle confirmation kuat (>= 0.6 ATR,
kecuali retest zon), M5/M15 dalam sesi London/NY, dan 2 confluence (trend TF paling besar +
RSI momentum). TP1/TP2/TP3 = 1R/2R/3R. Butiran rules: telegram_bot/README.md.

Env:
  TWELVEDATA_API_KEY        API key Twelve Data (percuma)
  TELEGRAM_BOT_TOKEN        token bot
  TELEGRAM_SIGNAL_CHAT_ID   chat ID group indicator
  ANTHROPIC_API_KEY         (pilihan) Claude tulis ulasan ringkas
  SIGNAL_SYMBOLS            (pilihan) cth "XAU/USD,EUR/USD", default XAU/USD
  SIGNAL_STATE_FILE         (pilihan) fail elak signal berulang
  SIGNAL_MIN_CONFLUENCES    (pilihan) 0-2, default 2
  SIGNAL_PLAN               (pilihan) strategi setiap TF, cth "M5=PULLBACK,DOJI;H1=SR"
  SIGNAL_STRATEGIES         (pilihan) senarai strategi yang sama untuk semua TF
  SIGNAL_SCALPING           (pilihan) 0 = matikan mod scalping
  SIGNAL_RISK_USD           (pilihan) risk setiap trade untuk kira lot, default 100
  SIGNAL_ZONE_PIPS          (pilihan) lebar Entry Zone, default 30
  SIGNAL_TIMEFRAMES         (pilihan) cth "M15,H1", default "M5,M15,H1,H4"
  SIGNAL_ENGINE_MODE        (pilihan) shadow (default) / off. Enjin confirmation baru (engine/) menilai
                            candle yang sama, rekod keputusan + hasil dalam signal_state/history.jsonl,
                            TIDAK hantar ke group.
  SIGNAL_ENGINE_CHAT_ID     (pilihan) chat peribadi/admin untuk preview signal enjin shadow
  SIGNAL_ENGINE_*           (pilihan) setting enjin, lihat engine/config.py

Guna --dry-run untuk cetak signal tanpa hantar.
"""

from __future__ import annotations

import argparse
import html
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine.indicators import atr, ema, rsi  # noqa: E402
from engine.market import market_open  # noqa: E402

OUTPUT_SIZE = 5000
MODEL = "claude-opus-5-5"
DISCLAIMER = "⚠️ Bukan nasihat kewangan. Guna risk management sendiri."
CAPTION_LIMIT = 1024
# Amaran "kecilkan lot" bermula signal searah ke-n yang terbuka. Tiada had bilangan: backtest Dis 2025 -
# Dis 2026 tanpa had +97R, had 2 terbuka +34R.
STACK_WARN_FROM = 3
SESSION_UTC = (7, 20)


def session_hours() -> tuple[int, int]:
    """Jam UTC M5/M15 boleh keluar signal. SIGNAL_SESSIONS=all → sepanjang market buka."""
    return (0, 24) if os.environ.get("SIGNAL_SESSIONS", "").strip().lower() == "all" else SESSION_UTC
COOLDOWN_BARS = 8
MIN_CONFLUENCES = int(os.environ.get("SIGNAL_MIN_CONFLUENCES") or "2")
DAY, WEEK = 1440, 10080
MYT = dt.timezone(dt.timedelta(hours=8))


@dataclass(frozen=True)
class TF:
    minutes: int
    source: str  # interval Twelve Data yang ditarik (TF ini di-resample darinya)
    trend: int  # TF bias utama (EMA50/EMA200)
    higher: int  # TF paling besar (confluence)
    higher_period: int
    session: bool  # hadkan ke sesi London/NY
    max_age: int  # minit: signal lebih lama dari ini tak dihantar
    expire_h: int  # jam: signal terbuka dijejak selama ini


TIMEFRAMES = {
    "M5": TF(5, "5min", 15, 60, 50, True, 12, 8),
    "M15": TF(15, "5min", 60, 240, 50, True, 40, 24),
    "H1": TF(60, "1h", 240, DAY, 50, False, 100, 72),
    "H4": TF(240, "1h", DAY, WEEK, 20, False, 300, 168),
}
TF_NAMES = {5: "M5", 15: "M15", 60: "H1", 240: "H4", DAY: "D1", WEEK: "W1"}
SOURCE_MIN = {"5min": 5, "1h": 60}


@dataclass
class Candle:
    t: dt.datetime
    o: float
    h: float
    l: float
    c: float


@dataclass
class Signal:
    symbol: str
    side: str  # BUY / SELL
    time: str  # masa candle confirmation (UTC, waktu buka)
    entry: float
    sl: float
    tp1: float
    tp2: float
    grade: str
    pattern: str
    confluences: list[str]
    index: int = -1
    tp3: float = 0.0
    atr: float = 0.0
    tf: str = "M15"
    strategy: str = "PULLBACK"
    core: list[str] = field(default_factory=list)
    total: int = 8
    marks: dict = field(default_factory=dict)
    mode: str = "NORMAL"  # NORMAL = ikut trend TF besar; SCALPING = ikut trend TF kecil (lawan TF besar)
    trends: dict = field(default_factory=dict)  # trend setiap TF untuk paparan


# ---------------------------------------------------------------- indikator


# ema / rsi / atr: satu sumber dalam engine/indicators.py (diimport di atas)


def resample(candles: list[Candle], minutes: int) -> list[Candle]:
    """Gabung candle kecil jadi timeframe besar (key = waktu buka bucket)."""
    out: list[Candle] = []
    for c in candles:
        if minutes == WEEK:  # minggu bermula Ahad 00:00 UTC (pasaran buka Ahad malam)
            d = c.t.date() - dt.timedelta(days=(c.t.weekday() + 1) % 7)
            bucket = dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc)
        else:
            epoch = int(c.t.timestamp()) // 60
            bucket = dt.datetime.fromtimestamp((epoch - epoch % minutes) * 60, dt.timezone.utc)
        if out and out[-1].t == bucket:
            b = out[-1]
            b.h, b.l, b.c = max(b.h, c.h), min(b.l, c.l), c.c
        else:
            out.append(Candle(bucket, c.o, c.h, c.l, c.c))
    return out


def _htf_lookup(candles: list[Candle], base_min: int, minutes: int, periods: tuple[int, ...]):
    """Untuk setiap candle, pulangkan (close, ema...) candle HTF terakhir yang SUDAH tutup."""
    htf = resample(candles, minutes)
    closes = [c.c for c in htf]
    emas = [ema(closes, p) for p in periods]
    result: list[tuple | None] = []
    j = -1
    step = dt.timedelta(minutes=base_min)
    for c in candles:
        close_time = c.t + step
        while j + 1 < len(htf) and htf[j + 1].t + dt.timedelta(minutes=minutes) <= close_time:
            j += 1
        if j < 0 or any(e[j] is None for e in emas):
            result.append(None)
        else:
            result.append((closes[j], *(e[j] for e in emas)))
    return result


# ---------------------------------------------------------------- detector

STRATEGIES = {
    "TRENDLINE": "TRENDLINE BOUNCE",
    "SR": "SUPPORT & RESISTANCE",
    "DOJI": "DOJI REVERSAL",
    "RBR": "RALLY BASE RALLY",
    "DBD": "DROP BASE DROP",
    "PULLBACK": "TREND PULLBACK EMA",
    "BREAKOUT": "BREAKOUT",
    "DBR": "DROP BASE RALLY (DEMAND)",
    "RBD": "RALLY BASE DROP (SUPPLY)",
    "RBS": "RESISTANCE JADI SUPPORT (RBS/SBR)",
}
# Strategi zon supply/demand -> arah signal
ZONE_KINDS = {"RBR": "BUY", "DBR": "BUY", "DBD": "SELL", "RBD": "SELL"}
FLIP_LOOKBACK = 30  # candle: breakout level untuk RBS/SBR mesti dalam tempoh ini
SCALP_TFS = {"M5", "M15"}  # TF kecil yang boleh jadi scalping bila lawan trend TF besar
SCALP_R = (1.0, 1.5, 2.0)  # TP1/TP2/TP3 scalping (dalam R)
NORMAL_R = (1.0, 2.0, 3.0)
SCALP_EXPIRE_H = {"M5": 4, "M15": 8}
SCALPING = os.environ.get("SIGNAL_SCALPING", "1") != "0"
# Strategi yang boleh jadi scalping lawan trend (backtest: breakout/SR/trendline rugi bila lawan trend)
SCALP_STRATEGIES = set(os.environ.get("SIGNAL_SCALP_STRATEGIES", "PULLBACK,RBR,DBD,DBR,RBD").upper().split(","))
# Strategi aktif setiap TF (ikut backtest XAUUSD: kombinasi yang jelas rugi dimatikan).
# Tukar dengan env SIGNAL_PLAN, cth "M5=PULLBACK,DOJI;H1=SR,TRENDLINE", atau
# SIGNAL_STRATEGIES untuk guna senarai yang sama di semua TF.
DEFAULT_PLAN = {
    "M5": "PULLBACK,RBR,DBD",
    "M15": "PULLBACK,RBR,DBD",
    # H1: RBS paling baik dalam backtest (Mei-Dis 2026: 41 signal, win 46%, +0.37R lepas spread);
    # PULLBACK H1 rugi (-0.22R) jadi dibuang.
    "H1": "TRENDLINE,RBS,DOJI,BREAKOUT,SR,RBR,DBD,DBR,RBD",
    "H4": "TRENDLINE,RBS,DOJI,BREAKOUT,SR,RBR,DBD,DBR,RBD,PULLBACK",
}


def plan_for(tf: str) -> str:
    if os.environ.get("SIGNAL_STRATEGIES"):
        return os.environ["SIGNAL_STRATEGIES"]
    plan = dict(DEFAULT_PLAN)
    for part in os.environ.get("SIGNAL_PLAN", "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            plan[k.strip().upper()] = v
    return plan.get(tf, "")
PIVOT_N = 3  # swing high/low: tertinggi/terendah dalam 3 candle kiri & kanan
LOOKBACK = 200  # candle untuk cari level S/R dan trendline
ZONE_MAX_AGE = 100  # candle: zon RBR/DBD lebih lama dianggap basi
STRONG_CANDLE_ATR = float(os.environ.get("SIGNAL_STRONG_CANDLE_ATR") or "0.6")


def _pattern(prev: Candle, cur: Candle, side: str) -> str | None:
    body = abs(cur.c - cur.o)
    rng = cur.h - cur.l
    if rng <= 0:
        return None
    if side == "BUY":
        if prev.c < prev.o and cur.c > cur.o and cur.c >= prev.o and cur.o <= prev.c:
            return "Bullish Engulfing"
        lower = min(cur.o, cur.c) - cur.l
        if lower >= 2 * max(body, rng * 0.05) and cur.c >= cur.l + rng * 2 / 3:
            return "Bullish Pin Bar"
    else:
        if prev.c > prev.o and cur.c < cur.o and cur.c <= prev.o and cur.o >= prev.c:
            return "Bearish Engulfing"
        upper = cur.h - max(cur.o, cur.c)
        if upper >= 2 * max(body, rng * 0.05) and cur.c <= cur.h - rng * 2 / 3:
            return "Bearish Pin Bar"
    return None


def is_doji(c: Candle, a: float) -> bool:
    rng = c.h - c.l
    return rng >= 0.5 * a and abs(c.c - c.o) <= 0.1 * rng


def pivots(candles: list[Candle], n: int = PIVOT_N) -> tuple[list[int], list[int]]:
    """Indeks swing high dan swing low. Pivot pada i hanya 'diketahui' selepas candle i+n tutup."""
    highs, lows = [], []
    for i in range(n, len(candles) - n):
        win = candles[i - n : i + n + 1]
        if candles[i].h == max(x.h for x in win):
            highs.append(i)
        if candles[i].l == min(x.l for x in win):
            lows.append(i)
    return highs, lows


def base_zones(candles: list[Candle], atrs: list[float | None]) -> list[dict]:
    """Zon RBR/DBR (demand) dan DBD/RBD (supply).

    leg-in: candle badan >= 0.8 ATR; base: 1-4 candle badan <= 0.5 ATR (julat base <= 1.2 ATR);
    leg-out: candle badan >= 1.0 ATR yang tutup melepasi base, arah sama dengan leg-in.
    Zon = base: proximal = badan tertinggi/terendah base, distal = low/high base.
    """
    zones = []
    for k in range(6, len(candles)):
        a = atrs[k]
        if not a:
            continue
        out = candles[k]
        ob = out.c - out.o
        if abs(ob) < a:
            continue
        for nb in range(1, 5):
            base = candles[k - nb : k]
            leg = candles[k - nb - 1]
            lb = leg.c - leg.o
            if any(abs(x.c - x.o) > 0.5 * a for x in base):
                break
            hi, lo = max(x.h for x in base), min(x.l for x in base)
            if hi - lo > 1.2 * a or abs(lb) < 0.8 * a:
                continue
            if ob > 0 and out.c > hi:  # leg-out naik: demand (RBR continuation / DBR reversal)
                zones.append({"kind": "RBR" if lb > 0 else "DBR", "side": "BUY", "k": k, "distal": lo,
                              "proximal": max(max(x.o, x.c) for x in base)})
                break
            if ob < 0 and out.c < lo:  # leg-out turun: supply (DBD continuation / RBD reversal)
                zones.append({"kind": "DBD" if lb < 0 else "RBD", "side": "SELL", "k": k, "distal": hi,
                              "proximal": min(min(x.o, x.c) for x in base)})
                break
    return zones


class Detector:
    def __init__(self, candles: list[Candle], tf: str = "M15", strategies: str | list[str] | None = None):
        self.c = candles
        self.tf = tf
        cfg = self.cfg = TIMEFRAMES[tf]
        if strategies is None:
            strategies = plan_for(tf)
        if isinstance(strategies, str):
            strategies = [x.strip().upper() for x in strategies.split(",") if x.strip()]
        self.strategies = strategies
        closes = [x.c for x in candles]
        self.e20 = ema(closes, 20)
        self.e50 = ema(closes, 50)
        self.rsi = rsi(closes)
        self.atr = atr(candles)
        self.h1 = _htf_lookup(candles, cfg.minutes, cfg.trend, (50, 200))
        self.h4 = _htf_lookup(candles, cfg.minutes, cfg.higher, (cfg.higher_period,))
        self.trend_label = f"Trend {TF_NAMES[cfg.trend]} sehala"
        self.higher_label = f"Trend {TF_NAMES[cfg.higher]} sehala"
        self.ph, self.pl = pivots(candles)
        self.zones = base_zones(candles, self.atr) if set(ZONE_KINDS) & set(strategies) else []

    # ---------------- bantuan

    def bias(self, i: int) -> str | None:
        t = self.h1[i]
        if t is None:
            return None
        tc, t50, t200 = t
        if tc > t50 > t200:
            return "BUY"
        if tc < t50 < t200:
            return "SELL"
        return None

    def local_trend(self, i: int) -> str | None:
        """Trend TF entry sendiri: close & EMA20 vs EMA50."""
        e20, e50, c = self.e20[i], self.e50[i], self.c[i].c
        if e20 is None or e50 is None:
            return None
        if c > e50 and e20 > e50:
            return "BUY"
        if c < e50 and e20 < e50:
            return "SELL"
        return None

    def optional(self, i: int, side: str) -> list[str]:
        r, r1, h4 = self.rsi[i], self.rsi[i - 1], self.h4[i]
        hits = []
        if h4 is not None and ((h4[0] > h4[1]) if side == "BUY" else (h4[0] < h4[1])):
            hits.append(self.higher_label)
        if r is not None and r1 is not None:
            if (40 <= r <= 70 and r > r1) if side == "BUY" else (30 <= r <= 60 and r < r1):
                hits.append("RSI momentum " + ("naik" if side == "BUY" else "turun"))
        return hits

    def _known(self, idx: list[int], i: int) -> list[int]:
        """Pivot yang dah disahkan pada candle i (tiada lookahead)."""
        lo = i - LOOKBACK
        return [p for p in idx if lo <= p <= i - PIVOT_N]

    def levels(self, i: int, side: str) -> list[tuple[float, int]]:
        """Level S/R (harga, bilangan sentuhan >= 2) dari kluster swing high + low."""
        a = self.atr[i]
        pts = sorted([self.c[p].h for p in self._known(self.ph, i)] + [self.c[p].l for p in self._known(self.pl, i)])
        out, cluster = [], []
        for x in pts:
            if cluster and x - cluster[0] > 0.3 * a:
                if len(cluster) >= 2:
                    out.append((sum(cluster) / len(cluster), len(cluster)))
                cluster = []
            cluster.append(x)
        if len(cluster) >= 2:
            out.append((sum(cluster) / len(cluster), len(cluster)))
        return out

    def touch_level(self, i: int, side: str) -> tuple[float, int] | None:
        c, a = self.c[i], self.atr[i]
        best = None
        for lvl, n in self.levels(i, side):
            if side == "BUY" and c.l <= lvl + 0.15 * a and c.c > lvl:
                hit = (lvl, n)
            elif side == "SELL" and c.h >= lvl - 0.15 * a and c.c < lvl:
                hit = (lvl, n)
            else:
                continue
            if best is None or hit[1] > best[1]:
                best = hit
        return best

    def trendline(self, i: int, side: str) -> tuple[float, tuple] | None:
        """Garis dari 2 swing terakhir (naik untuk BUY, turun untuk SELL) yang belum dipecahkan."""
        idx = self._known(self.pl if side == "BUY" else self.ph, i)
        if len(idx) < 2:
            return None
        p1, p2 = idx[-2], idx[-1]
        price = (lambda k: self.c[k].l) if side == "BUY" else (lambda k: self.c[k].h)
        y1, y2 = price(p1), price(p2)
        if p2 - p1 < 5 or (y2 <= y1 if side == "BUY" else y2 >= y1):
            return None
        m = (y2 - y1) / (p2 - p1)
        a = self.atr[i]
        for k in range(p2 + 1, i):
            line = y2 + m * (k - p2)
            if (self.c[k].c < line - 0.1 * a) if side == "BUY" else (self.c[k].c > line + 0.1 * a):
                return None
        return y2 + m * (i - p2), (p1, y1, p2, y2)

    # ---------------- strategi

    def _tl(self, i, side):
        c, a = self.c[i], self.atr[i]
        tl = self.trendline(i, side)
        if not tl:
            return None
        line, pts = tl
        touch = c.l <= line + 0.15 * a and c.c > line if side == "BUY" else c.h >= line - 0.15 * a and c.c < line
        pat = _pattern(self.c[i - 1], c, side)
        if not (touch and pat):
            return None
        sl = min(c.l, line) - 0.3 * a if side == "BUY" else max(c.h, line) + 0.3 * a
        label = "Sentuhan ke-3 trendline " + ("naik" if side == "BUY" else "turun")
        return pat, [label, pat], sl, {"line": pts}

    def _sr(self, i, side):
        c, a = self.c[i], self.atr[i]
        hit = self.touch_level(i, side)
        pat = _pattern(self.c[i - 1], c, side)
        if not (hit and pat):
            return None
        lvl, n = hit
        sl = min(c.l, lvl) - 0.3 * a if side == "BUY" else max(c.h, lvl) + 0.3 * a
        word = "support" if side == "BUY" else "resistance"
        return pat, [f"Reject {word} (disentuh {n}x)", pat], sl, {"level": lvl}

    def _doji(self, i, side):
        c, d, a = self.c[i], self.c[i - 1], self.atr[i]
        if not is_doji(d, a):
            return None
        if side == "BUY" and not (c.c > d.h and c.c > c.o):
            return None
        if side == "SELL" and not (c.c < d.l and c.c < c.o):
            return None
        where = None
        hit = self.touch_level(i - 1, side)
        if hit:
            where, marks = ("support" if side == "BUY" else "resistance"), {"level": hit[0]}
        else:
            tl = self.trendline(i - 1, side)
            if tl and (d.l <= tl[0] + 0.15 * a if side == "BUY" else d.h >= tl[0] - 0.15 * a):
                where, marks = "trendline", {"line": tl[1]}
        if not where:
            return None
        sl = d.l - 0.3 * a if side == "BUY" else d.h + 0.3 * a
        conf = "Candle break high doji" if side == "BUY" else "Candle break low doji"
        return "Doji + confirmation", [f"Doji di {where}", conf], sl, marks

    @staticmethod
    def _zone_reject(c: Candle, side: str, prox: float, dist: float, a: float) -> bool:
        if side == "BUY":
            return c.l <= prox and c.c > c.o and c.c > (prox + dist) / 2 and c.l > dist - 0.1 * a
        return c.h >= prox and c.c < c.o and c.c < (prox + dist) / 2 and c.h < dist + 0.1 * a

    def _flip(self, i, side):
        """RBS (resistance jadi support) / SBR: level dipecahkan, kemudian retest + reject."""
        c, a = self.c[i], self.atr[i]
        pat = _pattern(self.c[i - 1], c, side)
        if not pat:
            return None
        for lvl, n in sorted(self.levels(i, side), key=lambda x: -x[1]):
            if side == "BUY" and not (c.l <= lvl + 0.15 * a and c.c > lvl):
                continue
            if side == "SELL" and not (c.h >= lvl - 0.15 * a and c.c < lvl):
                continue
            for j in range(i - 2, max(1, i - FLIP_LOOKBACK) - 1, -1):
                p, b = self.c[j - 1], self.c[j]
                broke = (p.c <= lvl < b.c) if side == "BUY" else (b.c < lvl <= p.c)
                if not broke:
                    continue
                held = all((x.c > lvl) if side == "BUY" else (x.c < lvl) for x in self.c[j + 1 : i])
                if held:
                    sl = min(c.l, lvl) - 0.3 * a if side == "BUY" else max(c.h, lvl) + 0.3 * a
                    word = "Resistance jadi Support" if side == "BUY" else "Support jadi Resistance"
                    return pat, [f"{word} (disentuh {n}x)", "Retest level selepas breakout", pat], sl, {"level": lvl}
                break
        return None

    def _zone(self, i, side, kind=None):
        c, a = self.c[i], self.atr[i]
        for z in reversed(self.zones):
            if kind and z["kind"] != kind:
                continue
            if z["side"] != side or not (i - ZONE_MAX_AGE <= z["k"] <= i - 3):
                continue
            prox, dist = z["proximal"], z["distal"]
            between = self.c[z["k"] + 1 : i]
            if any((x.c < dist) if side == "BUY" else (x.c > dist) for x in between):
                continue  # zon dah dipecahkan
            # Satu signal sahaja setiap zon: langkau kalau candle sebelum ini dah reject dari zon
            if any(self._zone_reject(x, side, prox, dist, self.atr[z["k"] + 1 + j] or a)
                   for j, x in enumerate(between) if z["k"] + 1 + j >= z["k"] + 3):
                continue
            if self._zone_reject(c, side, prox, dist, a):
                word = "demand" if side == "BUY" else "supply"
                sl = dist - 0.3 * a if side == "BUY" else dist + 0.3 * a
                return (f"Retest zon {word}", [f"Zon {word} {z['kind']} belum dipecahkan",
                        "Candle reject dari zon"], sl, {"zone": (min(prox, dist), max(prox, dist))})
        return None

    def _breakout(self, i, side):
        c, prev, a = self.c[i], self.c[i - 1], self.atr[i]
        rng = c.h - c.l
        if rng <= 0 or abs(c.c - c.o) < 0.6 * rng or ((c.c <= c.o) if side == "BUY" else (c.c >= c.o)):
            return None
        word = "resistance" if side == "BUY" else "support"
        crossed = [(lv, n) for lv, n in self.levels(i - 1, side)
                   if ((prev.c <= lv < c.c) if side == "BUY" else (c.c < lv <= prev.c))]
        if crossed:
            level, n = max(crossed, key=lambda x: x[1])
            label = f"Breakout {word} (disentuh {n}x)"
        else:
            win = self.c[i - 20 : i]
            hi, lo = max(x.h for x in win), min(x.l for x in win)
            if hi - lo > 4 * a:
                return None
            if side == "BUY" and c.c > hi >= prev.c:
                level = hi
            elif side == "SELL" and c.c < lo <= prev.c:
                level = lo
            else:
                return None
            label = "Breakout range 20 candle"
        if abs(c.c - level) > 1.0 * a:  # jangan kejar breakout yang dah jauh
            return None
        sl = c.l - 0.3 * a if side == "BUY" else c.h + 0.3 * a
        return "Candle breakout", [label, "Candle breakout kuat (badan ≥ 60%)"], sl, {"level": level}

    def _pullback(self, i, side):
        c, a = self.c[i], self.atr[i]
        e20, e50 = self.e20[i], self.e50[i]
        if e20 is None or e50 is None:
            return None
        win = self.c[i - 6 : i + 1]
        prior3 = self.c[i - 3 : i]
        if side == "BUY":
            ok = e20 > e50 and min(x.l for x in win) <= e20 and min(x.c for x in win) >= e50 - 0.5 * a and c.c > e20
            ok = ok and c.c > max(x.h for x in prior3)
            sl = min(x.l for x in win) - 0.2 * a
        else:
            ok = e20 < e50 and max(x.h for x in win) >= e20 and max(x.c for x in win) <= e50 + 0.5 * a and c.c < e20
            ok = ok and c.c < min(x.l for x in prior3)
            sl = max(x.h for x in win) + 0.2 * a
        pat = _pattern(self.c[i - 1], c, side)
        if not (ok and pat):
            return None
        brk = "Break high 3 candle" if side == "BUY" else "Break low 3 candle"
        return pat, [f"Trend {self.tf} sehala", "Pullback ke EMA20", pat, brk], sl, {}

    # ---------------- utama

    def check(self, i: int, symbol: str = "") -> Signal | None:
        sigs = self.check_all(i, symbol)
        return sigs[0] if sigs else None

    def check_all(self, i: int, symbol: str = "") -> list[Signal]:
        c = self.c
        if i < 8 or i >= len(c):
            return []
        cur, a = c[i], self.atr[i]
        if not a or self.rsi[i] is None:
            return []
        start, end = session_hours()
        if self.cfg.session and not (start <= cur.t.hour < end):
            return []
        strong = cur.h - cur.l >= STRONG_CANDLE_ATR * a  # candle confirmation mesti kuat (kecuali retest zon)
        bias = self.bias(i)
        if not bias:
            return []
        local = self.local_trend(i)
        scalp = local is not None and local != bias
        if scalp and not (SCALPING and self.tf in SCALP_TFS):
            return []
        side = local if scalp else bias
        funcs = {"TRENDLINE": self._tl, "SR": self._sr, "DOJI": self._doji, "RBS": self._flip,
                 "PULLBACK": self._pullback, "BREAKOUT": self._breakout}
        for kind in ZONE_KINDS:
            funcs[kind] = lambda i, s, k=kind: self._zone(i, s, k)
        out = []
        for name in self.strategies:
            if name in ZONE_KINDS and ZONE_KINDS[name] != side:
                continue
            if not strong and name not in ZONE_KINDS:
                continue
            if scalp and name not in SCALP_STRATEGIES:
                continue
            res = funcs[name](i, side)
            if not res:
                continue
            pattern, core, sl, marks = res
            opt = self.optional(i, side)
            if scalp:  # lawan trend TF besar: cuma RSI momentum boleh sehala
                opt = [x for x in opt if x.startswith("RSI")]
                need, n_opt = min(MIN_CONFLUENCES, 1), 1
                core = [f"Trend {self.tf} {side} (scalping lawan {TF_NAMES[self.cfg.trend]})"] + core
            else:
                need, n_opt = min(MIN_CONFLUENCES, 2), 2
                core = [self.trend_label] + core
            if len(opt) < need:
                continue
            entry = cur.c
            risk = abs(entry - sl)
            if not (0.5 * a <= risk <= 3 * a):
                continue
            sign = 1 if side == "BUY" else -1
            r1, r2, r3 = SCALP_R if scalp else NORMAL_R
            out.append(Signal(
                symbol=symbol, side=side, time=cur.t.strftime("%Y-%m-%d %H:%M"), entry=entry, sl=sl,
                tp1=entry + sign * r1 * risk, tp2=entry + sign * r2 * risk,
                grade="A+" if len(opt) == n_opt else "A", pattern=pattern, confluences=opt, index=i,
                tp3=entry + sign * r3 * risk, atr=a, tf=self.tf, strategy=name, core=core,
                total=len(core) + n_opt, marks=marks, mode="SCALPING" if scalp else "NORMAL",
            ))
        return out


def scan(candles: list[Candle], symbol: str = "", tf: str = "M15", strategies=None) -> list[Signal]:
    """Imbas semua candle (untuk backtest) dengan cooldown per strategi + arah."""
    det = Detector(candles, tf, strategies)
    out: list[Signal] = []
    last: dict[tuple, int] = {}
    for i in range(len(candles)):
        for s in det.check_all(i, symbol):
            key = (s.strategy, s.side)
            if i - last.get(key, -10**9) > COOLDOWN_BARS:
                out.append(s)
                last[key] = i
    return out


# ---------------------------------------------------------------- data


def parse_candles(payload: dict) -> list[Candle]:
    if payload.get("status") != "ok":
        raise RuntimeError(f"Twelve Data error: {payload.get('message', payload)}")
    rows = []
    for v in payload["values"]:
        t = dt.datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        rows.append(Candle(t, float(v["open"]), float(v["high"]), float(v["low"]), float(v["close"])))
    rows.sort(key=lambda x: x.t)
    return rows


def fetch_candles(symbol: str, interval: str = "15min", size: int = OUTPUT_SIZE) -> list[Candle]:
    params = {"symbol": symbol, "interval": interval, "outputsize": size, "timezone": "UTC"}
    key = os.environ.get("TWELVEDATA_API_KEY")
    if key:
        params["apikey"] = key
    url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as resp:
        return parse_candles(json.loads(resp.read()))


FRESH_RETRY_S = 8  # jarak cubaan semula bila candle yang baru tutup belum muncul di Twelve Data
FRESH_RETRIES = 2
FRESH_EXTRA_PER_DAY = 100  # had request tambahan sehari (kuota percuma 800)


def fetch_fresh(fetch, minutes: int, now: dt.datetime, state: dict) -> list[Candle]:
    """Ambil candle; kalau candle yang baru tutup belum diterbitkan, cuba semula beberapa saat kemudian.

    Masih tiada selepas itu: pulangkan data yang ada (imbasan seterusnya semak 2 candle terakhir)."""
    step = minutes * 60
    want = dt.datetime.fromtimestamp(now.timestamp() // step * step - step, dt.timezone.utc)
    rows = fetch()
    for _ in range(FRESH_RETRIES):
        if not rows or rows[-1].t >= want or not market_open(want):
            break
        day, used = state.get("extra_fetch") or ["", 0]
        used = used if day == f"{now:%Y-%m-%d}" else 0
        if used >= FRESH_EXTRA_PER_DAY:
            break
        state["extra_fetch"] = [f"{now:%Y-%m-%d}", used + 1]
        time.sleep(FRESH_RETRY_S)
        rows = fetch()
    return rows


def cached_h1(path: Path, symbol: str, now: dt.datetime) -> list[Candle]:
    """Candle H1 dengan cache: request baru hanya bila candle H1 terakhir yang tutup belum ada (~1x sejam)."""
    want = now.replace(minute=0, second=0, microsecond=0) - dt.timedelta(hours=1)
    try:
        saved = json.loads(path.read_text())
        rows = [Candle(dt.datetime.fromisoformat(t), o, h, lo, c) for t, o, h, lo, c in saved[symbol]]
        if rows[-1].t >= want:
            return rows
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        saved = {}
    # hanya candle yang dah tutup disimpan: candle separuh siap tak boleh dianggap muktamad
    rows = closed_only(fetch_candles(symbol, "1h"), now, 60)
    saved[symbol] = [[c.t.isoformat(), c.o, c.h, c.l, c.c] for c in rows]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved))
    except OSError as exc:
        print(f"Amaran: cache H1 gagal disimpan: {exc}", file=sys.stderr)
    return rows


def closed_only(candles: list[Candle], now: dt.datetime, minutes: int = 15) -> list[Candle]:
    step = dt.timedelta(minutes=minutes)
    return [c for c in candles if c.t + step <= now]


def expire_hours(s: Signal) -> int:
    if s.mode == "SCALPING":
        return SCALP_EXPIRE_H.get(s.tf, TIMEFRAMES[s.tf].expire_h)
    return TIMEFRAMES[s.tf].expire_h


def candle_trend(candles: list[Candle]) -> str | None:
    """Trend candle terakhir: close & EMA20 vs EMA50."""
    closes = [c.c for c in candles]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    if not closes or e50[-1] is None:
        return None
    if closes[-1] > e50[-1] and e20[-1] > e50[-1]:
        return "BUY"
    if closes[-1] < e50[-1] and e20[-1] < e50[-1]:
        return "SELL"
    return None


def trend_map(data: dict[str, list[Candle]], now: dt.datetime) -> dict[str, str | None]:
    """Trend M5..D1 dari data yang ada (untuk paparan dalam signal)."""
    out: dict[str, str | None] = {}
    plan = [("M5", "5min", 5), ("M15", "5min", 15), ("H1", "1h", 60), ("H4", "1h", 240), ("D1", "1h", DAY)]
    for name, src, m in plan:
        if src in data:
            base = data[src]
            cs = base if m == SOURCE_MIN[src] else resample(base, m)
            out[name] = candle_trend(closed_only(cs, now, m))
    return out


def tf_candles(source: list[Candle], source_min: int, tf: str) -> list[Candle]:
    m = TIMEFRAMES[tf].minutes
    return source if m == source_min else resample(source, m)


def fresh_signals(candles: list[Candle], symbol: str, now: dt.datetime, sent: set[str], tf: str = "M15") -> list[Signal]:
    """Semak 2 candle tutup terakhir; pulangkan signal yang masih segar dan belum dihantar."""
    cfg = TIMEFRAMES[tf]
    candles = closed_only(candles, now, cfg.minutes)
    det = Detector(candles, tf)
    out = []
    for i in range(max(0, len(candles) - 2), len(candles)):
        if not market_open(candles[i].t):  # candle palsu masa market tutup (hujung minggu, cuti)
            continue
        s = det.check(i, symbol)
        if not s:
            continue
        close_t = candles[i].t + dt.timedelta(minutes=cfg.minutes)
        if now - close_t > dt.timedelta(minutes=cfg.max_age):
            continue
        if signal_key(s) in sent:
            continue
        out.append(s)
    return out


def signal_key(s: Signal) -> str:
    return f"{s.symbol}|{s.tf}|{s.side}|{s.time}"


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {"sent": []}


def save_state(path: Path, state: dict) -> None:
    state["sent"] = state.get("sent", [])[-200:]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1))


# ---------------------------------------------------------------- output


def _decimals(symbol: str) -> int:
    s = symbol.upper()
    if "XAU" in s:
        return 2
    if "JPY" in s:
        return 3
    return 5


BRAND = os.environ.get("SIGNAL_BRAND", "ZIQFX AI SIGNAL")
HARI = ["ISNIN", "SELASA", "RABU", "KHAMIS", "JUMAAT", "SABTU", "AHAD"]
BULAN = ["JANUARI", "FEBRUARI", "MAC", "APRIL", "MEI", "JUN", "JULAI", "OGOS",
         "SEPTEMBER", "OKTOBER", "NOVEMBER", "DISEMBER"]


def pip_size(symbol: str) -> float:
    s = symbol.upper()
    if "XAU" in s:
        return 0.1
    if "JPY" in s:
        return 0.01
    return 0.0001


def pips(symbol: str, diff: float) -> int:
    return round(diff / pip_size(symbol))


ZONE_PIPS = float(os.environ.get("SIGNAL_ZONE_PIPS", "30"))
RISK_USD = float(os.environ.get("SIGNAL_RISK_USD", "100"))


def pip_value_per_lot(symbol: str) -> float:
    """Nilai USD 1 pip untuk 1 lot standard (gold: 100 oz x 0.10 = $10)."""
    s = symbol.upper()
    if "XAU" in s:
        return 10.0
    if s.endswith("USD"):
        return 10.0
    return 10.0  # anggaran untuk pair bukan-USD quote


def lot_size(symbol: str, sl_pips: float, risk_usd: float = None) -> float:
    """Lot supaya kena SL = rugi risk_usd. Dibundarkan ke bawah (0.01), minimum 0.01."""
    import math

    risk = RISK_USD if risk_usd is None else risk_usd
    if sl_pips <= 0:
        return 0.01
    return max(0.01, math.floor(risk / (sl_pips * pip_value_per_lot(symbol)) * 100) / 100)


def signal_myt(s: Signal) -> dt.datetime:
    """Masa candle confirmation TUTUP, dalam MYT."""
    return dt.datetime.strptime(s.time, "%Y-%m-%d %H:%M") + dt.timedelta(minutes=TIMEFRAMES[s.tf].minutes, hours=8)


def passed(s: Signal) -> int:
    return len(s.core) + len(s.confluences)


def format_message(s: Signal, comment: str = "", number: int = 1, nth_open: int = 1) -> str:
    """Mesej signal gaya channel Telegram (HTML parse_mode). nth_open: signal searah ke berapa yang terbuka."""
    d = _decimals(s.symbol)
    sym = s.symbol.replace("/", "")
    e = html.escape
    buy = s.side == "BUY"
    myt = signal_myt(s)
    risk = abs(s.entry - s.sl)
    zone = pip_size(s.symbol) * ZONE_PIPS / 2
    rp = pips(s.symbol, risk)
    sign = 1 if buy else -1
    tp_pips = [pips(s.symbol, sign * (t - s.entry)) for t in (s.tp1, s.tp2, s.tp3)]
    lo, hi = s.entry - zone, s.entry + zone
    scalp = s.mode == "SCALPING"
    lines = [
        f"🤖🔥 <b>{e(BRAND)} KE-{number} ({BULAN[myt.month - 1][:3]} {myt.year})</b> 🤖",
        "",
        f"📅 <b>{myt:%d/%m/%Y} | {HARI[myt.weekday()]}</b> 📡",
        f"⏰ {myt:%H:%M} MYT | ⏱ TF {s.tf}",
        "",
        f"📊 <b>{sym} — {s.side}{' SCALP ⚡' if scalp else ''} {'🟢' if buy else '🔴'}</b>",
        "",
        f"💹 Market Price: {s.entry:.{d}f}",
        f"🎯 Entry Zone: {lo:.{d}f} – {hi:.{d}f}",
        "",
        "💰 <b>TAKE PROFIT</b>",
        f"🥇 TP1: +{tp_pips[0]} PIPS ({s.tp1:.{d}f})",
        f"🥈 TP2: +{tp_pips[1]} PIPS ({s.tp2:.{d}f})",
        f"🥉 TP3: +{tp_pips[2]} PIPS ({s.tp3:.{d}f})",
        "🏁 TP4: OPEN (biar lari, SL ikut harga)",
        f"🛑 STOP LOSS: -{rp} PIPS ({s.sl:.{d}f})",
        f"💼 Lot (risk ${RISK_USD:g}): {lot_size(s.symbol, rp):.2f}",
        *([f"⚠️ <b>Signal {s.side} ke-{nth_open} yang masih terbuka. Kecilkan lot.</b>"]
          if nth_open >= STACK_WARN_FROM else []),
        "",
        "🤖 <b>AI ANALYTICS</b>",
        f"✅ Setup Confirmation: {passed(s)}/{s.total} lulus",
        f"🔥 Strategy: {STRATEGIES.get(s.strategy, s.strategy)} ({s.tf})"
        + (" | ⚡ SCALPING" if scalp else ""),
        f"🕯 Pattern: {e(s.pattern)}",
    ]
    if s.trends:
        icon = {"BUY": "🟢", "SELL": "🔴", None: "⚪"}
        lines += ["📈 Trend: " + " | ".join(f"{k} {icon[v]}" for k, v in s.trends.items())]
    else:
        lines += [f"📈 Trend: {trend_text(s)} sehala"]
    lines += [f"✅ {e(x)}" for x in s.core + s.confluences if x != s.pattern and not x.startswith("Trend ")]
    if comment:
        lines += [f"🧠 {e(comment.strip()[:300])}"]
    lines += [
        "",
        "💡 <b>AI TRADE REMINDER</b>",
        "✔️ Ikut Entry Zone. Jangan FOMO.",
    ]
    if scalp:
        lines += [f"⚡ Scalping lawan trend {TF_NAMES[TIMEFRAMES[s.tf].trend]}: ambil untung cepat, lot kecil."]
    lines += [
        "✔️ TP1 kena → alih SL ke entry (BE). TP3 kena → SL ke TP2, TP4 open.",
        "✔️ Jaga lot size &amp; risk management.",
        "",
        "⚠️ <b>RISK DISCLAIMER</b>",
        "Signal AI ialah panduan teknikal, bukan jaminan untung. Spread dan execution boleh beri kesan pada keputusan.",
        "",
        f"#{sym} #GOLD #ZIQFX #AISIGNAL",
    ]
    return "\n".join(lines)


def trend_text(s: Signal) -> str:
    cfg = TIMEFRAMES[s.tf]
    names = [TF_NAMES[cfg.higher]] if any(TF_NAMES[cfg.higher] in c for c in s.confluences) else []
    return " + ".join(names + [TF_NAMES[cfg.trend], s.tf])


def visible_len(text: str) -> int:
    import re

    return len(html.unescape(re.sub(r"<[^>]+>", "", text)))


# ---------------------------------------------------------------- jejak TP/SL


def open_record(s: Signal, message_id: int | None, number: int = 0) -> dict:
    cfg = TIMEFRAMES[s.tf]
    opened = dt.datetime.strptime(s.time, "%Y-%m-%d %H:%M")
    # Jejak guna candle M5: mula selepas candle signal tutup
    checked = opened + dt.timedelta(minutes=cfg.minutes - 1)
    return {
        "key": signal_key(s), "symbol": s.symbol, "tf": s.tf, "side": s.side, "entry": s.entry, "sl": s.sl,
        "tp1": s.tp1, "tp2": s.tp2, "tp3": s.tp3 or s.entry + 3 * (s.tp1 - s.entry),
        "msg_id": message_id, "number": number, "time": s.time, "stage": 0,
        "checked": checked.strftime("%Y-%m-%d %H:%M"), "expire_h": expire_hours(s), "mode": s.mode,
    }


def track(rec: dict, candles: list[Candle], now: dt.datetime) -> list[tuple[str, float]]:
    """Gerakkan signal terbuka ikut candle baru. Pulangkan event [(jenis, harga)] dan kemas kini rec.

    stage 0: SL asal. TP1 kena -> stage 1 (SL di entry). TP2 kena -> stage 2 (SL di TP1).
    TP3 kena -> stage 3 (SL di TP2), baki = TP4 open sampai kena SL atau tamat tempoh.
    Jenis event: TP1, TP2, TP3, SL, BE, LOCK, LOCK2, EXPIRE. rec["closed"] = True bila tamat.
    Dalam satu candle, stop diperiksa dulu (andaian paling teruk).
    """
    fmt = "%Y-%m-%d %H:%M"
    checked = dt.datetime.strptime(rec["checked"], fmt).replace(tzinfo=dt.timezone.utc)
    opened = dt.datetime.strptime(rec["time"], fmt).replace(tzinfo=dt.timezone.utc)
    buy = rec["side"] == "BUY"
    stops = [("SL", rec["sl"]), ("BE", rec["entry"]), ("LOCK", rec["tp1"]), ("LOCK2", rec["tp2"])]
    targets = [("TP1", rec["tp1"]), ("TP2", rec["tp2"]), ("TP3", rec["tp3"])]
    events: list[tuple[str, float]] = []
    for c in candles:
        if c.t <= checked:
            continue
        rec["checked"] = c.t.strftime(fmt)
        name, stop = stops[rec["stage"]]
        if (c.l <= stop) if buy else (c.h >= stop):
            events.append((name, stop))
            rec["closed"] = True
            return events
        while rec["stage"] < 3:
            name, tgt = targets[rec["stage"]]
            if not ((c.h >= tgt) if buy else (c.l <= tgt)):
                break
            events.append((name, tgt))
            rec["stage"] += 1
    if candles and now - opened > dt.timedelta(hours=rec.get("expire_h", 24)):
        events.append(("EXPIRE", candles[-1].c))
        rec["closed"] = True
    return events


def format_update(rec: dict, kind: str, price: float, when: dt.datetime | None = None) -> str:
    """Mesej alert TP/SL gaya channel (HTML), dihantar sebagai reply pada signal asal."""
    sym = rec["symbol"].replace("/", "")
    buy = rec["side"] == "BUY"
    p = pips(rec["symbol"], (1 if buy else -1) * (price - rec["entry"]))
    d = _decimals(rec["symbol"])
    myt = (when or dt.datetime.now(dt.timezone.utc)).astimezone(MYT)
    n = rec.get("number")
    name = f"SIGNAL KE-{n}" if n else "SIGNAL"
    scalp = " SCALP ⚡" if rec.get("mode") == "SCALPING" else ""
    at = f"(@{price:.{d}f})"
    hours = rec.get("expire_h", 24)
    runner = rec.get("stage", 0) >= 3
    head, note = {
        "TP1": (f"🎯 {name} HIT TP1 +{p} PIPS {at}", "💡 Alih SL ke entry (BE)."),
        "TP2": (f"🎯🔥 {name} HIT TP2 +{p} PIPS {at}", "💡 SL dianjak ke TP1, biar run ke TP3."),
        "TP3": (f"🚀 {name} HIT TP3 +{p} PIPS {at}", "🏁 SL dianjak ke TP2. TP4 OPEN, biar baki lari."),
        "SL": (f"🛑 {name} HIT STOP LOSS {p} PIPS {at}", "Signal ditutup. Ikut risk management, tunggu setup seterusnya."),
        "BE": (f"🔒 {name} TUTUP BREAKEVEN {at}", "Harga kembali ke entry. TP1 dah lock."),
        "LOCK": (f"🔒 {name} TUTUP DI TP1 +{p} PIPS {at}", "TP2 dah lock. Signal selesai."),
        "LOCK2": (f"🏁 {name} TP4 DITUTUP +{p} PIPS {at}", "SL di TP2 kena. TP1-TP3 dah lock. Tahniah!"),
    }.get(kind, (
        f"🏁 {name} TP4 DITUTUP {p:+d} PIPS {at}" if runner else f"⏹ {name} TAMAT, TUTUP {p:+d} PIPS {at}",
        f"Tempoh jejak {hours} jam tamat. Signal selesai.",
    ))
    lines = [
        f"🤖🔥 <b>{html.escape(BRAND)} ALERT</b>",
        "",
        f"📅 {myt:%d/%m/%Y}",
        f"📡 {name}" + (f" | TF {rec['tf']}" if rec.get("tf") else ""),
        f"📊 {sym} — {rec['side']}{scalp} {'🟢' if buy else '🔴'}",
        "",
        f"<b>{html.escape(head)}</b>",
        note,
        "",
        f"#ZIQFX #{sym} #GOLD",
    ]
    return "\n".join(lines)


def claude_comment(s: Signal) -> str:
    """Ulasan 1-2 ayat dari Claude. Gagal senyap (signal tetap dihantar)."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return ""
    try:
        import anthropic

        client = anthropic.Anthropic(timeout=120)
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=(
                "Kau analis forex. Tulis SATU ayat ringkas (maks 25 patah perkataan) Bahasa Melayu santai yang menerangkan "
                "kenapa setup ini kuat dan apa yang patut trader perhatikan (cth invalidation). "
                "Teks biasa, tanpa markdown, tanpa janji untung, tanpa disclaimer."
            ),
            messages=[{"role": "user", "content": json.dumps(asdict(s))}],
        )
        if resp.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in resp.content if b.type == "text").strip()
    except Exception as exc:  # noqa: BLE001
        print(f"Amaran: ulasan Claude gagal: {exc}", file=sys.stderr)
        return ""


def send_comment(s: Signal, msg_id: int | None) -> None:
    """Ulasan Claude sebagai reply pada signal. Gagal senyap: signal dah sampai."""
    text = claude_comment(s)
    if not text:
        return
    try:
        send_message(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"],
                     f"🧠 {html.escape(text[:600])}", msg_id, parse_mode="HTML")
    except Exception as exc:  # noqa: BLE001
        print(f"Amaran: ulasan tak dihantar: {exc}", file=sys.stderr)


def render_chart(candles: list[Candle], s: Signal, path: Path, bars: int = 80) -> Path:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Error: pakej 'matplotlib' tiada. Jalankan: pip install -r telegram_bot/requirements.txt", file=sys.stderr)
        raise SystemExit(2)

    det = Detector(candles, s.tf)
    end = s.index + 1 if s.index >= 0 else len(candles)
    start = max(0, end - bars)
    view = candles[start:end]
    fig, ax = plt.subplots(figsize=(10, 5.6), dpi=120)
    bg, up, dn = "#0f1115", "#26a69a", "#ef5350"
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)
    for k, c in enumerate(view):
        col = up if c.c >= c.o else dn
        ax.vlines(k, c.l, c.h, color=col, linewidth=1)
        ax.add_patch(
            plt.Rectangle((k - 0.35, min(c.o, c.c)), 0.7, max(abs(c.c - c.o), 1e-9), color=col)
        )
    xs = range(len(view))
    for series, col, lbl in ((det.e20, "#f5c542", "EMA20"), (det.e50, "#4aa3ff", "EMA50")):
        ys = series[start:end]
        ax.plot([x for x, y in zip(xs, ys) if y is not None], [y for y in ys if y is not None], color=col, lw=1.2, label=lbl)
    n = len(view)
    d = _decimals(s.symbol)
    for price, col, lbl in ((s.entry, "#ffffff", "Entry"), (s.sl, dn, "SL"), (s.tp1, up, "TP1"), (s.tp2, up, "TP2"), (s.tp3, up, "TP3")):
        ax.hlines(price, n - 15, n + 6, color=col, linestyles="--", lw=1)
        ax.text(n + 6.3, price, f"{lbl} {price:.{d}f}", color=col, va="center", fontsize=8)
    ax.annotate("▲" if s.side == "BUY" else "▼", (n - 1, view[-1].l if s.side == "BUY" else view[-1].h),
                xytext=(0, -14 if s.side == "BUY" else 8), textcoords="offset points",
                color=up if s.side == "BUY" else dn, ha="center", fontsize=12)
    ax.set_xlim(-1, n + 14)
    n0 = start
    if "level" in s.marks:
        ax.axhline(s.marks["level"], color="#c792ea", lw=1.2, alpha=0.8)
        ax.text(1, s.marks["level"], " S/R", color="#c792ea", va="bottom", fontsize=8)
    if "zone" in s.marks:
        lo_z, hi_z = s.marks["zone"]
        ax.axhspan(lo_z, hi_z, color="#26a69a" if s.side == "BUY" else "#ef5350", alpha=0.18)
    if "line" in s.marks:
        p1, y1, p2, y2 = s.marks["line"]
        m = (y2 - y1) / (p2 - p1)
        x0 = max(p1, n0)
        ax.plot([x0 - n0, n - 1], [y1 + m * (x0 - p1), y1 + m * (end - 1 - p1)], color="#c792ea", lw=1.4)
    title = f"{s.symbol} {s.tf}  {s.side}  {STRATEGIES.get(s.strategy, s.strategy)}"
    ax.set_title(title, color="white")
    ax.tick_params(colors="#9aa0a6")
    ticks = list(range(0, n, max(1, n // 6)))
    ax.set_xticks(ticks, [view[k].t.strftime("%d/%m %H:%M") for k in ticks], fontsize=7)
    for sp in ax.spines.values():
        sp.set_color("#2a2e36")
    ax.grid(color="#1e222a", lw=0.5)
    ax.legend(loc="upper left", facecolor=bg, labelcolor="white", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, facecolor=bg)
    plt.close(fig)
    return path


TELEGRAM_RETRY_DELAYS = (2, 5)  # saat: cuba semula 2 kali bila sambungan putus / timeout


def _telegram_call(req: urllib.request.Request, timeout: int) -> dict:
    """Hantar request Telegram; cuba semula bila rangkaian gagal (bukan bila Telegram tolak request)."""
    for attempt, delay in enumerate((*TELEGRAM_RETRY_DELAYS, None)):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result = json.loads(resp.read())
            break
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or delay is None:
                raise
            print(f"Telegram 429, cuba semula ({attempt + 1})", file=sys.stderr)
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            if delay is None:
                raise
            print(f"Telegram gagal ({exc}), cuba semula dalam {delay}s", file=sys.stderr)
        time.sleep(delay)
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")
    return result


def send_photo(token: str, chat_id: str, photo: Path, caption: str = "", reply_to: int | None = None) -> int | None:
    boundary = uuid.uuid4().hex
    parts = []
    fields = [("chat_id", chat_id), ("parse_mode", "HTML")]
    if caption:
        fields.append(("caption", caption))
    if reply_to:
        fields.append(("reply_parameters", json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})))
    for name, value in fields:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="chart.png"\r\n'
        "Content-Type: image/png\r\n\r\n".encode()
        + photo.read_bytes()
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    result = _telegram_call(req, 60)
    return (result.get("result") or {}).get("message_id")


def send_message(token: str, chat_id: str, text: str, reply_to: int | None = None, parse_mode: str | None = None) -> int | None:
    body: dict = {"chat_id": chat_id, "text": text}
    if parse_mode:
        body["parse_mode"] = parse_mode
    if reply_to:
        body["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    result = _telegram_call(req, 30)
    return (result.get("result") or {}).get("message_id")


def post_signal(token: str, chat_id: str, chart: Path, text: str) -> int | None:
    """Gambar + caption kalau muat 1024 aksara; kalau tak, mesej teks dulu dan chart sebagai reply."""
    if visible_len(text) <= CAPTION_LIMIT:
        return send_photo(token, chat_id, chart, text)
    msg_id = send_message(token, chat_id, text, parse_mode="HTML")
    send_photo(token, chat_id, chart, reply_to=msg_id)
    return msg_id


def next_number(state: dict, when: dt.datetime) -> int:
    key = when.strftime("%Y-%m")
    counts = state.setdefault("count", {})
    counts[key] = counts.get(key, 0) + 1
    return counts[key]


# ---------------------------------------------------------------- main


# ---------------------------------------------------------------- sejarah signal + enjin confirmation (shadow)

HISTORY_MAX = int(os.environ.get("SIGNAL_HISTORY_MAX") or "20000")
_history: list[dict] = []  # baris baru untuk signal_state/history.jsonl (ditulis dalam main)


def outcome_r(side: str, entry: float, sl: float, events) -> float:
    """Hasil kasar dalam R ikut pengurusan bot: 25% tutup di TP1, TP2, TP3; baki di exit terakhir."""
    risk = abs(entry - sl)
    if risk <= 0:
        return 0.0
    sign = 1 if side == "BUY" else -1
    r, left = 0.0, 1.0
    for kind, price in events:
        move = sign * (price - entry) / risk
        if kind in ("TP1", "TP2", "TP3"):
            r += 0.25 * move
            left -= 0.25
        else:
            r += left * move
            left = 0.0
    return r


def record_result(kind: str, rec: dict) -> None:
    _history.append({
        "type": kind, "key": rec["key"], "symbol": rec["symbol"], "tf": rec.get("tf"), "side": rec["side"],
        "time": rec["time"], "entry": rec["entry"], "sl": rec["sl"], "number": rec.get("number"),
        "score": rec.get("score"), "events": rec.get("hist", []),
        "r": round(outcome_r(rec["side"], rec["entry"], rec["sl"], rec.get("hist", [])), 3),
        "closed": rec.get("checked"),
    })


def append_history(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text().splitlines() if path.exists() else []
    lines += [json.dumps(r, default=str, ensure_ascii=False) for r in rows]
    path.write_text("\n".join(lines[-HISTORY_MAX:]) + "\n")


def engine_mode() -> str:
    """off / shadow. shadow = enjin baru menilai setiap candle dan rekod keputusan; TIDAK hantar ke group."""
    mode = (os.environ.get("SIGNAL_ENGINE_MODE") or "shadow").strip().lower()
    return mode if mode in ("off", "shadow") else "shadow"


def engine_frames(data: dict[str, list[Candle]], now: dt.datetime) -> dict[str, list[Candle]]:
    """Candle tutup setiap TF untuk enjin, tanpa candle palsu hujung minggu."""
    from engine import drop_closed_market

    out: dict[str, list[Candle]] = {}
    m5 = drop_closed_market(data["5min"]) if "5min" in data else []
    if m5:
        out["M5"] = m5
        out["M15"] = closed_only(resample(m5, 15), now, 15)
    h1 = drop_closed_market(data["1h"]) if data.get("1h") else (closed_only(resample(m5, 60), now, 60) if m5 else [])
    if h1:
        out["H1"] = h1
        out["H4"] = closed_only(resample(h1, 240), now, 240)
        out["D1"] = closed_only(resample(h1, DAY), now, DAY)
    return out


def _compact(ev) -> dict:
    return {
        "tf": ev.tf, "side": ev.side, "time": ev.time, "price": ev.price, "score": ev.score, "band": ev.band,
        "condition": ev.condition, "decision": ev.decision, "reasons": ev.reasons, "entry": ev.entry, "sl": ev.sl,
        "tps": ev.tps, "volatility": ev.volatility, "mtf": ev.mtf,
        "checks": [[c["name"], c["passed"], c["points"], c["max"], c["detail"]] for c in ev.confirmations],
    }


def engine_record(symbol: str, ev) -> dict:
    opened = dt.datetime.strptime(ev.time, "%Y-%m-%d %H:%M")
    return {
        "key": f"{symbol}|{ev.tf}|{ev.side}|{ev.time}", "symbol": symbol, "tf": ev.tf, "side": ev.side,
        "entry": ev.entry, "sl": ev.sl, "tp1": ev.tps[0], "tp2": ev.tps[1], "tp3": ev.tps[2], "time": ev.time,
        "stage": 0, "checked": (opened + dt.timedelta(minutes=TIMEFRAMES[ev.tf].minutes - 1)).strftime("%Y-%m-%d %H:%M"),
        "expire_h": TIMEFRAMES[ev.tf].expire_h, "score": ev.score, "hist": [],
    }


def format_engine_message(ev, symbol: str, shadow: bool = True) -> str:
    """Signal enjin dengan semua medan (mesej teks HTML; terlalu panjang untuk caption gambar)."""
    d = _decimals(symbol)
    sym = symbol.replace("/", "")
    e = html.escape
    buy = ev.side == "BUY"
    myt = dt.datetime.strptime(ev.time, "%Y-%m-%d %H:%M") + dt.timedelta(minutes=TIMEFRAMES[ev.tf].minutes, hours=8)
    risk = abs(ev.entry - ev.sl)
    rp = pips(symbol, risk)
    zone = pip_size(symbol) * ZONE_PIPS / 2
    sign = 1 if buy else -1
    tp = [(t, pips(symbol, sign * (t - ev.entry)), abs(t - ev.entry) / risk) for t in ev.tps]
    checks = {c["name"]: c for c in ev.confirmations}

    def row(icon: str, label: str, name: str) -> str:
        c = checks[name]
        mark = "➖" if not c["enabled"] else ("✅" if c["passed"] else "❌")
        return f"{icon} {label}: {mark} {e(c['detail'])}"

    lines = [
        ("🧪 <b>SHADOW — ENJIN BARU (UJIAN, BUKAN UNTUK ENTRY)</b>\n" if shadow else "")
        + f"🤖🔥 <b>{e(BRAND)} — CONFIRMATION ENGINE</b>",
        "",
        f"📅 {myt:%d/%m/%Y} | ⏰ {myt:%H:%M} MYT | ⏱ TF {ev.tf}",
        f"📊 <b>{sym} — {ev.side} {'🟢' if buy else '🔴'}</b>",
        "",
        f"💹 Market Price: {ev.price:.{d}f}",
        f"🎯 Entry Zone: {ev.entry - zone:.{d}f} – {ev.entry + zone:.{d}f}",
        f"🛑 Stop Loss: {ev.sl:.{d}f} (-{rp} pips)",
    ]
    lines += [f"{m} TP{n}: {t:.{d}f} (+{p} pips, 1:{rr:g})" for n, (m, (t, p, rr)) in
              enumerate(zip(("🥇", "🥈", "🥉"), tp), start=1)]
    lines += [
        "🏁 TP4: OPEN / TRAILING STOP (SL ikut TP sebelumnya)",
        f"⚖️ Risk:Reward 1:{tp[0][2]:g} / 1:{tp[1][2]:g} / 1:{tp[2][2]:g} | 💼 Lot (risk ${RISK_USD:g}): {lot_size(symbol, rp):.2f}",
        "",
        f"🧠 <b>AI Confidence: {ev.score:.0f}/100 ({ev.band})</b>",
        f"🌍 Market Condition: {e(ev.condition)} | Volatiliti {ev.volatility}",
        row("📈", "EMA", "ema"),
        row("🏗", "Structure", "structure"),
        row("🧱", "Supply/Demand", "zones"),
        row("💧", "Liquidity", "liquidity"),
        row("🕯", "Candle", "candle"),
        row("📊", "RSI", "rsi"),
        row("🔊", "Volume", "volume"),
        row("🧭", "MTF", "mtf"),
        "",
        f"📝 {e(ev.explanation)}",
        "",
        "⚠️ Bukan nasihat kewangan. Guna risk management sendiri.",
        f"#{sym} #GOLD #ZIQFX #AIENGINE",
    ]
    return "\n".join(lines)


def run_engine(state: dict, symbol: str, data: dict[str, list[Candle]], now: dt.datetime, tfs: list[str],
               dry_run: bool) -> int:
    """Mod shadow: nilai candle tutup terkini dengan enjin baru, rekod keputusan, jejak hasil. Tak hantar ke group."""
    from engine import Engine, build_markets
    from engine.config import from_env

    cfg = from_env()
    errors = 0
    if "5min" in data:  # jejak signal shadow yang masih terbuka (tanpa mesej)
        keep = []
        for rec in state.get("engine_open", []):
            if rec["symbol"] == symbol:
                events = track(rec, data["5min"], now)
                rec["hist"] = rec.get("hist", []) + [[k, round(p, 5)] for k, p in events]
                if rec.get("closed"):
                    record_result("engine_result", rec)
                    continue
            keep.append(rec)
        state["engine_open"] = keep
    eng = Engine(build_markets(engine_frames(data, now), cfg), cfg)
    mem = state.setdefault("engine", {})
    seen = mem.setdefault("seen", [])
    stats = mem.setdefault("stats", {})
    preview = (os.environ.get("SIGNAL_ENGINE_CHAT_ID") or "").strip()
    for tf in tfs:
        mk = eng.markets.get(tf)
        if not mk:
            continue
        step = dt.timedelta(minutes=TIMEFRAMES[tf].minutes)
        for i in range(max(2, len(mk) - 2), len(mk)):
            if now - (mk.candles[i].t + step) > dt.timedelta(minutes=TIMEFRAMES[tf].max_age):
                continue
            for side in eng.triggers(tf, i):
                ev = eng.evaluate(tf, i, side)
                key = f"{symbol}|{ev.key}"
                if key in seen:
                    continue
                seen.append(key)
                if ev.is_signal:
                    eng.accept(ev, mem)
                day = stats.setdefault(ev.time[:10], {})
                tag = "SIGNAL" if ev.is_signal else (ev.reasons[0].split(" (")[0].split(":")[0] if ev.reasons else "?")
                day[tag] = day.get(tag, 0) + 1
                # rekod signal + calon hampir lulus (skor >= weak); kiraan semua calon dalam stats
                if ev.is_signal or ev.score >= cfg.weak:
                    _history.append({"type": "engine_eval", "symbol": symbol, "at": now.isoformat(timespec="minutes"),
                                     **_compact(ev)})
                if not ev.is_signal:
                    continue
                state.setdefault("engine_open", []).append(engine_record(symbol, ev))
                text = format_engine_message(ev, symbol)
                if dry_run:
                    print(f"[engine shadow]\n{text}\n")
                elif preview:
                    try:
                        send_message(os.environ["TELEGRAM_BOT_TOKEN"], preview, text, parse_mode="HTML")
                    except Exception as exc:  # noqa: BLE001
                        print(f"Error hantar preview enjin: {exc}", file=sys.stderr)
                        errors += 1
                print(f"Enjin (shadow): {key} skor {ev.score:.0f}")
    del seen[:-1000]
    for k in sorted(stats)[:-45]:
        del stats[k]
    return errors



def record_signal(s: Signal, number: int) -> None:
    _history.append({"type": "live_signal", "key": signal_key(s), "symbol": s.symbol, "tf": s.tf, "side": s.side,
                     "time": s.time, "entry": s.entry, "sl": s.sl, "number": number, "strategy": s.strategy,
                     "mode": s.mode, "sent": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")})


def load_history(path: Path) -> list[dict]:
    rows = []
    try:
        for line in path.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return rows


def tp1_hit(result: dict | None, open_rec: dict | None) -> bool | None:
    """Adakah signal dah kena TP1? None bila belum diketahui (masih open dan belum kena TP1)."""
    if result is not None:
        events = result.get("events")
        if events is None:  # rekod lama tanpa senarai event
            return result.get("r", 0) > 0
        return any(e[0] == "TP1" for e in events)
    if open_rec is not None and open_rec.get("stage", 0) >= 1:
        return True
    return None


def weekly_stats(rows: list[dict], state: dict, now: dt.datetime, days: int = 7) -> dict:
    """Statistik signal yang DIHANTAR dalam tempoh `days` hari (masa candle signal)."""
    start = (now - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    end = now.strftime("%Y-%m-%d %H:%M")
    sent = {r["key"]: r for r in rows if r.get("type") == "live_signal" and start <= r["time"] < end}
    results = {r["key"]: r for r in rows if r.get("type") == "live_result" and r["key"] in sent}
    open_recs = {r["key"]: r for r in state.get("open", [])}
    open_keys = set(open_recs)
    out = {"start": start, "end": end, "total": len(sent), "win": 0, "loss": 0, "be": 0, "open": 0,
           "pips": 0, "r": 0.0, "tp1": 0, "tp1_base": 0, "by_tf": {}}
    for key, sig in sent.items():
        tf = out["by_tf"].setdefault(sig["tf"], {"total": 0, "win": 0, "loss": 0, "open": 0, "pips": 0,
                                                 "tp1": 0, "tp1_base": 0})
        tf["total"] += 1
        res = results.get(key)
        hit = tp1_hit(res, open_recs.get(key))
        if hit is not None:
            for bucket in (out, tf):
                bucket["tp1_base"] += 1
                bucket["tp1"] += hit
        if res is None:
            # belum tutup (atau rekod hasil hilang): dikira open
            out["open"] += 1
            tf["open"] += 1
            continue
        r = res["r"]
        p = round(r * pips(sig["symbol"], abs(sig["entry"] - sig["sl"])))
        out["r"] += r
        out["pips"] += p
        tf["pips"] += p
        if r > 0:
            out["win"] += 1
            tf["win"] += 1
        elif r < 0:
            out["loss"] += 1
            tf["loss"] += 1
        else:
            out["be"] += 1
    out["unknown_open"] = out["open"] - len(open_keys & set(sent))
    out["r"] = round(out["r"], 2)
    return out


def format_weekly_report(st: dict) -> str:
    def d(x: str) -> str:
        return (dt.datetime.strptime(x, "%Y-%m-%d %H:%M") + dt.timedelta(hours=8)).strftime("%d/%m/%Y")

    closed = st["win"] + st["loss"] + st["be"]
    rate = f"{100 * st['win'] / closed:.0f}%" if closed else "-"
    lines = [
        f"📊 <b>{html.escape(BRAND)} — LAPORAN MINGGUAN</b>",
        f"📅 {d(st['start'])} – {d(st['end'])}",
        "",
        f"📡 Total signal: <b>{st['total']}</b>",
        f"✅ Win: {st['win']} | ❌ Loss: {st['loss']}" + (f" | ➖ BE: {st['be']}" if st["be"] else "")
        + (f" | ⏳ Masih open: {st['open']}" if st["open"] else ""),
        f"🎯 Win rate: <b>{rate}</b>" + (f" (daripada {closed} signal yang dah tutup)" if st["open"] else ""),
        *([f"🥇 TP1 hit: <b>{100 * st['tp1'] / st['tp1_base']:.0f}%</b> ({st['tp1']}/{st['tp1_base']})"]
          if st.get("tp1_base") else []),
        f"💰 Jumlah: <b>{st['pips']:+d} pips</b> ({st['r']:+.2f}R)",
    ]
    if st["by_tf"]:
        lines += ["", "<b>Ikut timeframe</b>"]
        for tf in ("M5", "M15", "H1", "H4"):
            t = st["by_tf"].get(tf)
            if t:
                lines.append(f"• {tf}: {t['total']} signal — {t['win']}W / {t['loss']}L"
                             + (f" / {t['open']} open" if t["open"] else "") + f" | {t['pips']:+d} pips"
                             + (f" | TP1 {t['tp1']}/{t['tp1_base']}" if t.get("tp1_base") else ""))
    if not st["total"]:
        lines += ["", "Tiada setup yang cukup kuat minggu ini. Quality over quantity. 💪"]
    lines += [
        "",
        "ℹ️ TP1 hit = peratus signal yang sampai TP1 (signal open yang belum sampai TP1 tak dikira).",
        "ℹ️ Pips dikira ikut pengurusan signal: 25% tutup di TP1, TP2, TP3 dan baki TP4, SL dianjak selepas TP1. "
        "Spread &amp; komisen broker belum ditolak.",
        "⚠️ Prestasi lepas bukan jaminan prestasi akan datang.",
        "",
        "#ZIQFX #XAUUSD #WEEKLYREPORT",
    ]
    return "\n".join(lines)


def weekly_report(state_path: Path, dry_run: bool, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.timezone.utc)
    state = load_state(state_path)
    st = weekly_stats(load_history(state_path.parent / "history.jsonl"), state, now)
    text = format_weekly_report(st)
    if dry_run:
        print(text)
        return 0
    send_message(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], text, parse_mode="HTML")
    print(f"Laporan mingguan dihantar: {st['total']} signal")
    return 0


def update_open_signals(state: dict, symbol: str, candles: list[Candle], now: dt.datetime, dry_run: bool) -> int:
    """Hantar update TP/SL (reply pada mesej signal asal). Pulangkan bilangan error."""
    errors = 0
    keep = []
    for rec in state.get("open", []):
        if rec["symbol"] != symbol:
            keep.append(rec)
            continue
        snapshot = dict(rec)
        events = track(rec, candles, now)
        rec["hist"] = rec.get("hist", []) + [[k, round(p, 5)] for k, p in events]  # list baru: snapshot kekal
        try:
            for kind, price in events:
                text = format_update(rec, kind, price)
                if dry_run:
                    print(f"[update] {text}")
                else:
                    send_message(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], text,
                                 rec.get("msg_id"), parse_mode="HTML")
        except Exception as exc:  # noqa: BLE001
            print(f"Error update {rec['key']}: {exc}", file=sys.stderr)
            errors += 1
            rec = snapshot  # cuba semula run seterusnya
        if not rec.get("closed"):
            keep.append(rec)
        else:
            record_result("live_result", rec)
    state["open"] = keep
    return errors


def conflicts(state: dict, s: Signal) -> bool:
    """Elak hantar arah bertentangan bila masih ada signal terbuka untuk pair yang sama."""
    return any(r["symbol"] == s.symbol and r["side"] != s.side for r in state.get("open", []))


def nth_open(state: dict, s: Signal) -> int:
    """Kedudukan signal ini antara signal searah yang masih terbuka (1 = tiada yang lain)."""
    return 1 + sum(r["symbol"] == s.symbol and r["side"] == s.side for r in state.get("open", []))


def token_shape(token: str) -> str:
    """Terangkan bentuk token (tanpa dedahkan isinya) untuk bantu cari salah paste."""
    import re

    ok = bool(re.fullmatch(r"\d{8,12}:[A-Za-z0-9_-]{30,40}", token))
    head, _, tail = token.partition(":")
    return (f"Bentuk token: {len(token)} aksara, sebelum ':' {len(head)} aksara "
            f"({'nombor' if head.isdigit() else 'BUKAN nombor'}), selepas ':' {len(tail)} aksara; "
            f"format {'nampak betul' if ok else 'SALAH'}")


def chat_id_shape(chat_id: str) -> str:
    ok = chat_id.startswith("-100") and chat_id[1:].isdigit()
    return (f"Bentuk Chat ID: {len(chat_id)} aksara, mula '{chat_id[:4]}'; "
            f"{'nampak macam ID group' if ok else 'BUKAN bentuk ID supergroup (-100...)'}")


def list_bot_chats(token: str) -> list[str]:
    """Senarai group/channel yang bot nampak dalam getUpdates (untuk cari Chat ID betul)."""
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30) as r:
            updates = json.loads(r.read()).get("result", [])
    except Exception as e:  # noqa: BLE001
        return [f"getUpdates gagal: {e}"]
    chats: dict = {}
    for u in updates:
        for key in ("message", "my_chat_member", "channel_post", "chat_member"):
            chat = (u.get(key) or {}).get("chat")
            if chat and chat.get("type") != "private":
                chats[chat["id"]] = chat.get("title", "")
    if not chats:
        return ["Bot tak nampak mana-mana group. Buang & add semula bot ke group, hantar /start dalam group, kemudian cuba lagi."]
    return ["Group yang bot nampak (guna ID ini):"] + [f"  {cid}  {title}" for cid, title in chats.items()]


def test_telegram(token: str, chat_id: str) -> int:
    """Hantar 1 mesej test supaya token + Chat ID boleh disahkan tanpa tunggu signal."""
    brand = os.environ.get("SIGNAL_BRAND") or "ZIQFX AI SIGNAL"
    try:
        send_message(token, chat_id, f"✅ Test {brand}: bot berjaya hantar ke group ini.")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        print(f"Error: Telegram tolak ({e.code}): {detail}", file=sys.stderr)
        print(token_shape(token), file=sys.stderr)
        if "chat not found" in detail:
            print(chat_id_shape(chat_id), file=sys.stderr)
            for line in list_bot_chats(token):
                print(line, file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"Error: Telegram gagal: {e}", file=sys.stderr)
        return 1
    print("OK: mesej test dihantar ke group")
    return 0


DEMO_HEADER = "🧪 <b>DEMO SIGNAL — CONTOH SAHAJA, JANGAN ENTRY</b>\nSetup yang dah lepas, untuk tunjuk format signal.\n\n"


def latest_past_signal(data: dict[str, list[Candle]], symbol: str, now: dt.datetime) -> tuple[Signal, list[Candle]] | None:
    """Setup sebenar paling baru (mana-mana TF) dari data sedia ada, untuk demo."""
    best = None
    for tf, cfg in TIMEFRAMES.items():
        if cfg.source not in data:
            continue
        candles = closed_only(tf_candles(data[cfg.source], SOURCE_MIN[cfg.source], tf), now, cfg.minutes)
        sigs = scan(candles, symbol, tf)
        if sigs and (best is None or candles[sigs[-1].index].t > best[1][best[0].index].t):
            best = (sigs[-1], candles)
    return best


def demo_signal(symbol: str, chart_dir: Path, dry_run: bool = False) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    try:
        data = {src: closed_only(fetch_candles(symbol, src), now, SOURCE_MIN[src]) for src in ("5min", "1h")}
    except Exception as exc:  # noqa: BLE001
        print(f"Error data: {exc}", file=sys.stderr)
        return 1
    found = latest_past_signal(data, symbol, now)
    if not found:
        print("Error: tiada setup lepas untuk dijadikan demo", file=sys.stderr)
        return 1
    s, candles = found
    s.trends = trend_map(data, now)
    chart_dir.mkdir(parents=True, exist_ok=True)
    chart = render_chart(candles, s, chart_dir / "demo.png")
    text = DEMO_HEADER + format_message(s, "", 0).replace("SIGNAL KE-0 ", "SIGNAL DEMO ").replace("#AISIGNAL", "#AISIGNAL #DEMO")
    if dry_run:
        print(text, f"\n[chart: {chart}]")
        return 0
    try:
        post_signal(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], chart, text)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: Telegram gagal: {exc}", file=sys.stderr)
        return 1
    print("OK: demo signal dihantar ke group")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="cetak signal + simpan chart, tak hantar")
    parser.add_argument("--symbols", default=os.environ.get("SIGNAL_SYMBOLS", "XAU/USD"))
    parser.add_argument("--timeframes", default=os.environ.get("SIGNAL_TIMEFRAMES", "M5,M15,H1,H4"))
    parser.add_argument("--state-file", default=os.environ.get("SIGNAL_STATE_FILE", "signal_state/state.json"))
    parser.add_argument("--chart-dir", default="signal_charts")
    parser.add_argument("--test-telegram", action="store_true", help="hantar 1 mesej test ke group, kemudian keluar")
    parser.add_argument("--weekly-report", action="store_true",
                        help="hantar laporan prestasi 7 hari lepas ke group (dari signal_state/history.jsonl)")
    parser.add_argument("--demo-signal", action="store_true",
                        help="hantar 1 contoh signal (setup lepas, label DEMO) ke group; tak dijejak")
    args = parser.parse_args(argv)
    # Secret yang di-paste dengan Enter/space di hujung akan rosakkan URL Telegram
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_SIGNAL_CHAT_ID", "TWELVEDATA_API_KEY"):
        if k in os.environ:
            os.environ[k] = os.environ[k].strip()

    tfs = [x.strip().upper() for x in args.timeframes.split(",") if x.strip()]
    bad = [x for x in tfs if x not in TIMEFRAMES]
    if bad:
        print(f"Error: timeframe tak disokong: {', '.join(bad)} (pilih {', '.join(TIMEFRAMES)})", file=sys.stderr)
        return 2
    if not args.dry_run:
        missing = [k for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_SIGNAL_CHAT_ID") if not os.environ.get(k)]
        if missing:
            print(f"Error: env tiada: {', '.join(missing)}", file=sys.stderr)
            return 2
    if args.demo_signal:
        return demo_signal(args.symbols.split(",")[0].strip(), Path(args.chart_dir), args.dry_run)
    if args.weekly_report:
        return weekly_report(Path(args.state_file), args.dry_run)
    if args.test_telegram:
        return test_telegram(os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_SIGNAL_CHAT_ID", ""))

    state_path = Path(args.state_file)
    state = load_state(state_path)
    sent = set(state.get("sent", []))
    now = dt.datetime.now(dt.timezone.utc)
    chart_dir = Path(args.chart_dir)
    chart_dir.mkdir(parents=True, exist_ok=True)
    errors = 0
    comments: list[tuple[Signal, int | None]] = []  # ulasan Claude dihantar SELEPAS signal (tak lambatkan signal)
    # 5min setiap run, 1h sekali sejam (cache): ~312 request sehari, bawah had percuma Twelve Data (800)
    sources = {"5min", "1h"}

    for symbol in [x.strip() for x in args.symbols.split(",") if x.strip()]:
        data: dict[str, list[Candle]] = {}
        for src in sorted(sources):
            try:
                data[src] = closed_only(fetch_fresh(
                    (lambda: cached_h1(state_path.parent / "candles_1h.json", symbol, now)) if src == "1h"
                    else (lambda src=src: fetch_candles(symbol, src)), SOURCE_MIN[src], now, state), now, SOURCE_MIN[src])
            except Exception as exc:  # noqa: BLE001
                print(f"Error {symbol} {src}: {exc}", file=sys.stderr)
                errors += 1
        if "5min" in data:
            errors += update_open_signals(state, symbol, data["5min"], now, args.dry_run)
        found = 0
        trends = trend_map(data, now)
        for tf in tfs:
            cfg = TIMEFRAMES[tf]
            if cfg.source not in data:
                continue
            candles = closed_only(tf_candles(data[cfg.source], SOURCE_MIN[cfg.source], tf), now, cfg.minutes)
            for s in fresh_signals(candles, symbol, now, sent, tf):
                if conflicts(state, s):
                    print(f"Langkau {signal_key(s)}: ada signal arah bertentangan masih terbuka")
                    sent.add(signal_key(s))
                    state.setdefault("sent", []).append(signal_key(s))
                    continue
                found += 1
                s.trends = trends
                chart = render_chart(candles, s, chart_dir / f"{symbol.replace('/', '')}_{tf}_{s.index}.png")
                number = next_number(state, signal_myt(s))
                caption = format_message(s, "", number, nth_open(state, s))
                if args.dry_run:
                    print(caption, f"\n[chart: {chart}]\n")
                    state.setdefault("open", []).append(open_record(s, None, number))
                else:
                    try:
                        msg_id = post_signal(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], chart, caption)
                        state.setdefault("open", []).append(open_record(s, msg_id, number))
                    except Exception as exc:  # noqa: BLE001
                        print(f"Error hantar {signal_key(s)}: {exc}", file=sys.stderr)
                        state["count"][signal_myt(s).strftime("%Y-%m")] -= 1
                        errors += 1
                        continue
                    print(f"Dihantar: {signal_key(s)}")
                    record_signal(s, number)
                    comments.append((s, msg_id))
                sent.add(signal_key(s))
                state.setdefault("sent", []).append(signal_key(s))
        if not found:
            print(f"{symbol}: tiada setup ({', '.join(t for t in tfs if TIMEFRAMES[t].source in data)})")
        if engine_mode() == "shadow" and data:
            try:
                run_engine(state, symbol, data, now, tfs, args.dry_run)  # error enjin tak gagalkan run
            except Exception as exc:  # noqa: BLE001  enjin shadow tak boleh ganggu signal live
                print(f"Error enjin shadow {symbol}: {exc}", file=sys.stderr)

    if not args.dry_run:
        save_state(state_path, state)
        append_history(state_path.parent / "history.jsonl", _history)
    _history.clear()
    for s, msg_id in comments:  # state dah disimpan: gagal di sini tak ulang signal
        send_comment(s, msg_id)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
