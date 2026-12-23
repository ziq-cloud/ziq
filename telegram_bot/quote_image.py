"""Jana gambar quote 1080x1080 (PNG) untuk ayat semangat pagi."""

from __future__ import annotations

import datetime as dt
import io
import re
from pathlib import Path

W = H = 1080
MONTHS = [
    "JANUARI", "FEBRUARI", "MAC", "APRIL", "MEI", "JUN",
    "JULAI", "OGOS", "SEPTEMBER", "OKTOBER", "NOVEMBER", "DISEMBER",
]  # fmt: skip
FONT_DIRS = [
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
]
GOLD = (212, 175, 55)
WHITE = (240, 242, 245)
MUTED = (150, 160, 175)

_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\U0000fe0f\U0000200d\U00002b00-\U00002bff]+"
)


def strip_emoji(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _EMOJI.sub("", text)).strip()


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    names = (
        ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"]
        if bold
        else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    )
    for d in FONT_DIRS:
        for n in names:
            if (d / n).exists():
                return ImageFont.truetype(str(d / n), size)
    return ImageFont.load_default(size=size)


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def render(quote: str, day: dt.date, label: str = "SEMANGAT PAGI TRADER") -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    top, bottom = (11, 19, 36), (14, 52, 60)
    for y in range(H):
        t = y / (H - 1)
        draw.line(
            [(0, y), (W, y)],
            fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)),
        )

    margin = 110
    draw.rectangle([margin, 150, margin + 90, 156], fill=GOLD)
    draw.text((margin, 180), label, font=_font(34, bold=True), fill=GOLD)

    text = strip_emoji(quote)
    size = 64
    while True:
        font = _font(size, bold=True)
        lines = _wrap(draw, text, font, W - 2 * margin)
        line_h = int(size * 1.35)
        if len(lines) * line_h <= 560 or size <= 34:
            break
        size -= 4
    y = 300 + (560 - len(lines) * line_h) // 2
    for line in lines:
        draw.text((margin, y), line, font=font, fill=WHITE)
        y += line_h

    date = f"{day.day} {MONTHS[day.month - 1]} {day.year}"
    draw.rectangle([margin, 920, W - margin, 922], fill=(60, 80, 95))
    draw.text((margin, 945), date, font=_font(30), fill=MUTED)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


RED = (232, 90, 79)


def render_alert(time_label: str, mins: int, events: list[tuple[str, str]]) -> bytes:
    """Kad amaran news: events = [(tajuk, "Forecast x | Previous y"), ...]."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H))
    draw = ImageDraw.Draw(img)
    top, bottom = (36, 14, 18), (14, 22, 40)
    for y in range(H):
        t = y / (H - 1)
        draw.line(
            [(0, y), (W, y)],
            fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)),
        )

    margin = 110
    draw.rectangle([margin, 130, margin + 90, 136], fill=RED)
    draw.text(
        (margin, 160), "HIGH IMPACT NEWS ALERT", font=_font(34, bold=True), fill=RED
    )
    draw.text(
        (margin, 215), f"{mins} MINIT LAGI", font=_font(96, bold=True), fill=WHITE
    )
    draw.text((margin, 335), time_label, font=_font(40), fill=GOLD)

    shown = events[:5]
    title_size = 46 if len(shown) <= 3 else 38
    title_font, sub_font = _font(title_size, bold=True), _font(30)
    y = 440
    for title, sub in shown:
        for line in _wrap(draw, strip_emoji(title), title_font, W - 2 * margin)[:2]:
            draw.text((margin, y), line, font=title_font, fill=WHITE)
            y += int(title_size * 1.25)
        if sub:
            draw.text((margin, y), sub, font=sub_font, fill=MUTED)
            y += 44
        y += 22
    if len(events) > len(shown):
        draw.text(
            (margin, y), f"+{len(events) - len(shown)} lagi", font=sub_font, fill=MUTED
        )

    draw.rectangle([margin, 900, W - margin, 902], fill=(90, 70, 80))
    draw.text(
        (margin, 925),
        "Jaga lot & SL. Spread boleh melebar.",
        font=_font(32),
        fill=MUTED,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
