"""Poster amaran news 1600x900 gaya "news night" (Pillow sahaja, tiada aset luar).

Satu reka bentuk untuk semua news: tajuk besar metalik (perak + emas), banner merah,
banner emas "... WATCH", pil tarikh/masa, kotak MARKET CONSENSUS (forecast/previous),
tiga kotak senario dan banner bawah. Hiasan (glow, streak, candlestick, bendera US,
jongkong emas) dilukis secara prosedur.
"""

from __future__ import annotations

import datetime as dt
import io
import itertools
import math
import random
import re
from pathlib import Path

W, H = 1600, 900
FONT_DIR = Path(__file__).resolve().parent / "fonts"
FALLBACK_DIR = Path("/usr/share/fonts/truetype/dejavu")
MONTHS = [
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
]  # fmt: skip

GOLD_HI, GOLD, GOLD_LO = (255, 236, 150), (245, 190, 40), (170, 110, 10)
SILVER_HI, SILVER_LO = (255, 255, 255), (140, 150, 165)
RED, RED_DK = (225, 30, 35), (120, 5, 10)
GREEN, GREEN_DK = (40, 220, 70), (10, 80, 25)
YELLOW = (255, 215, 0)
WHITE = (245, 245, 245)

COUNTRY = {
    "USD": "US", "EUR": "EU", "GBP": "UK", "JPY": "JP", "AUD": "AU",
    "CAD": "CA", "CHF": "CH", "NZD": "NZ", "CNY": "CN",
}  # fmt: skip

# (regex, nama pendek, kategori, inverse: nilai tinggi = mata wang lemah)
KEYWORDS = [
    (r"non-?farm", "NFP", "JOBS", False),
    (r"unemployment claims|jobless", "JOBLESS CLAIMS", "JOBS", True),
    (r"unemployment rate", "UNEMPLOYMENT", "JOBS", True),
    (r"\bjolts\b", "JOLTS", "JOBS", False),
    (r"\badp\b", "ADP", "JOBS", False),
    (r"employment change", "JOBS", "JOBS", False),
    (r"earnings|wages", "WAGES", "JOBS", False),
    (r"\bpce\b", "PCE", "INFLATION", False),
    (r"\bcpi\b", "CPI", "INFLATION", False),
    (r"\bppi\b", "PPI", "INFLATION", False),
    (r"\bgdp\b", "GDP", "GDP", False),
    (r"fomc|federal funds|rate statement|policy rate|cash rate|bank rate|refinancing rate|interest rate", "RATE DECISION", "RATE", False),
    (r"retail sales", "RETAIL SALES", "CONSUMER", False),
    (r"ism|pmi", "PMI", "BUSINESS", False),
    (r"consumer confidence|sentiment", "CONFIDENCE", "CONSUMER", False),
    (r"speaks|testifies|press conference|minutes", "SPEECH", "CENTRAL BANK", False),
]  # fmt: skip
_SUFFIX = re.compile(
    r"\b(m/m|q/q|y/y|final|prelim|flash|advance|core)\b", re.IGNORECASE
)


# ---------------------------------------------------------------- teks / data


def _lead(mins: int) -> str:
    h, m = divmod(max(1, mins), 60)
    if not h:
        return f"{m} MINIT LAGI"
    return f"{h} JAM {m} MINIT LAGI" if m else f"{h} JAM LAGI"


def classify(title: str):
    for pat, short, cat, inverse in KEYWORDS:
        if re.search(pat, title, re.IGNORECASE):
            return short, cat, inverse
    short = re.sub(r"\s{2,}", " ", _SUFFIX.sub("", title)).strip().upper()
    return short or "NEWS", "MARKET", False


