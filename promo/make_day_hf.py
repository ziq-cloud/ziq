"""'24 Jam Bersama TRAXA' - a day-in-the-life motion-graphics promo, built with HyperFrames.

Usage: python3 make_day_hf.py [--no-render]   -> out_day/project + out_day/traxa_24jam.mp4
Env: VOICE (default ms-MY-OsmanNeural), MUSIC=0 for voice only. Needs the `hyperframes` CLI.
"""
import hashlib, html, json, math, os, shutil, subprocess, sys, wave
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_video as mv   # screen recordings, screenshots, AssistiveTouch dot removal

OUT = os.path.join(HERE, "out_day"); PROJ = os.path.join(OUT, "project"); A = os.path.join(PROJ, "assets")
CODE, LINK = "IFANGFX", "traxatradingapp.com/?ref=IFANGFX"
W, H, SR = 1080, 1920, 44100
VOICE = os.environ.get("VOICE", "ms-MY-OsmanNeural")
def r(x): return round(float(x), 3)

# ------------------------------------------------------------------ script
# key, voice, caption line 1, caption line 2 (gold), clock, period label, sky
BEATS = [
    ("hook", "Macam mana rupa satu hari trader, dengan TRAXA?", "Macam mana rupa satu hari trader,", "dengan TRAXA?", None, None, "night"),
    ("t1", "Pukul lapan pagi. Semak trend dan key level, dari M5 sampai D1.", "Semak trend & key level,", "dari M5 sampai D1.", "08:00", "PAGI", "dawn"),
    ("t2", "Sebelas empat puluh lima. Harga hampir ke zon, TRAXA bagi get ready alert.", "Harga hampir ke zon,", "TRAXA bagi get ready alert.", "11:45", "TENGAH HARI", "day"),
    ("t3", "Dua suku petang. Setup masuk, siap dengan reason kenapa ia dihantar.", "Setup masuk, siap dengan", "reason kenapa ia dihantar.", "14:15", "PETANG", "day"),
    ("t4", "Lapan malam. Tiga puluh minit sebelum berita USD, amaran dah sampai.", "30 minit sebelum berita USD,", "amaran dah sampai.", "20:00", "MALAM", "dusk"),
    ("t5", "Sebelas malam. Masa belajar: market structure, liquidity, breakout.", "Masa belajar: market structure,", "liquidity, breakout.", "23:00", "LEWAT MALAM", "night"),
    ("cta", "Kau teruskan hidup. Biar TRAXA pantau pasaran. Guna kod, i-Fang F X.", "Kau teruskan hidup,", "biar TRAXA pantau pasaran.", None, None, "night"),
    ("risk", "Trading ada risiko. Tiada jaminan untung.", "Trading ada risiko.", "Tiada jaminan untung.", None, None, "night"),
]

def tts(key, text):
    d = os.path.join(HERE, "voice", VOICE); os.makedirs(d, exist_ok=True)
    mp3 = os.path.join(d, f"day_{key}_{hashlib.md5((text + '+6%').encode()).hexdigest()[:6]}.mp3")
    if not os.path.exists(mp3):
        cmd = ["edge-tts", "--voice", VOICE, "--rate=+6%", "--text", text, "--write-media", mp3]
        if os.environ.get("HTTPS_PROXY"): cmd[1:1] = ["--proxy", os.environ["HTTPS_PROXY"]]
        for _ in range(4):
            res = subprocess.run(cmd, capture_output=True)
            if res.returncode == 0 and os.path.getsize(mp3) > 2000: break
            if os.path.exists(mp3): os.remove(mp3)
        else: raise RuntimeError(res.stderr.decode()[-300:])
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", mp3, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    nz = np.where(np.abs(a) > .01)[0]
    return a[max(0, nz[0] - 800):nz[-1] + 2000]

CLIPS, T, cur = {}, {}, .4
GAP = {"hook": 0, "t1": 1.3, "t2": .7, "t3": .7, "t4": .7, "t5": .7, "cta": .9, "risk": .3}
for key, text, *_ in BEATS:
    cur += GAP[key]; a = tts(key, text); CLIPS[key] = a; T[key] = (cur, cur + len(a) / SR); cur = T[key][1] + .2
