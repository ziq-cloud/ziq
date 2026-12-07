"""Render a candle chart with marked support/resistance zones (PNG bytes)."""
import io
import math
import os
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
PLOT_L, PLOT_R, PLOT_T, PLOT_B = 10, 1170, 92, 660
BG = (11, 12, 16)
UP, DN = (38, 166, 154), (239, 83, 80)
GRID, AXIS, TXT, SUB = (34, 36, 44), (190, 194, 204), (236, 238, 242), (140, 145, 158)
GOLD = (240, 185, 60)

_FONT_DIRS = [
    "/usr/share/fonts/opentype/inter/Inter-{}.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-{}.ttf",
]
_DEJAVU = {"Bold": "-Bold", "Medium": "", "Regular": ""}
_LIB = {"Bold": "Bold", "Medium": "Regular", "Regular": "Regular"}
_font_cache = {}


def font(weight, size):
    key = (weight, size)
    if key in _font_cache:
        return _font_cache[key]
    names = [_FONT_DIRS[0].format(weight), _FONT_DIRS[1].format(_DEJAVU[weight]),
             _FONT_DIRS[2].format(_LIB[weight]),
             os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", f"{weight}.ttf")]
    f = None
    for n in names:
        if os.path.exists(n):
            f = ImageFont.truetype(n, size)
            break
    if f is None:
        f = ImageFont.load_default(size)
    _font_cache[key] = f
    return f


def nice_step(rng, n=7):
    raw = rng / n
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _label_time(ts, daily):
    if daily or len(ts) <= 10:
        return datetime.strptime(ts[:10], "%Y-%m-%d").strftime("%d %b")
    return datetime.strptime(ts[:16], "%Y-%m-%d %H:%M").strftime("%d %b %H:%M")


def render(bs, sup, res, title, subtitle, n=60):
    """bs: candles; sup/res: [{'lo','hi'}...]; returns PNG bytes."""
    bs = bs[-n:]
    daily = len(bs[0]["t"]) <= 10
    zl = [z["lo"] for z in sup + res] + [b["l"] for b in bs]
    zh = [z["hi"] for z in sup + res] + [b["h"] for b in bs]
    lo, hi = min(zl), max(zh)
    pad = (hi - lo) * 0.05
    top, bot = hi + pad, lo - pad
    k = (PLOT_B - PLOT_T) / (top - bot)
    Y = lambda p: PLOT_T + (top - p) * k
    slot = (PLOT_R - PLOT_L - 70) / len(bs)
    X = lambda i: PLOT_L + slot * (i + 0.5)

    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im, "RGBA")
    step = nice_step(top - bot)
    p = math.ceil(bot / step) * step
    while p <= top:
        y = Y(p)
        for x in range(PLOT_L, PLOT_R, 12):
            d.line((x, y, x + 5, y), fill=GRID)
        d.text((PLOT_R + 10, y - 11), f"{p:.0f}", font=font("Medium", 20), fill=AXIS)
        p += step
    every = max(1, len(bs) // 6)
    for i in range(every // 2, len(bs), every):
        lab = _label_time(bs[i]["t"], daily)
        tw = d.textlength(lab, font=font("Medium", 18))
        d.text((X(i) - tw / 2, PLOT_B + 14), lab, font=font("Medium", 18), fill=SUB)
    d.line((PLOT_R, PLOT_T - 20, PLOT_R, PLOT_B + 6), fill=(58, 61, 70), width=2)
    d.line((PLOT_L, PLOT_B + 6, PLOT_R, PLOT_B + 6), fill=(58, 61, 70), width=2)

    # zones behind the candles
    labels = []
    for zs, col, tag in ((res, DN, "R"), (sup, UP, "S")):
        for j, z in enumerate(zs, 1):
            y0, y1 = Y(z["hi"]), Y(z["lo"])
            if y1 - y0 < 6:
                c = (y0 + y1) / 2
                y0, y1 = c - 3, c + 3
            d.rectangle((PLOT_L, y0, PLOT_R, y1), fill=col + (48,), outline=col + (200,), width=1)
            labels.append((y0, y1, col, f"{tag}{j}  {z['lo']:.0f}–{z['hi']:.0f}"))

    bw = max(2, slot * 0.62)
    for i, b in enumerate(bs):
        col = UP if b["c"] >= b["o"] else DN
        x = X(i)
        d.line((x, Y(b["h"]), x, Y(b["l"])), fill=col, width=max(1, int(slot * 0.14)))
        y0, y1 = Y(max(b["o"], b["c"])), Y(min(b["o"], b["c"]))
        d.rectangle((x - bw / 2, y0, x + bw / 2, max(y1, y0 + 1)), fill=col)

    # zone labels on the left, nudged apart so they never overlap
    placed = []
    for y0, y1, col, txt in sorted(labels, key=lambda t: t[0]):
        ty = (y0 + y1) / 2 - 13
        for py in placed:
            if abs(ty - py) < 28:
                ty = py + 28
        placed.append(ty)
        tw = d.textlength(txt, font=font("Bold", 20))
        d.rectangle((PLOT_L + 6, ty - 2, PLOT_L + tw + 22, ty + 26), fill=(11, 12, 16, 225), outline=col + (230,))
        d.text((PLOT_L + 14, ty + 1), txt, font=font("Bold", 20), fill=col)

    last = bs[-1]
    yl = Y(last["c"])
    for x in range(PLOT_L, PLOT_R, 9):
        d.line((x, yl, x + 4, yl), fill=GOLD, width=2)
    d.rectangle((PLOT_R + 2, yl - 14, W - 2, yl + 14), fill=GOLD)
    d.text((PLOT_R + 8, yl - 12), f"{last['c']:.2f}", font=font("Bold", 20), fill=(20, 20, 20))

    d.text((16, 14), title, font=font("Bold", 30), fill=TXT)
    d.text((16, 52), subtitle, font=font("Regular", 19), fill=SUB)
    tag = "ZIQFX"
    d.text((W - d.textlength(tag, font=font("Bold", 26)) - 18, 16), tag, font=font("Bold", 26), fill=GOLD)
    d.text((16, H - 30), "Bukan nasihat kewangan • untuk pendidikan sahaja • data: Twelve Data",
           font=font("Regular", 16), fill=SUB)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _arrow(d, x0, y0, x1, y1, col, width=4, dash=14):
    """Dashed line with an arrow head at (x1, y1)."""
    length = math.hypot(x1 - x0, y1 - y0) or 1
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    t = 0.0
    while t < length - 18:
        t2 = min(t + dash, length - 18)
        d.line((x0 + ux * t, y0 + uy * t, x0 + ux * t2, y0 + uy * t2), fill=col, width=width)
        t += dash * 1.7
    hx, hy = x1, y1
    px, py = -uy, ux
    d.polygon([(hx, hy), (hx - ux * 22 + px * 10, hy - uy * 22 + py * 10),
               (hx - ux * 22 - px * 10, hy - uy * 22 - py * 10)], fill=col)


def render_scenario(bs, sup, res, up, dn, title, subtitle, n=70):
    """Naked chart for a news event: candles, S/R zones and two projected paths.

    up / dn: target prices for the weak-data (gold up) and strong-data (gold down) scenarios.
    """
    bs = bs[-n:]
    daily = len(bs[0]["t"]) <= 10
    lv = [z["lo"] for z in sup + res] + [z["hi"] for z in sup + res] + list(up) + list(dn)
    lo = min([b["l"] for b in bs] + lv)
    hi = max([b["h"] for b in bs] + lv)
    pad = (hi - lo) * 0.06
    top, bot = hi + pad, lo - pad
    k = (PLOT_B - PLOT_T) / (top - bot)
    Y = lambda p: PLOT_T + (top - p) * k
    proj_w = 420  # empty space on the right for the scenario arrows
    slot = (PLOT_R - PLOT_L - proj_w) / len(bs)
    X = lambda i: PLOT_L + slot * (i + 0.5)

    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im, "RGBA")
    step = nice_step(top - bot)
    p = math.ceil(bot / step) * step
    while p <= top:
        d.text((PLOT_R + 10, Y(p) - 11), f"{p:.0f}", font=font("Medium", 20), fill=SUB)
        p += step
    every = max(1, len(bs) // 5)
    for i in range(every // 2, len(bs), every):
        lab = _label_time(bs[i]["t"], daily)
        tw = d.textlength(lab, font=font("Medium", 18))
        d.text((X(i) - tw / 2, PLOT_B + 14), lab, font=font("Medium", 18), fill=SUB)
    d.line((PLOT_R, PLOT_T - 20, PLOT_R, PLOT_B + 6), fill=(58, 61, 70), width=2)

    # zones (labels drawn after the candles so they stay on top)
    labels = []
    for zs, col, tag in ((res, DN, "RESISTANCE"), (sup, UP, "SUPPORT")):
        for z in zs:
            y0, y1 = Y(z["hi"]), Y(z["lo"])
            if y1 - y0 < 8:
                c = (y0 + y1) / 2
                y0, y1 = c - 4, c + 4
            d.rectangle((PLOT_L, y0, PLOT_R, y1), fill=col + (55,), outline=col + (210,), width=2)
            labels.append(((y0 + y1) / 2 - 12, col, f"{tag} {z['lo']:.0f}–{z['hi']:.0f}"))

    bw = max(2, slot * 0.62)
    for i, b in enumerate(bs):
        col = UP if b["c"] >= b["o"] else DN
        x = X(i)
        d.line((x, Y(b["h"]), x, Y(b["l"])), fill=col, width=max(1, int(slot * 0.14)))
        y0, y1 = Y(max(b["o"], b["c"])), Y(min(b["o"], b["c"]))
        d.rectangle((x - bw / 2, y0, x + bw / 2, max(y1, y0 + 1)), fill=col)

    placed = []
    for ty, col, txt in sorted(labels):
        for py in placed:
            if abs(ty - py) < 30:
                ty = py + 30
        placed.append(ty)
        tw = d.textlength(txt, font=font("Bold", 19))
        d.rectangle((PLOT_L + 6, ty - 2, PLOT_L + tw + 20, ty + 24), fill=(11, 12, 16, 235), outline=col + (230,))
        d.text((PLOT_L + 13, ty), txt, font=font("Bold", 19), fill=col)

    last = bs[-1]
    x0, y0 = X(len(bs) - 1) + 8, Y(last["c"])
    # NEWS marker where the projection starts
    xn = x0 + 14
    for yy in range(PLOT_T - 10, PLOT_B, 12):
        d.line((xn, yy, xn, yy + 6), fill=GOLD + (200,), width=2)
    d.text((xn + 6, PLOT_T - 16), "NEWS", font=font("Bold", 18), fill=GOLD)

    # projected paths: a stair of arrows to each target, price tag right of each arrow head
    for targets, col, lab, ly in ((up, UP, "DATA LEMAH -> GOLD NAIK", PLOT_T + 4),
                                  (dn, DN, "DATA KUAT -> GOLD TURUN", PLOT_B - 28)):
        if not targets:
            continue
        d.text((xn + 14, ly), lab, font=font("Bold", 19), fill=col)
        px, py = xn, y0
        for j, tp in enumerate(targets):
            tx, ty = xn + 60 + j * 110, Y(tp)
            _arrow(d, px, py, tx, ty, col, width=4)
            tag = f"{tp:.0f}"
            tw = d.textlength(tag, font=font("Bold", 19))
            d.rectangle((tx + 6, ty - 13, tx + tw + 18, ty + 13), fill=col)
            d.text((tx + 12, ty - 12), tag, font=font("Bold", 19), fill=(255, 255, 255))
            px, py = tx, ty

    yl = Y(last["c"])
    d.rectangle((PLOT_R + 2, yl - 14, W - 2, yl + 14), fill=GOLD)
    d.text((PLOT_R + 8, yl - 12), f"{last['c']:.2f}", font=font("Bold", 20), fill=(20, 20, 20))
    d.text((16, 14), title, font=font("Bold", 30), fill=TXT)
    d.text((16, 52), subtitle, font=font("Regular", 19), fill=SUB)
    tag = "ZIQFX"
    d.text((W - d.textlength(tag, font=font("Bold", 26)) - 18, 16), tag, font=font("Bold", 26), fill=GOLD)
    d.text((16, H - 30), "Senario, bukan ramalan • bukan nasihat kewangan • data: Twelve Data",
           font=font("Regular", 16), fill=SUB)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()