def headline(events: list[dict]) -> tuple[str, str, str, bool]:
    """(negara, nama, subtajuk WATCH, inverse) dari senarai news."""
    first = events[0]
    short, _, inverse = classify(first["title"])
    cats = []
    for e in events:
        cat = classify(e["title"])[1]
        if cat not in cats:
            cats.append(cat)
    sub = " & ".join(cats[:2]) + " WATCH"
    return COUNTRY.get(first["country"], first["country"]), short, sub, inverse


def scenarios(ccy: str, short: str, inverse: bool, has_forecast: bool):
    """Tiga kotak: (tajuk, baris1, baris2, perkataan akhir, warna)."""
    up, down = f"{ccy} MAY STRENGTHEN", f"{ccy} MAY WEAKEN"
    gold = ccy == "USD"
    if not has_forecast:
        hi, lo = "HAWKISH TONE", "DOVISH TONE"
    elif len(short) <= 9:
        hi, lo = f"{short} HIGHER", f"{short} LOWER"
    else:
        hi, lo = "ABOVE FORECAST", "BELOW FORECAST"
    strong_first = not inverse  # nilai tinggi -> mata wang kuat
    strong = (
        hi if strong_first else lo,
        up,
        "GOLD POTENTIAL" if gold else "",
        "SELL" if gold else "",
    )
    weak = (
        lo if strong_first else hi,
        down,
        "GOLD POTENTIAL" if gold else "",
        "BUY" if gold else "",
    )
    # Ikut poster: kotak hijau = emas BUY (mata wang lemah), merah = emas SELL
    green = (*weak, GREEN, "up")
    red = (*strong, RED, "down")
    if not gold:
        green = (weak[0], down, f"{ccy} PAIRS", "VOLATILE", GREEN, "down")
        red = (strong[0], up, f"{ccy} PAIRS", "VOLATILE", RED, "up")
    mixed = ("MIXED DATA", "TWO-WAY", "", "VOLATILITY", YELLOW, "both")
    return [green, red, mixed]


# ---------------------------------------------------------------- lukisan asas


def _font(size: int, kind: str = "black"):
    from PIL import ImageFont

    name = {
        "black": "Montserrat-BlackItalic.ttf",
        "xbold": "Montserrat-ExtraBoldItalic.ttf",
        "bold": "Montserrat-Bold.ttf",
    }[kind]
    for path in (FONT_DIR / name, FALLBACK_DIR / "DejaVuSans-Bold.ttf"):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)


def _vgrad(size, stops):
    """Gambar RGB w x h dengan gradien menegak melalui senarai (t, warna)."""
    from PIL import Image

    w, h = size
    col = Image.new("RGB", (1, h))
    px = col.load()
    for y in range(h):
        t = y / max(1, h - 1)
        for (t0, c0), (t1, c1) in itertools.pairwise(stops):
            if t0 <= t <= t1:
                k = (t - t0) / max(1e-6, t1 - t0)
                px[0, y] = tuple(round(a + (b - a) * k) for a, b in zip(c0, c1))
                break
    return col.resize((w, h))


def _glow(img, xy, radius, color, alpha=200):
    from PIL import Image, ImageDraw, ImageFilter

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    x, y = xy
    ImageDraw.Draw(layer).ellipse(
        [x - radius, y - radius, x + radius, y + radius], fill=(*color, alpha)
    )
    layer = layer.filter(ImageFilter.GaussianBlur(radius * 0.55))
    img.alpha_composite(layer)


