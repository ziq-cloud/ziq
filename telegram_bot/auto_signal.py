"""Auto signal: cari setup confirmation kuat pada chart dan hantar ke group Telegram.

Strategi (M15 entry, bias H1/H4), semua syarat CORE wajib:
  1. Trend H1: close > EMA50 > EMA200 (BUY) / close < EMA50 < EMA200 (SELL)
  2. Trend M15: EMA20 > EMA50 (BUY) / EMA20 < EMA50 (SELL)
  3. Pullback: dalam 6 candle terakhir harga undur ke EMA20 tapi tak tutup jauh melepasi EMA50
  4. Candle confirmation: engulfing atau pin bar ikut arah trend, tutup semula melepasi EMA20
  5. Candle cukup kuat (range >= 0.6 ATR) dan dalam sesi London/New York (07:00-20:00 UTC)
Confluence tambahan (default wajib 3/3, boleh tukar dengan SIGNAL_MIN_CONFLUENCES):
  a. RSI14 dalam zon momentum (50-70 BUY, 30-50 SELL) dan sedang naik/turun
  b. Micro break of structure: close melepasi high/low 3 candle sebelumnya
  c. Trend H4 sehala (close vs EMA50 H4)
SL di luar swing pullback + 0.2 ATR. TP1 = 1R, TP2 = 2R.

Env:
  TWELVEDATA_API_KEY        API key Twelve Data (percuma)
  TELEGRAM_BOT_TOKEN        token bot
  TELEGRAM_SIGNAL_CHAT_ID   chat ID group indicator
  ANTHROPIC_API_KEY         (pilihan) Claude tulis ulasan ringkas
  SIGNAL_SYMBOLS            (pilihan) cth "XAU/USD,EUR/USD", default XAU/USD
  SIGNAL_STATE_FILE         (pilihan) fail elak signal berulang
  SIGNAL_MIN_CONFLUENCES    (pilihan) 2 atau 3, default 3

Guna --dry-run untuk cetak signal tanpa hantar.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

INTERVAL_MIN = 15
OUTPUT_SIZE = 1500
MODEL = "claude-opus-5-5"
DISCLAIMER = "⚠️ Bukan nasihat kewangan. Guna risk management sendiri."
CAPTION_LIMIT = 1024
SESSION_UTC = (7, 20)
PULLBACK_BARS = 6
MAX_SIGNAL_AGE_MIN = 40
COOLDOWN_BARS = 8
MIN_CONFLUENCES = int(os.environ.get("SIGNAL_MIN_CONFLUENCES", "3"))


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
        epoch = int(c.t.timestamp()) // 60
        bucket = dt.datetime.fromtimestamp((epoch - epoch % minutes) * 60, dt.timezone.utc)
        if out and out[-1].t == bucket:
            b = out[-1]
            b.h, b.l, b.c = max(b.h, c.h), min(b.l, c.l), c.c
        else:
            out.append(Candle(bucket, c.o, c.h, c.l, c.c))
    return out


def _htf_lookup(candles: list[Candle], minutes: int, periods: tuple[int, ...]):
    """Untuk setiap candle M15, pulangkan (close, ema...) candle HTF terakhir yang SUDAH tutup."""
    htf = resample(candles, minutes)
    closes = [c.c for c in htf]
    emas = [ema(closes, p) for p in periods]
    result: list[tuple | None] = []
    j = -1
    step = dt.timedelta(minutes=INTERVAL_MIN)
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
    def __init__(self, candles: list[Candle]):
        self.c = candles
        closes = [x.c for x in candles]
        self.e20 = ema(closes, 20)
        self.e50 = ema(closes, 50)
        self.rsi = rsi(closes)
        self.atr = atr(candles)
        self.h1 = _htf_lookup(candles, 60, (50, 200))
        self.h4 = _htf_lookup(candles, 240, (50,))

    def check(self, i: int, symbol: str = "") -> Signal | None:
        c = self.c
        if i < max(PULLBACK_BARS, 3) + 1 or i >= len(c):
            return None
        cur, prev = c[i], c[i - 1]
        e20, e50, a, r, r1 = self.e20[i], self.e50[i], self.atr[i], self.rsi[i], self.rsi[i - 1]
        h1 = self.h1[i]
        if None in (e20, e50, a, r, r1, h1) or not a:
            return None
        if not (SESSION_UTC[0] <= cur.t.hour < SESSION_UTC[1]):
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
                "Trend H4 sehala": h4 is not None and h4[0] > h4[1],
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
                "Trend H4 sehala": h4 is not None and h4[0] < h4[1],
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
        )


def scan(candles: list[Candle], symbol: str = "") -> list[Signal]:
    """Imbas semua candle (untuk backtest) dengan cooldown sama arah."""
    det = Detector(candles)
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


def fetch_candles(symbol: str, size: int = OUTPUT_SIZE) -> list[Candle]:
    params = {"symbol": symbol, "interval": f"{INTERVAL_MIN}min", "outputsize": size, "timezone": "UTC"}
    key = os.environ.get("TWELVEDATA_API_KEY")
    if key:
        params["apikey"] = key
    url = "https://api.twelvedata.com/time_series?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as resp:
        return parse_candles(json.loads(resp.read()))


def closed_only(candles: list[Candle], now: dt.datetime) -> list[Candle]:
    step = dt.timedelta(minutes=INTERVAL_MIN)
    return [c for c in candles if c.t + step <= now]


def fresh_signals(candles: list[Candle], symbol: str, now: dt.datetime, sent: set[str]) -> list[Signal]:
    """Semak 2 candle tutup terakhir; pulangkan signal yang masih segar dan belum dihantar."""
    candles = closed_only(candles, now)
    det = Detector(candles)
    out = []
    for i in range(max(0, len(candles) - 2), len(candles)):
        s = det.check(i, symbol)
        if not s:
            continue
        close_t = candles[i].t + dt.timedelta(minutes=INTERVAL_MIN)
        if now - close_t > dt.timedelta(minutes=MAX_SIGNAL_AGE_MIN):
            continue
        if signal_key(s) in sent:
            continue
        out.append(s)
    return out


def signal_key(s: Signal) -> str:
    return f"{s.symbol}|{s.side}|{s.time}"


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


BRAND = os.environ.get("SIGNAL_BRAND", "AI SIGNAL")
CORE_CHECKS = 5  # trend H1, trend M15, pullback, candle confirmation, sesi/kekuatan candle
MAX_TRACK_HOURS = 24


def pip_size(symbol: str) -> float:
    s = symbol.upper()
    if "XAU" in s:
        return 0.1
    if "JPY" in s:
        return 0.01
    return 0.0001


def pips(symbol: str, diff: float) -> int:
    return round(diff / pip_size(symbol))


def format_message(s: Signal, comment: str = "") -> str:
    d = _decimals(s.symbol)
    sym = s.symbol.replace("/", "")
    icon = "🟢" if s.side == "BUY" else "🔴"
    myt = dt.datetime.strptime(s.time, "%Y-%m-%d %H:%M") + dt.timedelta(minutes=INTERVAL_MIN, hours=8)
    risk = pips(s.symbol, abs(s.entry - s.sl))
    total = CORE_CHECKS + 3
    score = CORE_CHECKS + len(s.confluences)
    lines = [
        f"🤖 {BRAND}",
        "",
        f"{icon} {sym} {s.side} NOW @ {s.entry:.{d}f}",
        "",
        f"🎯 TP1 : {s.tp1:.{d}f}  (+{risk} pips)",
        f"🎯 TP2 : {s.tp2:.{d}f}  (+{2 * risk} pips)",
        f"❌ SL  : {s.sl:.{d}f}  (-{risk} pips)",
        "",
        f"📊 Confirmation {score}/{total} (Gred {s.grade})",
        f"• {s.pattern} selepas pullback EMA20",
        "• Trend H1 + M15 sehala",
    ]
    lines += [f"• {x}" for x in s.confluences]
    if comment:
        lines += ["", f"🧠 Analisis AI: {comment.strip()}"]
    lines += [
        "",
        "💡 TP1 kena → alih SL ke entry",
        f"⏰ {myt:%d/%m %H:%M} MYT  |  M15",
        "",
        DISCLAIMER,
    ]
    text = "\n".join(lines)
    if len(text) > CAPTION_LIMIT:
        text = text[: CAPTION_LIMIT - 1] + "…"
    return text


# ---------------------------------------------------------------- jejak TP/SL


def open_record(s: Signal, message_id: int | None) -> dict:
    return {
        "key": signal_key(s), "symbol": s.symbol, "side": s.side, "entry": s.entry, "sl": s.sl,
        "tp1": s.tp1, "tp2": s.tp2, "msg_id": message_id, "time": s.time, "tp1_hit": False,
        "checked": s.time,
    }


def track(rec: dict, candles: list[Candle], now: dt.datetime) -> list[tuple[str, float]]:
    """Gerakkan signal terbuka ikut candle baru. Pulangkan event [(jenis, harga)] dan kemas kini rec.

    Jenis: TP1, TP2, SL, BE, EXPIRE. rec["closed"] = True bila tamat.
    Kalau SL dan TP kena dalam candle yang sama, dikira SL (andaian paling teruk).
    """
    fmt = "%Y-%m-%d %H:%M"
    checked = dt.datetime.strptime(rec["checked"], fmt).replace(tzinfo=dt.timezone.utc)
    opened = dt.datetime.strptime(rec["time"], fmt).replace(tzinfo=dt.timezone.utc)
    buy = rec["side"] == "BUY"
    events: list[tuple[str, float]] = []
    for c in candles:
        if c.t <= checked:
            continue
        rec["checked"] = c.t.strftime(fmt)
        hit_sl = c.l <= rec["sl"] if buy else c.h >= rec["sl"]
        hit_tp1 = c.h >= rec["tp1"] if buy else c.l <= rec["tp1"]
        hit_tp2 = c.h >= rec["tp2"] if buy else c.l <= rec["tp2"]
        hit_be = c.l <= rec["entry"] if buy else c.h >= rec["entry"]
        if not rec["tp1_hit"]:
            if hit_sl:
                events.append(("SL", rec["sl"]))
            else:
                if hit_tp1:
                    rec["tp1_hit"] = True
                    events.append(("TP1", rec["tp1"]))
                if hit_tp2:
                    events.append(("TP2", rec["tp2"]))
        elif hit_be:
            events.append(("BE", rec["entry"]))
        elif hit_tp2:
            events.append(("TP2", rec["tp2"]))
        if events and events[-1][0] in ("SL", "TP2", "BE"):
            rec["closed"] = True
            return events
    if candles and now - opened > dt.timedelta(hours=MAX_TRACK_HOURS):
        events.append(("EXPIRE", candles[-1].c))
        rec["closed"] = True
    return events


def format_update(rec: dict, kind: str, price: float) -> str:
    sym = rec["symbol"].replace("/", "")
    sign = 1 if rec["side"] == "BUY" else -1
    p = pips(rec["symbol"], sign * (price - rec["entry"]))
    tp1 = pips(rec["symbol"], abs(rec["tp1"] - rec["entry"]))
    d = _decimals(rec["symbol"])
    if kind == "TP1":
        return f"✅ {sym} {rec['side']} TP1 HIT +{p} pips 🎯\nAlih SL ke entry, biar baki run ke TP2."
    if kind == "TP2":
        return f"✅✅ {sym} {rec['side']} TP2 HIT +{p} pips 🔥\nSignal ditutup. Tahniah yang ikut!"
    if kind == "SL":
        return f"❌ {sym} {rec['side']} kena SL {p} pips\nSignal ditutup. Ikut risk management, tunggu setup seterusnya."
    if kind == "BE":
        return f"🔒 {sym} {rec['side']} kembali ke entry, tutup breakeven.\nTP1 dah lock +{tp1} pips."
    return f"⏹ {sym} {rec['side']} tamat {MAX_TRACK_HOURS} jam, tutup @ {price:.{d}f} ({p:+d} pips)."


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
                "Kau analis forex. Tulis 1-2 ayat ringkas Bahasa Melayu santai yang menerangkan "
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

    det = Detector(candles)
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
    for price, col, lbl in ((s.entry, "#ffffff", "Entry"), (s.sl, dn, "SL"), (s.tp1, up, "TP1"), (s.tp2, up, "TP2")):
        ax.hlines(price, n - 15, n + 6, color=col, linestyles="--", lw=1)
        ax.text(n + 6.3, price, f"{lbl} {price:.{d}f}", color=col, va="center", fontsize=8)
    ax.annotate("▲" if s.side == "BUY" else "▼", (n - 1, view[-1].l if s.side == "BUY" else view[-1].h),
                xytext=(0, -14 if s.side == "BUY" else 8), textcoords="offset points",
                color=up if s.side == "BUY" else dn, ha="center", fontsize=12)
    ax.set_xlim(-1, n + 14)
    ax.set_title(f"{s.symbol} M15  {s.side}  ({s.pattern})", color="white")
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


def send_photo(token: str, chat_id: str, photo: Path, caption: str) -> int | None:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (("chat_id", chat_id), ("caption", caption)):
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


def send_message(token: str, chat_id: str, text: str, reply_to: int | None = None) -> None:
    body: dict = {"chat_id": chat_id, "text": text}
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="cetak signal + simpan chart, tak hantar")
    parser.add_argument("--symbols", default=os.environ.get("SIGNAL_SYMBOLS", "XAU/USD"))
    parser.add_argument("--state-file", default=os.environ.get("SIGNAL_STATE_FILE", "signal_state/state.json"))
    parser.add_argument("--chart-dir", default="signal_charts")
    args = parser.parse_args(argv)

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

    for symbol in [x.strip() for x in args.symbols.split(",") if x.strip()]:
        try:
            candles = closed_only(fetch_candles(symbol), now)
            signals = fresh_signals(candles, symbol, now, sent)
        except Exception as exc:  # noqa: BLE001
            print(f"Error {symbol}: {exc}", file=sys.stderr)
            errors += 1
            continue
        errors += update_open_signals(state, symbol, candles, now, args.dry_run)
        if not signals:
            print(f"{symbol}: tiada setup")
            continue
        for s in signals:
            chart = render_chart(candles, s, chart_dir / f"{symbol.replace('/', '')}_{s.index}.png")
            caption = format_message(s, claude_comment(s))
            if args.dry_run:
                print(caption, f"\n[chart: {chart}]\n")
            else:
                try:
                    msg_id = send_photo(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_SIGNAL_CHAT_ID"], chart, caption)
                    state.setdefault("open", []).append(open_record(s, msg_id))
                except Exception as exc:  # noqa: BLE001
                    print(f"Error hantar {symbol}: {exc}", file=sys.stderr)
                    errors += 1
                    continue
                print(f"Dihantar: {signal_key(s)}")
            sent.add(signal_key(s))
            state.setdefault("sent", []).append(signal_key(s))

    if not args.dry_run:
        save_state(state_path, state)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