DUR = cur + 1.2
# a beat's segment: from 0.5 s before its voice to the next beat's segment start
KEYS = [b[0] for b in BEATS]
SEG = {}
for i, k in enumerate(KEYS):
    s0 = 0 if i == 0 else T[k][0] - .55
    SEG[k] = s0
def seg_end(k):
    i = KEYS.index(k)
    nxt = [x for x in KEYS[i + 1:] if x != "risk"]
    return SEG[nxt[0]] if nxt and k != "cta" else DUR
DINGS = [T["t2"][0] - .35, T["t3"][0] - .35, T["t4"][0] - .35]

# ------------------------------------------------------------------ music: warm lo-fi, 84 bpm
def music(path):
    rng = np.random.default_rng(7); n = int(DUR * SR); out = np.zeros(n); t = np.arange(n) / SR
    def add(t0, sig, g=1.):
        i = int(t0 * SR)
        if 0 <= i < n: out[i:i + len(sig)] += sig[:n - i] * g
    beat = 60 / 84; bar = beat * 4
    chords = [[220, 261.6, 329.6, 392], [174.6, 220, 261.6, 329.6], [196, 246.9, 293.7, 349.2], [164.8, 207.7, 246.9, 329.6]]
    for bi in range(int(DUR / bar) + 1):
        b0 = bi * bar; ch = chords[bi % 4]; L = int(bar * SR); x = np.arange(L) / SR
        env = np.minimum(1, x * 3) * np.minimum(1, (bar - x) * 3)
        epiano = sum(np.sin(2 * np.pi * f * x) * (1 + .3 * np.sin(2 * np.pi * 5 * x)) + .2 * np.sin(4 * np.pi * f * x) for f in ch)
        add(b0, epiano * env * np.exp(-x * .6), .028)
        add(b0, np.sin(2 * np.pi * ch[0] / 4 * x) * env, .12)                              # bass
        if b0 < SEG["t1"] - .2: continue                                                     # drums from 08:00
        for k in (0, 2.5):                                                                   # kick
            xx = np.arange(int(.3 * SR)) / SR; add(b0 + k * beat, np.sin(2 * np.pi * (50 + 70 * np.exp(-xx * 35)) * xx) * np.exp(-xx * 10), .55)
        for k in (1, 3):                                                                     # soft snare
            xx = np.arange(int(.2 * SR)) / SR; add(b0 + k * beat, rng.standard_normal(len(xx)) * np.exp(-xx * 22), .14)
        for k in range(8):                                                                   # swung hats
            xx = np.arange(int(.04 * SR)) / SR; add(b0 + k * beat / 2 + (.06 if k % 2 else 0), rng.standard_normal(len(xx)) * np.exp(-xx * 90), .05)
    out += rng.standard_normal(n) * .004 * (rng.random(n) < .002) * 40                       # vinyl crackle
    for d in DINGS:
        xx = np.arange(int(.6 * SR)) / SR
        add(d, (np.sin(2 * np.pi * 1318.5 * xx) + .6 * np.sin(2 * np.pi * 1975.5 * xx)) * np.exp(-xx * 8) * np.minimum(1, xx * 400), .25)
    out *= np.minimum(1, np.minimum(t / .8, (DUR - t) / 1.5)); out = out / np.abs(out).max() * .3
    if os.environ.get("MUSIC") == "0": out[:] = 0
    vo = np.zeros(n)
    for k, (a0, _) in T.items():
        c = CLIPS[k]; i = int(a0 * SR); vo[i:i + len(c)] += c[:n - i]
    vo = vo / (np.abs(vo).max() + 1e-9) * .9
    duck = np.convolve((np.abs(vo) > .02).astype(float), np.ones(4410) / 4410, "same")
    mix = out * (1 - .4 * np.clip(duck * 3, 0, 1)) + vo
    mix = np.int16(np.clip(mix / max(1, np.abs(mix).max()), -1, 1) * .95 * 32767)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(mix.tobytes())

# ------------------------------------------------------------------ assets
def clip_mp4(frames, dst):
    tmp = dst + "_frames"; shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    for k, f in enumerate(frames):
        mv.hide_dot(Image.open(f).convert("RGB")).save(os.path.join(tmp, f"{k:05d}.jpg"), quality=92)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", os.path.join(tmp, "%05d.jpg"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", dst], check=True)
    shutil.rmtree(tmp)

