"""Auto signal: cari setup confirmation kuat pada chart dan hantar ke group Telegram.

Scan multi-timeframe: M5, M15, H1, H4. Setiap TF entry ikut bias 2 TF lebih besar:
  M5 -> M15 + H1 | M15 -> H1 + H4 | H1 -> H4 + D1 | H4 -> D1 + W1
Semua syarat CORE wajib (contoh BUY; SELL sebaliknya):
  1. Trend TF besar: close > EMA50 > EMA200
  2. Trend TF entry: EMA20 > EMA50
  3. Pullback: dalam 6 candle terakhir harga undur ke EMA20 tapi tak tutup jauh melepasi EMA50
  4. Candle confirmation: engulfing atau pin bar ikut arah trend, tutup semula melepasi EMA20
  5. Candle cukup kuat (range >= 0.6 ATR); M5/M15 hanya dalam sesi London/NY (07:00-20:00 UTC)
Confluence tambahan (default wajib 3/3, boleh tukar dengan SIGNAL_MIN_CONFLUENCES):
  a. RSI14 dalam zon momentum (50-70 BUY, 30-50 SELL) dan sedang naik/turun
  b. Micro break of structure: close melepasi high/low 3 candle sebelumnya
  c. Trend TF paling besar sehala (close vs EMA)
SL di luar swing pullback + 0.2 ATR. TP1/TP2/TP3 = 1R/2R/3R.

Env:
  TWELVEDATA_API_KEY        API key Twelve Data (percuma)
  TELEGRAM_BOT_TOKEN        token bot
  TELEGRAM_SIGNAL_CHAT_ID   chat ID group indicator
  ANTHROPIC_API_KEY         (pilihan) Claude tulis ulasan ringkas
  SIGNAL_SYMBOLS            (pilihan) cth "XAU/USD,EUR/USD", default XAU/USD
  SIGNAL_STATE_FILE         (pilihan) fail elak signal berulang
  SIGNAL_MIN_CONFLUENCES    (pilihan) 2 atau 3, default 3
  SIGNAL_TIMEFRAMES         (pilihan) cth "M15,H1", default "M5,M15,H1,H4"

Guna --dry-run untuk cetak signal tanpa hantar.
"""

from __future__ import annotations

import argparse
import html
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

OUTPUT_SIZE = 5000
MODEL = "claude-opus-5-5"
DISCLAIMER = "⚠️ Bukan nasihat kewangan. Guna risk management sendiri."
CAPTION_LIMIT = 1024
SESSION_UTC = (7, 20)
PULLBACK_BARS = 6
COOLDOWN_BARS = 8
MIN_CONFLUENCES = int(os.environ.get("SIGNAL_MIN_CONFLUENCES", "3"))
DAY, WEEK = 1440, 10080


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


# ---------------------------------------------------------------- indikator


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


def atr(candles: list[Candle], period: int = 14) -> list[float | None]:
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


