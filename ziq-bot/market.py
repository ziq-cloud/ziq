"""XAU/USD data + analysis for the ZIQFX Telegram bot.

Prices come from Twelve Data (time_series). Analysis is rule-based:
EMA20/EMA50 trend, swing structure (HH/HL vs LH/LL), ATR14 and support/resistance
zones built by clustering swing points plus the previous day's high/low.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

MYT = timezone(timedelta(hours=8))
TD_URL = "https://api.twelvedata.com/time_series"
TD_KEY = os.environ.get("TWELVEDATA_API_KEY", "proxy-injected").strip()

# timeframe -> (Twelve Data interval, bars, cache seconds, swing half-width)
TFS = {
    "d1": ("1day", 150, 3600, 2),
    "h4": ("4h", 300, 1800, 2),
    "h1": ("1h", 300, 900, 2),
    "m30": ("30min", 300, 900, 2),
    "m15": ("15min", 500, 600, 3),
    "m5": ("5min", 1000, 300, 3),
}
ORDER = ["d1", "h4", "h1", "m30", "m15", "m5"]
# zone lookback (bars) and candles drawn on the chart per timeframe
ZONE_LOOKBACK = {"d1": 60, "h4": 90, "h1": 120, "m30": 120, "m15": 120, "m5": 150}
CHART_BARS = {"d1": 45, "h4": 60, "h1": 80, "m30": 80, "m15": 90, "m5": 100}
LABEL = {"d1": "D1", "h4": "H4", "h1": "H1", "m30": "M30", "m15": "M15", "m5": "M5"}

_cache = {}
_lock = threading.Lock()


class DataError(Exception):
    pass


# ---------------------------------------------------------------- data

def market_open(ts):
    """Gold is closed roughly Sat 06:00 -> Mon 07:00 Malaysia time; drop the feed's filler bars."""
    if len(ts) <= 10:
        return datetime.strptime(ts[:10], "%Y-%m-%d").weekday() < 5
    dt = datetime.strptime(ts[:16], "%Y-%m-%d %H:%M")
    wd, hr = dt.weekday(), dt.hour
    if wd == 6 or (wd == 5 and hr >= 6) or (wd == 0 and hr < 7):
        return False
    return True


def is_market_open_now(now=None):
    now = now or datetime.now(MYT)
    return market_open(now.strftime("%Y-%m-%d %H:%M"))


_calls = []
_rl = threading.Lock()


def _rate_limit(per_min=7):
    """Twelve Data free tier allows 8 requests per minute; stay under it."""
    with _rl:
        while True:
            now = time.time()
            while _calls and now - _calls[0] > 61:
                _calls.pop(0)
            if len(_calls) < per_min:
                _calls.append(now)
                return
            time.sleep(61 - (now - _calls[0]))


def _fetch(tf):
    iv, n, _, _ = TFS[tf]
    q = urllib.parse.urlencode({"symbol": "XAU/USD", "interval": iv, "outputsize": n,
                                "timezone": "Asia/Kuala_Lumpur", "order": "ASC"})
    req = urllib.request.Request(f"{TD_URL}?{q}", headers={"Authorization": f"apikey {TD_KEY}"})
    last = None
    for attempt in range(3):
        _rate_limit()
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                d = json.loads(r.read().decode())
            if d.get("status") == "ok":
                bars = [{"t": v["datetime"], "o": float(v["open"]), "h": float(v["high"]),
                         "l": float(v["low"]), "c": float(v["close"])} for v in d["values"]]
                bars = [b for b in bars if market_open(b["t"])]
                if bars:
                    return bars
            last = d.get("message", "empty response")
        except Exception as e:  # network / JSON errors -> retry
            last = str(e)
        time.sleep(4 * (attempt + 1))
    raise DataError(f"{tf}: {last}")


def bars(tf):
    """Cached candles for a timeframe (refreshed after the TF's cache window)."""
    with _lock:
        hit = _cache.get(tf)
        if hit and time.time() - hit[0] < TFS[tf][2]:
            return hit[1]
    data = _fetch(tf)
    with _lock:
        _cache[tf] = (time.time(), data)
    return data


# ---------------------------------------------------------------- analysis

def ema(vals, n):
    k = 2 / (n + 1)
    out, e = [], vals[0]
    for v in vals:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def atr(bs, n=14):
    trs = []
    for i, b in enumerate(bs):
        pc = bs[i - 1]["c"] if i else b["o"]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
    tail = trs[-n:]
    return sum(tail) / len(tail)


def swings(bs, k=2):
    hs, ls = [], []
    for i in range(k, len(bs) - k):
        win = bs[i - k:i + k + 1]
        if bs[i]["h"] == max(b["h"] for b in win):
            hs.append(bs[i]["h"])
        if bs[i]["l"] == min(b["l"] for b in win):
            ls.append(bs[i]["l"])
    return hs, ls


def structure(hs, ls):
    if len(hs) < 2 or len(ls) < 2:
        return 0, "belum jelas"
    hh, hl = hs[-1] > hs[-2], ls[-1] > ls[-2]
    if hh and hl:
        return 1, "bullish (HH + HL)"
    if not hh and not hl:
        return -1, "bearish (LH + LL)"
    return 0, "bercampur (" + ("HH" if hh else "LH") + " + " + ("HL" if hl else "LL") + ")"