def _text_fx(
    img, xy, text, font, stops, *, anchor="mm", stroke=4, glow=None, shadow=True
):
    """Teks dengan isian gradien, garis luar gelap, bayang dan glow."""
    from PIL import Image, ImageDraw, ImageFilter

    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).text(xy, text, font=font, anchor=anchor, fill=255)
    outline = Image.new("L", img.size, 0)
    ImageDraw.Draw(outline).text(
        xy, text, font=font, anchor=anchor, fill=255, stroke_width=stroke
    )
    if glow:
        g = Image.new("RGBA", img.size, (*glow, 0))
        g.putalpha(
            outline.filter(ImageFilter.GaussianBlur(stroke * 4)).point(
                lambda v: v * 0.9
            )
        )
        img.alpha_composite(g)
    if shadow:
        s = Image.new("RGBA", img.size, (0, 0, 0, 0))
        s.putalpha(
            outline.filter(ImageFilter.GaussianBlur(3)).point(lambda v: v * 0.85)
        )
        img.alpha_composite(s, (5, 6))
    dark = Image.new("RGBA", img.size, (20, 12, 5, 255))
    img.paste(dark, (0, 0), outline)
    box = mask.getbbox()
    if not box:
        return
    grad = _vgrad((box[2] - box[0], box[3] - box[1]), stops).convert("RGBA")
    img.paste(grad, box[:2], mask.crop(box))


def _para(draw, box, slant, fill, outline=None, width=0):
    """Segi empat selari (banner condong)."""
    x0, y0, x1, y1 = box
    pts = [(x0 + slant, y0), (x1 + slant, y0), (x1 - slant, y1), (x0 - slant, y1)]
    draw.polygon(pts, fill=fill)
    if outline:
        draw.line(pts + [pts[0]], fill=outline, width=width, joint="curve")


def _banner(img, box, slant, stops, edge=None):
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = box
    m = Image.new("L", img.size, 0)
    _para(ImageDraw.Draw(m), box, slant, 255)
    g = _vgrad((x1 - x0 + 2 * slant, y1 - y0), stops).convert("RGBA")
    img.paste(g, (x0 - slant, y0), m.crop((x0 - slant, y0, x1 + slant, y1)))
    if edge:
        _para(ImageDraw.Draw(img), box, slant, None, edge, 3)


def _panel(img, box, edge, radius=22, fill=(8, 8, 12, 235), glow_alpha=150):
    from PIL import Image, ImageDraw, ImageFilter

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(
        box, radius, outline=(*edge, glow_alpha), width=14
    )
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, radius, fill=fill, outline=edge, width=4)


# ---------------------------------------------------------------- hiasan