class Detector:
    def __init__(self, candles: list[Candle], tf: str = "M15"):
        self.c = candles
        self.tf = tf
        cfg = self.cfg = TIMEFRAMES[tf]
        closes = [x.c for x in candles]
        self.e20 = ema(closes, 20)
        self.e50 = ema(closes, 50)
        self.rsi = rsi(closes)
        self.atr = atr(candles)
        self.h1 = _htf_lookup(candles, cfg.minutes, cfg.trend, (50, 200))
        self.h4 = _htf_lookup(candles, cfg.minutes, cfg.higher, (cfg.higher_period,))
        self.higher_label = f"Trend {TF_NAMES[cfg.higher]} sehala"

    def check(self, i: int, symbol: str = "") -> Signal | None:
        c = self.c
        if i < max(PULLBACK_BARS, 3) + 1 or i >= len(c):
            return None
        cur, prev = c[i], c[i - 1]
        e20, e50, a, r, r1 = self.e20[i], self.e50[i], self.atr[i], self.rsi[i], self.rsi[i - 1]
        h1 = self.h1[i]
        if None in (e20, e50, a, r, r1, h1) or not a:
            return None
        if self.cfg.session and not (SESSION_UTC[0] <= cur.t.hour < SESSION_UTC[1]):
            return None
        if cur.h - cur.l < 0.6 * a:
            return None
        h1c, h1e50, h1e200 = h1
        window = c[i - PULLBACK_BARS : i + 1]
        h4 = self.h4[i]
        prior3 = c[i - 3 : i]

        if h1c > h1e50 > h1e200 and e20 > e50:
            side = "BUY"
            pulled = min(x.l for x in window) <= e20
            held = min(x.c for x in window) >= e50 - 0.5 * a
            reclaim = cur.c > e20
            conf = {
                "RSI momentum naik": 50 <= r <= 70 and r > r1,
                "Break high 3 candle": cur.c > max(x.h for x in prior3),
                self.higher_label: h4 is not None and h4[0] > h4[1],
            }
            sl = min(x.l for x in window) - 0.2 * a
        elif h1c < h1e50 < h1e200 and e20 < e50:
            side = "SELL"
            pulled = max(x.h for x in window) >= e20
            held = max(x.c for x in window) <= e50 + 0.5 * a
            reclaim = cur.c < e20
            conf = {
                "RSI momentum turun": 30 <= r <= 50 and r < r1,
                "Break low 3 candle": cur.c < min(x.l for x in prior3),
                self.higher_label: h4 is not None and h4[0] < h4[1],
            }
            sl = max(x.h for x in window) + 0.2 * a
        else:
            return None

        if not (pulled and held and reclaim):
            return None
        pattern = _pattern(prev, cur, side)
        if not pattern:
            return None
        hits = [k for k, v in conf.items() if v]
        if len(hits) < MIN_CONFLUENCES:
            return None
        entry = cur.c
        risk = abs(entry - sl)
        if not (0.5 * a <= risk <= 3 * a):
            return None
        sign = 1 if side == "BUY" else -1
        return Signal(
            symbol=symbol,
            side=side,
            time=cur.t.strftime("%Y-%m-%d %H:%M"),
            entry=entry,
            sl=sl,
            tp1=entry + sign * risk,
            tp2=entry + sign * 2 * risk,
            grade="A+" if len(hits) == 3 else "A",
            pattern=pattern,
            confluences=hits,
            index=i,
            tp3=entry + sign * 3 * risk,
            atr=a,
            tf=self.tf,
        )


def scan(candles: list[Candle], symbol: str = "", tf: str = "M15") -> list[Signal]:
    """Imbas semua candle (untuk backtest) dengan cooldown sama arah."""
    det = Detector(candles, tf)
    out: list[Signal] = []
    last: dict[str, int] = {}
    for i in range(len(candles)):
        s = det.check(i, symbol)
        if s and i - last.get(s.side, -10**9) > COOLDOWN_BARS:
            out.append(s)
            last[s.side] = i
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


def closed_only(candles: list[Candle], now: dt.datetime, minutes: int = 15) -> list[Candle]:
    step = dt.timedelta(minutes=minutes)
    return [c for c in candles if c.t + step <= now]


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
CORE_CHECKS = 5  # trend TF besar, trend TF entry, pullback, candle confirmation, sesi/kekuatan candle
TOTAL_CHECKS = CORE_CHECKS + 3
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


def signal_myt(s: Signal) -> dt.datetime:
    """Masa candle confirmation TUTUP, dalam MYT."""
    return dt.datetime.strptime(s.time, "%Y-%m-%d %H:%M") + dt.timedelta(minutes=TIMEFRAMES[s.tf].minutes, hours=8)


def ai_score(s: Signal) -> int:
    return round((CORE_CHECKS + len(s.confluences)) / TOTAL_CHECKS * 100)


