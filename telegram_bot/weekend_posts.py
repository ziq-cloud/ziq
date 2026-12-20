"""Post hujung minggu untuk channel trader: Sabtu (Weekend Reflection) dan Ahad (Weekly Preparation).

Claude tulis post baru setiap minggu ikut "sudut" yang bergilir setiap minggu supaya tak
berulang. Kalau Claude gagal, guna post simpanan (bergilir ikut minggu).
"""

from __future__ import annotations

import datetime as dt

MONTHS = [
    "Januari", "Februari", "Mac", "April", "Mei", "Jun",
    "Julai", "Ogos", "September", "Oktober", "November", "Disember",
]  # fmt: skip

ANGLES = {
    "saturday": [
        "Profit atau loss, dua-dua guru: apa yang minggu ni ajar",
        "Proses lebih penting dari hasil: nilai disiplin, bukan PnL",
        "Bahaya overconfidence lepas minggu profit",
        "Cara hadam minggu loss tanpa hilang keyakinan",
        "Revenge trade: kenapa ia rosakkan minggu depan",
        "Review journal minggu ni: 3 soalan ringkas",
        "Rehat itu sebahagian dari strategi trading",
        "Hargai diri sebab masih bertahan dan konsisten belajar",
        "Small wins: progress kecil yang orang selalu terlepas pandang",
        "Kesilapan biasa minggu ni: overtrade, FOMO, alih SL",
        "Masa dengan keluarga dan kesihatan sebagai modal trader",
        "Market sentiasa ada peluang minggu depan, modal yang perlu dijaga",
        "Bezakan trade yang buruk dengan hasil yang buruk",
        "Bersyukur dan rendah diri: semangat community",
    ],
    "sunday": [
        "Set satu fokus utama untuk minggu ni",
        "Semak trading plan: pair, setup, waktu trade",
        "Risk management: risk per trade dan max loss sehari/seminggu",
        "Reset emosi sebelum market buka",
        "Economic calendar: tandakan news high impact minggu ni",
        "Volatility dan spread masa news: bila patut tunggu",
        "Top-down analysis hujung minggu: tandakan level penting dari weekly/daily",
        "Rutin pagi trader untuk minggu baru",
        "Kualiti lebih penting dari kuantiti trade minggu ni",
        "Gap market buka Isnin: jangan terburu-buru masuk",
        "Matlamat proses (ikut plan) bukan matlamat duit",
        "Belajar satu perkara baru minggu ni",
        "Sokong sesama trader dalam community",
        "Bangkit semula untuk minggu baru selepas minggu yang berat",
    ],
}

_COMMON_STYLE = (
    "Kau trader berpengalaman yang menulis untuk community Telegram trader forex dan gold "
    "(beginner hingga professional). Gaya: Bahasa Melayu santai campur English, trader kepada "
    "trader, natural, matang, tak terlalu formal, ikhlas dan buat community rasa dihargai. "
    "Seimbangkan motivasi, sedikit education, trading psychology dan community spirit. "
    "Panjang 120 hingga 200 patah perkataan. Emoji sederhana (3 hingga 6 sahaja). "
    "Teks biasa sedia copy paste ke Telegram: tanpa markdown (tiada *, #, _), boleh guna "
    "bullet • atau nombor 1️⃣ 2️⃣ 3️⃣. Baris pertama ialah tajuk pendek dengan 1 emoji. "
    "Jangan sebut nama brand, jangan jual apa-apa, jangan janji keuntungan, jangan beri "
    "signal atau arah buy/sell, dan jangan reka tarikh atau angka news tertentu. "
    "Tulis dengan ayat dan sudut yang segar, jangan guna ayat klise yang sama setiap minggu."
)

SYSTEM_PROMPTS = {
    "saturday": _COMMON_STYLE
    + " Hari ini SABTU, tulis post Weekend Reflection yang mesti ada: ucapan selamat "
    "berhujung minggu; motivasi untuk yang profit dan yang loss; pesanan jangan revenge "
    "trade; ajakan refleksi prestasi trading minggu ini; dan peringatan bahawa market "
    "sentiasa ada peluang minggu depan.",
    "sunday": _COMMON_STYLE
    + " Hari ini AHAD, tulis post Weekly Preparation yang mesti ada: ucapan selamat hari "
    "Ahad; motivasi persediaan minggu trading baharu; peringatan semak trading plan, risk "
    "management dan emosi; persediaan hadapi news dan volatility minggu depan (suruh semak "
    "economic calendar, tanpa reka event); dan semangat untuk kembali berjuang minggu baru.",
}

