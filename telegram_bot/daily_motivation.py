"""Hantar satu ayat semangat untuk trader setiap pagi ke Telegram, ayat berlainan setiap hari.

Claude tulis ayat baru setiap hari ikut tema yang bergilir. Kalau Claude gagal atau
ANTHROPIC_API_KEY tiada, ayat diambil dari senarai simpanan (bergilir, tak berulang).
Sabtu dan Ahad diganti dengan post Weekend Reflection / Weekly Preparation (weekend_posts.py).

Env:
  TELEGRAM_BOT_TOKEN           token dari @BotFather (wajib)
  TELEGRAM_CHAT_ID             ID group/channel (wajib, kecuali TELEGRAM_MOTIVATION_CHAT_ID diset)
  TELEGRAM_MOTIVATION_CHAT_ID  pilihan: channel untuk post ini (@username, link t.me/..., atau ID);
                               boleh lebih dari satu, dipisah koma atau baris baru
  TELEGRAM_MOTIVATION_CHAT_ID_2  pilihan: channel kedua
  ANTHROPIC_API_KEY            pilihan: tanpanya guna senarai simpanan

Guna --dry-run untuk lihat mesej tanpa hantar ke Telegram.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys

import weekend_posts
from daily_education import MODEL, MYT, TELEGRAM_LIMIT, send_telegram

HEADER = "🌅 Semangat Pagi Trader"
MONTHS = [
    "Januari", "Februari", "Mac", "April", "Mei", "Jun",
    "Julai", "Ogos", "September", "Oktober", "November", "Disember",
]  # fmt: skip

THEMES = [
    "Disiplin ikut trading plan",
    "Sabar tunggu setup yang betul",
    "Terima loss sebagai kos bisnes",
    "Jaga modal dulu, untung kemudian",
    "Konsisten lebih penting dari untung besar",
    "Kawal emosi: takut dan tamak",
    "Jangan revenge trade",
    "Elak FOMO, market sentiasa ada peluang",
    "Proses lebih penting dari hasil satu trade",
    "Belajar dari setiap kesilapan",
    "Journal trading sebagai cermin diri",
    "Stop loss ialah kawan, bukan musuh",
    "Kurang trade, lebih berkualiti",
    "Percaya pada edge dan statistik jangka panjang",
    "Mulakan hari dengan minda tenang",
    "Bersyukur dan rendah diri bila menang",
    "Bangkit semula selepas drawdown",
    "Kesabaran membayar lebih dari kepantasan",
    "Fokus pada apa yang boleh dikawal",
    "Trader hebat dibina, bukan dilahirkan",
    "Tak trade pun satu keputusan yang bijak",
    "Ikut market, bukan ego sendiri",
    "Risk kecil, hidup panjang dalam market",
    "Rehat bila penat, market tak lari",
    "Kecil-kecil lama-lama jadi bukit (compounding)",
    "Jangan banding diri dengan trader lain",
    "Persediaan sebelum market buka",
    "Keyakinan datang dari latihan dan backtest",
    "Tanggungjawab penuh atas setiap trade",
    "Perjalanan trading ialah maraton, bukan pecut",
    "Setiap hari ialah peluang baru",
    "Jaga kesihatan, minda tajam untuk trade",
]

FALLBACK_QUOTES = [
    "Market tak bayar orang yang paling sibuk, ia bayar orang yang paling sabar.",
    "Satu loss tak tentukan siapa kau. Cara kau bangkit selepas itu yang tentukan.",
    "Jaga modal hari ini supaya kau masih ada peluang esok.",
    "Ikut plan walaupun hati kata lain. Disiplin itu yang bezakan trader dan penjudi.",
    "Tak ada setup? Tak apa. Duduk diam pun satu posisi.",
    "Untung kecil yang konsisten lebih kuat dari untung besar sekali-sekala.",
    "Stop loss bukan tanda kalah. Ia tanda kau masih waras.",
    "Market akan buka esok, lusa dan minggu depan. Jangan kejar semua candle.",
    "Fokus pada proses yang betul, keputusan akan ikut perlahan-lahan.",
    "Tenangkan minda dulu, baru buka chart.",
    "Trader yang bertahan lama bukan yang paling pandai, tapi yang paling jaga risiko.",
    "Kesilapan semalam ialah pelajaran hari ini, bukan beban.",
    "Tulis journal. Kau tak boleh baiki apa yang kau tak ukur.",
    "Kurang trade, lebih fokus. Kualiti mengalahkan kuantiti.",
    "Ego paling mahal dalam trading. Biar market yang betul, bukan kau.",
    "Rugi kecil itu yuran belajar. Rugi besar itu tanda tiada stop loss.",
    "Jangan balas dendam pada market. Market tak kenal pun siapa kau.",
    "FOMO buat kau masuk lewat dan keluar awal. Sabar buat kau masuk tepat.",
    "Setiap pagi ialah muka surat baru. Tulis dengan disiplin.",
    "Kau tak perlu menang setiap trade. Kau cuma perlu edge dan masa.",
    "Bila ragu-ragu, kecilkan lot atau tak payah masuk langsung.",
    "Trading plan yang biasa tapi diikut lebih baik dari plan hebat yang diabaikan.",
    "Kemenangan buat kau gembira, kekalahan buat kau bijak. Dua-dua guru.",
    "Jangan biar satu trade rosakkan satu hari, dan satu hari rosakkan satu bulan.",
    "Risk 1% hari ini, masih ada 99 peluang esok.",
    "Bersyukur bila menang, belajar bila kalah, teruskan setiap hari.",
    "Market bergerak ikut likuiditi, bukan ikut harapan kau.",
    "Rehat juga sebahagian dari strategi. Minda penat buat keputusan buruk.",
    "Konsisten itu membosankan, tapi itulah rahsia akaun yang membesar.",
    "Jangan bandingkan bab satu kau dengan bab dua puluh orang lain.",
    "Persediaan sebelum market buka menentukan ketenangan semasa market buka.",
    "Keyakinan datang dari backtest dan latihan, bukan dari harapan.",
    "Kau yang tekan butang buy dan sell. Kau juga yang tanggung hasilnya. Ambil tanggungjawab.",
    "Trading ialah maraton. Langkah kecil yang stabil sampai ke garisan penamat.",
    "Hari merah tak bermakna kau gagal. Ia bermakna kau masih dalam permainan.",
    "Minda tenang nampak peluang, minda panik nampak bahaya di mana-mana.",
    "Jangan kejar harga. Biar harga datang ke zon kau.",
    "Satu setup A+ lebih bernilai dari sepuluh setup ragu-ragu.",
    "Drawdown itu sementara kalau risk kau terkawal.",
    "Kau tak boleh kawal market, tapi kau boleh kawal lot, entry dan stop loss.",
    "Duit yang kau tak rugi hari ini ialah modal untuk peluang esok.",
    "Trader yang baik tahu bila nak masuk. Trader yang hebat tahu bila nak duduk diam.",
    "Ulang perkara asas setiap hari sampai ia jadi tabiat.",
    "Jangan tambah posisi yang rugi. Tambah ilmu, bukan lot.",
    "Setiap pakar dulu pun pernah blow akaun. Yang penting mereka tak berhenti belajar.",
    "Market tak berhutang apa-apa dengan kau. Kau yang perlu bersedia untuk market.",
    "Sasaran hari ini: ikut plan. Untung itu bonus.",
    "Ketenangan ialah edge yang ramai trader tak ada.",
    "Bila emosi naik, tutup chart, tarik nafas, kemudian nilai semula.",
    "Compounding perlukan masa. Jangan rosakkan dengan tergesa-gesa.",
    "Jangan percaya janji untung pasti. Percaya pada proses dan pengurusan risiko.",
    "Hari ini, jadi trader yang kau sendiri bangga lihat dalam journal malam nanti.",
    "Kalah dengan disiplin lebih baik dari menang secara kebetulan.",
    "Kesabaran bukan menunggu. Kesabaran ialah cara kau berkelakuan semasa menunggu.",
    "Belajar sikit setiap hari. Setahun nanti kau orang yang berbeza.",
    "Jangan biar akaun yang membesar buat kau lupa asas.",
    "Market sentiasa betul. Tugas kau cuma ikut, bukan melawan.",
    "Tidur cukup, makan cukup, minda tajam. Kesihatan juga modal trader.",
    "Trade yang paling mahal ialah trade yang tak ada dalam plan.",
    "Kau sudah sejauh ini. Teruskan, satu trade berdisiplin pada satu masa.",
    "Mulakan hari dengan doa dan niat yang baik, akhiri dengan muhasabah.",
    "Peluang tak pernah habis. Yang selalu habis ialah modal orang yang tak sabar.",
    "Chart yang sama, trader yang berbeza. Yang bezakan untung dan rugi ialah disiplin.",
    "Hari ini cukup satu trade yang betul. Tak perlu sepuluh.",
    "Kalau plan kata tunggu, tunggu. Market tak pernah lari jauh dari orang yang sabar.",
    "Akaun kecil yang dijaga lebih berharga dari akaun besar yang dipertaruhkan.",
    "Sebelum tekan buy atau sell, tanya diri: ini setup, atau ini emosi?",
    "Pagi ini mulakan dengan niat, akhiri dengan journal.",
    "Gold bergerak laju, tapi trader yang menang bergerak dengan tenang.",
    "Profit hari ini dari keputusan semalam. Belajar hari ini untuk profit esok.",
]

SYSTEM_PROMPT = (
    "Kau penulis kata-kata semangat untuk group Telegram trader forex dan gold berbahasa Melayu "
    "(Malaysia, santai, ikhlas, bukan klise kosong). Tulis SATU ayat semangat pagi yang asli "
    "tentang tema yang diberi: 1 hingga 3 ayat pendek, maksimum 45 patah perkataan, boleh guna "
    "1 emoji. Teks biasa sahaja, tanpa markdown, tanpa tanda petik, tanpa tajuk dan tanpa "
    "hashtag. Jangan petik kata-kata orang terkenal. Jangan janji keuntungan dan jangan beri "
    "signal atau cadangan buy/sell."
)


def pick_theme(day: dt.date) -> str:
    return THEMES[day.toordinal() % len(THEMES)]


def pick_fallback(day: dt.date) -> str:
    return FALLBACK_QUOTES[day.toordinal() % len(FALLBACK_QUOTES)]


def normalize_chat_id(value: str) -> str:
    """Terima @username, username, link t.me/... atau ID nombor; pulangkan format Telegram."""
    value = value.strip()
    if not value or value.lstrip("-").isdigit() or value.startswith("@"):
        return value
    m = re.match(
        r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/([A-Za-z0-9_]+)/?$", value
    )
    if m:
        return "@" + m.group(1)
    return "@" + value


def parse_chat_ids(*values: str) -> list[str]:
    """Pecahkan senarai channel (koma, ruang atau baris baru), normalkan, buang duplikat."""
    ids: list[str] = []
    for value in values:
        for part in re.split(r"[,\s]+", value or ""):
            chat_id = normalize_chat_id(part)
            if chat_id and chat_id not in ids:
                ids.append(chat_id)
    return ids


def format_date(day: dt.date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def build_message(quote: str, day: dt.date) -> str:
    head = f"{HEADER}\n📅 {format_date(day)}\n\n"
    tail = "\n\nSemoga dipermudahkan urusan hari ini. Trade dengan disiplin! 💪"
    room = TELEGRAM_LIMIT - len(head) - len(tail)
    quote = quote.strip()
    if len(quote) > room:
        quote = quote[: room - 1].rstrip() + "…"
    return head + quote + tail


def ask_claude(system: str, user: str) -> str:
    try:
        import anthropic
    except ImportError:
        print(
            "Error: pakej 'anthropic' tiada. Jalankan: pip install -r telegram_bot/requirements.txt",
            file=sys.stderr,
        )
        raise SystemExit(2)

    client = anthropic.Anthropic(timeout=120)
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=2000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low"},
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude menolak permintaan")
    text = (
        "".join(b.text for b in response.content if b.type == "text")
        .strip()
        .strip('"“”')
    )
    if not text:
        raise RuntimeError("Claude tidak memulangkan teks")
    return text


def generate_quote(theme: str, day: dt.date) -> str:
    return ask_claude(
        SYSTEM_PROMPT, f"Tarikh: {format_date(day)}. Tema hari ini: {theme}"
    )


def fit_telegram(text: str) -> str:
    text = text.strip()
    if len(text) > TELEGRAM_LIMIT:
        text = text[: TELEGRAM_LIMIT - 1].rstrip() + "…"
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dry-run", action="store_true", help="cetak mesej, tak hantar"
    )
    parser.add_argument(
        "--offline", action="store_true", help="guna senarai simpanan sahaja"
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        help="paksa tarikh (YYYY-MM-DD) untuk ujian",
    )
    args = parser.parse_args(argv)
    env = {k: os.environ.get(k, "").strip() for k in (
        "ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_MOTIVATION_CHAT_ID", "TELEGRAM_MOTIVATION_CHAT_ID_2",
    )}  # fmt: skip
    chat_ids = parse_chat_ids(
        env["TELEGRAM_MOTIVATION_CHAT_ID"], env["TELEGRAM_MOTIVATION_CHAT_ID_2"]
    ) or parse_chat_ids(env["TELEGRAM_CHAT_ID"])

    if not args.dry_run:
        missing = [
            k
            for k, v in (
                ("TELEGRAM_BOT_TOKEN", env["TELEGRAM_BOT_TOKEN"]),
                ("TELEGRAM_CHAT_ID", chat_ids),
            )
            if not v
        ]
        if missing:
            print(f"Error: env tiada: {', '.join(missing)}", file=sys.stderr)
            return 2

    day = args.date or dt.datetime.now(MYT).date()
    use_claude = bool(env["ANTHROPIC_API_KEY"]) and not args.offline
    kind = weekend_posts.weekend_kind(day)
    quote = None
    if kind:  # Sabtu/Ahad: post hujung minggu penuh
        label = f"{kind}: {weekend_posts.pick_angle(day, kind)}"
        if use_claude:
            try:
                quote = ask_claude(
                    weekend_posts.SYSTEM_PROMPTS[kind],
                    weekend_posts.user_prompt(day, kind),
                )
            except Exception as exc:  # noqa: BLE001
                print(
                    f"Amaran: Claude gagal ({exc}), guna post simpanan", file=sys.stderr
                )
        message = fit_telegram(quote or weekend_posts.pick_fallback(day, kind))
    else:
        label = pick_theme(day)
        if use_claude:
            try:
                quote = generate_quote(label, day)
            except Exception as exc:  # noqa: BLE001
                print(
                    f"Amaran: Claude gagal ({exc}), guna senarai simpanan",
                    file=sys.stderr,
                )
        message = build_message(quote or pick_fallback(day), day)

    if args.dry_run:
        print(message)
        return 0
    failed = 0
    source = "Claude" if quote else "simpanan"
    for chat_id in chat_ids:
        try:
            send_telegram(env["TELEGRAM_BOT_TOKEN"], chat_id, message)
            print(f"Dihantar ke {chat_id} ({source}): {label}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"Error {chat_id}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
