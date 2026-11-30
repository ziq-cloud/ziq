"""Jana satu post pendidikan trading setiap hari dengan Claude dan hantar ke Telegram.

Env yang diperlukan:
  TELEGRAM_BOT_TOKEN  token dari @BotFather
  TELEGRAM_CHAT_ID    ID group/channel (cth: -1001234567890 atau @namachannel)
  ANTHROPIC_API_KEY   API key Claude

Guna --dry-run untuk lihat post tanpa hantar ke Telegram.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

TELEGRAM_LIMIT = 4096
MODEL = "claude-opus-5-5"
DISCLAIMER = "⚠️ Untuk tujuan pendidikan sahaja. Bukan nasihat kewangan."
MYT = dt.timezone(dt.timedelta(hours=8))

TOPICS = [
    "Apa itu support dan resistance",
    "Cara baca candlestick asas (body, wick)",
    "Candlestick hammer dan shooting star",
    "Bullish dan bearish engulfing",
    "Doji: maksud indecision",
    "Trend: higher high dan higher low",
    "Market order vs limit order vs stop order",
    "Kenapa stop loss wajib",
    "Peraturan risk 1% setiap trade",
    "Cara kira position size",
    "Risk:Reward 1:2 dan kenapa win rate 40% masih boleh untung",
    "Bahaya averaging down",
    "Leverage: kawan atau musuh",
    "Moving average 20, 50, 200",
    "Golden cross dan death cross",
    "RSI: overbought dan oversold",
    "MACD secara ringkas",
    "Volume: kenapa breakout perlu volume",
    "Breakout vs fakeout",
    "Pullback ke moving average",
    "Pattern VCP (Volatility Contraction Pattern)",
    "Cup and handle",
    "Double top dan double bottom",
    "Head and shoulders",
    "Gap up selepas earnings",
    "Timeframe: scalping, day trade, swing, position",
    "Top-down analysis: weekly ke daily",
    "ATR untuk letak stop loss",
    "Trailing stop: kunci keuntungan",
    "FOMO dan cara elak",
    "Revenge trading selepas loss",
    "Overtrading",
    "Kenapa susah cut loss (loss aversion)",
    "Cara buat trading journal",
    "Trading plan: apa yang patut ada",
    "Checklist sebelum masuk trade",
    "Sabar tunggu setup A+",
    "Drawdown dan kenapa ia berbahaya",
    "Matematik recovery: rugi 50% perlu untung 100%",
    "Expectancy: formula untung jangka panjang",
    "Backtest: kenapa penting sebelum guna duit sebenar",
    "Demo account vs live account",
    "Spread, komisen dan slippage",
    "Bull market vs bear market",
    "Market breadth: lihat lebih dari indeks",
    "Event berimpak tinggi: CPI, NFP, FOMC",
    "Kenapa elak trade sebelum berita besar",
    "Korelasi: jangan ambil risiko sama berganda",
    "Sector rotation secara ringkas",
    "Relative strength: pilih saham paling kuat",
    "Dividend vs growth investing",
    "Diversification: berapa banyak kedudukan",
    "Kenapa 90% trader baru rugi",
    "Scam 'signal guaranteed profit': cara kenal",
    "Compounding: kuasa untung kecil konsisten",
    "Bila patut berhenti trading untuk hari tu",
    "Psikologi: process vs outcome",
    "Cara review trade minggu lepas",
    "Fibonacci retracement asas",
    "Order block dan supply/demand zone",
]

SYSTEM_PROMPT = (
    "Kau penulis kandungan pendidikan trading untuk group Telegram berbahasa Melayu "
    "(Malaysia, santai tapi tepat). Tulis SATU post pendek tentang topik yang diberi. "
    "Format: tajuk dengan 1 emoji, hook 1 ayat, penerangan ringkas, 1 contoh mudah "
    "dengan nombor, dan 'Takeaway:' 1 ayat di hujung. Maksimum 180 patah perkataan. "
    "Teks biasa sahaja, tanpa markdown (tiada *, #, _). "
    "Jangan beri cadangan beli/jual saham, coin atau pair tertentu, jangan janji "
    "keuntungan, dan jangan tulis disclaimer (ia ditambah automatik)."
)


def pick_topic(day: dt.date) -> str:
    return TOPICS[day.toordinal() % len(TOPICS)]


def finalize_message(body: str) -> str:
    suffix = "\n\n" + DISCLAIMER
    room = TELEGRAM_LIMIT - len(suffix)
    body = body.strip()
    if len(body) > room:
        body = body[: room - 1].rstrip() + "…"
    return body + suffix


def generate_post(topic: str) -> str:
    try:
        import anthropic
    except ImportError:
        print(
            "Error: pakej 'anthropic' tiada. Jalankan: pip install -r telegram_bot/requirements.txt",
            file=sys.stderr,
        )
        raise SystemExit(2)

    client = anthropic.Anthropic(timeout=300)
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"Topik hari ini: {topic}"}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude menolak topik: {topic}")
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    if not text:
        raise RuntimeError("Claude tidak memulangkan teks")
    return text


def send_telegram(token: str, chat_id: str, text: str) -> None:
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=json.dumps({"chat_id": chat_id, "text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read())
    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result.get('description')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="cetak post, tak hantar")
    parser.add_argument("--topic", help="paksa topik tertentu")
    args = parser.parse_args(argv)

    required = ["ANTHROPIC_API_KEY"] + ([] if args.dry_run else ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"])
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        print(f"Error: env tiada: {', '.join(missing)}", file=sys.stderr)
        return 2

    topic = args.topic or pick_topic(dt.datetime.now(MYT).date())
    try:
        message = finalize_message(generate_post(topic))
        if args.dry_run:
            print(message)
        else:
            send_telegram(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"], message)
            print(f"Dihantar: {topic}")
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