def format_message(s: Signal, comment: str = "", number: int = 1) -> str:
    """Mesej signal gaya channel Telegram (HTML parse_mode)."""
    d = _decimals(s.symbol)
    sym = s.symbol.replace("/", "")
    e = html.escape
    buy = s.side == "BUY"
    myt = signal_myt(s)
    risk = abs(s.entry - s.sl)
    zone = max(s.atr * 0.1, pip_size(s.symbol) * 5)
    rp = pips(s.symbol, risk)
    lo, hi = s.entry - zone, s.entry + zone
    lines = [
        f"🤖🔥 <b>{e(BRAND)} KE-{number} ({BULAN[myt.month - 1][:3]} {myt.year})</b> 🤖",
        "",
        f"📅 <b>{myt:%d/%m/%Y} | {HARI[myt.weekday()]}</b> 📡",
        f"⏰ {myt:%H:%M} MYT | ⏱ TF {s.tf}",
        "",
        f"📊 <b>{sym} — {s.side} {'🟢' if buy else '🔴'}</b>",
        "",
        f"💹 Market Price: {s.entry:.{d}f}",
        f"🎯 Entry Zone: {lo:.{d}f} – {hi:.{d}f}",
        "",
        "💰 <b>TAKE PROFIT</b>",
        f"🥇 TP1: +{rp} PIPS ({s.tp1:.{d}f})",
        f"🥈 TP2: +{2 * rp} PIPS ({s.tp2:.{d}f})",
        f"🥉 TP3: +{3 * rp} PIPS ({s.tp3:.{d}f})",
        f"🛑 STOP LOSS: -{rp} PIPS ({s.sl:.{d}f})",
        "",
        "🤖 <b>AI ANALYTICS</b>",
        f"🎯 AI Score: {ai_score(s)}/100 ({CORE_CHECKS + len(s.confluences)}/{TOTAL_CHECKS} confirmation)",
        f"🕯 Pattern: {e(s.pattern)}",
        f"📈 Trend: {trend_text(s)} sehala",
        f"🔥 Strategy: TREND PULLBACK {s.tf}",
    ]
    if comment:
        lines += [f"🧠 {e(comment.strip()[:300])}"]
    lines += [
        "",
        "💡 <b>AI TRADE REMINDER</b>",
        "✔️ Ikut Entry Zone. Jangan FOMO.",
        "✔️ TP1 kena → alih SL ke entry (BE).",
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
        "checked": checked.strftime("%Y-%m-%d %H:%M"), "expire_h": cfg.expire_h,
    }


def track(rec: dict, candles: list[Candle], now: dt.datetime) -> list[tuple[str, float]]:
    """Gerakkan signal terbuka ikut candle baru. Pulangkan event [(jenis, harga)] dan kemas kini rec.

    stage 0: SL asal. TP1 kena -> stage 1 (SL di entry). TP2 kena -> stage 2 (SL di TP1). TP3 -> tutup.
    Jenis event: TP1, TP2, TP3, SL, BE, LOCK, EXPIRE. rec["closed"] = True bila tamat.
    Dalam satu candle, stop diperiksa dulu (andaian paling teruk).
    """
    fmt = "%Y-%m-%d %H:%M"
    checked = dt.datetime.strptime(rec["checked"], fmt).replace(tzinfo=dt.timezone.utc)
    opened = dt.datetime.strptime(rec["time"], fmt).replace(tzinfo=dt.timezone.utc)
    buy = rec["side"] == "BUY"
    stops = [("SL", rec["sl"]), ("BE", rec["entry"]), ("LOCK", rec["tp1"])]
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
        if rec["stage"] == 3:
            rec["closed"] = True
            return events
    if candles and now - opened > dt.timedelta(hours=rec.get("expire_h", 24)):
        events.append(("EXPIRE", candles[-1].c))
        rec["closed"] = True
    return events


