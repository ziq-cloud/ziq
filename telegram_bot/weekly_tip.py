"""Tip trading ringkas setiap Rabu (menggantikan ayat semangat pagi hari Rabu)."""

from __future__ import annotations

import datetime as dt

from daily_education import TOPICS

HEADER = "💡 Tip Trading Rabu"

SYSTEM_PROMPT = (
    "Kau trader berpengalaman yang menulis untuk community Telegram trader forex dan gold "
    "(beginner hingga professional). Tulis SATU tip trading ringkas tentang topik yang "
    "diberi. Gaya: Bahasa Melayu santai campur English, trader kepada trader, tepat dan "
    "praktikal. Format: 1 ayat hook, penerangan ringkas, 1 contoh mudah dengan nombor kalau "
    "sesuai, dan baris terakhir bermula 'Takeaway:'. Panjang 70 hingga 130 patah perkataan, "
    "emoji sederhana (1 hingga 3). Teks biasa tanpa markdown (tiada *, #, _) dan tanpa tajuk "
    "(tajuk ditambah automatik). Jangan sebut nama brand, jangan beri signal atau arah "
    "buy/sell pair tertentu, jangan janji keuntungan."
)

FALLBACK = [
    """Stop loss bukan tanda lemah, ia tanda kau tahu bila idea trade dah salah.

Letak SL di tempat setup jadi tak valid, bukan ikut berapa ringgit kau sanggup rugi. Lepas tu baru kira lot.

Contoh: modal $1,000, risk 1% = $10. Kalau SL 50 pips dan nilai pip $0.10 untuk 0.01 lot, lot yang sesuai ialah 0.02.

Takeaway: tentukan SL dulu, lot kemudian.""",
    """Win rate tinggi tak semestinya untung.

Yang penting ialah risk:reward. Dengan RR 1:2, win rate 40% pun masih boleh untung.

Contoh: 10 trade, risk $10 setiap satu. 4 menang x $20 = $80, 6 kalah x $10 = $60. Untung bersih $20.

Takeaway: kejar trade yang berkualiti, bukan peratus menang.""",
    """Masa news high impact, spread boleh melebar dan harga boleh lompat melepasi SL kau.

Kalau kau bukan news trader, lebih selamat tunggu 15 hingga 30 minit selepas news sebelum masuk. Biar market hadam data dulu.

Takeaway: semak economic calendar setiap pagi sebelum buka trade.""",
    """Revenge trade biasanya bermula dengan ayat "sekali je lagi".

Set had loss harian, contohnya 3% akaun. Bila sampai, tutup platform untuk hari itu, walau setup nampak cantik.

Takeaway: had loss harian lindungi akaun daripada emosi kau sendiri.""",
    """Top-down analysis buat entry kau lebih yakin.

Mula di H4 untuk arah trend, turun ke H1 untuk zon penting, dan M15 untuk timing entry. Kalau H4 uptrend, utamakan setup buy di zon support H1.

Takeaway: jangan entry di timeframe kecil tanpa tengok gambar besar.""",
    """Trading journal ialah coach percuma kau.

Catat setiap trade: setup, sebab masuk, SL, TP, hasil dan emosi masa itu. Selepas 20 trade, kau akan nampak setup mana yang betul-betul untung.

Takeaway: apa yang diukur, itu yang boleh diperbaiki.""",
    """Gold (XAUUSD) bergerak lebih laju dari kebanyakan pair forex.

Pergerakan 1,000 hingga 3,000 points sehari perkara biasa. Jadi lot yang "kecil" di EURUSD mungkin terlalu besar di gold.

Takeaway: kira semula lot ikut jarak SL setiap kali trade gold.""",
    """Breakeven terlalu awal boleh bunuh trade yang bagus.

Tunggu harga bergerak sekurang-kurangnya 1R (sama jarak dengan SL) sebelum alih SL ke entry. Kalau terlalu cepat, noise biasa pun boleh kena SL kau.

Takeaway: beri ruang trade bernafas, tapi lindungi selepas 1R.""",
]


def _week_index(day: dt.date) -> int:
    return day.toordinal() // 7


def pick_topic(day: dt.date) -> str:
    return TOPICS[_week_index(day) % len(TOPICS)]


def pick_fallback(day: dt.date) -> str:
    return FALLBACK[_week_index(day) % len(FALLBACK)]


def user_prompt(day: dt.date) -> str:
    return f"Topik tip minggu ini: {pick_topic(day)}"


def build_message(body: str) -> str:
    return f"{HEADER}\n\n{body.strip()}"
