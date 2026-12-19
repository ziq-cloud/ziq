"""Story-style TRAXA promo (BM): KL night, "hold dulu" pain, scam groups, then TRAXA.
Code-drawn motion graphics + real app footage. Usage: python3 make_story.py -> out_story/traxa_story.mp4
Env: VOICE (default ms-MY-OsmanNeural), MUSIC=0 for a voice-only mix.
"""
import math, os, random, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_video as mv  # reuse: fonts, 3D warp, phone mockup, logos, screen recordings
mv.LANG = "bm"          # on-screen UI text in Malay

W, H, FPS = 1080, 1920, 30
OUT = os.path.join(HERE, "out_story"); FR = os.path.join(OUT, "frames"); os.makedirs(FR, exist_ok=True)
GOLD, GOLD_HI, WHITE, RED, MUTED = mv.GOLD, mv.GOLD_HI, mv.WHITE, (235, 64, 80), mv.MUTED
font, ease, back, seg = mv.font, mv.ease, mv.back, mv.seg
def ifont(w, s): return ImageFont.truetype(f"/usr/share/fonts/opentype/inter/Inter-{w}Italic.otf", s)

# ---------------------------------------------------------------- script
VOICE = os.environ.get("VOICE", "ms-MY-OsmanNeural")
LINES = [  # key, voice line, subtitle line 1 (white), subtitle line 2 (gold italic)
    ("s1", "Pernah tak, sifu dalam group cakap... hold dulu!", "Pernah tak, sifu dalam group cakap...", "“Hold dulu!”"),
    ("s2", "Last-last, chart jatuh. Akaun merah.", "Last-last chart jatuh,", "akaun merah."),
    ("s3", "Join group sana sini. Bayar VIP. Tapi signal tak pernah ada sebab.", "Join group sana sini, bayar VIP,", "tapi signal tak pernah ada sebab."),
    ("s4", "Sampai satu tahap, kita cuma nak tahu... kenapa?", "Sampai satu tahap...", "kita cuma nak tahu kenapa?"),
    ("s5", "Sebab tu ada TRAXA.", "Sebab tu ada", "TRAXA."),
    ("s6", "Setiap setup ada reason, terus nampak kat chart.", "Setiap setup ada reason,", "terus nampak kat chart."),
    ("s7", "Notifikasi masuk terus phone, siap amaran berita.", "Notifikasi masuk terus phone,", "siap amaran berita."),
    ("s8", "Dah lebih lima ribu trader guna. Tak payah teka-teka lagi.", "5,000+ trader dah guna.", "Tak payah teka-teka lagi."),
    ("s9", "Cuba TRAXA. Guna kod, i-Fang F X. Link kat bio.", "Cuba TRAXA, guna kod", "IFANGFX — link kat bio."),
    ("risk", "Trading ada risiko. Tiada jaminan untung.", "Trading ada risiko.", "Tiada jaminan untung."),
]
VDIR = os.path.join(HERE, "voice", VOICE)

def tts(key, text):
    import hashlib
    os.makedirs(VDIR, exist_ok=True)
    mp3 = os.path.join(VDIR, f"story_{key}_{hashlib.md5((text + '+8%').encode()).hexdigest()[:6]}.mp3")
    if not os.path.exists(mp3):
        cmd = ["edge-tts", "--voice", VOICE, "--rate=+8%", "--text", text, "--write-media", mp3]
        if os.environ.get("HTTPS_PROXY"): cmd[1:1] = ["--proxy", os.environ["HTTPS_PROXY"]]
        for _ in range(4):
            r = subprocess.run(cmd, capture_output=True)
            if r.returncode == 0 and os.path.getsize(mp3) > 2000: break
            if os.path.exists(mp3): os.remove(mp3)
        else: raise RuntimeError(r.stderr.decode()[-300:])
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", mp3, "-f", "s16le", "-ac", "1", "-ar", "44100", "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    nz = np.where(np.abs(a) > 0.01)[0]
    return a[max(0, nz[0] - 800):nz[-1] + 2000]

CLIPS, T, cur = {}, {}, 0.3
for key, text, *_ in LINES:
    cur += {"s5": .5, "s6": 1.0, "s9": .4}.get(key, .25)   # breathing room before beats
    a = tts(key, text); CLIPS[key] = a; T[key] = (cur, cur + len(a) / 44100); cur = T[key][1] + .15
DUR = cur + 1.0; N = int(DUR * FPS)
SC_ = {k: T[k][0] - .25 for k in T}; SC_["s1"] = 0.0          # scene start times
KEYS = [l[0] for l in LINES]
def scene_of(t):
    k = "s1"
    for key in KEYS:
        if key == "risk": continue
        if t >= SC_[key]: k = key
    return k
def scene_end(k):
    i = KEYS.index(k); nxt = [x for x in KEYS[i + 1:] if x != "risk"]
    return SC_[nxt[0]] if nxt else DUR
DROP = SC_["s5"]          # music drops when the logo appears

# ---------------------------------------------------------------- backgrounds
random.seed(4)
def sky(top, bot):
    g = np.linspace(0, 1, H)[:, None]
    return (np.array(top)[None, None] * (1 - g[..., None]) + np.array(bot)[None, None] * g[..., None]).repeat(W, 1)
SKY_NIGHT = sky((6, 9, 26), (40, 30, 70)).astype(np.uint8)
SKY_DAWN = sky((20, 28, 70), (250, 150, 90)).astype(np.uint8)
STARS = [(random.uniform(0, W), random.uniform(0, H * .55), random.uniform(1, 2.6), random.uniform(0, 6)) for _ in range(120)]

