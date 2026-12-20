"""Jana satu post pendidikan forex setiap hari dengan Claude dan hantar ke Telegram.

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
    "Apa itu forex dan cara pasaran forex berfungsi",
    "Currency pair: base dan quote currency",
    "Major, minor dan exotic pairs",
    "Apa itu pip dan cara kira nilai pip",
    "Lot size: standard, mini, micro",
    "Bid, ask dan spread",
    "Leverage dan margin dalam forex",
    "Margin call dan stop out",
    "Sesi pasaran: Asia, London, New York",
    "Overlap London-New York: masa paling aktif",
    "Kenapa elak trade masa pasaran sunyi",
    "Swap / rollover fee",
    "Market order vs pending order (buy limit, sell stop)",
    "Kenapa stop loss wajib dalam forex",
    "Peraturan risk 1% setiap trade",
    "Cara kira lot size ikut risk dan jarak stop loss",
    "Risk:Reward 1:2 dan kenapa win rate 40% masih boleh untung",
    "Bahaya averaging down dan martingale",
    "Bahaya over-leverage",
    "Support dan resistance dalam forex",
    "Round number dan psychological level",
    "Trend: higher high dan higher low",
    "Cara baca candlestick asas",
    "Pin bar di level penting",
    "Bullish dan bearish engulfing",
    "Inside bar",
    "Moving average 20, 50, 200",
    "RSI: overbought, oversold dan divergence",
    "MACD secara ringkas",
    "ATR untuk letak stop loss",
    "Fibonacci retracement asas",
    "Breakout vs fakeout",
    "Supply dan demand zone",
    "Order block secara ringkas",
    "Liquidity sweep / stop hunt",
    "Top-down analysis: H4 ke H1 ke M15",
    "Timeframe: scalping, intraday, swing",
    "Berita berimpak tinggi: NFP, CPI, FOMC",
    "Kesan keputusan kadar faedah bank pusat",
    "Kenapa elak trade 15 minit sebelum berita besar",
    "Slippage dan spread melebar masa berita",
    "Dollar Index (DXY) dan pair USD",
    "Korelasi pair: EURUSD vs GBPUSD",
    "Jangan ambil risiko sama berganda (korelasi)",
    "XAUUSD (gold): kenapa lebih volatile",
    "Risk-on vs risk-off: JPY dan CHF sebagai safe haven",
    "Cara pilih broker: regulasi dan red flag",
    "Scam 'signal guaranteed profit' dan akaun 'dikelola'",
    "Demo account vs live account",
    "Backtest sebelum guna duit sebenar",
    "Expectancy: formula untung jangka panjang",
    "Matematik drawdown: rugi 50% perlu untung 100%",
    "Trailing stop dan breakeven",
    "Partial take profit",
    "FOMO dan cara elak",
    "Revenge trading selepas loss",
    "Overtrading",
    "Cara buat trading journal",
    "Trading plan dan checklist sebelum entry",
    "Psikologi: process vs outcome",
]

SYSTEM_PROMPT = (
    "Kau penulis kandungan pendidikan FOREX untuk group Telegram peribadi berbahasa Melayu "
    "(Malaysia, santai tapi tepat). Fokus forex sahaja (dan gold XAUUSD bila relevan); "
    "jangan sentuh saham atau crypto. Tulis SATU post pendek tentang topik yang diberi. "
    "Format: tajuk dengan 1 emoji, hook 1 ayat, penerangan ringkas, 1 contoh mudah "
    "dengan nombor, dan 'Takeaway:' 1 ayat di hujung. Maksimum 180 patah perkataan. "
    "Teks biasa sahaja, tanpa markdown (tiada *, #, _). "
    "Jangan beri signal atau cadangan buy/sell pair tertentu, jangan janji "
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
    for k in ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        if k in os.environ:
            os.environ[k] = os.environ[k].strip()

    required = ["ANTHROPIC_API_KEY"] + (
        [] if args.dry_run else ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    )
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
            send_telegram(
                os.environ["TELEGRAM_BOT_TOKEN"],
                os.environ["TELEGRAM_CHAT_ID"],
                message,
            )
            print(f"Dihantar: {topic}")
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
