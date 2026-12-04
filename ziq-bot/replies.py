"""Malay reply texts (ZIQFX tone) built from market.snapshot()."""
from datetime import datetime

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
        "📊 /mapping — chart D1 + H1 dengan zon support & resistance\n"
        "🧭 /direction — bias gold sekarang + zon BUY/SELL\n"
        "🎯 /zones — senarai zon support & resistance harian\n"
        "📰 /news — news high impact USD minggu ini\n\n"
        f"Boleh juga tag {at}, contoh: \"{at} mapping gold\" atau \"{at} direction\".\n\n" + DISCLAIMER
    )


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
        f"{EMOJI[s['intra']]} INTRADAY (H1): {s['intra']}",
        f"🎯 FOCUS: {s['focus']}",
        "",
        f"📊 Struktur: D1 {st['d1']['structure']} • H4 {st['h4']['structure']} • H1 {st['h1']['structure']}",
        f"EMA20/EMA50 H1: {p(st['h1']['ema20'])} / {p(st['h1']['ema50'])}",
        "",
    ]
    if res:
        lines.append("🔴 Resistance: " + " • ".join(z(r) for r in res[:2]))
    if sup:
        lines.append("🟢 Support: " + " • ".join(z(r) for r in sup[:2]))
    lines.append("")
    if sup:
        tgt = " → ".join(p(r["lo"]) for r in res[:2]) or "high sebelum ini"
        lines.append(f"📈 BUY jika: harga retrace ke {z(sup[0])}, ada bullish rejection M5/M15, "
                     f"dan break swing high + retest. Target {tgt}.")
    if res:
        tgt = " → ".join(p(r["hi"]) for r in sup[:2]) or "low sebelum ini"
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


def mapping_caption(s):
    sup, res = s["d1_sup"], s["d1_res"]
    return (f"📊 ZIQFX | XAUUSD MAPPING\n📅 {stamp(s)} waktu Malaysia\n"
            f"📍 Harga: {s['price']:.2f} • {EMOJI[s['main']]} Bias {s['main']} • 🎯 {s['focus']}\n"
            + (f"🔴 R1 D1: {z(res[0])}\n" if res else "")
            + (f"🟢 S1 D1: {z(sup[0])}\n" if sup else "")
            + "Chart 1: D1 • Chart 2: H1\n\n" + DISCLAIMER)
