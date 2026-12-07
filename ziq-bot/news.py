"""Upcoming high-impact USD news (public weekly calendar feed, cached)."""
import json
import threading
import time
import urllib.request
from datetime import datetime, timedelta

from market import MYT

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
_cache = {"t": 0, "rows": None}
_lock = threading.Lock()


def _load():
    with _lock:
        if _cache["rows"] is not None and time.time() - _cache["t"] < 1800:
            return _cache["rows"]
    req = urllib.request.Request(FEED, headers={"User-Agent": "Mozilla/5.0 (calendar bot)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        rows = json.loads(r.read().decode())
    with _lock:
        _cache.update(t=time.time(), rows=rows)
    return rows


def upcoming(rows, now=None, limit=8):
    """High-impact USD rows from one hour ago onwards, in Malaysia time."""
    now = now or datetime.now(MYT)
    out = []
    for r in rows:
        if r.get("country") != "USD" or r.get("impact") != "High":
            continue
        try:
            dt = datetime.fromisoformat(r["date"]).astimezone(MYT)
        except (KeyError, ValueError):
            continue
        if dt >= now - timedelta(hours=1):
            out.append({"dt": dt, "title": r.get("title", "?"),
                        "forecast": r.get("forecast") or "—", "previous": r.get("previous") or "—"})
    out.sort(key=lambda x: x["dt"])
    return out[:limit]


HARI = ["Isnin", "Selasa", "Rabu", "Khamis", "Jumaat", "Sabtu", "Ahad"]


def fmt_time(dt):
    h = dt.hour % 12 or 12
    ap = "AM" if dt.hour < 12 else "PM"
    return f"{HARI[dt.weekday()]} {dt.day}/{dt.month} • {h}:{dt.minute:02d} {ap}"


def news_text(now=None):
    try:
        rows = upcoming(_load(), now)
    except Exception:
        return ("📰 ZIQFX | USD HIGH IMPACT NEWS\n\n"
                "Maaf, kalendar ekonomi tak dapat diambil sekarang. Cuba lagi sebentar.")
    lines = ["📰 ZIQFX | USD HIGH IMPACT NEWS (minggu ini)", "⏰ Waktu Malaysia", ""]
    if not rows:
        lines.append("Tiada news high impact USD lagi untuk minggu ini. ✅")
    for r in rows:
        lines.append(f"🔴 {fmt_time(r['dt'])}\n   {r['title']} — Forecast {r['forecast']} | Previous {r['previous']}")
    lines += ["", "⚠️ Elak entry 15 minit sebelum dan selepas news. Spread dan slippage boleh melebar."]
    return "\n".join(lines)


# ---------------------------------------------------------------- /prediction

ALIASES = {
    "nfp": ("non-farm", "nonfarm"), "payroll": ("non-farm", "nonfarm"),
    "cpi": ("cpi",), "inflasi": ("cpi",), "ppi": ("ppi",), "pce": ("pce",),
    "fomc": ("fomc", "federal funds"), "fed": ("fomc", "federal funds", "powell"),
    "gdp": ("gdp",), "retail": ("retail",), "jolts": ("jolts", "job openings"),
    "claims": ("claims",), "unemployment": ("unemployment",), "ism": ("ism",),
}
# releases where a HIGHER number means a WEAKER economy / weaker USD
INVERSE = ("unemployment", "claims")


def num(v):
    """'90K' -> 90000.0, '-0.1%' -> -0.1, '—'/'' -> None."""
    if not v or v in ("—", "-"):
        return None
    s = str(v).strip().replace(",", "").replace("%", "")
    mult = 1.0
    if s and s[-1] in "KMBT":
        mult = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[s[-1]]
        s = s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def next_release(rows, now=None, words=()):
    """Events of the nearest upcoming high-impact USD release time (optionally matching keywords)."""
    keys = []
    for w in words:
        keys += list(ALIASES.get(w.lower(), ()))
    now = now or datetime.now(MYT)
    evs = [e for e in upcoming(rows, now, limit=50) if e["dt"] >= now]
    if keys:
        evs = [e for e in evs if any(k in e["title"].lower() for k in keys)]
    if not evs:
        return []
    t0 = evs[0]["dt"]
    return [e for e in evs if e["dt"] == t0]


def expectation(ev):
    """Market expectation from forecast vs previous, in USD terms: +1 stronger, -1 weaker, 0 flat/unknown."""
    f, p = num(ev["forecast"]), num(ev["previous"])
    if f is None or p is None or f == p:
        return 0
    s = 1 if f > p else -1
    if any(k in ev["title"].lower() for k in INVERSE):
        s = -s
    return s


def release_events(words=(), now=None):
    return next_release(_load(), now, words)
