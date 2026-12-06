"""Malay reply texts (ZIQFX tone) built from market.snapshot()."""
from datetime import datetime

from market import LABEL, ORDER
from news import HARI

DISCLAIMER = "⚠️ Bukan nasihat kewangan. Untuk tujuan pendidikan sahaja."
EMOJI = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"}


def p(x):
    return f"{x:.0f}"


def z(zone):
    return f"{p(zone['lo'])}–{p(zone['hi'])}"


def stamp(s):
    dt = datetime.strptime(s["time"][:16], "%Y-%m-%d %H:%M")
    h = dt.hour % 12 or 12
    return f"{HARI[dt.weekday()]} {dt.day}/{dt.month} • {h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def closed_note(s):
    return "" if s["open"] else "\n🔒 Market tutup sekarang — data dari harga penutupan terakhir.\n"


def help_text(botname):
    at = f"@{botname}" if botname else "bot"
    return (
        "🤖 ZIQFX GOLD BOT — senarai command\n\n"
        "📊 /mapping — chart 6 TF (D1, H4, H1, M30, M15, M5) dengan zon support & resistance\n"
        "📊 /mapping h4 — chart satu TF sahaja (d1, h4, h1, m30, m15, m5)\n"
        "🧭 /direction — bias gold sekarang + zon BUY/SELL\n"
        "🎯 /zones — senarai zon support & resistance harian\n"
        "📰 /news — news high impact USD minggu ini\n\n"
        f"Boleh juga tag {at}, contoh: \"{at} mapping gold\" atau \"{at} direction\".\n\n" + DISCLAIMER
    )


TREND_EMOJI = {"bullish": "🟢", "bearish": "🔴", "neutral": "🟡"}


def tf_lines(s):
    st = s["states"]
    return [f"{TREND_EMOJI[st[tf]['trend']]} {LABEL[tf]}: {st[tf]['structure']} • EMA {st[tf]['trend']}" for tf in ORDER]


def spaced(levels, gap, n=3):
    """First n levels that are at least `gap` apart (levels already ordered away from price)."""
    out = []
    for lv in levels:
        if all(abs(lv - o) >= gap for o in out):
            out.append(lv)
    return [round(x) for x in out[:n]]


def direction_text(s):
    st = s["states"]
    sup, res = s["h1_sup"], s["h1_res"]
    lines = [
        "🧭 ZIQFX | XAUUSD DIRECTION",
        f"📅 {stamp(s)} waktu Malaysia",
        closed_note(s),
        f"📍 Harga semasa: {s['price']:.2f}",
        f"📈 Hari ini: high {s['day_high']:.2f} / low {s['day_low']:.2f}",
        "",
        f"{EMOJI[s['main']]} BIAS UTAMA (D1/H4): {s['main']}",
        f"{EMOJI[s['intra']]} INTRADAY (H1/M30): {s['intra']}",
        f"{EMOJI[s['entry']]} ENTRY TIMING (M15/M5): {s['entry']}",
        f"🎯 FOCUS: {s['focus']}",
        "",
        "📊 Struktur & trend setiap TF:",
        *tf_lines(s),
        "",
    ]
    if res:
        lines.append("🔴 Resistance: " + " • ".join(z(r) for r in res[:2]))
    if sup:
        lines.append("🟢 Support: " + " • ".join(z(r) for r in sup[:2]))
    lines.append("")
    gap = 0.5 * s["states"]["h1"]["atr"]
    up = spaced(sorted(x["lo"] for x in res + s["zones"]["h4"][1] + s["d1_res"] if x["lo"] > s["price"] + gap), gap)
    dn = spaced(sorted((x["hi"] for x in sup + s["zones"]["h4"][0] + s["d1_sup"] if x["hi"] < s["price"] - gap),
                       reverse=True), gap)
    if sup:
        tgt = " → ".join(str(x) for x in up) or "high sebelum ini"
        lines.append(f"📈 BUY jika: harga retrace ke {z(sup[0])}, ada bullish rejection M5/M15, "
                     f"dan break swing high + retest. Target {tgt}.")
    if res:
        tgt = " → ".join(str(x) for x in dn) or "low sebelum ini"
        lines.append(f"📉 SELL jika: harga naik ke {z(res[0])}, ada bearish rejection M5/M15, "
                     f"dan break swing low. Target {tgt}.")
    lines += ["", "Tunggu harga datang ke zone + confirmation — tiada confirmation = NO ENTRY.", "", DISCLAIMER]
    return "\n".join(x for x in lines if x is not None)


def zones_text(s):
    lines = ["🎯 ZIQFX | XAUUSD DAILY ZONES (D1)", f"📅 {stamp(s)} waktu Malaysia", closed_note(s),
             f"📍 Harga semasa: {s['price']:.2f}", ""]
    for j, r in enumerate(reversed(s["d1_res"]), 0):
        lines.append(f"🔴 R{len(s['d1_res']) - j}: {z(r)}")
    lines.append(f"──── harga {s['price']:.2f} ────")
    for j, r in enumerate(s["d1_sup"], 1):
        lines.append(f"🟢 S{j}: {z(r)}")
    lines += ["", f"Previous day: high {s['prev_high']:.2f} / low {s['prev_low']:.2f}",
              f"EMA20 D1: {s['states']['d1']['ema20']:.2f}", "",
              "Zon dikira dari swing high/low D1. Tunggu reaksi harga di zone sebelum entry.", "", DISCLAIMER]
    return "\n".join(lines)


def mapping_caption(s, tfs=None):
    tfs = tfs or ORDER
    lines = [f"📊 ZIQFX | XAUUSD MAPPING ({' • '.join(LABEL[t] for t in tfs)})",
             f"📅 {stamp(s)} waktu Malaysia",
             f"📍 Harga: {s['price']:.2f} • {EMOJI[s['main']]} Bias {s['main']} • 🎯 {s['focus']}", ""]
    for tf in tfs:
        sup, res = s["zones"][tf]
        st = s["states"][tf]
        lines.append(f"{TREND_EMOJI[st['trend']]} {LABEL[tf]} "
                     + (f"R {z(res[0])}" if res else "R —") + " | " + (f"S {z(sup[0])}" if sup else "S —"))
    lines += ["", DISCLAIMER]
    return "\n".join(lines)
