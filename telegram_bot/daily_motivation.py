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

Ciri lain: gambar quote (hari biasa), tip trading (Rabu), poll mingguan + rumusan XAUUSD
(Sabtu), news high impact minggu ini + pin post (Ahad), post hari istimewa (special_days.py), dan sejarah ayat supaya Claude tak ulang
(--history-file atau env MOTIVATION_HISTORY_FILE).

Guna --dry-run untuk lihat mesej tanpa hantar ke Telegram.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import econ_news
import gold_recap
import quote_image
import special_days
import weekend_posts
import weekly_tip
from daily_education import MODEL, MYT, TELEGRAM_LIMIT, send_telegram
from telegram_send import (
    CAPTION_LIMIT,
    pin_message,
    send_message,
    send_photo,
    send_poll,
    unpin_message,
)

HISTORY_KEEP = 60  # bilangan post lepas yang diingat supaya Claude tak ulang
HISTORY_IN_PROMPT = 30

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


def load_history(path: Path | str | None) -> list[str]:
    if not path:
        return []
    try:
        data = json.loads(Path(path).read_text())
        return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def add_history(path: Path | str | None, text: str) -> None:
    if not path:
        return
    items = (load_history(path) + [text.strip()[:400]])[-HISTORY_KEEP:]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(items, ensure_ascii=False, indent=0))


def load_pins(path: Path | None) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(path.read_text())
        return (
            {str(k): int(v) for k, v in data.items()} if isinstance(data, dict) else {}
        )
    except (OSError, ValueError, AttributeError):
        return {}


def with_history(prompt: str, history: list[str]) -> str:
    recent = history[-HISTORY_IN_PROMPT:]
    if not recent:
        return prompt
    listed = "\n".join(f"- {h[:200]}" for h in recent)
    return f"{prompt}\n\nPost-post lepas (JANGAN ulang ayat, idea utama atau pembuka yang sama):\n{listed}"