def skyline(seed=1, lit=1.0):
    """KL skyline (Petronas Twin Towers + KL Tower) on a transparent layer, 1500 x 950."""
    r = random.Random(seed); L = Image.new("RGBA", (1500, 950), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    base = 950
    for _ in range(46):  # generic buildings
        w = r.randint(50, 140); x = r.randint(-40, 1500); h = r.randint(140, 430)
        d.rectangle([x, base - h, x + w, base], fill=(12, 14, 30, 255))
        for wy in range(base - h + 14, base - 10, 22):
            for wx in range(x + 8, x + w - 8, 16):
                if r.random() < .33 * lit: d.rectangle([wx, wy, wx + 6, wy + 9], fill=(255, 205, 130, r.randint(120, 230)))
    def tower(cx):  # Petronas-like tiers
        tiers = [(0, 430, 76), (430, 530, 62), (530, 605, 50), (605, 660, 38), (660, 700, 26)]
        for y0, y1, w in tiers:
            d.rectangle([cx - w / 2, base - y1, cx + w / 2, base - y0], fill=(34, 38, 66, 255))
            for sx in range(int(cx - w / 2) + 6, int(cx + w / 2) - 4, 9):
                d.line([(sx, base - y1 + 4), (sx, base - y0)], fill=(170, 185, 235, int(120 * lit)), width=2)
        d.polygon([(cx - 3, base - 700), (cx + 3, base - 700), (cx, base - 830)], fill=(200, 210, 240, 255))
    tower(640); tower(780)
    d.rectangle([640, base - 300, 780, base - 288], fill=(60, 66, 100, 255))   # skybridge
    d.rectangle([1150, base - 520, 1166, base], fill=(28, 30, 54, 255))       # KL Tower
    d.ellipse([1124, base - 575, 1192, base - 520], fill=(40, 44, 80, 255))
    d.line([(1158, base - 575), (1158, base - 720)], fill=(150, 160, 200, 255), width=3)
    return L
SKYLINE = skyline(1); SKYLINE_BACK = skyline(7, .6).resize((1500, 950)).point(lambda v: v)
def background(img, t, mode="night", drift=1.0):
    a = SKY_NIGHT if mode == "night" else SKY_DAWN
    img.paste(Image.fromarray(a))
    d = ImageDraw.Draw(img)
    for x, y, s, ph in STARS:
        al = int(160 * (0.4 + 0.6 * math.sin(t * 2.2 + ph) ** 2) * (0.4 if mode == "dawn" else 1))
        d.ellipse([x - s, y - s, x + s, y + s], fill=(255, 245, 225, al))
    ox = -200 + 60 * math.sin(t * .15) * drift
    back_ = SKYLINE_BACK.copy(); back_.putalpha(back_.getchannel("A").point(lambda v: int(v * .55)))
    img.alpha_composite(back_, (int(ox * .5) - 100, H - 950 - 120))
    img.alpha_composite(SKYLINE, (int(ox), H - 950 + 40))
    # warm city haze
    haze = Image.new("RGBA", (W, 500), (0, 0, 0, 0)); hd = ImageDraw.Draw(haze)
    for i in range(500): hd.line([(0, i), (W, i)], fill=(255, 150, 70, int(60 * (i / 500) ** 2)))
    img.alpha_composite(haze, (0, H - 500))

# ---------------------------------------------------------------- character (silhouette with rim + phone light)
def char_mask(pose, s=1.0):
    """Return (mask L, anchor offsets) for a stylised bust. Unit ~ 100 px * s."""
    S = 100 * s; Wm, Hm = int(5.4 * S), int(7.2 * S); m = Image.new("L", (Wm, Hm), 0); d = ImageDraw.Draw(m)
    ox, oy = Wm / 2, 2.0 * S
    P = lambda x, y: (ox + x * S, oy + y * S)
    if pose in ("phone", "proud"):
        d.ellipse([*P(-2.5, 2.0), *P(2.5, 7.5)], fill=255)                      # shoulders / torso
        d.rectangle([*P(-.38, .6), *P(.38, 2.4)], fill=255)                      # neck
        d.ellipse([*P(-.95, -1.5), *P(.95, 1.0)], fill=255)                      # head
        d.ellipse([*P(-1.08, -.35), *P(-.78, .3)], fill=255); d.ellipse([*P(.78, -.35), *P(1.08, .3)], fill=255)  # ears
        hair = [P(-1.0, -.3), P(-1.08, -.95), P(-.85, -1.5), P(-.35, -1.78), P(.25, -1.85), P(.8, -1.62),
                P(1.08, -1.15), P(1.02, -.3), P(.75, -.95), P(.1, -1.05), P(-.6, -.9)]
        d.polygon(hair, fill=255)
        if pose == "phone":
            d.line([P(1.9, 3.4), P(1.25, 1.6), P(.85, .9)], fill=255, width=int(.62 * S), joint="curve")  # arm up
        else:
            d.rounded_rectangle([*P(-1.9, 3.1), *P(1.9, 3.9)], int(.35 * S), fill=255)                   # crossed arms
    elif pose == "slump":
        d.rectangle([*P(-2.7, 4.6), *P(2.7, 5.2)], fill=255)                     # desk
        d.ellipse([*P(-2.3, 3.0), *P(2.3, 6.5)], fill=255)                       # back / shoulders
        d.ellipse([*P(-2.2, 3.9), *P(.6, 4.8)], fill=255); d.ellipse([*P(-.6, 3.9), *P(2.2, 4.8)], fill=255)   # arms
        d.ellipse([*P(-.95, 2.6), *P(.95, 4.4)], fill=255)                       # head down
        d.polygon([P(-.95, 3.2), P(-.7, 2.5), P(-.2, 2.45), P(.2, 2.3), P(.7, 2.5), P(.95, 3.2)], fill=255)
    return m, (ox, oy), S

def draw_char(img, pose, cx, cy, s, t, light=(120, 200, 255), light_xy=(.9, .2), light_amt=1.0, rim=(255, 196, 110)):
    m, (ox, oy), S = char_mask(pose, s)
    x0, y0 = int(cx - ox), int(cy - oy)
    rimL = Image.new("RGBA", m.size, rim + (0,)); rimL.putalpha(m.point(lambda v: int(v * .9)))
    img.alpha_composite(rimL.filter(ImageFilter.GaussianBlur(3)), (x0 + 5, y0 - 3))
    body = np.zeros((m.height, m.width, 4), np.float32); body[..., :3] = (13, 15, 26); body[..., 3] = np.array(m)
    if light_amt > 0:  # phone glow falling on face/hand
        yy, xx = np.mgrid[0:m.height, 0:m.width]
        lx, ly = ox + light_xy[0] * S, oy + light_xy[1] * S
        fall = np.clip(1 - np.hypot(xx - lx, yy - ly) / (1.9 * S), 0, 1) ** 1.6 * light_amt
        body[..., :3] += np.array(light)[None, None] * fall[..., None] * .75
    img.alpha_composite(Image.fromarray(body.clip(0, 255).astype(np.uint8), "RGBA"), (x0, y0))
    return x0 + ox, y0 + oy, S

def phone_in_hand(img, hx, hy, S, color, t, a=1.0):
    ph = Image.new("RGBA", (int(.9 * S), int(1.6 * S)), (0, 0, 0, 0)); d = ImageDraw.Draw(ph)
    d.rounded_rectangle([0, 0, ph.width - 1, ph.height - 1], int(.16 * S), fill=(10, 10, 16, 255))
    d.rounded_rectangle([5, 5, ph.width - 6, ph.height - 6], int(.13 * S), fill=color + (255,))
    ph = ph.rotate(-14, Image.BICUBIC, expand=True)
    glow = Image.new("RGBA", (ph.width + 240, ph.height + 240), (0, 0, 0, 0))
    glow.alpha_composite(Image.new("RGBA", ph.size, color + (200,)), (120, 120)); glow = glow.filter(ImageFilter.GaussianBlur(50))
    mv.paste_alpha(img, glow, (hx - glow.width / 2, hy - glow.height / 2), a)
    mv.paste_alpha(img, ph, (hx - ph.width / 2, hy - ph.height / 2), a)

# ---------------------------------------------------------------- UI bits
def bubble(img, x, y, text, t, t0, side="left", kind="chat", name=None):
    p = seg(t, t0, t0 + .3)
    if p <= 0: return
    q = back(p); f = font("SemiBold", 40); tw = f.getlength(text); bw, bh = int(tw + 60), 96 + (34 if name else 0)
    L = Image.new("RGBA", (bw + 20, bh + 20), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    fill = (36, 40, 56, 235) if kind == "chat" else (70, 30, 36, 235) if kind == "alert" else (60, 60, 66, 200)
    d.rounded_rectangle([10, 10, 10 + bw, 10 + bh], 30, fill=fill)
    yy = 10 + 26
    if name: d.text((40, yy - 8), name, font=font("Bold", 28), fill=GOLD); yy += 34
    d.text((40, yy), text, font=f, fill=(240, 240, 245) if kind != "system" else (190, 190, 195))
    L = L.resize((max(2, int(L.width * q)), max(2, int(L.height * q))), Image.BICUBIC)
    xx = x if side == "left" else W - x - L.width
    mv.paste_alpha(img, L, (xx, y + (1 - q) * 40), min(1, p * 2))

def subtitles(img, t):
    for key, _, l1, l2 in LINES:
        t0, t1 = T[key]
        if not (t0 - .1 <= t < t1 + .35): continue
        if key in ("s5",) : y = 1500
        else: y = 1480
        a = min(1, seg(t, t0 - .1, t0 + .15) * 1.0) * (1 - seg(t, t1 + .15, t1 + .35))
        for i, (txt, f, col) in enumerate([(l1, font("Bold", 50), WHITE), (l2, ifont("ExtraBold", 54), GOLD_HI)]):
            ai = a * ease(seg(t, t0 + i * .35, t0 + i * .35 + .2))
            if ai <= 0: continue
            st = 6; asc, desc = f.getmetrics()
            ti = Image.new("RGBA", (int(f.getlength(txt)) + 2 * st + 8, asc + desc + 2 * st), (0, 0, 0, 0))
            ImageDraw.Draw(ti).text((st + 4, st), txt, font=f, fill=col, stroke_width=st, stroke_fill=(0, 0, 0))
            if ti.width > W - 60: ti = ti.resize((W - 60, int(ti.height * (W - 60) / ti.width)), Image.LANCZOS)
            mv.paste_alpha(img, ti, ((W - ti.width) / 2, y + i * 72 + 10 * (1 - ai)), ai)
        return

def candles_crash(img, t, t0, dur):
    p = seg(t, t0, t0 + dur); n = int(5 + 22 * p)
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(L); r = random.Random(3)
    price = 420.0
    for i in range(n):
        o = price; c = o + r.gauss(28 if i > 4 else -4, 16); hi = min(o, c) - abs(r.gauss(0, 10)); lo = max(o, c) + abs(r.gauss(0, 10))
        x = 80 + i * 36; col = (255, 70, 90, 230) if c > o else (60, 220, 150, 230)
        d.line([(x, 500 + hi), (x, 500 + lo)], fill=col, width=4)
        d.rectangle([x - 12, 500 + min(o, c), x + 12, 500 + max(o, c) + 2], fill=col)
        price = c
    img.alpha_composite(L.filter(ImageFilter.GaussianBlur(6)), (0, 0)); img.alpha_composite(L)

def speed_lines(img, t):
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(L); r = random.Random(11)
    for _ in range(90):
        ang = r.uniform(0, 2 * math.pi); sp = r.uniform(.4, 1.2); ph = r.uniform(0, 1)
        k = ((t * sp * .8 + ph) % 1)
        r0, r1 = 80 + k * 1300, 80 + k * 1300 + 60 + 160 * k
        cx, cy = W / 2, 820
        d.line([(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0), (cx + math.cos(ang) * r1, cy + math.sin(ang) * r1)],
               fill=(200, 220, 255, int(200 * k)), width=2)
    img.alpha_composite(L)

# ---------------------------------------------------------------- recordings for the app scenes
REASON = mv.extract("rec3.mp4", "rec_rec3.mp4_5.0_11.0", f"fps={FPS},scale={mv.PW}:-2", 6.0, ss=5.0)
NOTIF = mv.SCREENS["notif"]

def phone_scene(img, t, s0, s1, src, ys, zoom=None):
    pin, pout = ease(seg(t, s0, s0 + .6)), seg(t, s1 - .35, s1)
    ry = 70 * (1 - pin) - 70 * ease(pout) + 5 * math.sin(t * 1.1); rx = 3 * math.sin(t * .8)
    cx = W / 2 + 500 * (1 - pin) - 500 * ease(pout); cy = 860
    L = mv.phone_layer(src, ys, (), sheen=ry / 90); z = .86
    if zoom:
        sx, sy, zp, zmax = zoom; z = .86 * (1 + (zmax - 1) * zp)
        dxp = mv.M3 + mv.BZ + sx * mv.SC - L.width / 2; dyp = mv.M3 + mv.BZ + sy * mv.SC - ys - L.height / 2
        cx = (1 - zp) * cx + zp * (W / 2 - dxp * z); cy = (1 - zp) * cy + zp * (900 - dyp * z)
    mv.warp3d(img, L, cx, cy, ry=ry, rx=rx, scale=z, a=min(1, pin * 1.5) * (1 - pout ** 3))

# ---------------------------------------------------------------- illustrated scenes (assets/story/01..08.jpg)
STYLE = os.environ.get("STORY_STYLE", "anime")          # "anime" (illustrations) or "silhouette" (code-drawn)
IMG_DIR = os.path.join(HERE, "assets", "story")
USE_IMG = STYLE == "anime" and os.path.exists(os.path.join(IMG_DIR, "01.jpg"))
_IMC = {}
def cover(idx):
    if idx not in _IMC:
        im = Image.open(os.path.join(IMG_DIR, f"{idx:02d}.jpg")).convert("RGB")
        s_ = max(W / im.width, H / im.height); im = im.resize((round(im.width * s_), round(im.height * s_)), Image.LANCZOS)
        _IMC[idx] = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    return _IMC[idx]

def kb(idx, t, s0, s1, z0, z1, fx=.5, fy=.4, dx=0, dy=0):
    """Ken Burns: slow zoom/pan across an illustration."""
    p = seg(t, s0, s1 + .3); p = p * p * (3 - 2 * p)
    z = z0 + (z1 - z0) * p; cw, ch = W / z, H / z
    cx = min(max(W * fx + dx * p, cw / 2), W - cw / 2); cy = min(max(H * fy + dy * p, ch / 2), H - ch / 2)
    return cover(idx).crop((cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)).resize((W, H), Image.BICUBIC).convert("RGBA")

# ---- 2.5D: person layer moves separately from the background plate (assets/story/layers, see prep_layers.py)
LAYER_DIR = os.path.join(IMG_DIR, "layers")
USE_LAYERS = USE_IMG and os.path.exists(os.path.join(LAYER_DIR, "01_fg.png")) and os.environ.get("MOTION", "1") != "0"
_LC = {}
def layers(idx):
    if idx not in _LC:
        def cov(im):
            s_ = max(W / im.width, H / im.height); im = im.resize((round(im.width * s_), round(im.height * s_)), Image.LANCZOS)
            return im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
        bg = cov(Image.open(os.path.join(LAYER_DIR, f"{idx:02d}_bg.jpg")).convert("RGB")).convert("RGBA")
        fg = cov(Image.open(os.path.join(LAYER_DIR, f"{idx:02d}_fg.png")).convert("RGBA"))
        a = np.array(fg.getchannel("A")); ys, xs = np.where(a > 128)
        anchor = (float(np.median(xs)), float(ys.max()))           # pivot at the bottom-centre of the person
        _LC[idx] = (bg, fg, anchor)
    return _LC[idx]

# per-scene motion: (breath amplitude, sway degrees, sway speed, extra lean)
MOTION = {1: (.010, .9, .9, 0), 2: (.018, 1.6, 2.4, 0), 3: (.010, .8, .8, 0), 4: (.016, .5, .5, 0),
          5: (.012, .9, .9, 0), 6: (.012, 1.3, 1.3, 0), 7: (.012, 1.0, 1.6, 0), 8: (.010, 1.1, 1.0, 0)}
def kb25(idx, t, s0, s1, z0, z1, fx=.5, fy=.4, dx=0, dy=0):
    """Ken Burns with depth: background plate drifts one way, the person (breathing, swaying) the other."""
    if not USE_LAYERS: return kb(idx, t, s0, s1, z0, z1, fx, fy, dx, dy)
    bg, fg, (ax, ay) = layers(idx)
    br, sw, sp, _ = MOTION.get(idx, (.01, .8, 1, 0))
    p = seg(t, s0, s1 + .3); p = p * p * (3 - 2 * p); z = z0 + (z1 - z0) * p
    # person life: breathing (vertical stretch from the waist down) + gentle sway around the pivot
    sy = 1 + br * math.sin(2 * math.pi * t / (3.0 / max(sp, .3)) + idx)
    th = math.radians(sw * math.sin(2 * math.pi * t * sp / 4.0 + idx * 1.3))
    c, s_ = math.cos(th), math.sin(th)
    M = (c, s_, 0, -s_ / sy, c / sy, 0)
    M = (M[0], M[1], ax - M[0] * ax - M[1] * ay, M[3], M[4], ay - M[3] * ax - M[4] * ay)
    fg2 = fg.transform((W, H), Image.AFFINE, M, Image.BICUBIC)
    def cam(layer, zz, ox):
        cw, ch = W / zz, H / zz
        cx = min(max(W * fx + dx * p + ox, cw / 2), W - cw / 2); cy = min(max(H * fy + dy * p, ch / 2), H - ch / 2)
        return layer.crop((cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)).resize((W, H), Image.BICUBIC)
    out = cam(bg, z * .985, 18 * (p - .5))            # background: slightly wider, drifts right
    out.alpha_composite(cam(fg2, z * 1.01, -14 * (p - .5)))  # person: slightly closer, drifts left
    return out

random.seed(9)
DUST = [(random.uniform(0, W), random.uniform(0, H), random.uniform(1.5, 4), random.uniform(8, 30), random.uniform(0, 6)) for _ in range(40)]
VIGNETTE = Image.fromarray((np.clip((np.hypot(*(np.mgrid[0:H, 0:W] - np.array([H / 2, W / 2])[:, None, None]) /
                                               np.array([H, W])[:, None, None] * 2) - .55) * 1.6, 0, 1) * 200).astype(np.uint8))
def finish(img, t, warm=(255, 220, 170)):
    d = ImageDraw.Draw(img)
    for x, y, r, sp, ph in DUST:  # floating dust in the light
        yy = (y - sp * t) % H; a = int(70 * (.5 + .5 * math.sin(t * 1.7 + ph)))
        d.ellipse([x - r, yy - r, x + r, yy + r], fill=warm + (a,))
    v = Image.new("RGBA", (W, H), (0, 0, 0, 255)); v.putalpha(VIGNETTE); img.alpha_composite(v)

def anime_scene(img, t, k, s0, s1):
    shake = (0, 0)
    if k == "s1":
        img = kb25(1, t, s0, s1, 1.04, 1.16, .5, .36); finish(img, t)
        bubble(img, 40, 880, "Hold dulu! Confirm naik \u2191", t, s0 + .9, side="right", name="Sifu VIP")
        bubble(img, 40, 1050, "Jangan cut loss, sabar", t, s0 + 1.8, side="right", name="Sifu VIP")
    elif k == "s2":
        p = seg(t, s0, s0 + .45); z = 1.0 + .18 * ease(p) + .03 * seg(t, s0 + .45, s1)
        img = kb25(2, t, s0, s1, z, z, .5, .33)
        img.alpha_composite(Image.new("RGBA", (W, H), (200, 0, 25, int(70 * (.6 + .4 * math.sin(t * 9))))))
        finish(img, t, (255, 120, 120))
        st_ = Image.new("RGBA", (680, 150), (0, 0, 0, 0)); d = ImageDraw.Draw(st_)
        d.rounded_rectangle([5, 5, 675, 145], 20, outline=RED + (255,), width=8)
        d.text((340, 75), "MARGIN CALL", font=font("Black", 86), fill=RED, anchor="mm")
        p2 = seg(t, s0 + .9, s0 + 1.2)
        if p2 > 0:
            st_ = st_.rotate(-8, Image.BICUBIC, expand=True); sc = 1.6 - .6 * ease(p2)
            st_ = st_.resize((int(st_.width * sc), int(st_.height * sc)), Image.BICUBIC)
            mv.paste_alpha(img, st_, (W / 2 - st_.width / 2, 1180 - st_.height / 2), ease(p2))
        if seg(t, s0 + .4, s0 + 2.0) < 1 and t > s0 + .4: shake = (int(9 * math.sin(t * 61)), int(7 * math.sin(t * 47)))
    elif k == "s3":
        img = kb25(3, t, s0, s1, 1.05, 1.14, .5, .4, dx=-40); finish(img, t)
        img.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, int(70 * ease(seg(t, s0 + .2, s0 + .8))))))
        msgs = [("VIP SIGNAL RM299/bulan", "chat", "Gold King Signals"), ("BUY GOLD NOW, confirm naik!", "chat", "Sifu Profit 100%"),
                ("Slot terhad! Join cepat", "chat", "Forex Jutawan VIP"), ("Kumpulan ini telah dipadam", "system", None)]
        for i, (txt, kind, nm) in enumerate(msgs):
            bubble(img, 50, 720 + i * 165, txt, t, s0 + .3 + i * .9, side="left" if i % 2 == 0 else "right", kind=kind, name=nm)
    elif k == "s4":
        a = kb25(4, t, s0, s1, 1.04, 1.14, .5, .4)
        cf = ease(seg(t, s0 + 1.5, s0 + 2.1))
        if cf > 0:
            b = kb25(5, t, s0 + 1.5, s1, 1.14, 1.02, .5, .38)
            a = Image.blend(a, b, cf)
        img = a; finish(img, t)
        if cf > 0:  # a hint of light: the turn in the story
            gl = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(gl).ellipse([300, 500, 900, 1100], fill=GOLD + (int(70 * cf),))
            img.alpha_composite(gl.filter(ImageFilter.GaussianBlur(120)))
    elif k == "s7":
        img = kb25(6, t, s0, s1, 1.04, 1.13, .5, .36); finish(img, t, GOLD_HI)
        for i, (title, body) in enumerate([("Setup baru: GOLD SELL", "M15  \u2022  Entry, SL & TP siap dengan reason"),
                                           ("Get ready: BITCOIN", "Harga hampir ke zon, setup mungkin datang"),
                                           ("Amaran berita USD", "30 minit sebelum berita impak tinggi")]):
            mv.notif_banner(img, 860 + i * 205, title, body, t, s0 + .5 + i * .55, 1 - seg(t, s1 - .3, s1))
    elif k == "s8":
        img = kb25(7, t, s0, s1, 1.03, 1.12, .5, .42); finish(img, t)
        band = Image.new("RGBA", (W, 520), (0, 0, 0, 0)); bd = ImageDraw.Draw(band)
        for y in range(520): bd.line([(0, y), (W, y)], fill=(0, 0, 0, int(170 * (1 - y / 520))))
        img.alpha_composite(band)
        for i, (val, suf, lab) in enumerate([(5000, "+", "TRADER"), (38, "", "NEGARA")]):
            st = s0 + .3 + i * .5; a = ease(seg(t, st, st + .4))
            if a <= 0: continue
            v = int(val * (1 - (1 - seg(t, st, st + 1.4)) ** 4))
            ti = mv.text_img(f"{v:,}{suf if seg(t, st, st + 1.4) >= 1 else ''}", font("Black", 120), "gold")
            li = mv.text_img(lab, font("Bold", 44), WHITE)
            cx = 290 + i * 500
            mv.paste_alpha(img, ti, (cx - ti.width / 2, 120), a); mv.paste_alpha(img, li, (cx - li.width / 2, 270), a)
    else:  # s9: the illustration first, then it darkens under the end card
        img = kb25(8, t, s0, s1, 1.0, 1.1, .5, .36); finish(img, t)
        dk = ease(seg(t, T["s9"][0] + .6, T["s9"][0] + 1.2))
        img.alpha_composite(Image.new("RGBA", (W, H), (4, 6, 18, int(185 * dk))))
        if dk > 0:
            sp = dk
            mv.logo3d(img, mv.TRAXA, W / 2, 420, 230, sp, 360 * (1 - sp) + 12 * math.sin(t * 1.3), glow=GOLD)
            mv.ctext(img, 590, "TRAXA", font("Black", 130), "gold", sp, glow=GOLD)
        endcard_details(img, t)
    return img, shake