def zones(bs, k=2, lookback=60, max_each=4):
    """Support/resistance zones around the last close.

    Candidate levels: swing highs/lows in the last `lookback` bars plus the highs/lows of
    the last k bars (not yet confirmed as swings). Levels within 0.35*ATR are merged into
    one zone (a zone spans at most 0.6*ATR); a zone is never thinner than 0.12*ATR.
    """
    price = bs[-1]["c"]
    a = atr(bs)
    recent = bs[-lookback:]
    hs, ls = swings(recent, k)
    levels = hs + ls + [b["h"] for b in recent[-k:]] + [b["l"] for b in recent[-k:]]
    levels.sort()
    groups = []
    for lv in levels:
        if groups and lv - groups[-1][-1] <= 0.35 * a and lv - groups[-1][0] <= 0.6 * a:
            groups[-1].append(lv)
        else:
            groups.append([lv])
    zs = []
    for g in groups:
        lo, hi = min(g), max(g)
        if hi - lo < 0.12 * a:
            mid = (lo + hi) / 2
            lo, hi = mid - 0.06 * a, mid + 0.06 * a
        zs.append({"lo": round(lo, 2), "hi": round(hi, 2), "touches": len(g)})
    # keep zones visibly apart: at least 0.4 ATR or 0.25% of price, whichever is larger
    gap = max(0.4 * a, 0.0025 * price)

    def pick(cands, far):
        out = []
        for zn in cands:
            if all(abs(far(zn) - far(o)) >= gap for o in out):
                out.append(zn)
            if len(out) == max_each:
                break
        return out

    sup = pick(sorted([z for z in zs if (z["lo"] + z["hi"]) / 2 < price], key=lambda z: -z["hi"]), lambda z: z["hi"])
    res = pick(sorted([z for z in zs if (z["lo"] + z["hi"]) / 2 >= price], key=lambda z: z["lo"]), lambda z: z["lo"])
    return sup, res


def tf_state(bs, k=2):
    closes = [b["c"] for b in bs]
    e20, e50 = ema(closes, 20)[-1], ema(closes, 50)[-1]
    last = closes[-1]
    if last > e20 > e50:
        trend, ts = "bullish", 1
    elif last < e20 < e50:
        trend, ts = "bearish", -1
    else:
        trend, ts = "neutral", 0
    hs, ls = swings(bs, k)
    ss, stxt = structure(hs, ls)
    return {"close": last, "ema20": e20, "ema50": e50, "trend": trend, "trend_score": ts,
            "structure": stxt, "structure_score": ss, "atr": atr(bs),
            "last_high": hs[-1] if hs else None, "last_low": ls[-1] if ls else None}


def _score(states, tfs):
    return sum(states[t]["trend_score"] + states[t]["structure_score"] for t in tfs)


def _lab(s, hi):
    return "BULLISH" if s >= hi else "BEARISH" if s <= -hi else "NEUTRAL"


def bias_from(states):
    """Main bias from D1+H4, intraday from H1+M30, entry timing from M15+M5."""
    return (_lab(_score(states, ("d1", "h4")), 2), _lab(_score(states, ("h1", "m30")), 2),
            _lab(_score(states, ("m15", "m5")), 2))


def focus_for(main, intra):
    if main == "BULLISH" and intra != "BEARISH":
        return "BUY ON DIP"
    if main == "BEARISH" and intra != "BULLISH":
        return "SELL ON RALLY"
    if intra == "BULLISH":
        return "BUY ON DIP (intraday)"
    if intra == "BEARISH":
        return "SELL ON RALLY (intraday)"
    return "TUNGGU BREAKOUT"


# ---------------------------------------------------------------- snapshot

def session_hl(m5):
    """High/low of the current trading day (07:00 MYT -> next 05:00) from M5 bars."""
    last = datetime.strptime(m5[-1]["t"][:16], "%Y-%m-%d %H:%M")
    start = last.replace(hour=7, minute=0)
    if last.hour < 7:
        start -= timedelta(days=1)
    s = start.strftime("%Y-%m-%d %H:%M")
    day = [b for b in m5 if b["t"][:16] >= s] or m5[-1:]
    return max(b["h"] for b in day), min(b["l"] for b in day)


def snapshot():
    """Fetch every timeframe and return the full analysis used by the bot commands."""
    data = {tf: bars(tf) for tf in ORDER}
    states = {tf: tf_state(data[tf], TFS[tf][3]) for tf in ORDER}
    main, intra, entry = bias_from(states)
    zs = {tf: zones(data[tf], TFS[tf][3], ZONE_LOOKBACK[tf], 4 if tf == "d1" else 3) for tf in ORDER}
    last = data["m5"][-1]
    d1 = data["d1"]
    return {
        "bars": data, "states": states, "zones": zs,
        "main": main, "intra": intra, "entry": entry, "focus": focus_for(main, intra),
        "price": last["c"], "time": last["t"],
        "day_high": session_hl(data["m5"])[0], "day_low": session_hl(data["m5"])[1],
        "prev_high": d1[-2]["h"], "prev_low": d1[-2]["l"],
        "d1_sup": zs["d1"][0], "d1_res": zs["d1"][1], "h1_sup": zs["h1"][0], "h1_res": zs["h1"][1],
        "open": is_market_open_now(),
    }