def build_assets():
    if os.path.exists(PROJ): shutil.rmtree(PROJ)
    os.makedirs(A)
    shutil.copy(os.path.join(HERE, "assets/vendor/gsap.min.js"), A)
    shutil.copy(os.path.join(HERE, "assets/traxa_icon.png"), A)
    mv.IFANG.save(os.path.join(A, "ifang.png"))
    mv.SCREENS["levels"].save(os.path.join(A, "levels.png")); mv.SCREENS["notif"].save(os.path.join(A, "notif.png"))
    clip_mp4(mv.REC_SHOTS[("rec3.mp4", 5.0, 11.0)], os.path.join(A, "reason.mp4"))
    clip_mp4(mv.REC_SHOTS[("rec4.mp4", 4.3, 10.4)], os.path.join(A, "news.mp4"))
    clip_mp4(mv.REC_SHOTS[("rec6.mp4", 0.0, 4.3)], os.path.join(A, "edu.mp4"))
    music(os.path.join(A, "audio.wav"))

# ------------------------------------------------------------------ page
def words(text, cls): return f'<div class="{cls}">' + " ".join(f'<span class="w">{html.escape(w)}</span>' for w in text.split()) + "</div>"
def banner(bid, title, body, top):
    return (f'<div class="banner" id="{bid}" style="top:{top}px"><img src="assets/traxa_icon.png"><div>'
            f'<div class="bt"><b>TRAXA</b><i>sekarang</i></div><div class="bh">{html.escape(title)}</div>'
            f'<div class="bb">{html.escape(body)}</div></div></div>')

def page():
    t1, t2, t3, t4, t5, cta = (SEG[k] for k in ("t1", "t2", "t3", "t4", "t5", "cta"))
    # screen content inside the phone, each piece timed at root level of the phone (the phone itself is untimed)
    screens = [
        f'<img id="sc-levels" class="clip scr" src="assets/levels.png" data-start="{r(t1)}" data-duration="{r(t2 - t1)}" style="top:-87px">',
        f'<img id="sc-notif" class="clip scr" src="assets/notif.png" data-start="{r(t2)}" data-duration="{r(T["t3"][0] - .1 - t2)}" style="top:-87px">',
        f'<video id="sc-reason" class="clip scr" src="assets/reason.mp4" muted data-start="{r(T["t3"][0] - .1)}" data-duration="{r(t4 - T["t3"][0] + .1)}" data-media-start="1" style="top:-87px"></video>',
        f'<video id="sc-news" class="clip scr" src="assets/news.mp4" muted data-start="{r(t4)}" data-duration="{r(t5 - t4)}" data-media-start="0" style="top:-87px"></video>',
        f'<video id="sc-edu" class="clip scr" src="assets/edu.mp4" muted data-start="{r(t5)}" data-duration="{r(cta - t5)}" data-media-start="0" style="top:-87px"></video>',
    ]
    clocks = "".join(f'<div class="clock" id="ck-{b[0]}"><span class="hh">{b[4]}</span><div class="per">{b[5]}</div></div>'
                     for b in BEATS if b[4])
    subs = "".join(f'<div class="clip sub" id="sub-{k}" data-start="{r(T[k][0] - .1)}" data-duration="{r(T[k][1] - T[k][0] + .45)}">'
                   + words(l1, "l1") + words(l2, "l2") + "</div>" for k, _, l1, l2, *_ in BEATS)
    stars = "".join(f'<i class="star" style="left:{(k * 137) % 1060 + 10}px;top:{(k * 263) % 900 + 20}px;'
                    f'transform:scale({.5 + (k % 5) * .25})"></i>' for k in range(70))
    return f"""<!doctype html>
<html lang="ms" data-resolution="portrait"><head><meta charset="UTF-8"><meta name="viewport" content="width=1080, height=1920">
<script src="assets/gsap.min.js"></script><style>{CSS}</style></head>
<body><div id="root" data-composition-id="main" data-start="0" data-duration="{r(DUR)}" data-width="1080" data-height="1920">
  <div class="sky" id="sky-night"></div><div class="sky" id="sky-dawn"></div><div class="sky" id="sky-day"></div><div class="sky" id="sky-dusk"></div>
  <div id="stars">{stars}</div>
  <div class="orb sun" id="sun"></div><div class="orb moon" id="moon"></div>
  <div class="city"></div>
  <div class="hook" id="hook"><div class="big" id="bigclock">00:00</div><div class="h24" id="h24">24 JAM</div><div class="hb" id="hb">bersama <b>TRAXA</b></div></div>
  {clocks}
  <div class="stage"><div class="phone" id="phone"><div class="screen">{''.join(screens)}</div></div></div>
  {banner("bn2", "Get ready: GOLD", "Harga hampir ke zon, setup mungkin datang", 560)}
  {banner("bn3", "Setup baru: GOLD", "M15  \u2022  Entry, SL & TP siap dengan reason", 560)}
  {banner("bn4", "Amaran berita USD", "30 minit sebelum berita impak tinggi", 560)}
  <div class="end" id="end">
    <div class="elogo" id="elogo"><img src="assets/traxa_icon.png"></div>
    <div class="ebrand" id="ebrand">TRAXA</div>
    <div class="codebox" id="codebox"><div class="shine" id="shine"></div>{''.join(f'<span class="cl">{c}</span>' for c in CODE)}</div>
    <div class="link" id="link">{LINK}</div><div class="bio" id="bio">Link kat bio \u2191</div>
    <div class="tg" id="tg"><img src="assets/ifang.png"><span>t.me/iFangFx</span></div>
  </div>
  {subs}
  <div class="risk">Trading melibatkan risiko. Bukan nasihat kewangan.</div>
  <audio id="vo" src="assets/audio.wav" data-start="0" data-duration="{r(DUR)}" data-volume="1"></audio>
</div>
<script>
  window.__timelines = window.__timelines || {{}};
  const tl = gsap.timeline({{ paused: true }});
  {js()}
  window.__timelines["main"] = tl;
  tl.seek(0);
</script></body></html>"""