def endcard_details(img, t):
    p = seg(t, T["s9"][0] + 1.0, T["s9"][0] + 1.4); a2 = ease(p)
    if a2 > 0:
        bw, bh = 720, 220; box = [W // 2 - bw // 2, 800, W // 2 + bw // 2, 800 + bh]
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g).rounded_rectangle(box, 50, fill=GOLD + (int(140 * a2),))
        img.alpha_composite(g.filter(ImageFilter.GaussianBlur(40)))
        m = Image.new("L", (bw, bh), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, bh - 1], 50, fill=int(255 * a2))
        img.paste(mv.GOLD_GRAD.resize((bw, bh)), (box[0], box[1]), m)
        ti = mv.text_img("IFANGFX", font("Black", 128), mv.BLACK); mv.paste_alpha(img, ti, (W / 2 - ti.width / 2, 910 - ti.height / 2), a2)
        mv.shine(img, box, ((t - T["s9"][0]) % 1.6) / 1.0, 50)
    mv.ctext(img, 1080, "traxatradingapp.com/?ref=IFANGFX", font("Bold", 42), WHITE, ease(seg(t, T["s9"][0] + 1.8, T["s9"][0] + 2.2)))
    mv.ctext(img, 1150, "Link kat bio \u2191", font("SemiBold", 46), MUTED, ease(seg(t, T["s9"][0] + 2.2, T["s9"][0] + 2.6)))
    mv.logo(img, mv.IFANG, W / 2 - 150, 1300, 150, ease(seg(t, T["s9"][1], T["s9"][1] + .4)))
    mv.ctext(img, 1280, "t.me/iFangFx", font("SemiBold", 40), WHITE, ease(seg(t, T["s9"][1], T["s9"][1] + .4)), dx=80)