def format_update(rec: dict, kind: str, price: float) -> str:
    sym = rec["symbol"].replace("/", "")
    sign = 1 if rec["side"] == "BUY" else -1
    p = pips(rec["symbol"], sign * (price - rec["entry"]))
    d = _decimals(rec["symbol"])
    tag = f"{sym} {rec['side']} {rec.get('tf', '')}".rstrip() + (f" (Signal KE-{rec['number']})" if rec.get("number") else "")
    msgs = {
        "TP1": f"🥇 {tag}\n✅ TP1 HIT +{p} PIPS 🎯\nAlih SL ke entry (BE).",
        "TP2": f"🥈 {tag}\n✅✅ TP2 HIT +{p} PIPS 🔥\nSL dianjak ke TP1, biar run ke TP3.",
        "TP3": f"🥉 {tag}\n✅✅✅ TP3 HIT +{p} PIPS 🚀\nSignal ditutup. Tahniah yang ikut!",
        "SL": f"🛑 {tag}\n❌ Kena SL {p} PIPS\nSignal ditutup. Ikut risk management, tunggu setup seterusnya.",
        "BE": f"🔒 {tag}\nKembali ke entry, tutup BE. TP1 dah lock.",
        "LOCK": f"🔒 {tag}\nKembali ke TP1, tutup dengan +{p} PIPS. TP2 dah lock.",
    }
    return msgs.get(kind, f"⏹ {tag}\nTamat {rec.get('expire_h', 24)} jam, tutup @ {price:.{d}f} ({p:+d} PIPS).")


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
    ax.set_title(f"{s.symbol} {s.tf}  {s.side}  ({s.pattern})", color="white")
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
    with urllib.request.urlopen(req, timeout=60) as resp:
        result = json.loads(resp.read())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")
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
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")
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
        try:
            for kind, price in events:
                text = format_update(rec, kind, price)
                if dry_run:
                    print(f"[update] {text}")
                else:
                    send_message(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], text, rec.get("msg_id"))
        except Exception as exc:  # noqa: BLE001
            print(f"Error update {rec['key']}: {exc}", file=sys.stderr)
            errors += 1
            rec = snapshot  # cuba semula run seterusnya
        if not rec.get("closed"):
            keep.append(rec)
    state["open"] = keep
    return errors


def conflicts(state: dict, s: Signal) -> bool:
    """Elak hantar arah bertentangan bila masih ada signal terbuka untuk pair yang sama."""
    return any(r["symbol"] == s.symbol and r["side"] != s.side for r in state.get("open", []))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="cetak signal + simpan chart, tak hantar")
    parser.add_argument("--symbols", default=os.environ.get("SIGNAL_SYMBOLS", "XAU/USD"))
    parser.add_argument("--timeframes", default=os.environ.get("SIGNAL_TIMEFRAMES", "M5,M15,H1,H4"))
    parser.add_argument("--state-file", default=os.environ.get("SIGNAL_STATE_FILE", "signal_state/state.json"))
    parser.add_argument("--chart-dir", default="signal_charts")
    args = parser.parse_args(argv)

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

    state_path = Path(args.state_file)
    state = load_state(state_path)
    sent = set(state.get("sent", []))
    now = dt.datetime.now(dt.timezone.utc)
    chart_dir = Path(args.chart_dir)
    chart_dir.mkdir(parents=True, exist_ok=True)
    errors = 0
    # Data H1 hanya berubah sejam sekali: tarik dalam 20 minit pertama setiap jam (jimat kredit API)
    sources = {"5min"} | {TIMEFRAMES[t].source for t in tfs if TIMEFRAMES[t].source != "1h" or now.minute < 20}

    for symbol in [x.strip() for x in args.symbols.split(",") if x.strip()]:
        data: dict[str, list[Candle]] = {}
        for src in sorted(sources):
            try:
                data[src] = closed_only(fetch_candles(symbol, src), now, SOURCE_MIN[src])
            except Exception as exc:  # noqa: BLE001
                print(f"Error {symbol} {src}: {exc}", file=sys.stderr)
                errors += 1
        if "5min" in data:
            errors += update_open_signals(state, symbol, data["5min"], now, args.dry_run)
        found = 0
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
                chart = render_chart(candles, s, chart_dir / f"{symbol.replace('/', '')}_{tf}_{s.index}.png")
                number = next_number(state, signal_myt(s))
                caption = format_message(s, claude_comment(s), number)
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
                sent.add(signal_key(s))
                state.setdefault("sent", []).append(signal_key(s))
        if not found:
            print(f"{symbol}: tiada setup ({', '.join(t for t in tfs if TIMEFRAMES[t].source in data)})")

    if not args.dry_run:
        save_state(state_path, state)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
