"""Render a ~1 minute vertical (1080x1920) forex education video with Malay voiceover.

Usage:
  python3 edu_video/make_edu_video.py script.json --out out/video.mp4

script.json:
{
  "title": "Apa Itu Pip?",
  "day": 20, "series": "Asas Forex",        # optional: badge "HARI #20 · ASAS FOREX"
  "next": "Apa itu lot size",               # optional: "Esok: ..." on the outro card
  "style": "classic",                       # optional: classic | tiktok | neon | light
  "scenes": [
    {"heading": "Hook text", "points": [], "say": "Narration..."},
    {"heading": "Section", "points": ["line 1", "line 2"], "say": "Narration..."},
    {"heading": "Section", "points": ["max 2 short lines"], "say": "...",
     "visual": {"type": "zone", "kind": "support"}},
    ...
    {"heading": "Takeaway", "points": ["one sentence"], "say": "Narration..."}
  ]
}
The first scene is shown as a big hook, the last as the takeaway card. A short branded
intro sting and an outro card ("Join @educationziq") are added automatically, with soft
sound effects (whoosh on scene change, ding when a point appears). A designed cover
image is written next to the video as <name>_cover.jpg.
Optional "visual" on middle scenes draws an animated chart; see charts.py for the types.
Voice: ElevenLabs (EDU_TTS=elevenlabs, default; key injected by the environment proxy or
ELEVENLABS_API_KEY) or edge-tts (EDU_TTS=edge). Needs ffmpeg, Pillow, numpy.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Error: perlukan numpy dan Pillow. pip install -r edu_video/requirements.txt", file=sys.stderr)
    sys.exit(2)

import charts  # noqa: E402

W, H, FPS, SR = 1080, 1920, 30, 44100
TTS_ENGINE = os.environ.get("EDU_TTS", "elevenlabs")  # "elevenlabs" or "edge"
EL_VOICE = os.environ.get("EDU_EL_VOICE", "jtEc6V0BMZoMqpAMRJbl")  # Rizal - Malay explainer voice
EL_MODEL = os.environ.get("EDU_EL_MODEL", "eleven_multilingual_v2")
VOICE = os.environ.get("EDU_VOICE", "ms-MY-OsmanNeural")  # edge-tts fallback
RATE = os.environ.get("EDU_RATE", "+10%")
BRAND = "EDUCATION CHANNEL"
HANDLE = "@educationziq"
DISCLAIMER = "Untuk tujuan pendidikan sahaja. Bukan nasihat kewangan."
FONT_DIR = "/usr/share/fonts/opentype/inter/"

BG = (10, 14, 24)
GOLD, GOLD_LO = (232, 186, 96), (150, 108, 40)
WHITE, MUTED, GREEN, RED = (245, 245, 245), (150, 158, 175), (60, 200, 140), (224, 84, 88)
PANEL = (22, 29, 46)
SHADOW = (0, 0, 0)

# Visual styles. WHITE is the main text colour and GOLD the accent in every style.
THEMES = {
    "classic": {"bg_kind": "glow", "caption": "box", "glow": False},
    "tiktok": {"bg_kind": "glow", "caption": "karaoke", "glow": False},
    "neon": {"bg_kind": "grid", "caption": "karaoke", "glow": True,
             "BG": (3, 6, 10), "GOLD": (0, 240, 170), "WHITE": (240, 250, 255), "MUTED": (110, 140, 150),
             "GREEN": (0, 235, 140), "RED": (255, 60, 110), "PANEL": (8, 16, 22),
             "chart": {"PANEL": (6, 14, 20), "GRID": (0, 90, 80), "PANEL2": (8, 22, 28)}},
    "light": {"bg_kind": "light", "caption": "box", "glow": False,
              "BG": (246, 242, 234), "GOLD": (190, 128, 28), "WHITE": (24, 28, 38), "MUTED": (110, 112, 120),
              "GREEN": (22, 150, 96), "RED": (206, 58, 62), "PANEL": (255, 255, 255), "SHADOW": (220, 210, 190),
              "chart": {"PANEL": (255, 255, 255), "GRID": (222, 214, 198), "PANEL2": (250, 246, 238)}},
}
STYLE = dict(THEMES["classic"])


def apply_theme(name: str):
    """Switch the module colours (and the chart colours) to one of THEMES."""
    global BG, GOLD, WHITE, MUTED, GREEN, RED, PANEL, SHADOW, STYLE
    if name not in THEMES:
        raise ValueError(f"style tidak dikenali: {name} (pilih: {', '.join(THEMES)})")
    t = THEMES[name]
    base = {"BG": (10, 14, 24), "GOLD": (232, 186, 96), "WHITE": (245, 245, 245), "MUTED": (150, 158, 175),
            "GREEN": (60, 200, 140), "RED": (224, 84, 88), "PANEL": (22, 29, 46), "SHADOW": (0, 0, 0)}
    base.update({k: v for k, v in t.items() if k.isupper()})
    BG, GOLD, WHITE, MUTED = base["BG"], base["GOLD"], base["WHITE"], base["MUTED"]
    GREEN, RED, PANEL, SHADOW = base["GREEN"], base["RED"], base["PANEL"], base["SHADOW"]
    STYLE = {k: v for k, v in t.items() if not k.isupper()}
    chart = {"GREEN": GREEN, "RED": RED, "GOLD": GOLD, "WHITE": WHITE, "MUTED": MUTED,
             "PANEL": (16, 22, 36), "GRID": (36, 44, 64), "PANEL2": (22, 30, 48)}
    chart.update(t.get("chart", {}))
    charts.set_theme(**chart)

_fonts: dict = {}


def font(weight: str, size: int):
    key = (weight, size)
    if key not in _fonts:
        try:
            _fonts[key] = ImageFont.truetype(f"{FONT_DIR}Inter-{weight}.otf", size)
        except OSError:
            _fonts[key] = ImageFont.load_default(size)
    return _fonts[key]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def wrap(text: str, f, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if f.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def timed_chunks(words, offset: float, end: float, max_words: int = 6):
    """Caption chunks from word timings [(word, start, end)] relative to the clip."""
    out = []
    for i in range(0, len(words), max_words):
        grp = words[i:i + max_words]
        out.append([offset + grp[0][1], None, " ".join(w for w, _, _ in grp),
                    [(w, offset + a, offset + b) for w, a, b in grp]])
    for k in range(len(out)):
        out[k][1] = out[k + 1][0] if k + 1 < len(out) else end
    return [tuple(c) for c in out]


def caption_chunks(say: str, start: float, dur: float, max_words: int = 6):
    """Split narration into short chunks timed proportionally to their length."""
    words = say.split()
    chunks = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)] or [""]
    total = sum(len(c) + 1 for c in chunks)
    out, t = [], start
    for c in chunks:
        d = dur * (len(c) + 1) / total
        out.append((t, t + d, c, None))
        t += d
    return out


# ---------------------------------------------------------------- audio
def _decode(path: str) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def _words_from_alignment(al: dict):
    words, cur, st, en = [], "", None, None
    for ch, a, b in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if ch.isspace():
            if cur:
                words.append((cur, st, en))
            cur, st = "", None
            continue
        if st is None:
            st = a
        cur += ch
        en = b
    if cur:
        words.append((cur, st, en))
    return words


def _tts_elevenlabs(text: str, cache_dir: str):
    import base64
    import urllib.request

    stem = os.path.join(cache_dir, "el_" + hashlib.md5(f"{EL_VOICE}{EL_MODEL}{text}".encode()).hexdigest()[:12])
    if not os.path.exists(stem + ".json"):
        url = (f"https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}/with-timestamps"
               "?output_format=mp3_44100_128")
        body = json.dumps({"text": text, "model_id": EL_MODEL,
                           "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}).encode()
        headers = {"Content-Type": "application/json"}
        if os.environ.get("ELEVENLABS_API_KEY"):
            headers["xi-api-key"] = os.environ["ELEVENLABS_API_KEY"]
        err = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=120) as r:
                    d = json.loads(r.read())
                break
            except Exception as exc:  # noqa: BLE001
                err = exc
                time.sleep(3 * (attempt + 1))
        else:
            raise RuntimeError(f"ElevenLabs gagal: {err}")
        with open(stem + ".mp3", "wb") as fh:
            fh.write(base64.b64decode(d["audio_base64"]))
        with open(stem + ".json", "w") as fh:
            json.dump(d.get("alignment") or {}, fh)
    with open(stem + ".json") as fh:
        al = json.load(fh)
    return _decode(stem + ".mp3"), (_words_from_alignment(al) if al.get("characters") else None)


def _tts_edge(text: str, cache_dir: str):
    mp3 = os.path.join(cache_dir, hashlib.md5(f"{VOICE}{RATE}{text}".encode()).hexdigest()[:12] + ".mp3")
    if not os.path.exists(mp3):
        cmd = ["edge-tts", "--voice", VOICE, f"--rate={RATE}", "--text", text, "--write-media", mp3]
        if os.environ.get("HTTPS_PROXY"):
            cmd[1:1] = ["--proxy", os.environ["HTTPS_PROXY"]]
        err = b""
        for _ in range(4):
            r = subprocess.run(cmd, capture_output=True, timeout=120)
            err = r.stderr
            if r.returncode == 0 and os.path.exists(mp3) and os.path.getsize(mp3) > 2000:
                break
            if os.path.exists(mp3):
                os.remove(mp3)
            time.sleep(2)
        else:
            raise RuntimeError(f"TTS gagal: {err.decode(errors='ignore')[-300:]}")
    return _decode(mp3), None


def tts(text: str, cache_dir: str):
    """Return (audio, words) with leading/trailing silence trimmed; words may be None."""
    os.makedirs(cache_dir, exist_ok=True)
    a, words = (_tts_elevenlabs if TTS_ENGINE == "elevenlabs" else _tts_edge)(text, cache_dir)
    nz = np.where(np.abs(a) > 0.01)[0]
    if not len(nz):
        return a, words
    cut = max(0, nz[0] - 800)
    if words:
        words = [(w, max(0.0, s0 - cut / SR), max(0.0, s1 - cut / SR)) for w, s0, s1 in words]
    return a[cut: nz[-1] + 2000], words


def music_bed(dur: float) -> np.ndarray:
    """Soft original ambient pad (Am - F - C - G), very low volume."""
    t = np.arange(int(SR * dur)) / SR
    out = np.zeros_like(t)
    prog = [[220.0, 261.6, 329.6], [174.6, 220.0, 261.6], [261.6, 329.6, 392.0], [196.0, 246.9, 293.7]]
    bar = 4.0
    for i in range(int(dur / bar) + 1):
        a, b = int(i * bar * SR), min(len(t), int((i + 1) * bar * SR))
        if a >= b:
            break
        tt = t[a:b] - i * bar
        env = np.minimum(1, tt / 0.8) * np.minimum(1, (bar - tt) / 0.8)
        out[a:b] += sum(np.sin(2 * np.pi * f / 2 * tt) for f in prog[i % 4]) * env
    fade = np.minimum(1, np.minimum(t / 1.5, (dur - t) / 2.0))
    return out / 3 * 0.05 * fade


def sfx_whoosh(dur: float = 0.45) -> np.ndarray:
    """Soft filtered-noise sweep, original synthesis."""
    n = int(SR * dur)
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 1, n)
    # crude band-pass sweep: moving average with shrinking window
    out = np.zeros(n)
    for k, win in enumerate(np.linspace(40, 6, 8).astype(int)):
        a, b = k * n // 8, (k + 1) * n // 8
        seg = np.convolve(noise, np.ones(win) / win, mode="same")[a:b]
        out[a:b] = seg
    t = np.arange(n) / n
    env = np.sin(np.pi * t) ** 2
    return out * env * 0.10


def sfx_ding(dur: float = 0.5) -> np.ndarray:
    t = np.arange(int(SR * dur)) / SR
    tone = np.sin(2 * np.pi * 1318.5 * t) + 0.5 * np.sin(2 * np.pi * 1975.5 * t)
    return tone * np.exp(-t * 9) * np.minimum(1, t / 0.004) * 0.045


def mix_at(audio: np.ndarray, clip: np.ndarray, start: float):
    i = int(start * SR)
    if 0 <= i < len(audio):
        audio[i:i + len(clip)] += clip[: len(audio) - i]


# ---------------------------------------------------------------- visuals
def background(candles: bool = True) -> Image.Image:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.35) / H) ** 2)
    glow = np.clip(1 - r * 1.7, 0, 1) ** 2
    bg = np.zeros((H, W, 3), np.float32)
    kind = STYLE.get("bg_kind", "glow")
    tint = {"glow": (40, 30, 10), "grid": (0, 34, 28), "light": (8, 4, -6)}[kind]
    for i, g in enumerate(tint):
        bg[..., i] = BG[i] + glow * g
    img = Image.fromarray(bg.clip(0, 255).astype(np.uint8)).convert("RGBA")
    if kind == "grid":
        gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(gl)
        for x in range(0, W + 1, 90):
            gd.line([(x, 0), (x, H)], fill=GOLD + (14,), width=1)
        for y in range(0, H + 1, 90):
            gd.line([(0, y), (W, y)], fill=GOLD + (14,), width=1)
        img.alpha_composite(gl)
    # faint candlestick chart in the lower half
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    rng = np.random.default_rng(7)
    p, cs = 100.0, []
    for _ in range(26):
        o = p
        c = o + rng.normal(0.3, 2.0)
        cs.append((o, max(o, c) + abs(rng.normal(0, 1)), min(o, c) - abs(rng.normal(0, 1)), c))
        p = c
    lo, hi = min(c[2] for c in cs), max(c[1] for c in cs)
    top, bot, cw = 1180, 1640, W / 26

    def y(v):
        return bot - (v - lo) / (hi - lo) * (bot - top)

    for i, (o, h, l, c) in enumerate(cs):
        if not candles:
            break
        col = (GREEN if c >= o else RED) + (60 if STYLE.get("bg_kind") == "grid" else 38,)
        x = i * cw + cw / 2
        d.line([(x, y(h)), (x, y(l))], fill=col, width=3)
        d.rectangle([x - cw * 0.3, min(y(o), y(c)), x + cw * 0.3, max(y(o), y(c)) + 2], fill=col)
    img.alpha_composite(lay)
    # header
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([60, 90, W - 60, 190], radius=28, fill=PANEL + (235,),
                        outline=(GOLD + (120,)) if STYLE.get("bg_kind") != "glow" else None, width=2)
    d.ellipse([90, 118, 134, 162], fill=GOLD)
    d.text((112, 140), "FX", font=font("Black", 18), fill=BG, anchor="mm")
    d.text((152, 140), BRAND, font=font("ExtraBold", 34), fill=WHITE, anchor="lm")
    d.text((W - 90, 140), HANDLE, font=font("SemiBold", 30), fill=GOLD, anchor="rm")
    # footer disclaimer
    d.text((W / 2, H - 70), DISCLAIMER, font=font("Medium", 28), fill=MUTED, anchor="mm")
    return img


def text_layer(lines, f, fill, line_h, x=None, anchor="mm"):
    """Render wrapped lines centred on a transparent layer; returns (layer, height)."""
    h = line_h * len(lines)
    lay = Image.new("RGBA", (W, h + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, ln in enumerate(lines):
        if x is None:
            d.text((W / 2, i * line_h + line_h / 2), ln, font=f, fill=fill, anchor="mm")
        else:
            d.text((x, i * line_h + line_h / 2), ln, font=f, fill=fill, anchor="lm")
    if STYLE.get("glow"):
        from PIL import ImageFilter
        a = lay.getchannel("A").filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.55))
        halo = Image.new("RGBA", lay.size, GOLD + (0,))
        halo.putalpha(a)
        halo.alpha_composite(lay)
        lay = halo
    return lay, h


def paste(img, lay, y, alpha=1.0, dy=0):
    if alpha <= 0:
        return
    if alpha < 1:
        a = lay.getchannel("A").point(lambda v: int(v * alpha))
        lay = lay.copy()
        lay.putalpha(a)
    img.alpha_composite(lay, (0, int(y + dy)))


def paste_at(img, lay, x, y, alpha=1.0):
    if alpha <= 0:
        return
    if alpha < 1:
        lay = lay.copy()
        lay.putalpha(lay.getchannel("A").point(lambda v: int(v * alpha)))
    img.alpha_composite(lay, (int(x), int(y)))


def draw_karaoke(img, words, t):
    """Big centred caption; the word being spoken sits on an accent-coloured pill."""
    d = ImageDraw.Draw(img)
    f = font("Black", 66)
    space = f.getlength(" ") + 12
    stroke = (0, 0, 0) if STYLE.get("bg_kind") != "light" else (255, 255, 255)
    lines, cur, cur_w = [], [], 0.0
    for w in words:
        ww = f.getlength(w[0])
        if cur and cur_w + space + ww > W - 180:
            lines.append(cur)
            cur, cur_w = [], 0.0
        cur.append(w)
        cur_w += (space if len(cur) > 1 else 0) + ww
    if cur:
        lines.append(cur)
    lh = 100
    top = 1650 - lh * len(lines)
    for li, ln in enumerate(lines):
        total = sum(f.getlength(w[0]) for w in ln) + space * (len(ln) - 1)
        x = W / 2 - total / 2
        y = top + li * lh + lh / 2
        for word, a, b in ln:
            ww = f.getlength(word)
            if a <= t < max(b, a + 0.12):
                d.rounded_rectangle([x - 12, y - 44, x + ww + 12, y + 42], radius=16, fill=GOLD)
                d.text((x + ww / 2, y), word, font=f, fill=BG if STYLE.get("bg_kind") != "light" else (255, 255, 255),
                       anchor="mm")
            else:
                d.text((x + ww / 2, y), word, font=f, fill=WHITE if t >= a else MUTED, anchor="mm",
                       stroke_width=6, stroke_fill=stroke)
            x += ww + space


class Scene:
    def __init__(self, idx, n, data, start, dur, badge=""):
        self.idx, self.n, self.start, self.dur = idx, n, start, dur
        self.badge = badge
        self.kind = "hook" if idx == 0 else ("takeaway" if idx == n - 1 else "body")
        words = data.get("_words")
        mw = 4 if STYLE.get("caption") == "karaoke" else 6
        self.caps = (timed_chunks(words, start, start + dur, max_words=mw) if words
                     else caption_chunks(data["say"], start, dur))
        heading = data.get("heading", "")
        points = data.get("points", [])
        if self.kind == "hook":
            f = font("Black", 92)
            self.head = text_layer(wrap(heading.upper(), f, W - 160), f, WHITE, 110)
        elif self.kind == "takeaway":
            f = font("Black", 70)
            self.head = text_layer(["TAKEAWAY"], f, GOLD, 90)
        else:
            f = font("ExtraBold", 72)
            self.head = text_layer(wrap(heading, f, W - 160), f, GOLD, 88)
        self.chart = charts.build(data["visual"]) if data.get("visual") and self.kind == "body" else None
        if self.chart:
            pf, lh = font("SemiBold", 42), 54
            points = points[:2]
        else:
            pf = font("Bold" if self.kind == "takeaway" else "SemiBold", 54 if self.kind == "takeaway" else 50)
            lh = 66
        self.points = []
        for p in points:
            lines = wrap(p, pf, W - 260)
            self.points.append(text_layer(lines, pf, WHITE, lh, x=170 if self.kind == "body" else None))

    def point_times(self):
        """Absolute times at which each point appears (used for the ding SFX)."""
        n = max(1, len(self.points))
        off = self.dur * 0.35 if self.chart else 0.35
        return [self.start + (self.dur * 0.8) * i / n + off for i in range(len(self.points))]

    def draw(self, img, t):
        lt = t - self.start
        a_in = ease(lt / 0.45)
        a_out = 1 - ease((lt - (self.dur - 0.3)) / 0.3) if self.idx < self.n - 1 else 1.0
        alpha = a_in * a_out
        d = ImageDraw.Draw(img)
        # progress pills
        pw, gap = 60, 14
        x0 = W / 2 - (self.n * pw + (self.n - 1) * gap) / 2
        for i in range(self.n):
            col = GOLD if i < self.idx else (GOLD if i == self.idx else (60, 66, 84))
            x = x0 + i * (pw + gap)
            d.rounded_rectangle([x, 230, x + pw, 240], radius=5, fill=(60, 66, 84))
            if i < self.idx:
                d.rounded_rectangle([x, 230, x + pw, 240], radius=5, fill=col)
            elif i == self.idx:
                d.rounded_rectangle([x, 230, x + max(10, pw * min(1, lt / self.dur)), 240], radius=5, fill=col)

        head, hh = self.head
        if self.kind == "hook":
            if self.badge:
                bf = font("ExtraBold", 36)
                bw = bf.getlength(self.badge) + 70
                ba = int(255 * alpha)
                by = 600 - hh / 2 - 120
                d.rounded_rectangle([W / 2 - bw / 2, by, W / 2 + bw / 2, by + 70], radius=35,
                                    fill=GOLD + (ba,))
                d.text((W / 2, by + 35), self.badge, font=bf, fill=BG + (ba,), anchor="mm")
            paste(img, head, 600 - hh / 2, alpha, dy=(1 - a_in) * 40)
            bar_w = 220 * ease((lt - 0.3) / 0.6)
            d.rounded_rectangle([W / 2 - bar_w / 2, 600 + hh / 2 + 40, W / 2 + bar_w / 2, 600 + hh / 2 + 52],
                                radius=6, fill=GOLD + (int(255 * alpha),))
        else:
            paste(img, head, 300 if self.chart else 320, alpha, dy=(1 - a_in) * 30)
            y = 320 + hh + 60
            n = max(1, len(self.points))
            if self.chart:
                cy = 300 + hh + 30
                cimg = charts.draw_chart(self.chart, max(0.0, (lt - 0.2) / (self.dur * 0.8)))
                paste_at(img, cimg, 60, cy, alpha * min(1.0, a_in * 1.5))
                y = cy + cimg.height + 45
            for i, (lay, h) in enumerate(self.points):
                appear = (self.dur * 0.8) * i / n + (self.dur * 0.35 if self.chart else 0.35)
                pa = ease((lt - appear) / 0.4) * a_out
                if pa <= 0:
                    break
                if self.kind == "takeaway":
                    d.rounded_rectangle([70, y - 30, W - 70, y + h + 30], radius=30,
                                        fill=PANEL + (int(235 * pa),), outline=GOLD + (int(255 * pa),), width=4)
                else:
                    c = 15 if self.chart else 21
                    d.ellipse([110, y + c, 134, y + c + 24], fill=GOLD + (int(255 * pa),))
                paste(img, lay, y, pa, dy=(1 - pa) * 20)
                y += h + (24 if self.chart else 50)

        # caption
        for c0, c1, txt, cw in self.caps:
            if c0 <= t < c1 and txt and cw and STYLE.get("caption") == "karaoke":
                draw_karaoke(img, cw, t)
                break
            if c0 <= t < c1 and txt:
                f = font("Bold", 46)
                lines = wrap(txt, f, W - 220)
                box_h = 64 * len(lines) + 40
                top = 1700 - box_h
                d.rounded_rectangle([90, top, W - 90, top + box_h], radius=24, fill=(0, 0, 0, 170))
                for i, ln in enumerate(lines):
                    d.text((W / 2, top + 20 + 64 * i + 32), ln, font=f, fill=(245, 245, 245), anchor="mm")
                break


INTRO = 0.9   # seconds of brand sting before the hook
OUTRO = 2.8   # seconds of the "join" card at the end


def logo(d, cx, cy, r, alpha=255):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=GOLD + (alpha,))
    d.text((cx, cy), "FX", font=font("Black", int(r * 0.8)), fill=BG + (alpha,), anchor="mm")


def draw_intro(img, t):
    """Logo pops in, brand name slides up (t in seconds from 0)."""
    d = ImageDraw.Draw(img)
    p = ease(t / 0.5)
    a = int(255 * min(1.0, t / 0.25) * (1 - ease((t - (INTRO - 0.2)) / 0.2)))
    logo(d, W / 2, 820, 40 + 60 * p, a)
    d.text((W / 2, 1000 + (1 - p) * 40), BRAND, font=font("Black", 64), fill=WHITE + (a,), anchor="mm")
    d.text((W / 2, 1080 + (1 - p) * 40), "Belajar forex 1 minit sehari", font=font("SemiBold", 40),
           fill=GOLD + (a,), anchor="mm")


def draw_outro(img, lt, next_topic=""):
    d = ImageDraw.Draw(img)
    p = ease(lt / 0.5)
    a = int(255 * p)
    logo(d, W / 2, 560, 90 * p + 1, a)
    d.text((W / 2, 740), "Belajar setiap hari", font=font("Black", 76), fill=WHITE + (a,), anchor="mm")
    d.text((W / 2, 830), "di Telegram", font=font("Black", 76), fill=WHITE + (a,), anchor="mm")
    pw = font("ExtraBold", 60).getlength(HANDLE) + 100
    d.rounded_rectangle([W / 2 - pw / 2, 920, W / 2 + pw / 2, 1030], radius=55, fill=GOLD + (a,))
    d.text((W / 2, 975), HANDLE, font=font("ExtraBold", 60), fill=BG + (a,), anchor="mm")
    if next_topic:
        pa = int(255 * ease((lt - 0.5) / 0.5))
        f = font("SemiBold", 44)
        lines = wrap(f"Esok: {next_topic}", f, W - 220)
        for i, ln in enumerate(lines):
            d.text((W / 2, 1160 + 60 * i), ln, font=f, fill=MUTED + (pa,), anchor="mm")


def make_cover(script: dict, badge: str, path: str):
    """Designed thumbnail: badge, big title, mini chart motif, brand."""
    img = background(candles=True)
    d = ImageDraw.Draw(img)
    title = (script.get("title") or script["scenes"][0].get("heading", "")).upper()
    size = 132
    while size > 70:
        f = font("Black", size)
        lines = wrap(title, f, W - 140)
        if len(lines) <= 4:
            break
        size -= 8
    lh = int(size * 1.12)
    top = 820 - lh * len(lines) / 2
    if badge:
        bf = font("ExtraBold", 40)
        bw = bf.getlength(badge) + 80
        d.rounded_rectangle([W / 2 - bw / 2, top - 150, W / 2 + bw / 2, top - 70], radius=40, fill=GOLD)
        d.text((W / 2, top - 110), badge, font=bf, fill=BG, anchor="mm")
    for i, ln in enumerate(lines):
        y = top + lh * i + lh / 2
        d.text((W / 2 + 5, y + 6), ln, font=f, fill=SHADOW, anchor="mm")
        d.text((W / 2, y), ln, font=f, fill=GOLD if i == len(lines) - 1 else WHITE, anchor="mm")
    y = top + lh * len(lines) + 50
    d.rounded_rectangle([W / 2 - 130, y, W / 2 + 130, y + 14], radius=7, fill=GOLD)
    d.text((W / 2, y + 90), "Faham dalam 1 minit", font=font("Bold", 50), fill=WHITE, anchor="mm")
    img.convert("RGB").save(path, quality=90)


def render(script: dict, out_path: str, cache_dir: str) -> float:
    apply_theme(os.environ.get("EDU_STYLE") or script.get("style") or "classic")
    scenes = script["scenes"]
    if len(scenes) < 3:
        raise ValueError("perlukan sekurang-kurangnya 3 scene (hook, isi, takeaway)")
    badge = ""
    if script.get("day"):
        badge = f"HARI #{int(script['day'])}"
    if script.get("series"):
        badge = f"{badge} · {script['series'].upper()}" if badge else script["series"].upper()
    gap = 0.35
    clips, objs, cur = [], [], INTRO + 0.15
    for i, s in enumerate(scenes):
        a, words = tts(s["say"], cache_dir)
        s = dict(s, _words=words)
        dur = len(a) / SR + gap
        clips.append((cur, a))
        objs.append(Scene(i, len(scenes), s, cur, dur, badge=badge if i == 0 else ""))
        cur += dur
    speech_end = cur + 0.4
    total = speech_end + OUTRO

    audio = music_bed(total)
    for start, a in clips:
        mix_at(audio, a, start)
    whoosh, ding = sfx_whoosh(), sfx_ding()
    mix_at(audio, whoosh, 0.0)
    for o in objs[1:]:
        mix_at(audio, whoosh, max(0.0, o.start - 0.2))
        if o.kind == "body":
            for pt in o.point_times():
                if pt < o.start + o.dur:
                    mix_at(audio, ding, pt)
    mix_at(audio, whoosh, speech_end - 0.2)
    mix_at(audio, ding * 1.4, speech_end + 0.3)
    audio = np.clip(audio, -1, 1)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wav = out_path + ".wav.raw"
    (audio * 32767).astype(np.int16).tofile(wav)

    bg, bg_plain = background(), background(candles=False)
    nframes = int(total * FPS)
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", wav,
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", out_path],
        stdin=subprocess.PIPE,
    )
    for n in range(nframes):
        t = n / FPS
        if t < INTRO or t >= speech_end:
            img = bg_plain.copy()
            if t < INTRO:
                draw_intro(img, t)
            else:
                draw_outro(img, t - speech_end, script.get("next", ""))
            ff.stdin.write(img.convert("RGB").tobytes())
            continue
        sc = objs[-1]
        for o in objs:
            if o.start <= t < o.start + o.dur:
                sc = o
                break
        if t < objs[0].start:
            sc = objs[0]
        img = (bg_plain if sc.chart else bg).copy()
        sc.draw(img, max(t, objs[0].start))
        ff.stdin.write(img.convert("RGB").tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg gagal")
    os.remove(wav)
    make_cover(script, badge, os.path.splitext(out_path)[0] + "_cover.jpg")
    return total


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render video pendidikan forex 1 minit")
    ap.add_argument("script", help="fail JSON skrip")
    ap.add_argument("--out", default="edu_video/out/video.mp4")
    ap.add_argument("--cache", default="edu_video/out/tts_cache")
    args = ap.parse_args(argv)
    try:
        with open(args.script, encoding="utf-8") as fh:
            script = json.load(fh)
        dur = render(script, args.out, args.cache)
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"OK {args.out} {dur:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