# ---------------------------------------------------------------- frame
def frame(n):
    t = n / FPS; k = scene_of(t); s0, s1 = SC_[k], scene_end(k)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    shake = (0, 0)
    if USE_IMG and k in ("s1", "s2", "s3", "s4", "s7", "s8", "s9"):
        img, shake = anime_scene(img, t, k, s0, s1)
    elif k in ("s1", "s2"):
        background(img, t)
        if k == "s2":
            p = seg(t, s0, s0 + 2.5)
            red = Image.new("RGBA", (W, H), (180, 0, 20, int(90 * (.6 + .4 * math.sin(t * 9)) * min(1, p * 3))))
            img.alpha_composite(red); candles_crash(img, t, s0, 2.0)
            shake = (int(8 * math.sin(t * 61)), int(6 * math.sin(t * 47))) if p < .9 else (0, 0)
        zoom = 1 + .05 * seg(t, 0, s1)
        col = (90, 200, 255) if k == "s1" else (255, 60, 70)
        hx, hy, S = draw_char(img, "phone", 470, 1180, 1.25, t, light=col, light_amt=1.0)
        phone_in_hand(img, hx + .85 * S, hy + .05 * S, S, col, t)
        if k == "s1":
            bubble(img, 70, 470, "Hold dulu! Confirm naik ↑", t, s0 + .9, side="right", name="Sifu VIP")
            bubble(img, 70, 640, "Jangan cut loss, sabar", t, s0 + 1.8, side="right", name="Sifu VIP")
        else:
            st_ = Image.new("RGBA", (680, 150), (0, 0, 0, 0)); d = ImageDraw.Draw(st_)
            d.rounded_rectangle([5, 5, 675, 145], 20, outline=RED + (255,), width=8)
            d.text((340, 75), "MARGIN CALL", font=font("Black", 86), fill=RED, anchor="mm")
            p2 = seg(t, s0 + .9, s0 + 1.2)
            if p2 > 0:
                st_ = st_.rotate(-8, Image.BICUBIC, expand=True); sc = 1.6 - .6 * ease(p2)
                st_ = st_.resize((int(st_.width * sc), int(st_.height * sc)), Image.BICUBIC)
                mv.paste_alpha(img, st_, (W / 2 - st_.width / 2, 430 - st_.height / 2), ease(p2))
        if zoom != 1:
            big = img.resize((int(W * zoom), int(H * zoom)), Image.BILINEAR)
            img = big.crop(((big.width - W) // 2, (big.height - H) // 2 - 40, (big.width - W) // 2 + W, (big.height - H) // 2 - 40 + H))
    elif k == "s3":
        background(img, t); img = img.filter(ImageFilter.GaussianBlur(10))
        img.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 120)))
        msgs = [("\U0001F4E2 VIP SIGNAL RM299/bulan", "chat", "Gold King Signals", "left"),
                ("BUY GOLD NOW, confirm naik!", "chat", "Sifu Profit 100%", "right"),
                ("Slot terhad! Join cepat", "chat", "Forex Jutawan VIP", "left"),
                ("Bukti profit? Nanti admin post", "chat", "Gold King Signals", "right"),
                ("Kumpulan ini telah dipadam", "system", None, "left")]
        for i, (txt, kind, nm, side) in enumerate(msgs):
            txt = txt.replace("\U0001F4E2 ", "")
            bubble(img, 60, 330 + i * 185, txt, t, s0 + .3 + i * .7, side=side, kind=kind, name=nm)
    elif k == "s4":
        background(img, t, drift=.3)
        dark = Image.new("RGBA", (W, H), (0, 0, 0, 150)); img.alpha_composite(dark)
        cone = Image.new("RGBA", (W, H), (0, 0, 0, 0)); cd = ImageDraw.Draw(cone)
        cd.polygon([(250, 640), (330, 640), (900, 1330), (-100, 1330)], fill=(255, 200, 120, 70))
        img.alpha_composite(cone.filter(ImageFilter.GaussianBlur(30)))
        cd2 = ImageDraw.Draw(img); cd2.polygon([(220, 560), (360, 560), (330, 640), (250, 640)], fill=(40, 36, 30))
        cd2.line([(290, 560), (290, 300)], fill=(40, 36, 30), width=8)
        draw_char(img, "slump", 560, 1000, 1.25, t, light=(255, 190, 110), light_xy=(-1.5, 2.0), light_amt=.8)
        p = seg(t, s0 + 1.6, s0 + 2.1)
        if p > 0:
            q = text_q = mv.text_img("?", font("Black", 300), "gold")
            mv.logo(img, q, W / 2 + 140, 520 - 30 * math.sin(t * 2), 300 * back(p), ease(p), glow=GOLD)
    elif k == "s5":
        img.paste(Image.fromarray(sky((4, 8, 30), (12, 24, 60)).astype(np.uint8)))
        speed_lines(img, t)
        sp = ease(seg(t, s0, s0 + 1.1))
        mv.logo3d(img, mv.TRAXA, W / 2, 700, 340, min(1, sp * 3), -540 * (1 - sp) + 10 * math.sin(t * 1.3), glow=GOLD)
        mv.ctext(img, 930, "TRAXA", font("Black", 170), "gold", ease(seg(t, s0 + .5, s0 + 1.0)), glow=GOLD)
        mv.ctext(img, 1130, "T H E   F U T U R E   O F   T R A D I N G", font("SemiBold", 34), WHITE, ease(seg(t, s0 + .8, s0 + 1.3)))
    elif k == "s6":
        img.paste(Image.fromarray(sky((4, 8, 30), (14, 18, 46)).astype(np.uint8))); speed_lines(img, t * .3)
        fr = REASON[int(seg(t, s0 + .3, s1 - .3) * (len(REASON) - 1))]
        src = mv.hide_dot(Image.open(fr).convert("RGB"))
        zp = ease(seg(t, s0 + 1.3, s0 + 1.8)) * (1 - ease(seg(t, s1 - .9, s1 - .4)))
        phone_scene(img, t, s0, s1, src, int(130 * mv.SC), zoom=(560, 1120, zp, 1.7))
    elif k == "s7":
        img.paste(Image.fromarray(sky((4, 8, 30), (14, 18, 46)).astype(np.uint8))); speed_lines(img, t * .3)
        phone_scene(img, t, s0, s1, NOTIF, int(130 * mv.SC))
        for i, (title, body) in enumerate([("Setup baru: GOLD SELL", "M15  •  Entry, SL & TP siap dengan reason"),
                                           ("Get ready: BITCOIN", "Harga hampir ke zon, setup mungkin datang"),
                                           ("Amaran berita USD", "30 minit sebelum berita impak tinggi")]):
            mv.notif_banner(img, 240 + i * 215, title, body, t, s0 + .7 + i * .55, 1 - seg(t, s1 - .3, s1))
    elif k == "s8":
        background(img, t, mode="dawn")
        draw_char(img, "proud", 540, 1150, 1.3, t, light=(255, 170, 110), light_xy=(0, 0), light_amt=.5, rim=(255, 190, 120))
        for i, (val, suf, lab) in enumerate([(5000, "+", "TRADER"), (38, "", "NEGARA")]):
            st = s0 + .3 + i * .5; a = ease(seg(t, st, st + .4))
            if a <= 0: continue
            v = int(val * (1 - (1 - seg(t, st, st + 1.4)) ** 4))
            ti = mv.text_img(f"{v:,}{suf if seg(t, st, st + 1.4) >= 1 else ''}", font("Black", 120), "gold")
            li = mv.text_img(lab, font("Bold", 44), WHITE)
            cx = 290 + i * 500
            mv.paste_alpha(img, ti, (cx - ti.width / 2, 330), a); mv.paste_alpha(img, li, (cx - li.width / 2, 480), a)
    else:  # s9 end card
        img.paste(Image.fromarray(sky((4, 8, 30), (14, 24, 60)).astype(np.uint8))); speed_lines(img, t)
        sp = ease(seg(t, s0, s0 + 1.0))
        mv.logo3d(img, mv.TRAXA, W / 2, 420, 230, min(1, sp * 3), 360 * (1 - sp) + 12 * math.sin(t * 1.3), glow=GOLD)
        mv.ctext(img, 590, "TRAXA", font("Black", 130), "gold", sp, glow=GOLD)
        p = seg(t, T["s9"][0] + 1.0, T["s9"][0] + 1.4); a2 = ease(p)
        if a2 > 0:
            bw, bh = 720, 220; box = [W // 2 - bw // 2, 800, W // 2 + bw // 2, 800 + bh]
            g = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(g).rounded_rectangle(box, 50, fill=GOLD + (int(140 * a2),))
            img.alpha_composite(g.filter(ImageFilter.GaussianBlur(40)))
            m = Image.new("L", (bw, bh), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, bh - 1], 50, fill=int(255 * a2))
            img.paste(mv.GOLD_GRAD.resize((bw, bh)), (box[0], box[1]), m)
            ti = mv.text_img("IFANGFX", font("Black", 128), mv.BLACK); mv.paste_alpha(img, ti, (W / 2 - ti.width / 2, 910 - ti.height / 2), a2)
            mv.shine(img, box, ((t - T["s9"][0]) % 1.6) / 1.0, 50)
        mv.ctext(img, 1080, "traxatradingapp.com/?ref=IFANGFX", font("Bold", 42), WHITE, ease(seg(t, T["s9"][0] + 1.8, T["s9"][0] + 2.2)))
        mv.ctext(img, 1150, "Link kat bio ↑", font("SemiBold", 46), MUTED, ease(seg(t, T["s9"][0] + 2.2, T["s9"][0] + 2.6)))
        mv.logo(img, mv.IFANG, W / 2 - 150, 1300, 150, ease(seg(t, T["s9"][1], T["s9"][1] + .4)))
        mv.ctext(img, 1280, "t.me/iFangFx", font("SemiBold", 40), WHITE, ease(seg(t, T["s9"][1], T["s9"][1] + .4)), dx=80)
    if shake != (0, 0):
        img = img.transform(img.size, Image.AFFINE, (1, 0, shake[0], 0, 1, shake[1]))
    # flash on every scene cut
    for key in KEYS:
        c = SC_[key]
        if key != "s1" and key != "risk" and c - .04 <= t < c + .22:
            img.alpha_composite(Image.new("RGBA", (W, H), (255, 240, 210, int(110 * (1 - seg(t, c - .04, c + .22))))))
    subtitles(img, t)
    d = ImageDraw.Draw(img); f = font("Regular", 28); rl = "Trading melibatkan risiko. Bukan nasihat kewangan."
    d.text(((W - d.textlength(rl, font=f)) / 2, 1830), rl, font=f, fill=(200, 195, 185))
    img.convert("RGB").save(os.path.join(FR, f"{n:05d}.jpg"), quality=92)

