"""Render a ~1 minute vertical (1080x1920) forex education video with Malay voiceover.

Usage:
  python3 edu_video/make_edu_video.py script.json --out out/video.mp4

script.json:
{
  "title": "Apa Itu Pip?",
  "scenes": [
    {"heading": "Hook text", "points": [], "say": "Narration..."},
    {"heading": "Section", "points": ["line 1", "line 2"], "say": "Narration..."},
    {"heading": "Section", "points": ["max 2 short lines"], "say": "...",
     "visual": {"type": "zone", "kind": "support"}},
    ...
    {"heading": "Takeaway", "points": ["one sentence"], "say": "Narration..."}
  ]
}
The first scene is shown as a big hook, the last as the takeaway card.
Optional "visual" on middle scenes draws an animated chart; see charts.py for the types.
Needs: ffmpeg, Pillow, numpy, edge-tts (network access to speech.platform.bing.com).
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
VOICE = os.environ.get("EDU_VOICE", "ms-MY-OsmanNeural")
RATE = os.environ.get("EDU_RATE", "+10%")
BRAND = "EDUCATION CHANNEL"
HANDLE = "@educationziq"
DISCLAIMER = "Untuk tujuan pendidikan sahaja. Bukan nasihat kewangan."
FONT_DIR = "/usr/share/fonts/opentype/inter/"

BG = (10, 14, 24)
GOLD, GOLD_LO = (232, 186, 96), (150, 108, 40)
WHITE, MUTED, GREEN, RED = (245, 245, 245), (150, 158, 175), (60, 200, 140), (224, 84, 88)
PANEL = (22, 29, 46)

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


def caption_chunks(say: str, start: float, dur: float, max_words: int = 6):
    """Split narration into short chunks timed proportionally to their length."""
    words = say.split()
    chunks = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)] or [""]
    total = sum(len(c) + 1 for c in chunks)
    out, t = [], start
    for c in chunks:
        d = dur * (len(c) + 1) / total
        out.append((t, t + d, c))
        t += d
    return out


# ---------------------------------------------------------------- audio
def tts(text: str, cache_dir: str) -> np.ndarray:
    os.makedirs(cache_dir, exist_ok=True)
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
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", mp3, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True, check=True,
    ).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    nz = np.where(np.abs(a) > 0.01)[0]
    return a[max(0, nz[0] - 800): nz[-1] + 2000] if len(nz) else a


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


# ---------------------------------------------------------------- visuals
def background(candles: bool = True) -> Image.Image:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.35) / H) ** 2)
    glow = np.clip(1 - r * 1.7, 0, 1) ** 2
    bg = np.zeros((H, W, 3), np.float32)
    for i, g in enumerate((40, 30, 10)):
        bg[..., i] = BG[i] + glow * g
    img = Image.fromarray(bg.clip(0, 255).astype(np.uint8)).convert("RGBA")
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
        col = (GREEN if c >= o else RED) + (38,)
        x = i * cw + cw / 2
        d.line([(x, y(h)), (x, y(l))], fill=col, width=3)
        d.rectangle([x - cw * 0.3, min(y(o), y(c)), x + cw * 0.3, max(y(o), y(c)) + 2], fill=col)
    img.alpha_composite(lay)
    # header
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([60, 90, W - 60, 190], radius=28, fill=PANEL + (235,))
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


class Scene:
    def __init__(self, idx, n, data, start, dur):
        self.idx, self.n, self.start, self.dur = idx, n, start, dur
        self.kind = "hook" if idx == 0 else ("takeaway" if idx == n - 1 else "body")
        self.caps = caption_chunks(data["say"], start, dur)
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
            paste(img, head, 560 - hh / 2, alpha, dy=(1 - a_in) * 40)
            bar_w = 220 * ease((lt - 0.3) / 0.6)
            d.rounded_rectangle([W / 2 - bar_w / 2, 560 + hh / 2 + 40, W / 2 + bar_w / 2, 560 + hh / 2 + 52],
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
        for c0, c1, txt in self.caps:
            if c0 <= t < c1 and txt:
                f = font("Bold", 46)
                lines = wrap(txt, f, W - 220)
                box_h = 64 * len(lines) + 40
                top = 1700 - box_h
                d.rounded_rectangle([90, top, W - 90, top + box_h], radius=24, fill=(0, 0, 0, 170))
                for i, ln in enumerate(lines):
                    d.text((W / 2, top + 20 + 64 * i + 32), ln, font=f, fill=WHITE, anchor="mm")
                break


def render(script: dict, out_path: str, cache_dir: str) -> float:
    scenes = script["scenes"]
    if len(scenes) < 3:
        raise ValueError("perlukan sekurang-kurangnya 3 scene (hook, isi, takeaway)")
    gap = 0.35
    clips, objs, cur = [], [], 0.4
    for i, s in enumerate(scenes):
        a = tts(s["say"], cache_dir)
        dur = len(a) / SR + gap
        clips.append((cur, a))
        objs.append(Scene(i, len(scenes), s, cur, dur))
        cur += dur
    total = cur + 0.8

    audio = music_bed(total)
    for start, a in clips:
        i = int(start * SR)
        audio[i:i + len(a)] += a[: len(audio) - i]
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
    cover = None
    for n in range(nframes):
        t = n / FPS
        sc = objs[-1]
        for o in objs:
            if o.start <= t < o.start + o.dur:
                sc = o
                break
        if t < objs[0].start:
            sc = objs[0]
        img = (bg_plain if sc.chart else bg).copy()
        sc.draw(img, max(t, objs[0].start))
        rgb = img.convert("RGB")
        if cover is None and t >= objs[0].start + 1.2:
            cover = rgb
        ff.stdin.write(rgb.tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg gagal")
    os.remove(wav)
    if cover is not None:
        cover.save(os.path.splitext(out_path)[0] + "_cover.jpg", quality=90)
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
