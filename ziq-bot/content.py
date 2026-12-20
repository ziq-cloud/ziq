"""Published ZIQFX posts (outlook / session updates from the public GitHub repo), lot calculator,
/price text and zone-touch alerts for the Telegram bot."""
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from market import MYT

RAW = os.environ.get("CONTENT_BASE",
                     "https://raw.githubusercontent.com/ziq-cloud/ziq/"
                     "claude/xauusd-market-outlook-video-dlsbl6/video-outlook")
DISCLAIMER = "⚠️ Bukan nasihat kewangan. Untuk tujuan pendidikan sahaja."
SESSIONS = [("newyork", "New York"), ("london", "London"), ("asia", "Asia")]
_cache = {}


def fetch(path, ttl=300):
    """Text of a published file, or None if it does not exist. Cached for `ttl` seconds."""
    hit = _cache.get(path)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        with urllib.request.urlopen(f"{RAW}/{path}", timeout=15) as r:
            txt = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        txt = None
    _cache[path] = (time.time(), txt)
    return txt


def trading_days(now=None, n=5):
    """Most recent trading days (Mon–Fri) as YYYY-MM-DD, newest first.
    Before 06:00 MYT the day that just ended (07:00 -> 05:00 window) is still 'today' for posts."""
    now = now or datetime.now(MYT)
    d = now.date() - timedelta(days=1) if now.hour < 6 else now.date()
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out


def latest_outlook(now=None, get=fetch):
    for day in trading_days(now):
        txt = get(f"outlooks/{day}.md")
        if txt:
            return day, txt
    return None, None


def latest_session(now=None, get=fetch):
    for day in trading_days(now, 3):
        for key, name in SESSIONS:
            txt = get(f"updates/{day}-{key}.md")
            if txt:
                return day, name, txt
    return None, None, None


def outlook_reply(now=None, get=fetch):
    now = now or datetime.now(MYT)
    day, txt = latest_outlook(now, get)
    if not txt:
        return "Maaf, outlook belum tersedia. Outlook harian dihantar setiap hari dagangan jam 6:10 pagi. 🙏"
    note = "" if day == trading_days(now)[0] else f"ℹ️ Outlook terkini ({day}). Outlook baharu keluar 6:10 pagi.\n\n"
    return note + txt.strip() + "\n\n" + DISCLAIMER


def session_reply(now=None, get=fetch):
    day, name, txt = latest_session(now, get)
    if not txt:
        return "Maaf, outlook sesi belum tersedia. Ia keluar sebelum sesi Asia (7:47 pagi), London (3:45 petang) dan New York (8:45 malam). 🙏"
    return txt.strip() + "\n\n" + DISCLAIMER


# ---------------------------------------------------------------- /price

def price_text(m5, now=None):
    """Price, change since the trading-day open (07:00 MYT) and day high/low, from M5 bars."""
    last = m5[-1]
    lt = datetime.strptime(last["t"][:16], "%Y-%m-%d %H:%M")
    start = lt.replace(hour=7, minute=0)
    if lt.hour < 7:
        start -= timedelta(days=1)
    s = start.strftime("%Y-%m-%d %H:%M")
    day = [b for b in m5 if b["t"][:16] >= s] or m5[-1:]
    op, hi, lo, px = day[0]["o"], max(b["h"] for b in day), min(b["l"] for b in day), last["c"]
    ch = px - op
    arrow = "🟢 naik" if ch > 0 else "🔴 turun" if ch < 0 else "⚪ tiada perubahan"
    h = lt.hour % 12 or 12
    when = f"{lt.day}/{lt.month} {h}:{lt.minute:02d} {'AM' if lt.hour < 12 else 'PM'}"
    from market import is_market_open_now
    closed = "" if is_market_open_now(now) else "\n🔒 Market tutup sekarang — harga penutupan terakhir."
    return (f"💰 ZIQFX | HARGA GOLD (XAUUSD)\n\n"
            f"📍 Harga: {px:.2f}\n"
            f"{arrow} {abs(ch):.2f} point sejak buka hari ini ({op:.2f})\n"
            f"⬆️ High hari ini: {hi:.2f}\n⬇️ Low hari ini: {lo:.2f}\n"
            f"🕒 {when} waktu Malaysia (M5){closed}\n\n{DISCLAIMER}")


# ---------------------------------------------------------------- /lot

LOT_HELP = ("🧮 ZIQFX | KALKULATOR LOT GOLD\n\n"
            "Format: /lot <modal> <risk %> <SL point>\n"
            "Contoh: /lot 1000 1 5\n"
            "→ modal $1000, risk 1%, stop loss 5 point (contoh entry 3690, SL 3685)\n\n"
            "Nota: 1 point = pergerakan $1 harga gold. 1.00 lot = 100 oz, jadi 1 point = $100 untuk 1 lot "
            "($1 untuk 0.01 lot). Semak contract size broker anda.\n\n" + DISCLAIMER)


