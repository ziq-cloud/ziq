"""Animated, illustrative candlestick charts for education videos.

Every chart is synthetic (made-up prices) and exists only to illustrate a concept.
A visual is described in the video script as e.g. {"type": "zone", "kind": "support"}.

Types:
  trend        {"dir": "up"|"down"}                       swings labelled HH/HL or LH/LL
  zone         {"kind": "support"|"resistance"|"demand"|"supply"}
  breakout     {"dir": "up"|"down"}
  pattern      {"name": "bullish_engulfing"|"bearish_engulfing"|"pin_bar"|"doji"}
  rr           {"dir": "buy"|"sell", "ratio": 2}           entry / SL / TP boxes
  timeframes   {"frames": ["H4","H1","M15"]}              three panels, top-down
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

GREEN, RED = (60, 200, 140), (224, 84, 88)
GOLD, WHITE, MUTED = (232, 186, 96), (245, 245, 245), (150, 158, 175)
PANEL, GRID = (16, 22, 36), (36, 44, 64)
FONT_DIR = "/usr/share/fonts/opentype/inter/"
_fonts: dict = {}

TYPES = ("trend", "zone", "breakout", "pattern", "rr", "timeframes")


def _font(weight: str, size: int):
    if (weight, size) not in _fonts:
        try:
            _fonts[(weight, size)] = ImageFont.truetype(f"{FONT_DIR}Inter-{weight}.otf", size)
        except OSError:
            _fonts[(weight, size)] = ImageFont.load_default(size)
    return _fonts[(weight, size)]


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def candles_from(waypoints, steps, seed=1, noise=0.9):
    """Build OHLC candles that walk through the given price waypoints."""
    rng = np.random.default_rng(seed)
    closes = []
    for (a, b), k in zip(zip(waypoints[:-1], waypoints[1:]), steps):
        for i in range(1, k + 1):
            closes.append(a + (b - a) * i / k + rng.normal(0, noise))
    out, o = [], float(waypoints[0])
    for c in closes:
        h = max(o, c) + abs(rng.normal(0, noise * 0.7))
        lo = min(o, c) - abs(rng.normal(0, noise * 0.7))
        out.append([o, h, lo, float(c)])
        o = float(c)
    return out


def _turning_points(steps):
    idx, s = [], 0
    for k in steps[:-1]:
        s += k
        idx.append(s - 1)
    return idx


# ------------------------------------------------------------------ chart specs
def spec_trend(direction="up"):
    up = direction != "down"
    wp = [20, 45, 33, 62, 50, 82, 70, 92] if up else [92, 67, 79, 50, 62, 32, 44, 18]
    steps = [6, 4, 6, 4, 6, 4, 5]
    cs = candles_from(wp, steps, seed=3)
    ann = []
    for j, i in enumerate(_turning_points(steps)):
        high = (j % 2 == 0) if up else (j % 2 == 1)
        if up:
            txt = "HH" if high else "HL"
        else:
            txt = "LH" if high else "LL"
        ann.append({"t": "label", "i": i, "price": cs[i][1] if high else cs[i][2], "text": txt,
                    "pos": "above" if high else "below", "at": (i + 1) / len(cs)})
    ann.append({"t": "arrow", "i0": 2, "p0": wp[0] + 4, "i1": len(cs) - 3, "p1": wp[-1] - 6,
                "color": GREEN if up else RED, "at": 0.9})
    title = "UPTREND" if up else "DOWNTREND"
    return {"candles": cs, "ann": ann, "title": title}


def spec_zone(kind="support"):
    low = kind in ("support", "demand")
    if low:
        wp, steps = [70, 30, 55, 31, 60, 32, 80], [7, 5, 5, 5, 5, 8]
        z = (26, 34)
    else:
        wp, steps = [30, 70, 45, 69, 40, 68, 20], [7, 5, 5, 5, 5, 8]
        z = (66, 74)
    cs = candles_from(wp, steps, seed=5, noise=0.8)
    col = GREEN if low else RED
    label = {"support": "SUPPORT", "resistance": "RESISTANCE", "demand": "DEMAND ZONE", "supply": "SUPPLY ZONE"}[kind]
    ann = [{"t": "zone", "y0": z[0], "y1": z[1], "color": col, "text": label, "at": 0.2}]
    for i in _turning_points(steps)[::2]:
        ann.append({"t": "ring", "i": i, "price": cs[i][2] if low else cs[i][1], "color": col,
                    "at": (i + 1) / len(cs)})
    return {"candles": cs, "ann": ann, "title": label}


def spec_breakout(direction="up"):
    up = direction != "down"
    lvl = 70 if up else 30
    wp = [40, 69, 55, 69, 57, 68, 58, 90] if up else [60, 31, 45, 31, 43, 32, 42, 10]
    steps = [6, 4, 4, 4, 4, 3, 6]
    cs = candles_from(wp, steps, seed=8, noise=0.7)
    bi = sum(steps[:-1]) + 1
    o = cs[bi - 1][3]
    c = lvl + (8 if up else -8)
    cs[bi] = [o, max(o, c) + 1, min(o, c) - 1, c]
    for k in range(bi + 1, len(cs)):  # keep continuation beyond the level
        if (cs[k][3] < lvl) if up else (cs[k][3] > lvl):
            d = (lvl + 4 - cs[k][3]) if up else (lvl - 4 - cs[k][3])
            cs[k] = [v + d for v in cs[k]]
    ann = [{"t": "hline", "y": lvl, "color": RED if up else GREEN,
            "text": "RESISTANCE" if up else "SUPPORT", "at": 0.15},
           {"t": "label", "i": bi, "price": cs[bi][1] if up else cs[bi][2], "text": "BREAKOUT",
            "pos": "above" if up else "below", "color": GOLD, "at": (bi + 1) / len(cs)}]
    return {"candles": cs, "ann": ann, "title": "BREAKOUT"}


def spec_pattern(name="bullish_engulfing"):
    bull = name in ("bullish_engulfing", "pin_bar")
    wp = [80, 40] if bull else [20, 60]
    if name == "doji":
        wp = [80, 50]
    cs = candles_from(wp, [14], seed=11, noise=0.8)
    last = cs[-1][3]
    if name == "bullish_engulfing":
        cs.append([last + 0.5, last + 1.2, last - 3.2, last - 2.5])
        cs.append([last - 3.2, last + 6.5, last - 3.6, last + 6.0])
        hi, label = (len(cs) - 2, len(cs) - 1), "BULLISH ENGULFING"
    elif name == "bearish_engulfing":
        cs.append([last - 0.5, last + 3.2, last - 1.2, last + 2.5])
        cs.append([last + 3.2, last + 3.6, last - 6.5, last - 6.0])
        hi, label = (len(cs) - 2, len(cs) - 1), "BEARISH ENGULFING"
    elif name == "pin_bar":
        cs.append([last, last + 1.6, last - 12, last + 1.2])
        hi, label = (len(cs) - 1, len(cs) - 1), "PIN BAR"
    else:
        cs.append([last, last + 6, last - 6, last + 0.15])
        hi, label = (len(cs) - 1, len(cs) - 1), "DOJI"
    follow = candles_from([cs[-1][3], cs[-1][3] + (14 if bull else -14) * (0 if name == "doji" else 1) + 0.01],
                          [5], seed=12, noise=0.7)
    cs += follow
    ann = [{"t": "box", "i0": hi[0], "i1": hi[1], "color": GOLD, "text": label,
            "pos": "below" if bull or name == "doji" else "above",
            "at": (hi[1] + 1) / len(cs)}]
    return {"candles": cs, "ann": ann, "title": label}


def spec_rr(direction="buy", ratio=2):
    buy = direction != "sell"
    wp = [60, 40, 48] if buy else [40, 60, 52]
    cs = candles_from(wp, [10, 4], seed=21, noise=0.7)
    entry = cs[-1][3]
    risk = 8
    sl = entry - risk if buy else entry + risk
    tp = entry + risk * ratio if buy else entry - risk * ratio
    cs += candles_from([entry, sl + (2 if buy else -2), tp + (1 if buy else -1)], [3, 7], seed=22, noise=0.6)
    ent_i = 13
    ann = [{"t": "rr", "i": ent_i, "entry": entry, "sl": sl, "tp": tp, "ratio": ratio, "at": (ent_i + 1) / len(cs)}]
    return {"candles": cs, "ann": ann, "title": f"RISK : REWARD  1 : {ratio}"}


def spec_timeframes(frames=("H4", "H1", "M15")):
    frames = list(frames)[:3] or ["H4", "H1", "M15"]
    subs = [spec_trend("up"), spec_zone("support"), spec_pattern("bullish_engulfing")]
    notes = ["Arah trend", "Zon penting", "Signal entry"]
    return {"panels": [{"tf": f, "spec": s, "note": n} for f, s, n in zip(frames, subs, notes)],
            "title": " > ".join(frames)}


def build(visual: dict) -> dict:
    t = visual.get("type")
    if t == "trend":
        return spec_trend(visual.get("dir", "up"))
    if t == "zone":
        return spec_zone(visual.get("kind", "support"))
    if t == "breakout":
        return spec_breakout(visual.get("dir", "up"))
    if t == "pattern":
        return spec_pattern(visual.get("name", "bullish_engulfing"))
    if t == "rr":
        return spec_rr(visual.get("dir", "buy"), int(visual.get("ratio", 2)))
    if t == "timeframes":
        return spec_timeframes(visual.get("frames", ["H4", "H1", "M15"]))
    raise ValueError(f"visual type tidak dikenali: {t} (pilih: {', '.join(TYPES)})")


# ------------------------------------------------------------------ drawing
def _draw_candles(d, spec, box, p, compact=False):
    x0, y0, x1, y1 = box
    cs = spec["candles"]
    lo = min(c[2] for c in cs)
    hi = max(c[1] for c in cs)
    for a in spec.get("ann", []):
        if a["t"] == "rr":
            lo, hi = min(lo, a["sl"], a["tp"]), max(hi, a["sl"], a["tp"])
    pad = (hi - lo) * 0.12
    lo, hi = lo - pad, hi + pad
    n = len(cs)
    cw = (x1 - x0) / n

    def X(i):
        return x0 + cw * (i + 0.5)

    def Y(v):
        return y1 - (v - lo) / (hi - lo) * (y1 - y0)

    for k in range(1, 5):
        gy = y0 + (y1 - y0) * k / 5
        d.line([(x0, gy), (x1, gy)], fill=GRID, width=1)
    vis = n * min(1.0, p / 0.75)
    # zones / lines go behind candles
    fsz = 22 if compact else 30
    for a in spec.get("ann", []):
        aa = _ease((p - a["at"] * 0.75) / 0.12) if a["t"] in ("zone", "hline") else 0
        if a["t"] == "zone" and aa > 0:
            c = a["color"]
            d.rectangle([x0, Y(a["y1"]), x1, Y(a["y0"])], fill=c + (int(60 * aa),), outline=c + (int(200 * aa),), width=2)
            d.text((x1 - 12, Y(a["y1"]) - 6), a["text"], font=_font("ExtraBold", fsz), fill=c + (int(255 * aa),), anchor="rd")
        if a["t"] == "hline" and aa > 0:
            c = a["color"]
            for sx in range(int(x0), int(x1), 28):
                d.line([(sx, Y(a["y"])), (min(sx + 16, x1), Y(a["y"]))], fill=c + (int(230 * aa),), width=4)
            d.text((x0 + 12, Y(a["y"]) - 8), a["text"], font=_font("ExtraBold", fsz), fill=c + (int(255 * aa),), anchor="ld")
    for i, (o, h, l, c) in enumerate(cs):
        f = vis - i
        if f <= 0:
            break
        f = min(1.0, f)
        col = (GREEN if c >= o else RED) + (int(255 * f),)
        cc = o + (c - o) * f
        d.line([(X(i), Y(h)), (X(i), Y(l))], fill=col, width=2 if compact else 3)
        top, bot = Y(max(o, cc)), Y(min(o, cc))
        d.rectangle([X(i) - cw * 0.32, top, X(i) + cw * 0.32, max(bot, top + 2)], fill=col)
    for a in spec.get("ann", []):
        aa = _ease((p - a["at"] * 0.75) / 0.12)
        if aa <= 0 or a["t"] in ("zone", "hline"):
            continue
        A = int(255 * aa)
        if a["t"] == "label":
            c = a.get("color", WHITE)
            y = Y(a["price"]) + (-14 if a["pos"] == "above" else 14)
            d.text((X(a["i"]), y), a["text"], font=_font("ExtraBold", fsz), fill=c + (A,),
                   anchor="md" if a["pos"] == "above" else "ma")
        elif a["t"] == "ring":
            r = 26 if not compact else 16
            d.ellipse([X(a["i"]) - r, Y(a["price"]) - r, X(a["i"]) + r, Y(a["price"]) + r],
                      outline=a["color"] + (A,), width=4)
        elif a["t"] == "arrow":
            c = a["color"]
            xa, ya, xb, yb = X(a["i0"]), Y(a["p0"]), X(a["i1"]), Y(a["p1"])
            xb, yb = xa + (xb - xa) * aa, ya + (yb - ya) * aa
            d.line([(xa, ya), (xb, yb)], fill=c + (220,), width=6 if not compact else 4)
            ang = np.arctan2(yb - ya, xb - xa)
            s = 26 if not compact else 16
            pts = [(xb, yb), (xb - s * np.cos(ang - 0.45), yb - s * np.sin(ang - 0.45)),
                   (xb - s * np.cos(ang + 0.45), yb - s * np.sin(ang + 0.45))]
            d.polygon(pts, fill=c + (220,))
        elif a["t"] == "box":
            i0, i1 = a["i0"], a["i1"]
            bh = max(cs[i][1] for i in range(i0, i1 + 1))
            bl = min(cs[i][2] for i in range(i0, i1 + 1))
            m = 10
            d.rounded_rectangle([X(i0) - cw * 0.6 - m, Y(bh) - m, X(i1) + cw * 0.6 + m, Y(bl) + m], radius=12,
                                outline=a["color"] + (A,), width=4)
            txt = a["text"].split()[-1] if compact else a["text"]
            below = a.get("pos") == "below"
            d.text((X((i0 + i1) / 2), Y(bl) + m + 10 if below else Y(bh) - m - 10), txt,
                   font=_font("ExtraBold", fsz), fill=a["color"] + (A,), anchor="ma" if below else "md")
        elif a["t"] == "rr":
            xe = X(a["i"]) - cw * 0.5
            for lvl, col, txt in ((a["tp"], GREEN, f"TP  ({a['ratio']}R)"), (a["sl"], RED, "SL  (1R)")):
                d.rectangle([xe, min(Y(lvl), Y(a["entry"])), x1, max(Y(lvl), Y(a["entry"]))],
                            fill=col + (int(55 * aa),), outline=col + (int(180 * aa),), width=2)
                d.text((x1 - 12, Y(lvl) + (8 if lvl < a["entry"] else -8)), txt, font=_font("ExtraBold", fsz),
                       fill=col + (A,), anchor="ra" if lvl < a["entry"] else "rd")
            d.line([(xe, Y(a["entry"])), (x1, Y(a["entry"]))], fill=WHITE + (A,), width=3)
            d.text((xe + 10, Y(a["entry"]) - 8), "ENTRY", font=_font("ExtraBold", fsz), fill=WHITE + (A,), anchor="ld")


def draw_chart(spec: dict, p: float, size=(960, 800)) -> Image.Image:
    """Return an RGBA image of the chart at animation progress p (0..1)."""
    w, h = size
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=28, fill=PANEL + (240,), outline=GRID + (255,), width=2)
    d.text((28, 26), spec.get("title", ""), font=_font("ExtraBold", 30), fill=GOLD, anchor="la")
    d.text((w - 28, 30), "ilustrasi", font=_font("Medium", 22), fill=MUTED, anchor="ra")
    if "panels" in spec:
        n = len(spec["panels"])
        gap = 16
        pw = (w - 40 - gap * (n - 1)) / n
        for k, pan in enumerate(spec["panels"]):
            px0 = 20 + k * (pw + gap)
            pp = (p - k / n * 0.85) * n / 0.85
            if pp <= 0:
                continue
            a = int(255 * _ease(pp / 0.15))
            d.rounded_rectangle([px0, 80, px0 + pw, h - 20], radius=18, fill=(22, 30, 48, a), outline=GOLD + (a,), width=3)
            d.text((px0 + pw / 2, 110), pan["tf"], font=_font("Black", 34), fill=GOLD + (a,), anchor="mm")
            d.text((px0 + pw / 2, h - 46), pan["note"], font=_font("Bold", 22), fill=WHITE + (a,), anchor="mm")
            _draw_candles(d, pan["spec"], (px0 + 10, 140, px0 + pw - 10, h - 80), min(1.0, pp), compact=True)
    else:
        _draw_candles(d, spec, (24, 80, w - 24, h - 24), p)
    return img