def _background(img, rng):
    from PIL import Image, ImageDraw, ImageFilter

    img.paste(_vgrad(img.size, [(0, (6, 8, 22)), (0.6, (4, 4, 10)), (1, (12, 6, 4))]))
    _glow(img, (230, 260), 420, (150, 10, 20), 150)
    _glow(img, (1400, 200), 420, (20, 60, 190), 170)
    _glow(img, (800, 120), 300, (200, 120, 20), 70)
    # streak cahaya
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(26):
        y = rng.randint(380, 880)
        side = rng.choice([0, 1])
        x0 = rng.randint(-200, 300) if side == 0 else rng.randint(1150, 1500)
        length = rng.randint(250, 600)
        col = rng.choice([(255, 170, 30), (255, 60, 40), (255, 220, 120)])
        d.line(
            [(x0, y), (x0 + length, y - length * 0.18)],
            fill=(*col, rng.randint(90, 200)),
            width=rng.randint(2, 5),
        )
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(3)))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(12)))
    # kilat biru kanan atas
    bolt = Image.new("RGBA", img.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(bolt)
    for _ in range(3):
        x, y = rng.randint(1250, 1580), 0
        pts = [(x, y)]
        while y < 300:
            x += rng.randint(-40, 40)
            y += rng.randint(25, 55)
            pts.append((x, y))
        bd.line(pts, fill=(140, 190, 255, 220), width=3)
    img.alpha_composite(bolt.filter(ImageFilter.GaussianBlur(6)))
    img.alpha_composite(bolt.filter(ImageFilter.GaussianBlur(1)))


def _candles(img, rng, x0, x1, base, amp):
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    price = base
    for x in range(x0, x1, 22):
        move = rng.uniform(-1, 1.4) * amp + (price - base) * 0.05
        o, c = price, price - move
        hi, lo = min(o, c) - rng.uniform(4, amp), max(o, c) + rng.uniform(4, amp)
        col = (40, 210, 80, 230) if c < o else (230, 40, 45, 230)
        d.line([(x + 6, hi), (x + 6, lo)], fill=col, width=2)
        d.rectangle([x, min(o, c), x + 12, max(o, c) + 2], fill=col)
        price = c


def _us_flag(img):
    """Bendera US berombak di kiri atas, pudar ke tengah."""
    from PIL import Image, ImageDraw, ImageFilter

    fw, fh = 640, 400
    flag = Image.new("RGBA", (fw, fh))
    d = ImageDraw.Draw(flag)
    sh = fh / 13
    for i in range(13):
        d.rectangle(
            [0, i * sh, fw, (i + 1) * sh],
            fill=(190, 20, 35, 255) if i % 2 == 0 else (235, 235, 240, 255),
        )
    d.rectangle([0, 0, fw * 0.42, sh * 7], fill=(20, 40, 110, 255))
    for r in range(9):
        for c in range(11 if r % 2 == 0 else 10):
            cx = 18 + c * 24 + (12 if r % 2 else 0)
            cy = 14 + r * 23
            pts = [
                (
                    cx + 8 * math.cos(math.pi / 2 + k * 4 * math.pi / 5),
                    cy - 8 * math.sin(math.pi / 2 + k * 4 * math.pi / 5),
                )
                for k in range(5)
            ]
            d.polygon(pts, fill=(255, 255, 255, 255))
    # ombak: anjak setiap lajur + bayang lipatan
    wave = Image.new("RGBA", (fw, fh + 80), (0, 0, 0, 0))
    shade = Image.new("RGBA", (fw, fh + 80), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for x in range(fw):
        off = 40 + 30 * math.sin(x / 70)
        wave.paste(flag.crop((x, 0, x + 1, fh)), (x, int(off)))
        a = int(90 * (0.5 - 0.5 * math.cos(x / 70)))
        sd.line([(x, off), (x, off + fh)], fill=(0, 0, 0, a))
    wave.alpha_composite(shade)
    wave = wave.rotate(8, resample=Image.BICUBIC, expand=True)
    # pudar ke kanan dan bawah
    fade = Image.new("L", wave.size, 0)
    fd = ImageDraw.Draw(fade)
    ww, wh = wave.size
    for x in range(ww):
        fd.line([(x, 0), (x, wh)], fill=int(255 * max(0, 1 - x / ww) ** 0.8))
    fade = fade.filter(ImageFilter.GaussianBlur(20))
    alpha = Image.eval(wave.getchannel("A"), lambda v: v)
    from PIL import ImageChops

    wave.putalpha(ImageChops.multiply(alpha, fade).point(lambda v: v * 0.85))
    img.alpha_composite(wave, (-120, -70))


def _gold_bars(img, x, y):
    """Dua jongkong emas isometrik."""
    from PIL import Image, ImageDraw, ImageFilter

    _glow(img, (x + 120, y + 90), 170, (255, 170, 20), 120)
    for dx, dy in ((0, 70), (40, 0)):
        bx, by = x + dx, y + dy
        top = [(bx + 40, by), (bx + 230, by + 30), (bx + 200, by + 75), (bx, by + 45)]
        front = [
            (bx, by + 45),
            (bx + 200, by + 75),
            (bx + 200, by + 145),
            (bx, by + 115),
        ]
        side = [
            (bx + 200, by + 75),
            (bx + 230, by + 30),
            (bx + 230, by + 100),
            (bx + 200, by + 145),
        ]
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.polygon(front, fill=(200, 130, 15, 255))
        d.polygon(side, fill=(140, 85, 5, 255))
        d.polygon(top, fill=(255, 215, 90, 255))
        d.line(top + [top[0]], fill=(255, 245, 190, 255), width=2)
        d.text(
            (bx + 55, by + 18),
            "FINE GOLD",
            font=_font(18, "bold"),
            fill=(150, 95, 5, 255),
        )
        img.alpha_composite(layer)
    spark = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(spark).ellipse(
        [x + 225, y + 20, x + 250, y + 45], fill=(255, 255, 230, 255)
    )
    img.alpha_composite(spark.filter(ImageFilter.GaussianBlur(8)))


def _arrow(draw, cx, cy, kind, color):
    s = 34
    if kind == "up":
        draw.line(
            [(cx - s, cy + s), (cx + s * 0.6, cy - s * 0.6)], fill=color, width=16
        )
        draw.polygon(
            [(cx + s, cy - s), (cx + s * 0.1, cy - s), (cx + s, cy - s * 0.1)],
            fill=color,
        )
    elif kind == "down":
        draw.rectangle([cx - 9, cy - s, cx + 9, cy + s * 0.3], fill=color)
        draw.polygon(
            [(cx - 28, cy + s * 0.2), (cx + 28, cy + s * 0.2), (cx, cy + s * 1.1)],
            fill=color,
        )
    else:
        draw.rectangle([cx - s * 0.6, cy - 7, cx + s * 0.6, cy + 7], fill=color)
        draw.polygon(
            [(cx - s * 1.2, cy), (cx - s * 0.5, cy - 24), (cx - s * 0.5, cy + 24)],
            fill=color,
        )
        draw.polygon(
            [(cx + s * 1.2, cy), (cx + s * 0.5, cy - 24), (cx + s * 0.5, cy + 24)],
            fill=color,
        )


def _calendar_icon(draw, x, y, col):
    draw.rounded_rectangle([x, y, x + 40, y + 38], 5, outline=col, width=3)
    draw.rectangle([x, y, x + 40, y + 10], fill=col)
    for r in range(2):
        for c in range(4):
            draw.rectangle(
                [x + 6 + c * 8, y + 16 + r * 9, x + 10 + c * 8, y + 20 + r * 9],
                fill=col,
            )


def _clock_icon(draw, cx, cy, col):
    draw.ellipse([cx - 20, cy - 20, cx + 20, cy + 20], outline=col, width=4)
    draw.line([(cx, cy), (cx, cy - 12)], fill=col, width=4)
    draw.line([(cx, cy), (cx + 10, cy + 4)], fill=col, width=4)


# ---------------------------------------------------------------- poster


def _fit(draw, text, kind, size, max_w, min_size=14):
    while size > min_size:
        f = _font(size, kind)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return _font(min_size, kind)


def _wrap2(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > 2:
        lines = [lines[0], " ".join(lines[1:])]
    return lines


def render(when: dt.datetime, mins: int, events: list[dict]) -> bytes:
    """events: dict dengan country, title, forecast, previous (seperti econ_news)."""
    from PIL import Image, ImageDraw

    rng = random.Random(when.strftime("%Y%m%d%H%M"))
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    _background(img, rng)
    ccy = events[0]["country"]
    if ccy == "USD":
        _us_flag(img)
    _candles(img, rng, 1360, 1600, 520, 16)
    _candles(img, rng, 0, 230, 790, 12)
    if ccy == "USD":
        _gold_bars(img, 20, 330)

    d = ImageDraw.Draw(img)
    country, short, sub, inverse = headline(events)

    # --- tajuk: negara perak + nama emas
    silver = [
        (0, SILVER_HI),
        (0.45, (210, 215, 225)),
        (0.55, SILVER_LO),
        (1, (230, 232, 240)),
    ]
    gold = [(0, GOLD_HI), (0.45, GOLD), (0.55, GOLD_LO), (1, (255, 210, 90))]
    title = f"{country} {short}"
    tf = _fit(d, title, "black", 150, 1040, 70)
    cw = d.textlength(country + " ", font=tf)
    tw = d.textlength(title, font=tf)
    x = (W - tw) / 2
    _text_fx(
        img, (x, 105), country, tf, silver, anchor="lm", stroke=6, glow=(255, 255, 255)
    )
    _text_fx(
        img, (x + cw, 105), short, tf, gold, anchor="lm", stroke=6, glow=(255, 180, 40)
    )

    # --- banner merah + banner emas
    label = "NIGHT" if when.hour >= 18 or when.hour < 5 else "ALERT"
    _banner(
        img,
        (560, 188, 1040, 262),
        26,
        [(0, (255, 70, 60)), (0.5, RED), (1, RED_DK)],
        (255, 120, 100),
    )
    d.line([(420, 225), (540, 225)], fill=RED, width=5)
    d.line([(1060, 225), (1180, 225)], fill=RED, width=5)
    _text_fx(img, (800, 225), label, _font(70, "black"), silver, stroke=3, shadow=False)
    _banner(
        img,
        (420, 272, 1180, 330),
        22,
        [(0, GOLD_HI), (0.5, GOLD), (1, GOLD_LO)],
        (255, 240, 170),
    )
    d.text(
        (800, 301),
        sub,
        font=_fit(d, sub, "black", 44, 700),
        anchor="mm",
        fill=(15, 10, 5),
    )

    # --- pil tarikh | masa (lebar ikut kandungan)
    date = f"{when.day} {MONTHS[when.month - 1]} {when.year}"
    hour = when.hour % 12 or 12
    tm = f"{hour}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'} MYT"
    df, tmf = _font(34, "xbold"), _font(38, "black")
    dw, tmw = d.textlength(date, font=df), d.textlength(tm, font=tmf)
    total = 40 + 16 + dw + 60 + 40 + 16 + tmw
    px0 = (W - total) / 2
    _panel(img, (px0 - 50, 345, px0 + total + 50, 410), GOLD, radius=32, glow_alpha=120)
    _calendar_icon(d, px0, 358, WHITE)
    d.text((px0 + 56, 378), date, font=df, anchor="lm", fill=WHITE)
    sep = px0 + 56 + dw + 30
    d.line([(sep, 357), (sep, 399)], fill=(160, 140, 90), width=3)
    _clock_icon(d, sep + 50, 378, WHITE)
    _text_fx(
        img,
        (sep + 86, 378),
        tm,
        tmf,
        [(0, (255, 120, 110)), (1, RED)],
        anchor="lm",
        stroke=2,
        shadow=False,
    )

    # --- MARKET CONSENSUS
    shown = events[:4]
    has_fc = any(e.get("forecast") for e in events)
    _panel(img, (300, 440, 1300, 622), GOLD)
    _banner(img, (610, 420, 990, 464), 16, [(0, GOLD_HI), (0.5, GOLD), (1, GOLD_LO)])
    d.text(
        (800, 442),
        "MARKET CONSENSUS" if has_fc else "HIGH IMPACT EVENT",
        font=_font(28, "black"),
        anchor="mm",
        fill=(15, 10, 5),
    )
    colw = 1000 / len(shown)
    many = len(shown) > 2
    for i, e in enumerate(shown):
        cx = 300 + colw * (i + 0.5)
        if i:
            d.line(
                [(300 + colw * i, 478), (300 + colw * i, 600)],
                fill=(150, 120, 40),
                width=2,
            )
        name = re.sub(r"\s{2,}", " ", e["title"]).strip()
        if not e.get("forecast"):  # speech / tiada forecast: nama sahaja, lebih besar
            nf = _font(30 if many else 40, "xbold")
            lines = _wrap2(d, name, nf, colw - 30)
            y0 = 532 - (len(lines) - 1) * 22
            for j, ln in enumerate(lines):
                f = _fit(d, ln, "xbold", nf.size, colw - 24)
                _text_fx(img, (cx, y0 + j * 44), ln, f, gold, stroke=2, shadow=False)
            continue
        size = 22 if many else 30
        nf = _font(size, "bold")
        lines = _wrap2(d, name, nf, colw - 24)
        top = 494 if len(lines) == 1 else 482
        for j, ln in enumerate(lines):
            f = _fit(d, ln, "bold", size, colw - 20)
            d.text((cx, top + j * (size + 4)), ln, font=f, anchor="mm", fill=WHITE)
        _text_fx(
            img,
            (cx, 558),
            e["forecast"],
            _font(50 if many else 62, "black"),
            gold,
            stroke=3,
            shadow=False,
        )
        if e.get("previous"):
            d.text(
                (cx, 603),
                f"(Previous: {e['previous']})",
                font=_font(20 if many else 22, "bold"),
                anchor="mm",
                fill=(225, 225, 225),
            )

    # --- jalur emas: minit lagi / news lain
    extra = [f"{x['title']}" for x in events[4:]]
    strip = (
        _lead(mins)
        + "  |  "
        + (", ".join(extra) if extra else "JAGA LOT & SL, SPREAD BOLEH MELEBAR")
    )
    _banner(img, (390, 634, 1210, 680), 20, [(0, GOLD_HI), (0.5, GOLD), (1, GOLD_LO)])
    for k in range(3):
        d.polygon(
            [
                (330 + k * 16, 680),
                (345 + k * 16, 634),
                (353 + k * 16, 634),
                (338 + k * 16, 680),
            ],
            fill=RED,
        )
        d.polygon(
            [
                (1230 + k * 16, 680),
                (1245 + k * 16, 634),
                (1253 + k * 16, 634),
                (1238 + k * 16, 680),
            ],
            fill=RED,
        )
    d.text(
        (800, 657),
        strip,
        font=_fit(d, strip, "black", 30, 760),
        anchor="mm",
        fill=(15, 10, 5),
    )

    # --- tiga kotak senario
    boxes = scenarios(ccy, short, inverse, has_fc)
    bw, gap, bx0 = 440, 30, (W - (3 * 440 + 2 * 30)) // 2
    for i, (head, l1, l2, last, col, arrow) in enumerate(boxes):
        x0 = bx0 + i * (bw + gap)
        box = (x0, 702, x0 + bw, 814)
        dark = tuple(int(c * 0.18) for c in col)
        _panel(img, box, col, radius=20, fill=(*dark, 240))
        _arrow(d, x0 + 62, 756, arrow, col)
        tx = x0 + 120
        d.text(
            (tx, 722),
            head,
            font=_fit(d, head, "black", 34, bw - 135),
            anchor="lm",
            fill=WHITE,
        )
        d.text(
            (tx, 760),
            f"→ {l1}",
            font=_fit(d, f"→ {l1}", "xbold", 23, bw - 135),
            anchor="lm",
            fill=WHITE,
        )
        if l2:
            f2 = _font(23, "xbold")
            d.text((tx, 790), f"→ {l2} ", font=f2, anchor="lm", fill=WHITE)
            lx = tx + d.textlength(f"→ {l2} ", font=f2)
            d.text(
                (lx, 790),
                last,
                font=_fit(d, last, "black", 32, x0 + bw - 12 - lx),
                anchor="lm",
                fill=col,
            )
        else:
            d.text(
                (tx, 790),
                last,
                font=_fit(d, last, "black", 34, bw - 135),
                anchor="lm",
                fill=col,
            )

    # --- banner bawah
    _banner(
        img,
        (330, 828, 1270, 884),
        24,
        [(0, (255, 60, 50)), (0.5, RED), (1, RED_DK)],
        (255, 110, 90),
    )
    _text_fx(
        img,
        (800, 856),
        "WAIT FOR ACTUAL DATA & MARKET CONFIRMATION",
        _fit(d, "WAIT FOR ACTUAL DATA & MARKET CONFIRMATION", "black", 36, 880),
        [(0, WHITE), (1, (220, 220, 225))],
        stroke=2,
        shadow=False,
    )

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()
