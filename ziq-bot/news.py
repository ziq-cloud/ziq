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


FXM = "https://api.fxmacrodata.com/v1/calendar/usd?limit=100"
TIER_IMPACT = {1: "High", 2: "Medium", 3: "Low"}


def _get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ZIQFX calendar bot)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _from_fxmacrodata(payload):
    """FXMacroData release calendar -> rows shaped like the weekly feed (no forecast/previous)."""
    rows = []
    for e in payload.get("data", []):
        if e.get("event_type") == "treasury_auction" or not e.get("announcement_datetime_utc"):
            continue
        rows.append({"title": e.get("name") or e.get("release", "?"), "country": "USD",
                     "date": e["announcement_datetime_utc"],
                     "impact": TIER_IMPACT.get(e.get("market_tier"), "Low"),
                     "forecast": "", "previous": "", "source": "fxmacrodata"})
    return rows


def _load():
    """Calendar rows: the weekly feed (has forecast/previous), else FXMacroData (times + tier only)."""
    with _lock:
        if _cache["rows"] is not None and time.time() - _cache["t"] < 1800:
            return _cache["rows"]
    rows = None
    try:
        rows = _get_json(FEED, timeout=10)
        if not isinstance(rows, list) or not rows:
            rows = None
    except Exception:
        rows = None
    if rows is None:
        rows = _from_fxmacrodata(_get_json(FXM, timeout=20))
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
            out.append({"dt": dt, "title": r.get("title", "?"), "source": r.get("source", "ff"),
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
    lines = ["📰 ZIQFX | USD HIGH IMPACT NEWS (akan datang)", "⏰ Waktu Malaysia", ""]
    if not rows:
        lines.append("Tiada news high impact USD lagi untuk minggu ini. ✅")
    for r in rows:
        fp = "" if r["source"] == "fxmacrodata" else f" — Forecast {r['forecast']} | Previous {r['previous']}"
        lines.append(f"🔴 {fmt_time(r['dt'])}\n   {r['title']}{fp}")
    if rows and all(r["source"] == "fxmacrodata" for r in rows):
        lines += ["", "ℹ️ Sumber: kalendar rasmi (FXMacroData) — forecast/previous belum tersedia."]
    lines += ["", "⚠️ Elak entry 15 minit sebelum dan selepas news. Spread dan slippage boleh melebar."]
    return "\n".join(lines)


# ---------------------------------------------------------------- /prediction

ALIASES = {
    "nfp": ("non-farm", "nonfarm payroll", "payroll"), "payroll": ("non-farm", "payroll"),
    "cpi": ("cpi", "inflation"), "inflasi": ("cpi", "inflation"), "ppi": ("ppi",), "pce": ("pce",),
    "fomc": ("fomc", "federal funds"), "fed": ("fomc", "federal funds", "powell"),
    "rate": ("fomc", "federal funds"), "kadar": ("fomc", "federal funds"),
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


# ---------------------------------------------------------------- countdown alerts

LEADS = (30, 5)  # minutes before a high-impact USD release
DISCLAIMER = "⚠️ Bukan nasihat kewangan. Untuk tujuan pendidikan sahaja."


def due_alerts(rows, now=None, sent=(), leads=LEADS):
    """Countdown alerts to post now: [{dt, lead, mins, events, keys}].

    For each upcoming release time, the smallest lead whose window has opened (release - lead <= now)
    is due, unless already in `sent`. `keys` marks that lead and every larger one as done, so a bot
    that wakes up late posts one alert, not two."""
    now = now or datetime.now(MYT)
    groups = {}
    for e in upcoming(rows, now, limit=50):
        if e["dt"] > now:
            groups.setdefault(e["dt"], []).append(e)
    out = []
    for dt in sorted(groups):
        secs = (dt - now).total_seconds()
        hit = [lead for lead in leads if secs <= lead * 60]
        if not hit:
            continue
        lead = min(hit)
        stamp = dt.isoformat()
        if (stamp, lead) in sent:
            continue
        out.append({"dt": dt, "lead": lead, "mins": max(1, int(-(-secs // 60))), "events": groups[dt],
                    "keys": [(stamp, x) for x in hit]})
    return out


def _nearest(zones, price):
    below = [z for z in zones if z["hi"] < price]
    above = [z for z in zones if z["lo"] > price]
    inside = [z for z in zones if z["lo"] <= price <= z["hi"]]
    res = min(above, key=lambda z: z["lo"] - price, default=None)
    sup = min(below, key=lambda z: price - z["hi"], default=None)
    return inside, res, sup


def news_alert_text(alert, price=None, zones=()):
    """Group post for one countdown alert; zones/price (from today's outlook) are optional."""
    lines = [f"⏰ ZIQFX NEWS ALERT | {alert['mins']} MINIT LAGI", f"🗓 {fmt_time(alert['dt'])} (waktu Malaysia)", ""]
    for e in alert["events"]:
        lines.append(f"🔴 USD — {e['title']}")
        if e["source"] != "fxmacrodata" and (e["forecast"] != "—" or e["previous"] != "—"):
            lines.append(f"   Forecast {e['forecast']} | Previous {e['previous']}")
        s = expectation(e)
        if s:
            lines.append("   Jangkaan: USD lebih kuat → gold cenderung tertekan" if s > 0 else
                         "   Jangkaan: USD lebih lemah → gold cenderung disokong")
    if price is not None and zones:
        inside, res, sup = _nearest(zones, price)
        lines += ["", f"📍 Harga sekarang: {price:.2f}"]
        for z in inside:
            lines.append(f"⚠️ Harga dalam ZONE {z['num']} — {z['kind']} {z['rng']}")
        if res:
            lines.append(f"🔴 Resistance terdekat: ZONE {res['num']} {res['rng']}")
        if sup:
            lines.append(f"🟢 Support terdekat: ZONE {sup['num']} {sup['rng']}")
    lines += ["", "🚫 Elak entry baru 15 minit sebelum dan selepas news. Spread dan slippage boleh melebar.",
              "🛡 Yang ada posisi: pastikan SL dah set atau kecilkan lot.", "", DISCLAIMER]
    return "\n".join(lines)
