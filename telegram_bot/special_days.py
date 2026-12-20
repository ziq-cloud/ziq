"""Hari istimewa: post khas menggantikan post biasa pada hari itu.

Tarikh tetap (Tahun Baru, Krismas, Merdeka, Hari Malaysia) automatik setiap tahun.
Tarikh Islam ikut kalendar Hijri dan berubah setiap tahun: KEMAS KINI JADUAL `DATED`
setiap tahun ikut pengumuman rasmi (Penyimpan Mohor Besar Raja-Raja / JAKIM).
"""

from __future__ import annotations

import datetime as dt

FIXED = {
    (1, 1): "new_year",
    (8, 31): "merdeka",
    (9, 16): "malaysia_day",
    (12, 25): "christmas",
}

# Anggaran tarikh Malaysia; sahkan dan betulkan ikut pengumuman rasmi.
DATED = {
    dt.date(2027, 2, 9): "ramadan",  # 1 Ramadan 1448
    dt.date(2027, 3, 10): "aidilfitri",  # 1 Syawal 1448
    dt.date(2027, 5, 17): "aidiladha",  # 10 Zulhijjah 1448
    dt.date(2027, 6, 7): "awal_muharram",  # 1 Muharram 1449
}

INFO = {
    "new_year": (
        "Tahun Baru",
        "Kebanyakan market forex tutup atau likuiditi sangat nipis hari ini.",
    ),
    "christmas": (
        "Krismas",
        "Kebanyakan market forex tutup atau likuiditi sangat nipis hari ini.",
    ),
    "merdeka": ("Hari Merdeka", "Market forex global tetap buka seperti biasa."),
    "malaysia_day": ("Hari Malaysia", "Market forex global tetap buka seperti biasa."),
    "ramadan": (
        "Awal Ramadan",
        "Market forex tetap buka. Jaga tenaga dan elak trade waktu badan penat.",
    ),
    "aidilfitri": (
        "Hari Raya Aidilfitri",
        "Market forex global tetap buka, tapi tak salah rehat dan beraya dengan keluarga.",
    ),
    "aidiladha": (
        "Hari Raya Aidiladha",
        "Market forex global tetap buka, tapi utamakan keluarga hari ini.",
    ),
    "awal_muharram": ("Awal Muharram", "Market forex global tetap buka seperti biasa."),
}

FALLBACK = {
    "new_year": """🎆 Selamat Tahun Baru, traders!

Satu tahun lagi dah lepas. Ada bulan yang hijau, ada bulan yang menguji. Semua tu bentuk siapa kita hari ini.

Tahun ni, jangan sekadar set target duit. Set target disiplin:
• Risk setiap trade yang konsisten
• Journal setiap minggu
• Kurang trade, lebih berkualiti

Hari ni kebanyakan market tutup atau sangat sunyi, jadi rehat dan susun plan untuk tahun baru.

Terima kasih sebab terus bersama community ni. Kita grow sama-sama tahun ni. 🤝""",
    "christmas": """🎄 Market Break Hari Ini

Hari ni kebanyakan market forex tutup atau likuiditi sangat nipis. Spread boleh melebar dan harga bergerak pelik, jadi tak perlu paksa diri untuk trade.

Guna masa ni untuk:
• Review prestasi tahun ni
• Kemas kini trading plan
• Rehat dan spend time dengan orang tersayang

Market akan kembali aktif. Yang penting modal dan minda kita masih terjaga. 💪""",
    "merdeka": """🇲🇾 Selamat Hari Merdeka, traders!

Merdeka bagi seorang trader bermaksud bebas dari emosi yang mengawal keputusan: bebas dari FOMO, revenge trade dan tamak.

Hari ni market forex global tetap buka. Kalau trade, ikut plan dan jaga risk macam biasa.

Semoga kita semua terus bebas, berdisiplin dan berjaya. 🤝""",
    "malaysia_day": """🇲🇾 Selamat Hari Malaysia, traders!

Macam Malaysia yang kuat sebab bersatu, trader pun kuat bila plan, risk dan emosi bergerak seiring.

Market forex global tetap buka hari ni. Trade dengan tenang, atau ambil masa rehat bersama keluarga.

Terima kasih sebab jadi sebahagian dari community ni. 🤝""",
    "ramadan": """🌙 Salam Ramadan, traders!

Bulan ni bulan latihan sabar dan disiplin, dua benda yang paling penting dalam trading juga.

Tips trading masa puasa:
• Kurangkan screen time, fokus pada setup yang jelas sahaja
• Elak trade bila badan penat atau lapar
• Jangan biar keputusan trade ganggu ibadah

Semoga Ramadan ni bawa ketenangan dan keberkatan untuk kita semua. 🤲""",
    "aidilfitri": """🌙 Selamat Hari Raya Aidilfitri, traders!

Maaf zahir dan batin dari kami. Terima kasih sebab terus bersama community ni sepanjang Ramadan.

Market forex global tetap buka, tapi hari ni hari untuk keluarga. Tutup chart, nikmati juadah dan raikan dengan orang tersayang.

Trading boleh sambung esok. Kenangan beraya tak boleh diulang. 🤝""",
    "aidiladha": """🐑 Selamat Hari Raya Aidiladha, traders!

Aidiladha ajar kita tentang pengorbanan dan keikhlasan. Dalam trading pun sama: kadang kita kena korbankan trade yang menggoda demi disiplin jangka panjang.

Market forex tetap buka, tapi utamakan keluarga hari ini.

Semoga kita semua diberkati. 🤲""",
    "awal_muharram": """🌙 Salam Maal Hijrah, traders!

Tahun baru Hijrah, masa terbaik untuk hijrah dari tabiat trading lama: dari overtrade kepada sabar, dari emosi kepada plan.

Pilih satu tabiat yang nak diubah mulai hari ini, dan pegang betul-betul.

Semoga tahun baru ni membawa keberkatan untuk kita semua. 🤲""",
}

SYSTEM_PROMPT = (
    "Kau trader berpengalaman yang menulis untuk community Telegram trader forex dan gold "
    "(beginner hingga professional). Gaya: Bahasa Melayu santai campur English, trader kepada "
    "trader, ikhlas, matang dan buat community rasa dihargai. Tulis SATU post ucapan untuk hari "
    "istimewa yang diberi, kaitkan dengan pelajaran atau mindset trading secara ringkas, dan "
    "sebut nota market yang diberi. Panjang 70 hingga 140 patah perkataan, emoji sederhana "
    "(2 hingga 5). Teks biasa sedia copy paste: tanpa markdown (tiada *, #, _). Baris pertama "
    "tajuk pendek dengan 1 emoji. Jangan sebut nama brand, jangan jual apa-apa, jangan janji "
    "keuntungan, jangan beri signal."
)


def lookup(day: dt.date) -> dict | None:
    key = DATED.get(day) or FIXED.get((day.month, day.day))
    if not key:
        return None
    name, note = INFO[key]
    return {"key": key, "name": name, "note": note}


def all_entries() -> list[dict]:
    keys = set(FIXED.values()) | set(DATED.values())
    return [{"key": k, "name": INFO[k][0], "note": INFO[k][1]} for k in sorted(keys)]


def user_prompt(entry: dict, day: dt.date) -> str:
    return f"Tarikh: {day.isoformat()}. Hari istimewa: {entry['name']}. Nota market: {entry['note']}"
