"""Build the TRAXA story promo as a HyperFrames project (HTML + GSAP) and render it to MP4.

Reuses the story timeline, voice-over and music from make_story.py, and the illustrations
(+ person/background layers) in assets/story. Usage:
    python3 make_story_hf.py            -> out_hf/project (HyperFrames project) + out_hf/traxa_story_hf.mp4
    python3 make_story_hf.py --no-render
Env: VOICE (as make_story), MUSIC=0 for a voice-only mix. Needs the `hyperframes` CLI (npm i -g hyperframes).
"""
import html, json, os, shutil, subprocess, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("STORY_STYLE", "anime")
import make_story as s
mv = s.mv

OUT = os.path.join(HERE, "out_hf"); PROJ = os.path.join(OUT, "project"); A = os.path.join(PROJ, "assets")
CODE, LINK = "IFANGFX", "traxatradingapp.com/?ref=IFANGFX"
W, H = 1080, 1920
T, SC_, DUR = s.T, s.SC_, s.DUR
end = s.scene_end

def r(x): return round(float(x), 3)

# ------------------------------------------------------------------ assets
def build_assets():
    if os.path.exists(PROJ): shutil.rmtree(PROJ)
    os.makedirs(A)
    shutil.copy(os.path.join(HERE, "assets/vendor/gsap.min.js"), A)
    for i in range(1, 9):
        shutil.copy(os.path.join(HERE, f"assets/story/layers/{i:02d}_bg.jpg"), A)
        shutil.copy(os.path.join(HERE, f"assets/story/layers/{i:02d}_fg.png"), A)
    shutil.copy(os.path.join(HERE, "assets/traxa_icon.png"), A)
    mv.IFANG.save(os.path.join(A, "ifang.png"))
    mv.SCREENS["notif"].save(os.path.join(A, "notif.png"))
    # app footage for the "reason" scene, AssistiveTouch dot removed
    tmp = os.path.join(OUT, "reason_frames"); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    for k, f in enumerate(s.REASON):
        mv.hide_dot(Image.open(f).convert("RGB")).save(os.path.join(tmp, f"{k:05d}.jpg"), quality=92)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "30", "-i", os.path.join(tmp, "%05d.jpg"), "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", os.path.join(A, "reason.mp4")], check=True)
    s.music(os.path.join(A, "audio.wav"))

# ------------------------------------------------------------------ html pieces
def words(text, cls):
    return f'<div class="{cls}">' + " ".join(f'<span class="w">{html.escape(w)}</span>' for w in text.split()) + "</div>"

def layered(i, sid):
    return (f'<div class="cam" id="{sid}-bg" style="background-image:url(assets/{i:02d}_bg.jpg)"></div>'
            f'<div class="cam" id="{sid}-fgw"><div class="fg" id="{sid}-fg" style="background-image:url(assets/{i:02d}_fg.png)"></div></div>'
            '<div class="vig"></div>')

def bubble(bid, name, text, kind="chat", side="left", top=0):
    nm = f'<span class="nm">{html.escape(name)}</span>' if name else ""
    pos = "left:50px" if side == "left" else "right:50px"
    return f'<div class="bubble {kind}" id="{bid}" style="top:{top}px;{pos}">{nm}{html.escape(text)}</div>'

def banner(bid, title, body, top):
    return (f'<div class="banner" id="{bid}" style="top:{top}px"><img src="assets/traxa_icon.png">'
            f'<div><div class="bt"><b>TRAXA</b><i>sekarang</i></div><div class="bh">{html.escape(title)}</div>'
            f'<div class="bb">{html.escape(body)}</div></div></div>')

def scene(sid, k, inner, extra_cls="", timed=True):
    s0, s1 = SC_[k], end(k)
    if not timed:
        return f'<div class="scene untimed {extra_cls}" id="{sid}">{inner}</div>'
    return (f'<div class="clip scene {extra_cls}" id="{sid}" data-start="{r(s0)}" data-duration="{r(s1 - s0)}">'
            f'{inner}</div>')