# ---------------------------------------------------------------- music: emotional pad, beat drop at the logo
def music(path):
    sr = 44100; tt_ = np.arange(int(sr * DUR)) / sr; out = np.zeros_like(tt_); rng = np.random.default_rng(2)
    def add(t0, sig, g=1.0):
        i = int(t0 * sr)
        if 0 <= i < len(out): out[i:i + len(sig)] += sig[:len(out) - i] * g
    def env(L, dec): x = np.arange(L) / sr; return x, np.exp(-x * dec)
    prog = [(55.0, [220, 261.6, 329.6]), (43.65, [174.6, 220, 261.6]), (65.4, [261.6, 329.6, 392]), (49.0, [196, 246.9, 293.7])]
    step = 60 / 140 / 4; bar = step * 16
    for bi in range(int(DUR / bar) + 1):
        b0 = bi * bar; root, ch = prog[bi % 4]; on = b0 >= DROP - 1e-6
        x = np.arange(int(bar * sr)) / sr; pe = np.minimum(1, x * 2) * np.minimum(1, (bar - x) * 4)
        add(b0, sum(np.sin(2 * np.pi * f / 2 * x) + .3 * np.sin(2 * np.pi * f * x) for f in ch) * pe, .03)
        for k_ in range(8 if on else 4):  # piano-like plucks (sparser before the drop)
            f = ch[k_ % 3] * 2; x, e = env(int(.6 * sr), 5)
            add(b0 + k_ * (step * (2 if on else 4)), (np.sin(2 * np.pi * f * x) + .25 * np.sin(4 * np.pi * f * x)) * e, .05)
        if not on:
            if bi % 2 == 0:  # heartbeat
                for o in (0, .28):
                    x, e = env(int(.25 * sr), 18); add(b0 + o, np.sin(2 * np.pi * (45 + 40 * np.exp(-x * 30)) * x) * e, .35)
            continue
        for st, ln in ((0, 7), (10, 6)):
            x = np.arange(int(step * ln * sr)) / sr; f = root * (1 + .6 * np.exp(-x * 40))
            add(b0 + st * step, np.tanh(2.2 * np.sin(2 * np.pi * np.cumsum(f) / sr)) * np.minimum(1, (step * ln - x) * 20), .4)
        for st in (0, 7, 10):
            x, e = env(int(.2 * sr), 18); add(b0 + st * step, np.sin(2 * np.pi * (45 + 120 * np.exp(-x * 45)) * x) * e, .7)
        x, e = env(int(.18 * sr), 28); add(b0 + 8 * step, (rng.standard_normal(len(x)) * .8 + np.sin(2 * np.pi * 190 * x)) * e, .3)
        for h in range(8):
            x, e = env(int(.035 * sr), 110); add(b0 + h * 2 * step, rng.standard_normal(len(x)) * e, .09)
    L = int(1.2 * sr); x = np.arange(L) / sr; add(DROP - 1.2, rng.standard_normal(L) * (x / 1.2) ** 2, .3)   # riser
    x, e = env(int(1.5 * sr), 2.5); add(DROP, np.sin(2 * np.pi * (40 + 60 * np.exp(-x * 8)) * x) * e, .9)  # boom
    out *= np.minimum(1, np.minimum(tt_ / .5, (DUR - tt_) / 1.5))
    out = out / np.abs(out).max() * .25
    if os.environ.get("MUSIC") == "0": out[:] = 0
    vo = np.zeros_like(out)
    for k_, (a0, _) in T.items():
        a = CLIPS[k_]; i = int(a0 * sr); vo[i:i + len(a)] += a[:len(vo) - i]
    vo = vo / (np.abs(vo).max() + 1e-9) * .9
    duck = np.convolve((np.abs(vo) > .02).astype(np.float32), np.ones(4410) / 4410, "same")
    mix = out * (1 - .45 * np.clip(duck * 3, 0, 1)) + vo
    mix = np.int16(np.clip(mix / max(1.0, np.abs(mix).max()), -1, 1) * .95 * 32767)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(mix.tobytes())

if __name__ == "__main__":
    only = [float(x) for x in sys.argv[1:]]
    if only:
        for x in only: frame(int(x * FPS))
        sys.exit()
    for n in range(N): frame(n)
    wav = os.path.join(OUT, "audio.wav"); music(wav); mp4 = os.path.join(OUT, "traxa_story.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(FR, "%05d.jpg"), "-i", wav,
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
                    "-shortest", "-movflags", "+faststart", mp4], check=True)
    print("done", mp4, round(DUR, 1))
