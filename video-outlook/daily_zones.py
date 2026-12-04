"""Render a D1 XAUUSD chart with marked daily support/resistance zones.

Usage: python3 daily_zones.py "lo-hi:Label" ... [--res "lo-hi:Label" ...] [--bars 45]
Reads data/d1.json (run weekly.py first); writes charts/d1_zones.png.
"""
import json, os, sys
from datetime import datetime
from PIL import Image, ImageDraw
import xau_charts as XC

args = sys.argv[1:]
nbars, sup, res, cur = 45, [], [], None
i = 0
while i < len(args):
    a = args[i]
    if a == "--bars": nbars = int(args[i + 1]); i += 2; continue
    if a == "--res": cur = res; i += 1; continue
    if a == "--sup": cur = sup; i += 1; continue
    (cur if cur is not None else sup).append(a); i += 1

bars = json.load(open(os.path.join(XC.DATA, "d1.json")))["bars"]
bars = [b for b in bars if datetime.strptime(b["t"][:10], "%Y-%m-%d").weekday() < 5][-nbars:]
json.dump({"tf": "d1z", "bars": bars}, open(os.path.join(XC.DATA, "d1z.json"), "w"))
XC.LABEL["d1z"] = "D1 • DAILY ZONES"
m = XC.render_one("d1z")
Y = lambda p: m["a"] - m["b"] * p
path = os.path.join(XC.OUT, "d1z.png")
im = Image.open(path).convert("RGB")
ov = ImageDraw.Draw(im, "RGBA")
for zones, col in ((sup, (38, 166, 154)), (res, (239, 83, 80))):
    for z in zones:
        rng, _, lab = z.partition(":")
        lo, hi = sorted(float(x) for x in rng.split("-"))
        y0, y1 = Y(hi), Y(lo)
        if y1 - y0 < 6: y0, y1 = y0 - 3, y1 + 3
        ov.rectangle((0, y0, XC.PLOT_R, y1), fill=col + (45,), outline=col + (230,), width=2)
        txt = f"{lab}  {lo:.0f}–{hi:.0f}"
        tw = ov.textlength(txt, font=XC.f("Bold", 26))
        ov.rectangle((14, y0 - 36, tw + 40, y0 - 4), fill=(12, 13, 17, 220))
        ov.text((26, y0 - 34), txt, font=XC.f("Bold", 26), fill=col + (255,))
out = os.path.join(XC.OUT, "d1_zones.png")
im.save(out)
os.remove(path)
print(out, "close", m["close"])