def js():
    J = []; a = J.append
    t1, t2, t3, t4, t5, cta = (SEG[k] for k in ("t1", "t2", "t3", "t4", "t5", "cta"))
    # sky: cross-fade between the four skies by time of day
    a('tl.set("#sky-dawn,#sky-day,#sky-dusk",{opacity:0},0);')
    for sky, t in (("dawn", t1), ("day", t2), ("dusk", t4)):
        a(f'tl.to("#sky-{sky}",{{opacity:1,duration:1.0,ease:"sine.inOut"}},{r(t - .2)});')
    a(f'tl.to("#sky-dawn,#sky-day,#sky-dusk",{{opacity:0,duration:1.2,ease:"sine.inOut"}},{r(t5 - .2)});')
    a(f'tl.fromTo("#stars",{{opacity:1}},{{opacity:0,duration:1}},{r(t1 - .2)}); tl.to("#stars",{{opacity:1,duration:1.2}},{r(t5 - .2)});')
    # sun travels an arc from dawn to dusk; the moon rises at night
    a(f'tl.fromTo("#sun",{{x:-160,y:520,opacity:0}},{{x:120,y:140,opacity:1,duration:{r(t2 - t1)},ease:"sine.out"}},{r(t1 - .2)});')
    a(f'tl.to("#sun",{{x:620,y:60,duration:{r(t4 - t2)},ease:"none"}},{r(t2)});')
    a(f'tl.to("#sun",{{x:1100,y:520,opacity:0,duration:{r(t5 - t4)},ease:"sine.in"}},{r(t4)});')
    a(f'tl.fromTo("#moon",{{x:-140,y:600,opacity:0}},{{x:150,y:150,opacity:1,duration:{r(cta - t5 + 1)},ease:"sine.out"}},{r(t5 - .2)});')
    # hook: clock spins 00:00 -> 24:00, then "24 JAM" slams in
    a('(function(){const o={m:0};tl.to(o,{m:1440,duration:1.8,ease:"power2.in",onUpdate:()=>{const m=Math.round(o.m)%1441;'
      'document.querySelector("#bigclock").textContent=String(Math.floor(m/60)).padStart(2,"0")+":"+String(m%60).padStart(2,"0");}},.2);})();')
    a('tl.from("#bigclock",{scale:.6,opacity:0,duration:.4,ease:"back.out(2)"},0);')
    a('tl.from("#h24",{scale:2.6,opacity:0,duration:.35,ease:"power4.in"},2.0);')
    a('tl.from("#hb",{y:40,opacity:0,duration:.4,ease:"power3.out"},2.3);')
    a(f'tl.to("#hook",{{y:-120,opacity:0,duration:.45,ease:"power2.in"}},{r(t1 - .45)});')
    # clocks: each time slot rolls in from below, rolls out upward
    slots = [b for b in BEATS if b[4]]
    for i, b in enumerate(slots):
        k = b[0]; s0 = SEG[k]; s1 = SEG[slots[i + 1][0]] if i + 1 < len(slots) else cta
        a(f'tl.fromTo("#ck-{k}",{{y:90,opacity:0,filter:"blur(10px)"}},{{y:0,opacity:1,filter:"blur(0px)",duration:.45,ease:"power3.out"}},{r(s0)});')
        a(f'tl.to("#ck-{k}",{{y:-90,opacity:0,duration:.35,ease:"power2.in"}},{r(s1 - .35)});')
    # phone: swings in at 08:00, gentle float, leaves before the end card
    a(f'tl.set("#phone",{{opacity:0}},0);')
    a(f'tl.fromTo("#phone",{{rotationY:-70,x:-520,opacity:0}},{{rotationY:6,x:0,opacity:1,duration:.8,ease:"power3.out"}},{r(t1)});')
    for i, (tA, tB) in enumerate(((t1 + .8, t2), (t2, t3), (t3, t4), (t4, t5), (t5, cta))):
        a(f'tl.to("#phone",{{rotationY:{-6 if i % 2 == 0 else 6},y:{-10 if i % 2 == 0 else 10},duration:{r(tB - tA)},ease:"sine.inOut"}},{r(tA)});')
    a(f'tl.to("#phone",{{rotationY:70,x:520,opacity:0,duration:.5,ease:"power2.in"}},{r(cta - .5)});')
    # notifications drop onto the phone with a ding
    for bid, k, out in (("bn2", "t2", T["t2"][1] + .2), ("bn3", "t3", T["t3"][0] + .9), ("bn4", "t4", T["t4"][1] + .1)):
        t0 = T[k][0] - .35
        a(f'tl.fromTo("#{bid}",{{rotationX:-80,y:-180,opacity:0,scale:.85}},{{rotationX:0,y:0,opacity:1,scale:1,duration:.55,ease:"back.out(1.6)"}},{r(t0)});')
        a(f'tl.to("#{bid}",{{y:-60,opacity:0,duration:.3,ease:"power2.in"}},{r(out)});')
    # end card
    a(f'tl.set("#end",{{opacity:0}},0); tl.set("#end",{{opacity:1}},{r(cta)});')
    a(f'tl.fromTo("#elogo",{{rotationY:-540,scale:.2,opacity:0}},{{rotationY:0,scale:1,opacity:1,duration:1.1,ease:"power3.out"}},{r(cta)});')
    a(f'tl.fromTo("#ebrand",{{y:60,opacity:0}},{{y:0,opacity:1,duration:.5,ease:"power3.out"}},{r(cta + .4)});')
    tc = T["cta"][1] - 1.6
    a(f'tl.fromTo("#codebox",{{scale:0,opacity:0}},{{scale:1,opacity:1,duration:.5,ease:"back.out(2)"}},{r(tc - .3)});')
    a(f'tl.from("#codebox .cl",{{y:-90,opacity:0,duration:.35,stagger:.12,ease:"bounce.out"}},{r(tc - .1)});')
    a(f'tl.fromTo("#shine",{{x:-500}},{{x:900,duration:1.2,repeat:2,repeatDelay:.4,ease:"power1.inOut"}},{r(tc + .8)});')
    a(f'tl.fromTo("#link",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(tc + .6)});')
    a(f'tl.fromTo("#bio",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(tc + 1.0)});')
    a(f'tl.fromTo("#tg",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(T["risk"][0])});')
    # captions
    for k, *_ in BEATS:
        t0, t1_ = T[k]
        a(f'tl.from("#sub-{k} .l1 .w",{{y:40,opacity:0,duration:.28,stagger:.05,ease:"back.out(2.4)"}},{r(t0 - .05)});')
        a(f'tl.from("#sub-{k} .l2",{{opacity:0,scale:1.15,filter:"blur(10px)",duration:.35,ease:"power3.out"}},{r(t0 + .35)});')
        a(f'tl.to("#sub-{k}",{{opacity:0,duration:.2}},{r(t1_ + .15)});')
    a(f'tl.fromTo(".star",{{opacity:.3}},{{opacity:1,duration:1.3,stagger:{{each:.05,repeat:{int(DUR / 1.3)},yoyo:true}},ease:"sine.inOut"}},0);')
    return "\n  ".join(J)

CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:1080px; height:1920px; overflow:hidden; background:#060818; font-family:'Inter', sans-serif; }
#root { position:relative; width:1080px; height:1920px; overflow:hidden; }
.clip { position:absolute; }
.sky { position:absolute; inset:0; }
#sky-night { background:linear-gradient(180deg, #050816 0%, #0d1638 55%, #1d1f4a 100%); }
#sky-dawn  { background:linear-gradient(180deg, #2a3570 0%, #c86a5a 55%, #ffb36b 100%); }
#sky-day   { background:linear-gradient(180deg, #1f6fd1 0%, #5aa7ec 55%, #bfe2ff 100%); }
#sky-dusk  { background:linear-gradient(180deg, #1b1446 0%, #6a2f7a 55%, #e0675a 100%); }
#stars { position:absolute; inset:0; }
.star { position:absolute; width:5px; height:5px; border-radius:50%; background:#fff6e0; }
.orb { position:absolute; left:0; top:0; width:170px; height:170px; border-radius:50%; }
.sun { background:radial-gradient(circle, #fff6c8 0%, #ffd36b 45%, rgba(255,190,90,0) 70%); }
.moon { background:radial-gradient(circle at 35% 35%, #fffbe8 0%, #e8e2cf 55%, rgba(232,226,207,0) 72%); }
.city { position:absolute; left:0; right:0; bottom:0; height:520px;
        background:linear-gradient(180deg, rgba(5,6,15,0) 0%, rgba(5,6,15,.85) 35%, #05060f 100%); }
.hook { position:absolute; left:0; right:0; top:520px; text-align:center; z-index:6; }
.hook .big { font:900 220px 'Inter'; color:#fff; letter-spacing:4px; text-shadow:0 0 50px rgba(255,226,150,.5); font-variant-numeric:tabular-nums; }
.hook .h24 { font:900 150px 'Inter'; background:linear-gradient(180deg,#FFE296,#E2B25C 55%,#A0702C); -webkit-background-clip:text;
             background-clip:text; color:transparent; margin-top:10px; }
.hook .hb { font:600 60px 'Inter'; color:#fff; margin-top:6px; }
.hook .hb b { color:#FFE296; }
.clock { position:absolute; left:0; right:0; top:200px; text-align:center; z-index:6; opacity:0; }
.clock .hh { font:900 150px 'Inter'; color:#fff; letter-spacing:6px; text-shadow:0 6px 30px rgba(0,0,0,.35); font-variant-numeric:tabular-nums; }
.clock .per { font:800 40px 'Inter'; color:#fff; letter-spacing:14px; margin-top:-6px; opacity:.9; }
.stage { position:absolute; inset:0; perspective:1600px; z-index:4; }
.phone { position:absolute; left:214px; top:430px; width:652px; height:1212px; border-radius:72px; background:#141210;
         border:3px solid #E2B25C; padding:16px; box-shadow:0 30px 120px rgba(0,0,0,.55), 0 0 80px rgba(226,178,92,.35);
         transform:scale(.68); transform-origin:50% 0%; }
.screen { position:relative; width:620px; height:1180px; border-radius:58px; overflow:hidden; background:#000; }
.scr { left:0; width:620px; height:auto; }
video.scr { height:1347px; object-fit:cover; }
.banner { position:absolute; left:70px; width:940px; height:180px; border-radius:38px; background:rgba(28,26,24,.95);
          border:2px solid rgba(226,178,92,.6); display:flex; align-items:center; gap:26px; padding:0 30px; color:#fff;
          box-shadow:0 18px 60px rgba(0,0,0,.55); transform-origin:50% 0%; z-index:8; opacity:0; }
.banner img { width:84px; height:84px; border-radius:18px; }
.banner .bt { display:flex; justify-content:space-between; width:740px; font:600 30px 'Inter'; color:#aaa091; }
.banner .bt i { font-style:normal; font-weight:400; }
.banner .bh { font:700 44px 'Inter'; margin-top:4px; }
.banner .bb { font:400 33px 'Inter'; color:#d2cdc3; }
.end { position:absolute; inset:0; z-index:7; }
.elogo { position:absolute; left:50%; top:300px; margin-left:-130px; width:260px; height:260px; perspective:900px; }
.elogo img { width:260px; height:260px; filter:drop-shadow(0 0 50px rgba(226,178,92,.75)); }
.ebrand { position:absolute; left:0; right:0; top:580px; text-align:center; font:900 130px 'Inter';
          background:linear-gradient(180deg,#FFE296,#E2B25C 55%,#A0702C); -webkit-background-clip:text; background-clip:text; color:transparent; }
.codebox { position:absolute; left:50%; top:760px; margin-left:-330px; width:660px; height:190px; border-radius:50px; overflow:hidden;
           background:linear-gradient(180deg, #FFE296, #E2B25C 55%, #A0702C); box-shadow:0 0 90px rgba(226,178,92,.6);
           display:flex; align-items:center; justify-content:center; gap:2px; opacity:0; }
.codebox .cl { font:900 108px 'Inter'; color:#0d0b08; display:inline-block; }
.shine { position:absolute; top:-40px; left:0; width:120px; height:300px; background:linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,.55), rgba(255,255,255,0)); transform:rotate(18deg); }
.link { position:absolute; left:0; right:0; top:985px; text-align:center; font:700 36px 'Inter'; color:#fff; opacity:0; }
.bio { position:absolute; left:0; right:0; top:1045px; text-align:center; font:600 42px 'Inter'; color:#c9c1b2; opacity:0; }
.tg { position:absolute; left:0; right:0; top:1125px; display:flex; justify-content:center; align-items:center; gap:24px; font:600 40px 'Inter'; color:#fff; opacity:0; }
.tg img { height:84px; }
.sub { left:0; right:0; top:1300px; height:200px; text-align:center; z-index:20; }
.sub .l1 { font:700 50px 'Inter'; color:#fff; text-shadow:0 0 6px #000, 0 0 14px #000, 0 4px 10px #000; padding:0 30px; }
.sub .l2 { font:italic 800 54px 'Inter'; color:#FFE296; margin-top:8px; text-shadow:0 0 6px #000, 0 0 14px #000, 0 4px 10px #000; padding:0 30px; }
.sub .w { display:inline-block; }
.risk { position:absolute; left:0; right:0; top:1478px; text-align:center; font:400 28px 'Inter'; color:#c8c3b9; z-index:25; }
"""

def build():
    build_assets()
    open(os.path.join(PROJ, "index.html"), "w").write(page())
    json.dump({"$schema": "https://hyperframes.heygen.com/schema/hyperframes.json", "paths": {"assets": "assets"}},
              open(os.path.join(PROJ, "hyperframes.json"), "w"), indent=2)
    json.dump({"id": "traxa-24jam", "name": "TRAXA 24 jam"}, open(os.path.join(PROJ, "meta.json"), "w"))
    print("project ready", PROJ, "duration", r(DUR), {k: (r(a), r(b)) for k, (a, b) in T.items()})

if __name__ == "__main__":
    build()
    if "--no-render" not in sys.argv:
        env = dict(os.environ, PUPPETEER_EXECUTABLE_PATH=os.environ.get("PUPPETEER_EXECUTABLE_PATH", "/opt/pw-browsers/chromium"),
                   HYPERFRAMES_SKIP_SKILLS="1")
        out = os.path.join(OUT, "traxa_24jam.mp4")
        subprocess.run(["hyperframes", "render", "-o", out, "-q", "delivery", "-w", "4"], cwd=PROJ, env=env, check=True)
        print("done", out)