FALLBACK = {
    "saturday": [
        """🌤️ Weekend Reflection

Selamat berhujung minggu, traders! ☕

Minggu ni ada yang close green, ada yang tengah hadam loss. Dua-dua normal. Market bukan tempat untuk menang setiap hari, tapi tempat untuk jadi lebih baik setiap minggu.

Yang profit, alhamdulillah. Tapi jangan terus naikkan lot sebab rasa confident lebih. Yang loss, it's okay. Asalkan loss tu ikut plan dan SL dihormati, itu cost of doing business, bukan kegagalan.

Satu pesanan: jangan revenge trade minggu depan semata-mata nak "cover balik". Account tak perlu dibalas dendam. Account perlu dijaga.

Ambil 10 minit hari ni untuk reflect:
• Berapa trade ikut plan, berapa ikut emosi?
• Setup mana yang paling consistent?
• Satu kesilapan yang tak nak ulang lagi?

Rehat betul-betul. Market akan buka semula minggu depan dan peluang tak pernah habis. Yang penting, modal masih ada dan minda masih fresh. 💪

Terima kasih sebab terus istiqamah dengan community ni. 🤝""",
        """🧭 Weekend Check-in

Selamat berhujung minggu, semua! 🌿

Satu minggu dah lepas. Sebelum tutup laptop, tanya diri satu soalan jujur: minggu ni aku trade ikut plan, atau ikut perasaan?

Kalau minggu ni profit, syukur, tapi jangan biar ego naik sama dengan equity. Kalau minggu ni loss, jangan hukum diri. Setiap trader yang bertahan lama pernah lalu fasa yang sama.

Yang paling penting: no revenge trade. Masuk minggu depan dengan niat nak "balas balik" market biasanya berakhir dengan lot besar dan keputusan tergesa-gesa.

Weekend ni:
• Buka journal, tengok 3 trade terbaik dan 3 trade terburuk
• Cari satu pattern dalam kesilapan
• Tutup chart, spend time dengan family 😊

Market akan sentiasa ada peluang minggu depan. Yang tak boleh diganti ialah modal dan kesihatan mental kita.

Bangga dengan korang yang terus belajar. Rehat cukup-cukup. 🤝""",
        """☕ Saturday Reflection

Selamat berhujung minggu, traders!

Trading ni bukan pasal satu trade, satu hari atau satu minggu. Ia pasal ratusan keputusan kecil yang konsisten.

Minggu ni hijau? Tahniah, tapi tanya: menang sebab skill, atau sebab nasib? Minggu ni merah? Tak apa. Loss yang ikut plan tetap trade yang betul. Yang bahaya ialah loss tanpa SL dan tanpa sebab.

Pesanan ikhlas: jangan revenge trade. Kalau rasa nak "cover" cepat-cepat minggu depan, itu tanda emosi sedang drive, bukan plan.

Cuba reflect hari ni:
1️⃣ Berapa % trade minggu ni ikut checklist?
2️⃣ Ada tak trade yang masuk sebab FOMO?
3️⃣ Apa satu benda yang nak improve minggu depan?

Market tak ke mana. Minggu depan peluang baru akan datang lagi, dan kita masuk dengan versi diri yang lebih tenang. 🌱

Terima kasih sebab jadi sebahagian dari community ni. 🙏""",
        """🌙 Weekend Mode: On

Selamat berhujung minggu, kawan-kawan trader! 😊

Hari ni rehatkan mata dari chart. Otak yang penat buat keputusan yang mahal.

Untuk yang profit minggu ni: kekalkan disiplin yang sama, jangan ubah apa yang dah berfungsi. Untuk yang loss: ingat, satu minggu tak tentukan perjalanan trading kau. Ramai trader consistent hari ni pernah ada bulan-bulan yang merah.

Satu benda yang aku nak ingatkan: revenge trade tak pernah selesaikan masalah. Ia cuma besarkan masalah.

Refleksi ringkas weekend ni:
• Apa yang aku buat betul minggu ni?
• Apa yang aku buat sebab emosi?
• Kalau ulang minggu ni, apa yang aku ubah?

Minggu depan market buka dengan peluang baru, macam setiap minggu sebelum ni. Datang dengan modal yang terjaga dan minda yang segar. 💪

Appreciate korang semua yang terus support dan belajar sama-sama. 🤝""",
    ],
    "sunday": [
        """📋 Weekly Preparation

Selamat hari Ahad, traders! 🌙

Esok market buka semula. Hari ni masa terbaik untuk set minda sebelum chart mula bergerak.

Sebelum Isnin, semak 3 benda ni:
1️⃣ Trading plan: pair mana nak fokus, setup apa yang valid, bila tak perlu masuk langsung.
2️⃣ Risk management: risk per trade berapa %? Max loss sehari berapa? Tetapkan sekarang, bukan masa tengah panik.
3️⃣ Emosi: kalau minggu lepas berat, reset dulu. Masuk minggu baru dengan kepala tenang, bukan dengan dendam.

Jangan lupa check economic calendar. Kalau ada high impact news macam CPI, NFP atau FOMC, expect volatility tinggi dan spread melebar. Kecilkan lot atau tunggu lepas news. Tak trade pun satu keputusan.

Minggu baru, page baru. Tak perlu jadi perfect. Cukup jadi trader yang lebih disiplin dari minggu lepas. 🔥

Bismillah, kita gerak sama-sama minggu ni. 🚀""",
        """🗓️ Sunday Game Plan

Selamat hari Ahad, semua! ☀️

Trader yang bersedia tak perlu kelam-kabut bila market buka. Jadi jom guna petang Ahad ni untuk prepare.

Checklist ringkas:
• Tandakan level penting dari chart weekly dan daily
• Pilih 2 hingga 3 pair sahaja untuk fokus
• Tetapkan risk per trade dan max loss seminggu
• Tanya diri: emosi aku dah reset ke belum?

Satu lagi: buka economic calendar dan tandakan news high impact minggu ni. Masa news, market boleh jadi liar. Spread melebar, slippage berlaku. Kalau tak pasti, duduk tepi dulu.

Ingat, kita tak dibayar untuk banyak trade. Kita dibayar untuk trade yang betul.

Minggu baru, semangat baru. Kita sambung berjuang dengan tenang dan berdisiplin. 💪""",
        """🔋 Recharge & Ready

Selamat hari Ahad, traders! 🌿

Weekend hampir habis. Harap bateri dah penuh untuk minggu baru.

Sebelum esok, buat sedikit homework:
1️⃣ Baca balik trading plan. Rule mana yang minggu lepas kau langgar?
2️⃣ Semak risk: jangan naikkan lot sebab nak kejar target. Risk management yang konsisten lebih penting dari satu minggu yang hebat.
3️⃣ Check emosi: masuk minggu ni dengan rasa neutral. Bukan takut, bukan tamak.

Jangan lupa semak economic calendar. Minggu yang ada news besar biasanya datang dengan volatility tinggi. Plan siap-siap: nak trade, nak kecilkan lot, atau nak tunggu.

Tak kisah minggu lepas macam mana, minggu ni ialah peluang baru untuk buktikan disiplin kita.

Jumpa di chart esok. Kita gerak sama-sama! 🚀""",
        """🧠 Mindset Ahad

Selamat hari Ahad, kawan-kawan trader! 😊

Persediaan yang baik hari ni buat trading esok lebih tenang. Market tak tunggu sesiapa, tapi trader yang bersedia tak perlu kejar market.

Sebelum minggu baru bermula:
• Trading plan: setup apa yang aku trade, dan setup apa yang aku skip?
• Risk management: berapa % setiap trade, dan bila aku berhenti untuk hari itu?
• Emosi: apa trigger yang buat aku overtrade minggu lepas?

Semak juga economic calendar dan tandakan news high impact. Elak masuk trade beberapa minit sebelum news besar. Volatility tinggi boleh hentam SL dalam sekelip mata.

Minggu ni, fokus pada proses. Profit akan ikut bila proses betul.

Semoga minggu ni penuh keberkatan dan disiplin. Bismillah, kita mulakan! 🔥""",
    ],
}