def compose(day: dt.date, use_claude: bool, history: list[str], with_news: bool):
    """Pulangkan (jenis, mesej, teks_untuk_sejarah, label, sumber)."""
    special = special_days.lookup(day)
    kind = weekend_posts.weekend_kind(day)
    text = None
    if special:
        kind, label = "special", special["name"]
        system, prompt = (
            special_days.SYSTEM_PROMPT,
            special_days.user_prompt(special, day),
        )
        fallback = special_days.FALLBACK[special["key"]]
    elif kind:
        label = f"{kind}: {weekend_posts.pick_angle(day, kind)}"
        system, prompt = (
            weekend_posts.SYSTEM_PROMPTS[kind],
            weekend_posts.user_prompt(day, kind),
        )
        fallback = weekend_posts.pick_fallback(day, kind)
    elif day.weekday() == 2:
        kind, label = "tip", f"tip: {weekly_tip.pick_topic(day)}"
        system, prompt = weekly_tip.SYSTEM_PROMPT, weekly_tip.user_prompt(day)
        fallback = weekly_tip.pick_fallback(day)
    else:
        kind, label = "weekday", pick_theme(day)
        system = SYSTEM_PROMPT
        prompt = f"Tarikh: {format_date(day)}. Tema hari ini: {label}"
        fallback = pick_fallback(day)
    if use_claude:
        try:
            text = ask_claude(system, with_history(prompt, history))
        except Exception as exc:  # noqa: BLE001
            print(f"Amaran: Claude gagal ({exc}), guna teks simpanan", file=sys.stderr)
    body = text or fallback
    if kind == "weekday":
        message = build_message(body, day)
    elif kind == "tip":
        message = fit_telegram(weekly_tip.build_message(body))
    else:
        message = body.strip()
        if kind == "sunday" and with_news:
            now = dt.datetime.combine(day, dt.time(7, 0), MYT)
            block = econ_news.format_block(
                econ_news.select_events(econ_news.fetch_week(now), now)
            )
            if block:
                message = f"{message}\n\n{block}"
        if kind == "saturday":
            key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
            block = gold_recap.format_block(gold_recap.fetch_weekly(key)) if key else ""
            if block:
                message = f"{message}\n\n{block}"
        message = fit_telegram(message)
    return kind, message, body, label, "Claude" if text else "simpanan"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dry-run", action="store_true", help="cetak mesej, tak hantar"
    )
    parser.add_argument(
        "--offline", action="store_true", help="guna teks simpanan sahaja"
    )
    parser.add_argument(
        "--date",
        type=dt.date.fromisoformat,
        help="paksa tarikh (YYYY-MM-DD) untuk ujian",
    )
    parser.add_argument(
        "--history-file", default=os.environ.get("MOTIVATION_HISTORY_FILE")
    )
    parser.add_argument(
        "--no-image", action="store_true", help="hantar teks tanpa gambar"
    )
    parser.add_argument(
        "--no-poll", action="store_true", help="jangan hantar poll Sabtu"
    )
    parser.add_argument(
        "--no-news", action="store_true", help="jangan tambah news pada Ahad"
    )
    parser.add_argument(
        "--save-image", help="simpan gambar quote ke fail (untuk preview)"
    )
    args = parser.parse_args(argv)
    env = {k: os.environ.get(k, "").strip() for k in (
        "ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
        "TELEGRAM_MOTIVATION_CHAT_ID", "TELEGRAM_MOTIVATION_CHAT_ID_2",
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
    history = load_history(args.history_file)
    kind, message, body, label, source = compose(
        day, use_claude, history, not args.no_news
    )

    png = None
    if kind == "weekday" and not args.no_image and len(message) <= CAPTION_LIMIT:
        try:
            png = quote_image.render(body, day)
            if args.save_image:
                Path(args.save_image).write_bytes(png)
        except Exception as exc:  # noqa: BLE001
            print(f"Amaran: gambar gagal ({exc}), hantar teks sahaja", file=sys.stderr)
    poll = (
        weekend_posts.pick_poll(day)
        if kind == "saturday" and not args.no_poll
        else None
    )

    if args.dry_run:
        print(message)
        if poll:
            print(f"\n[POLL] {poll[0]} | {' / '.join(poll[1])}")
        if png:
            print(f"\n[GAMBAR] {len(png)} bait")
        return 0

    token = env["TELEGRAM_BOT_TOKEN"]
    pins_file = (
        Path(args.history_file).parent / "pins.json" if args.history_file else None
    )
    pins = load_pins(pins_file)
    failed = 0
    for chat_id in chat_ids:
        try:
            if kind == "sunday":
                msg_id = send_message(token, chat_id, message)
                try:
                    pin_message(token, chat_id, msg_id)
                    old = pins.get(chat_id)
                    if old and old != msg_id:
                        unpin_message(token, chat_id, old)
                    pins[chat_id] = msg_id
                except Exception as exc:  # noqa: BLE001
                    print(f"Amaran: pin di {chat_id} gagal ({exc})", file=sys.stderr)
            elif png:
                try:
                    send_photo(token, chat_id, png, message)
                except Exception as exc:  # noqa: BLE001
                    print(
                        f"Amaran: gambar ke {chat_id} gagal ({exc}), hantar teks",
                        file=sys.stderr,
                    )
                    send_telegram(token, chat_id, message)
            else:
                send_telegram(token, chat_id, message)
            print(f"Dihantar ke {chat_id} ({source}): {label}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"Error {chat_id}: {exc}", file=sys.stderr)
            continue
        if poll:
            try:
                send_poll(token, chat_id, poll[0], poll[1])
            except Exception as exc:  # noqa: BLE001
                print(f"Amaran: poll ke {chat_id} gagal: {exc}", file=sys.stderr)
    if failed < len(chat_ids):
        add_history(args.history_file, body)
    if pins_file and kind == "sunday":
        pins_file.parent.mkdir(parents=True, exist_ok=True)
        pins_file.write_text(json.dumps(pins))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