def build_html():
    sc = []
    # 1-2-3: hold dulu, crash, groups
    sc.append(scene("sc1", "s1", layered(1, "sc1") +
                    bubble("b11", "Sifu VIP", "Hold dulu! Confirm naik \u2191", side="right", top=880) +
                    bubble("b12", "Sifu VIP", "Jangan cut loss, sabar", side="right", top=1050)))
    sc.append(scene("sc2", "s2", layered(2, "sc2") + '<div class="redpulse" id="sc2-red"></div>'
                    '<div class="stamp" id="stamp" data-layout-allow-occlusion>MARGIN CALL</div>'))
    msgs = [("Gold King Signals", "VIP SIGNAL RM299/bulan", "chat"), ("Sifu Profit 100%", "BUY GOLD NOW, confirm naik!", "chat"),
            ("Forex Jutawan VIP", "Slot terhad! Join cepat", "chat"), (None, "Kumpulan ini telah dipadam", "system")]
    sc.append(scene("sc3", "s3", layered(3, "sc3") + '<div class="dim" id="sc3-dim"></div>' +
                    "".join(bubble(f"b3{i}", n, t, kd, "left" if i % 2 == 0 else "right", 660 + i * 150) for i, (n, t, kd) in enumerate(msgs))))
    # 4: slump -> determined (cross-fade inside one scene)
    sc.append(scene("sc4", "s4", layered(4, "sc4") + f'<div class="cam" id="sc4b-bg" style="background-image:url(assets/05_bg.jpg)"></div>'
                    f'<div class="cam" id="sc4b-fgw"><div class="fg" id="sc4b-fg" style="background-image:url(assets/05_fg.png)"></div></div>'
                    '<div class="hope" id="hope"></div>'))
    # 5: logo reveal
    lines = "".join(f'<div class="ray" style="transform:rotate({a}deg)"><i></i></div>' for a in range(0, 360, 9))
    sc.append(scene("sc5", "s5", f'<div class="space"></div><div class="rays" id="rays">{lines}</div>'
                    '<div class="logo3d" id="logo"><img src="assets/traxa_icon.png"></div>'
                    '<div class="brand" id="brand">' + "".join(f'<span>{c}</span>' for c in "TRAXA") + '</div>'
                    '<div class="tag" id="tag">THE FUTURE OF TRADING</div>', "dark"))
    # 6: app footage in a 3D phone
    s6, s6e = SC_["s6"], end("s6")
    sc.append(scene("sc6", "s6", f'<div class="space"></div><div class="rays slow">{lines}</div>'
                    '<div class="stage"><div class="phone" id="phone"><div class="screen">'
                    f'<video id="rv" class="clip" src="assets/reason.mp4" muted data-start="{r(s6)}" data-duration="{r(s6e - s6)}" data-media-start="1"></video>'
                    '</div></div></div>', "dark", timed=False))
    # 7: notifications over illustration 6
    bans = [("Setup baru: GOLD SELL", "M15  \u2022  Entry, SL & TP siap dengan reason"),
            ("Get ready: BITCOIN", "Harga hampir ke zon, setup mungkin datang"),
            ("Amaran berita USD", "30 minit sebelum berita impak tinggi")]
    sc.append(scene("sc7", "s7", layered(6, "sc7") + "".join(banner(f"bn{i}", a, b, 640 + i * 195) for i, (a, b) in enumerate(bans))))
    # 8: friends + counters
    sc.append(scene("sc8", "s8", layered(7, "sc8") + '<div class="topband"></div>'
                    '<div class="stat" id="st1" style="left:90px"><div class="num gold" id="n1">0</div><div class="lab">TRADER</div></div>'
                    '<div class="stat" id="st2" style="left:600px"><div class="num gold" id="n2">0</div><div class="lab">NEGARA</div></div>'))
    # 9: pointing -> end card
    sc.append(scene("sc9", "s9", layered(8, "sc9") + '<div class="darken" id="dk"></div>'
                    '<div class="logo3d small" id="logo9"><img src="assets/traxa_icon.png"></div>'
                    '<div class="brand small" id="brand9">TRAXA</div>'
                    '<div class="codebox" id="codebox"><div class="shine" id="shine"></div>' +
                    "".join(f'<span class="cl">{c}</span>' for c in CODE) + '</div>'
                    f'<div class="link" id="link">{LINK}</div><div class="bio" id="bio">Link kat bio \u2191</div>'
                    '<div class="tg" id="tg"><img src="assets/ifang.png"><span>t.me/iFangFx</span></div>'))
    subs = "".join(f'<div class="clip sub" id="sub-{k}" data-start="{r(T[k][0] - .1)}" data-duration="{r(T[k][1] - T[k][0] + .45)}">'
                   + words(l1, "l1") + words(l2, "l2") + "</div>" for k, _, l1, l2 in s.LINES)
    cuts = [SC_[k] for k in s.KEYS if k not in ("s1", "risk")]
    flashes = "".join(f'<div class="clip flash" id="fl{i}" data-start="{r(c - .05)}" data-duration=".4"></div>' for i, c in enumerate(cuts))
    return sc, subs, flashes, cuts