POLLS = [
    (
        "Minggu ni trading korang macam mana?",
        ["Profit 🟢", "Breakeven ⚪", "Loss 🔴", "Tak trade minggu ni"],
    ),
    (
        "Minggu ni berapa % trade korang ikut plan?",
        ["Hampir semua", "Lebih separuh", "Kurang separuh", "Masih belajar buat plan"],
    ),
    (
        "Apa cabaran paling besar korang minggu ni?",
        ["FOMO", "Revenge trade", "Overtrade", "Tak sabar tunggu setup", "Alih SL"],
    ),
    (
        "Minggu ni korang trade berapa kali?",
        ["0 hingga 3", "4 hingga 10", "11 hingga 20", "Lebih 20"],
    ),
    (
        "Korang tulis trading journal minggu ni?",
        ["Ya, setiap trade", "Kadang-kadang", "Belum mula", "Apa tu journal?"],
    ),
    (
        "Pair mana paling banyak korang trade minggu ni?",
        ["XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "Lain-lain"],
    ),
]


def pick_poll(day: dt.date) -> tuple[str, list[str]]:
    return POLLS[_week_index(day) % len(POLLS)]


def weekend_kind(day: dt.date) -> str | None:
    return {5: "saturday", 6: "sunday"}.get(day.weekday())


def _week_index(day: dt.date) -> int:
    return day.toordinal() // 7


def pick_angle(day: dt.date, kind: str) -> str:
    pool = ANGLES[kind]
    return pool[_week_index(day) % len(pool)]


def pick_fallback(day: dt.date, kind: str) -> str:
    pool = FALLBACK[kind]
    return pool[_week_index(day) % len(pool)]


def user_prompt(day: dt.date, kind: str) -> str:
    date = f"{day.day} {MONTHS[day.month - 1]} {day.year}"
    return f"Tarikh: {date}. Sudut utama post minggu ini: {pick_angle(day, kind)}"
