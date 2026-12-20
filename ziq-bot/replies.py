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
        "📰 /news — news high impact USD minggu ini\n"
        "🔮 /prediction — senario gold untuk news seterusnya (cth /prediction cpi, /prediction fomc)\n"
        "💰 /price — harga gold sekarang + high/low hari ini\n"
        "📋 /outlook — outlook harian ZIQFX hari ini\n"
        "🕒 /session — outlook sesi terkini (Asia / London / New York)\n"
        "🧮 /lot — kalkulator lot, cth /lot 1000 1 5 (modal, risk %, SL point)\n\n"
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


def scenario_levels(s):
    """Targets for the weak-data (up) and strong-data (down) paths, plus the zones to draw."""
    gap = 0.5 * s["states"]["h1"]["atr"]
    res = s["h1_res"] + s["zones"]["h4"][1] + s["d1_res"]
    sup = s["h1_sup"] + s["zones"]["h4"][0] + s["d1_sup"]
    up = spaced(sorted(x["lo"] for x in res if x["lo"] > s["price"] + gap), gap)
    dn = spaced(sorted((x["hi"] for x in sup if x["hi"] < s["price"] - gap), reverse=True), gap)

    def nearest(zs, key, n=2):
        out = []
        for z in sorted(zs, key=key):
            if all(abs(z["lo"] - o["lo"]) >= gap for o in out):
                out.append(z)
        return out[:n]

    res_z = nearest(res, lambda z: z["lo"])
    sup_z = nearest(sup, lambda z: -z["hi"])
    return up, dn, sup_z, res_z


def prediction_title(events):
    from news import fmt_time
    names = ", ".join(e["title"] for e in events)
    if len(names) > 38:
        names = names[:36] + "…"
    return f"{names} • {fmt_time(events[0]['dt'])}"


def prediction_text(s, events):
    """Rule-based news scenarios with live zones. `events`: one release time from news.next_release()."""
    from news import expectation, fmt_time
    if not events:
        return ("🔮 ZIQFX | NEWS PREDICTION\n\nTiada news high impact USD yang akan datang dalam kalendar minggu ini. ✅\n\n"
                + DISCLAIMER)
    up, dn, _, _ = scenario_levels(s)
    lines = ["🔮 ZIQFX | NEWS PREDICTION", f"📰 {', '.join(e['title'] for e in events)}",
             f"⏰ {fmt_time(events[0]['dt'])} waktu Malaysia", "", "📊 Forecast vs Previous:"]
    score = 0
    for e in events:
        x = expectation(e)
        score += x
        tag = {1: "jangkaan lebih kuat", -1: "jangkaan lebih lemah", 0: "tiada perubahan / belum ada data"}[x]
        lines.append(f"• {e['title']}: Forecast {e['forecast']} | Previous {e['previous']} → {tag}")
    lines.append("")
    if score > 0:
        lines.append("🧠 Jangkaan pasaran: data AS dijangka lebih kuat → USD cenderung kuat → tekanan kepada gold. "
                     "Tapi kalau actual lebih lemah dari forecast, reaksi boleh terbalik dengan kuat.")
    elif score < 0:
        lines.append("🧠 Jangkaan pasaran: data AS dijangka lebih lemah → USD cenderung lemah → menyokong gold. "
                     "Tapi kalau actual lebih kuat dari forecast, gold boleh jatuh mendadak.")
    else:
        lines.append("🧠 Jangkaan pasaran: tiada arah jelas dari forecast — reaksi gold bergantung sepenuhnya "
                     "pada beza actual vs forecast.")
    if any(k in " ".join(e["title"].lower() for e in events) for k in ("fomc", "federal funds", "powell")):
        lines.append("🏦 FOMC: nada hawkish (kekal ketat / naik kadar) biasanya negatif untuk gold; "
                     "nada dovish (isyarat potong kadar) biasanya positif untuk gold.")
    lines += ["", f"📍 Harga semasa: {s['price']:.2f} • Bias {s['main']} • Intraday {s['intra']}", ""]
    lines.append("🟢 Data LEMAH (bawah forecast) → USD lemah → gold berpotensi naik"
                 + (f" ke {' → '.join(str(v) for v in up)}" if up else ""))
    lines.append("🔴 Data KUAT (atas forecast) → USD kuat → gold berpotensi turun"
                 + (f" ke {' → '.join(str(v) for v in dn)}" if dn else ""))
    if up and dn:
        lines.append(f"🟡 SELARI jangkaan → kemungkinan whipsaw dalam range {dn[0]}–{up[0]}")
    lines += ["", "⚠️ Elak entry 15 minit sebelum dan selepas news. Spread dan slippage boleh melebar.",
              "Ini senario, bukan ramalan angka actual. Tunggu candle M15 close selepas news + retest.",
              "", DISCLAIMER]
    return "\n".join(lines)