# ------------------------------------------------------------------ animation (GSAP, absolute times)
def build_js(cuts):
    J = []
    def a(code): J.append(code)
    def cam(sid, k, z0, z1, br=1.012, sway=.8, period=1.6):
        s0, s1 = SC_[k], end(k); d = r(s1 - s0)
        a(f'tl.fromTo("#{sid}-bg",{{scale:{z0 * .985},x:-18}},{{scale:{z1 * .985},x:18,duration:{d},ease:"none"}},{r(s0)});')
        a(f'tl.fromTo("#{sid}-fgw",{{scale:{z0 * 1.01},x:14}},{{scale:{z1 * 1.01},x:-14,duration:{d},ease:"none"}},{r(s0)});')
        n = max(0, int((s1 - s0) / period) - 1)
        a(f'tl.fromTo("#{sid}-fg",{{scaleY:1,rotation:{-sway}}},{{scaleY:{br},rotation:{sway},duration:{period},ease:"sine.inOut",yoyo:true,repeat:{n}}},{r(s0)});')
    def enter(sel, k):  # whip-in for each new scene
        a(f'tl.fromTo("{sel}",{{scale:1.12,filter:"blur(14px)"}},{{scale:1,filter:"blur(0px)",duration:.4,ease:"power3.out"}},{r(SC_[k])});')

    for sid, k, img_zoom in (("sc1", "s1", (1.04, 1.16)), ("sc3", "s3", (1.05, 1.14)), ("sc7", "s7", (1.04, 1.13)), ("sc8", "s8", (1.03, 1.12)), ("sc9", "s9", (1.0, 1.1))):
        cam(sid, k, *img_zoom)
        if k != "s1": enter(f"#{sid}", k)
    # 2: shock punch-in + shake + red pulse + stamp
    s2 = SC_["s2"]
    cam("sc2", "s2", 1.0, 1.06, br=1.02, sway=1.8, period=.5)
    a(f'tl.fromTo("#sc2",{{scale:1}},{{scale:1.18,duration:.45,ease:"power4.out"}},{r(s2)});')
    a(f'tl.fromTo("#sc2",{{x:-9,y:6}},{{x:9,y:-6,duration:.05,repeat:31,yoyo:true,ease:"none"}},{r(s2 + .4)});')
    a(f'tl.set("#sc2",{{x:0,y:0}},{r(s2 + 2.0)});')
    a(f'tl.fromTo("#sc2-red",{{opacity:.15}},{{opacity:.45,duration:.35,repeat:{max(1, int((end("s2") - s2) / .35) - 1)},yoyo:true,ease:"sine.inOut"}},{r(s2)});')
    a(f'tl.fromTo("#stamp",{{scale:2.4,opacity:0,rotation:-24}},{{scale:1,opacity:1,rotation:-8,duration:.28,ease:"power4.in"}},{r(s2 + .9)});')
    a(f'tl.fromTo("#stamp",{{x:-6}},{{x:6,duration:.04,repeat:7,yoyo:true}},{r(s2 + 1.18)});')
    # bubbles
    s1 = SC_["s1"]
    for i, t0 in ((1, T["s1"][0] + .9), (2, T["s1"][0] + 1.8)):
        a(f'tl.from("#b1{i}",{{scale:.3,opacity:0,y:40,duration:.4,ease:"back.out(2.2)"}},{r(t0)});')
    s3 = SC_["s3"]
    a(f'tl.fromTo("#sc3-dim",{{opacity:0}},{{opacity:.35,duration:.6}},{r(s3 + .2)});')
    for i in range(4):
        a(f'tl.from("#b3{i}",{{scale:.3,opacity:0,x:{-60 if i % 2 == 0 else 60},duration:.4,ease:"back.out(2.2)"}},{r(s3 + .3 + i * .9)});')
    a(f'tl.to("#b30,#b31,#b32",{{opacity:.35,filter:"blur(2px)",duration:.4}},{r(s3 + .3 + 3 * .9)});')
    # 4: slump, then cross-fade to the determined shot with a warm glow
    s4, s4e = SC_["s4"], end("s4")
    cam("sc4", "s4", 1.04, 1.14, br=1.02, sway=.4, period=2.2)
    enter("#sc4", "s4")
    a(f'tl.fromTo("#sc4b-bg,#sc4b-fgw",{{opacity:0}},{{opacity:1,duration:.6,ease:"sine.inOut"}},{r(s4 + 1.5)});')
    a(f'tl.fromTo("#sc4b-bg",{{scale:1.14}},{{scale:1.0,duration:{r(s4e - s4 - 1.5)},ease:"none"}},{r(s4 + 1.5)});')
    a(f'tl.fromTo("#sc4b-fgw",{{scale:1.17}},{{scale:1.03,duration:{r(s4e - s4 - 1.5)},ease:"none"}},{r(s4 + 1.5)});')
    a(f'tl.fromTo("#sc4b-fg",{{scaleY:1}},{{scaleY:1.014,duration:.9,yoyo:true,repeat:1,ease:"sine.inOut"}},{r(s4 + 1.5)});')
    a(f'tl.fromTo("#hope",{{opacity:0,scale:.6}},{{opacity:1,scale:1.2,duration:1.2,ease:"sine.out"}},{r(s4 + 1.7)});')
    # 5: logo reveal
    s5, s5e = SC_["s5"], end("s5")
    a(f'tl.fromTo("#rays .ray i",{{scaleX:0,opacity:0}},{{scaleX:1,opacity:1,duration:.5,stagger:{{each:.01,repeat:{max(1, int((s5e - s5) / .5) - 2)},yoyo:true}},ease:"power2.out"}},{r(s5)});')
    a(f'tl.fromTo("#rays",{{rotation:0,scale:.6}},{{rotation:40,scale:1.3,duration:{r(s5e - s5)},ease:"none"}},{r(s5)});')
    a(f'tl.fromTo("#logo",{{rotationY:-540,scale:.2,opacity:0}},{{rotationY:0,scale:1,opacity:1,duration:1.1,ease:"power3.out"}},{r(s5)});')
    a(f'tl.from("#brand span",{{y:120,opacity:0,rotationX:-90,duration:.5,stagger:.07,ease:"back.out(1.8)"}},{r(s5 + .5)});')
    a(f'tl.fromTo("#tag",{{opacity:0,scaleX:.7}},{{opacity:1,scaleX:1,duration:.8,ease:"power2.out"}},{r(s5 + .9)});')
    # 6: phone swings in, pushes into the SELL / SL / TP area, then back
    s6, s6e = SC_["s6"], end("s6")
    a(f'tl.set("#sc6",{{autoAlpha:0}},0); tl.set("#sc6",{{autoAlpha:1}},{r(s6)}); tl.set("#sc6",{{autoAlpha:0}},{r(s6e)});')
    a(f'tl.fromTo("#phone",{{rotationY:70,x:520,opacity:0}},{{rotationY:-4,x:0,opacity:1,duration:.7,ease:"power3.out"}},{r(s6)});')
    a(f'tl.to("#phone",{{scale:1.6,x:-123,y:-418,rotationY:0,duration:.6,ease:"power2.inOut"}},{r(s6 + 1.3)});')
    a(f'tl.to("#phone",{{scale:1,x:0,y:0,duration:.5,ease:"power2.inOut"}},{r(max(s6 + 2.0, s6e - .9))});')
    a(f'tl.to("#phone",{{rotationY:-70,x:-520,opacity:0,duration:.35,ease:"power2.in"}},{r(s6e - .35)});')
    # 7: banners drop in with a 3D flip
    s7 = SC_["s7"]
    for i in range(3):
        a(f'tl.from("#bn{i}",{{rotationX:-80,y:-160,opacity:0,scale:.8,duration:.5,ease:"back.out(1.6)"}},{r(s7 + .5 + i * .55)});')
    # 8: counters
    s8 = SC_["s8"]
    for i, (sel, val, suf) in enumerate((("#n1", 5000, "+"), ("#n2", 38, ""))):
        st = s8 + .3 + i * .5
        a(f'tl.from("#st{i + 1}",{{y:-60,opacity:0,duration:.4,ease:"back.out(2)"}},{r(st)});')
        a(f'(function(){{const o={{v:0}};tl.to(o,{{v:{val},duration:1.4,ease:"power4.out",onUpdate:()=>{{document.querySelector("{sel}").textContent='
          f'Math.round(o.v).toLocaleString("en-US")+(o.v>={val}-.5?"{suf}":"");}}}},{r(st)});}})();')
        a(f'tl.fromTo("{sel}",{{scale:1}},{{scale:1.15,duration:.18,yoyo:true,repeat:1,ease:"power2.out"}},{r(st + 1.4)});')
    # 9: end card
    t9, t9e = T["s9"][0], T["s9"][1]
    a(f'tl.fromTo("#dk",{{opacity:0}},{{opacity:.8,duration:.6}},{r(t9 + .6)});')
    a(f'tl.fromTo("#logo9",{{rotationY:360,opacity:0,scale:.4}},{{rotationY:0,opacity:1,scale:1,duration:.9,ease:"power3.out"}},{r(t9 + .6)});')
    a(f'tl.fromTo("#brand9",{{opacity:0,y:40}},{{opacity:1,y:0,duration:.5,ease:"power2.out"}},{r(t9 + .8)});')
    a(f'tl.fromTo("#codebox",{{scale:0,opacity:0}},{{scale:1,opacity:1,duration:.5,ease:"back.out(2)"}},{r(t9 + 1.0)});')
    a(f'tl.from("#codebox .cl",{{y:-90,opacity:0,duration:.35,stagger:.12,ease:"bounce.out"}},{r(t9 + 1.2)});')
    a(f'tl.fromTo("#shine",{{x:-500}},{{x:900,duration:1.2,repeat:4,repeatDelay:.4,ease:"power1.inOut"}},{r(t9 + 2.0)});')
    a(f'tl.fromTo("#link",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(t9 + 1.8)});')
    a(f'tl.fromTo("#bio",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(t9 + 2.2)});')
    a(f'tl.fromTo("#tg",{{opacity:0,y:20}},{{opacity:1,y:0,duration:.4}},{r(t9e)});')
    # subtitles: words bounce in, gold line un-blurs, both fade out
    for k, _, l1, l2 in s.LINES:
        t0, t1 = T[k]
        a(f'tl.from("#sub-{k} .l1 .w",{{y:40,opacity:0,duration:.28,stagger:.05,ease:"back.out(2.4)"}},{r(t0 - .05)});')
        a(f'tl.from("#sub-{k} .l2",{{opacity:0,scale:1.15,filter:"blur(10px)",duration:.35,ease:"power3.out"}},{r(t0 + .35)});')
        a(f'tl.to("#sub-{k}",{{opacity:0,duration:.2}},{r(t1 + .15)});')
    for i, c in enumerate(cuts):
        a(f'tl.fromTo("#fl{i}",{{opacity:.55}},{{opacity:0,duration:.35,ease:"power2.out"}},{r(c - .05)});')
    # floating dust over the whole film
    a(f'tl.fromTo(".dust",{{y:0}},{{y:-260,duration:{r(DUR)},ease:"none",stagger:0}},0);')
    return "\n    ".join(J)

CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
html, body { width:1080px; height:1920px; overflow:hidden; background:#05060f; font-family:'Inter', sans-serif; }
#root { position:relative; width:1080px; height:1920px; overflow:hidden; }
.clip { position:absolute; inset:0; }
.scene { overflow:hidden; }
.untimed { position:absolute; inset:0; }
.cam { position:absolute; inset:0; background-size:cover; background-position:center; }
.fg { position:absolute; inset:0; background-size:cover; background-position:center; transform-origin:50% 92%; }
.stamp, .bubble, .banner, .stat, .codebox, .link, .bio, .tg, .logo3d, .brand, .tag, .stage { z-index:5; }
.vig { position:absolute; inset:0; z-index:1; background:radial-gradient(ellipse at 50% 42%, rgba(0,0,0,0) 45%, rgba(0,0,0,.65) 100%); pointer-events:none; }
.dim { position:absolute; inset:0; background:#000; opacity:0; }
.redpulse { position:absolute; inset:0; background:radial-gradient(circle at 50% 40%, rgba(255,20,40,.25), rgba(160,0,20,.85)); mix-blend-mode:multiply; }
.stamp { position:absolute; left:50%; top:930px; margin-left:-350px; width:700px; text-align:center; font:900 92px 'Inter'; color:#eb4050;
         border:9px solid #eb4050; border-radius:22px; padding:6px 0; letter-spacing:2px; text-shadow:0 0 30px rgba(235,64,80,.7); opacity:0; }
.bubble { position:absolute; background:rgba(36,40,56,.94); border-radius:30px; padding:20px 32px; color:#f0f0f5; font:600 40px 'Inter';
          box-shadow:0 12px 40px rgba(0,0,0,.45); max-width:980px; }
.bubble .nm { display:block; font:700 28px 'Inter'; color:#E2B25C; margin-bottom:4px; }
.bubble.system { background:rgba(70,70,76,.85); color:#c8c8cd; }
.hope { position:absolute; left:240px; top:460px; width:600px; height:600px; border-radius:50%;
        background:radial-gradient(circle, rgba(255,210,120,.55), rgba(255,180,80,0) 70%); mix-blend-mode:screen; opacity:0; }
.dark .vig { display:none; }
.space { position:absolute; inset:0; background:radial-gradient(ellipse at 50% 40%, #16224f 0%, #070a1d 60%, #03040c 100%); }
.rays { position:absolute; left:540px; top:780px; width:0; height:0; }
.rays .ray { position:absolute; left:0; top:0; width:900px; height:3px; transform-origin:0 50%; }
.rays .ray i { display:block; margin-left:160px; width:520px; height:3px; transform-origin:0 50%;
               background:linear-gradient(90deg, rgba(200,220,255,0), rgba(200,220,255,.75), rgba(255,226,150,0)); }
.rays.slow { opacity:.35; }
.logo3d { position:absolute; left:50%; top:470px; margin-left:-180px; width:360px; height:360px; perspective:900px; }
.logo3d img { width:360px; height:360px; filter:drop-shadow(0 0 50px rgba(226,178,92,.75)); }
.logo3d.small { top:300px; margin-left:-115px; width:230px; height:230px; }
.logo3d.small img { width:230px; height:230px; }
.brand { position:absolute; left:0; right:0; top:860px; text-align:center; font:900 170px 'Inter'; letter-spacing:6px; perspective:600px; }
.brand span, .brand.small, .gold { background:linear-gradient(180deg, #FFE296 0%, #E2B25C 50%, #A0702C 100%);
          -webkit-background-clip:text; background-clip:text; color:transparent; filter:drop-shadow(0 0 22px rgba(226,178,92,.55)); display:inline-block; }
.brand.small { top:550px; font-size:120px; width:100%; display:block; }
.tag { position:absolute; left:0; right:0; top:1080px; text-align:center; font:600 34px 'Inter'; color:#fff; letter-spacing:14px; }
.stage { position:absolute; inset:0; perspective:1600px; }
.phone { position:absolute; left:214px; top:314px; width:652px; height:1212px; border-radius:72px; background:#141210;
         border:3px solid #E2B25C; padding:16px; box-shadow:0 0 120px rgba(226,178,92,.45); transform-origin:50% 50%; }
.phone .screen { position:relative; width:620px; height:1180px; border-radius:58px; overflow:hidden; background:#000; }
.phone video { position:absolute; left:0; top:-87px; width:620px; height:1347px; object-fit:cover; inset:auto; }
.banner { position:absolute; left:70px; width:940px; height:180px; border-radius:38px; background:rgba(38,36,34,.94);
          border:2px solid rgba(226,178,92,.55); display:flex; align-items:center; gap:26px; padding:0 30px; color:#fff;
          box-shadow:0 16px 50px rgba(0,0,0,.5); transform-origin:50% 0%; }
.banner img { width:84px; height:84px; border-radius:18px; }
.banner .bt { display:flex; justify-content:space-between; width:740px; font:600 30px 'Inter'; color:#aaa091; }
.banner .bt i { font-style:normal; font-weight:400; }
.banner .bh { font:700 44px 'Inter'; margin-top:4px; }
.banner .bb { font:400 33px 'Inter'; color:#d2cdc3; }
.topband { position:absolute; left:0; right:0; top:0; height:520px; background:linear-gradient(180deg, rgba(0,0,0,.7), rgba(0,0,0,0)); }
.stat { position:absolute; top:110px; width:390px; text-align:center; }
.stat .num { font:900 124px 'Inter'; }
.stat .lab { font:700 44px 'Inter'; color:#fff; letter-spacing:2px; }
.darken { position:absolute; inset:0; background:#04060f; opacity:0; }
.codebox { position:absolute; left:50%; top:720px; margin-left:-330px; width:660px; height:190px; border-radius:50px; overflow:hidden;
           background:linear-gradient(180deg, #FFE296, #E2B25C 55%, #A0702C); box-shadow:0 0 90px rgba(226,178,92,.6);
           display:flex; align-items:center; justify-content:center; gap:2px; }
.codebox .cl { font:900 108px 'Inter'; color:#0d0b08; display:inline-block; }
.shine { position:absolute; top:-40px; left:0; width:120px; height:300px; background:linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,.55), rgba(255,255,255,0)); transform:rotate(18deg); }
.link { position:absolute; left:0; right:0; top:950px; text-align:center; font:700 36px 'Inter'; color:#fff; }
.bio { position:absolute; left:0; right:0; top:1010px; text-align:center; font:600 42px 'Inter'; color:#aaa091; }
.tg { position:absolute; left:0; right:0; top:1090px; display:flex; justify-content:center; align-items:center; gap:24px; font:600 40px 'Inter'; color:#fff; }
.tg img { height:84px; }
.sub { position:absolute; inset:auto 0 auto 0; top:1290px; height:200px; text-align:center; z-index:20; }
.sub .l1 { font:700 50px 'Inter'; color:#fff; text-shadow:0 0 6px #000, 0 0 14px #000, 0 4px 10px #000; padding:0 30px; }
.sub .l2 { font:italic 800 54px 'Inter'; color:#FFE296; margin-top:8px; text-shadow:0 0 6px #000, 0 0 14px #000, 0 4px 10px #000; padding:0 30px; }
.sub .w { display:inline-block; }
.flash { background:#fff4d8; opacity:0; z-index:30; }
.risk { position:absolute; left:0; right:0; top:1478px; text-align:center; font:400 28px 'Inter'; color:#c8c3b9; z-index:25; }
.dust { position:absolute; width:6px; height:6px; border-radius:50%; background:rgba(255,226,170,.45); z-index:15; }
"""

def build():
    build_assets()
    scenes, subs, flashes, cuts = build_html()
    import random
    rr = random.Random(5)
    dust = "".join(f'<div class="dust" style="left:{rr.randint(0, 1070)}px;top:{rr.randint(200, 1900)}px;'
                   f'transform:scale({rr.uniform(.5, 1.4):.2f});opacity:{rr.uniform(.3, .9):.2f}"></div>' for _ in range(36))
    page = f"""<!doctype html>
<html lang="ms" data-resolution="portrait">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1080, height=1920" />
<script src="assets/gsap.min.js"></script>
<style>{CSS}</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{r(DUR)}" data-width="1080" data-height="1920">
  {''.join(scenes)}
  {subs}
  {flashes}
  {dust}
  <div class="risk">Trading melibatkan risiko. Bukan nasihat kewangan.</div>
  <audio id="vo" src="assets/audio.wav" data-start="0" data-duration="{r(DUR)}" data-volume="1"></audio>
</div>
<script>
  window.__timelines = window.__timelines || {{}};
  const tl = gsap.timeline({{ paused: true }});
  {build_js(cuts)}
  window.__timelines["main"] = tl;
  tl.seek(0);
</script>
</body>
</html>
"""
    open(os.path.join(PROJ, "index.html"), "w").write(page)
    json.dump({"$schema": "https://hyperframes.heygen.com/schema/hyperframes.json", "paths": {"assets": "assets"}},
              open(os.path.join(PROJ, "hyperframes.json"), "w"), indent=2)
    json.dump({"id": "traxa-story", "name": "TRAXA story"}, open(os.path.join(PROJ, "meta.json"), "w"))
    print("project ready", PROJ, "duration", r(DUR))

if __name__ == "__main__":
    build()
    if "--no-render" not in sys.argv:
        env = dict(os.environ, PUPPETEER_EXECUTABLE_PATH=os.environ.get("PUPPETEER_EXECUTABLE_PATH", "/opt/pw-browsers/chromium"),
                   HYPERFRAMES_SKIP_SKILLS="1")
        out = os.path.join(OUT, "traxa_story_hf.mp4")
        subprocess.run(["hyperframes", "render", "-o", out, "-q", "delivery", "-w", "4"], cwd=PROJ, env=env, check=True)
        print("done", out)