def _num(s):
    return float(s.replace("$", "").replace("%", "").replace(",", "").replace("rm", ""))


def lot_reply(text):
    parts = text.lower().split()[1:]
    try:
        bal, risk, sl = (_num(x) for x in parts[:3])
    except (ValueError, TypeError):
        return LOT_HELP
    if len(parts) < 3 or bal <= 0 or sl <= 0 or not 0 < risk <= 100:
        return LOT_HELP
    risk_usd = bal * risk / 100
    raw = risk_usd / (sl * 100)
    lot = int(raw * 100) / 100  # round down to 0.01
    lines = [f"🧮 ZIQFX | KALKULATOR LOT GOLD\n",
             f"💼 Modal: ${bal:,.2f}", f"⚖️ Risk: {risk:g}% = ${risk_usd:,.2f}", f"🛑 Stop loss: {sl:g} point\n"]
    if lot < 0.01:
        lines.append(f"📦 Lot: kurang dari 0.01 (kiraan {raw:.4f}).\n⚠️ Lot minimum 0.01 akan risk "
                     f"${sl:g} ({sl / bal * 100:.1f}% modal). Besarkan modal atau kecilkan SL.")
    else:
        lines.append(f"📦 Lot cadangan: {lot:.2f} lot")
        lines.append(f"💸 Jika SL kena: -${lot * sl * 100:,.2f}")
        if risk > 2:
            lines.append("⚠️ Risk lebih 2% setiap trade adalah tinggi. Ramai trader guna 0.5–1%.")
    lines.append("\nKiraan: 1.00 lot = $100 setiap 1 point. Semak contract size broker anda.\n\n" + DISCLAIMER)
    return "\n".join(lines)


# ---------------------------------------------------------------- zone alerts

RNG = r"(\d{3,5}(?:\.\d+)?)\s*[–-]\s*(\d{3,5}(?:\.\d+)?)"


def outlook_zones(txt):
    """Zones from an outlook: [{num, kind, lo, hi, rng, blocks:[(label, targets)]}]."""
    zones, cur, label = [], None, None
    for line in (txt or "").splitlines():
        c = line.strip()
        m = re.search(rf"ZONE\s*(\d+)\s*[—–-]\s*(RESISTANCE|SUPPORT)\s*{RNG}", c, re.I)
        if m:
            a, b = float(m[3]), float(m[4])
            cur = {"num": int(m[1]), "kind": m[2].upper(), "lo": min(a, b), "hi": max(a, b),
                   "rng": f"{m[3]}–{m[4]}", "blocks": []}
            zones.append(cur)
            label = None
            continue
        if re.match(r"^[━]{3,}", c) or "MAIN MARKET SCENARIO" in c.upper():
            cur = None
            continue
        if not cur:
            continue
        mb = re.search(r"(BUY|SELL)\s+(confirmation|continuation)", c, re.I)
        if mb and c.endswith(":"):
            label = f"{mb[1].upper()} {mb[2].lower()}"
        mt = re.search(r"Target:\s*(.+)$", c)
        if mt and label:
            cur["blocks"].append((label, mt[1].strip()))
            label = None
    return zones


def outlook_start(day):
    """Bars from 06:00 MYT of the outlook day count for alerts."""
    return f"{day} 06:00"


def touched(bar, z):
    return bar["l"] <= z["hi"] and bar["h"] >= z["lo"]


def new_touches(m5, zones, day, sent):
    """Zones whose FIRST touch since the outlook is the latest M5 bar (stateless across restarts),
    minus those already in `sent`."""
    bars = [b for b in m5 if b["t"][:16] >= outlook_start(day)]
    if not bars:
        return []
    last, earlier = bars[-1], bars[:-1]
    if not earlier:  # price already sitting in a zone when the day starts is not a new touch
        return []
    out = []
    for z in zones:
        key = (day, z["num"])
        if key in sent or not touched(last, z):
            continue
        if any(touched(b, z) for b in earlier):
            sent.add(key)
            continue
        out.append(z)
    return out


def alert_text(z, price):
    icon = "🔴" if z["kind"] == "RESISTANCE" else "🟢"
    lines = [f"⚡ ZIQFX ALERT | HARGA MASUK ZON",
             f"\n{icon} ZONE {z['num']} — {z['kind']} {z['rng']}",
             f"📍 Harga sekarang: {price:.2f}\n"]
    for label, tg in z["blocks"]:
        emo = "📈" if label.startswith("BUY") else "📉"
        lines.append(f"{emo} {label}: 🎯 {tg}")
    lines.append("\nIni bukan signal entry. Rujuk outlook pagi (/outlook) dan tunggu confirmation M5/M15 — "
                 "tiada confirmation = NO ENTRY.\n\n" + DISCLAIMER)
    return "\n".join(lines)
