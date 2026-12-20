"""Daily forex education topic schedule (60-day cycle) shared by every scheduled task.

  python3 edu_video/topics.py                 # today's topic (Asia/Kuala_Lumpur) as JSON
  python3 edu_video/topics.py --date 2026-12-25
  python3 edu_video/topics.py --week          # the last 7 days (for the Saturday recap)
  python3 edu_video/topics.py --index         # pinned "Mula Di Sini" message text

JSON fields: n (topic index), day (running day number, 2 Dec 2026 = Hari 1), topic,
series, hashtag, next (tomorrow's topic).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import zoneinfo

START = dt.date(2026, 12, 2)  # Hari 1
OFFSET = 37  # topic shown on START

TOPICS = [
    "Apa itu forex dan cara pasaran forex berfungsi",
    "Currency pair: base dan quote",
    "Major, minor dan exotic pairs",
    "Apa itu pip dan cara kira nilai pip",
    "Lot size: standard, mini, micro",
    "Bid, ask dan spread",
    "Leverage dan margin",
    "Margin call dan stop out",
    "Sesi pasaran Asia, London, New York",
    "Overlap London-New York",
    "Kenapa elak trade masa pasaran sunyi",
    "Swap/rollover fee",
    "Market order vs pending order",
    "Kenapa stop loss wajib",
    "Peraturan risk 1% setiap trade",
    "Cara kira lot size ikut risk dan jarak stop loss",
    "Risk:Reward 1:2 dan win rate",
    "Bahaya averaging down dan martingale",
    "Bahaya over-leverage",
    "Support dan resistance",
    "Round number / psychological level",
    "Trend: higher high dan higher low",
    "Asas candlestick",
    "Pin bar di level penting",
    "Bullish dan bearish engulfing",
    "Inside bar",
    "Moving average 20, 50, 200",
    "RSI: overbought, oversold, divergence",
    "MACD ringkas",
    "ATR untuk letak stop loss",
    "Fibonacci retracement asas",
    "Breakout vs fakeout",
    "Supply dan demand zone",
    "Order block ringkas",
    "Liquidity sweep / stop hunt",
    "Top-down analysis H4-H1-M15",
    "Timeframe: scalping, intraday, swing",
    "Berita berimpak tinggi NFP, CPI, FOMC",
    "Kesan keputusan kadar faedah bank pusat",
    "Kenapa elak trade sebelum berita besar",
    "Slippage dan spread melebar masa berita",
    "Dollar Index (DXY) dan pair USD",
    "Korelasi EURUSD vs GBPUSD",
    "Elak risiko berganda kerana korelasi",
    "XAUUSD: kenapa gold lebih volatile",
    "Risk-on vs risk-off, JPY dan CHF safe haven",
    "Cara pilih broker: regulasi dan red flag",
    "Scam 'signal guaranteed profit' dan akaun dikelola",
    "Demo vs live account",
    "Backtest sebelum guna duit sebenar",
    "Expectancy",
    "Matematik drawdown",
    "Trailing stop dan breakeven",
    "Partial take profit",
    "FOMO",
    "Revenge trading",
    "Overtrading",
    "Trading journal",
    "Trading plan dan checklist entry",
    "Psikologi: process vs outcome",
]

# (first index, series name, hashtag)
SERIES = [
    (0, "Asas Forex", "#asas"),
    (13, "Pengurusan Risiko", "#risk"),
    (19, "Analisis Teknikal", "#teknikal"),
    (37, "Berita & Makro", "#berita"),
    (46, "Broker & Persediaan", "#persediaan"),
    (50, "Pengurusan Trade", "#risk"),
    (54, "Psikologi Trading", "#psikologi"),
]


def series_of(n: int) -> tuple[str, str]:
    name, tag = SERIES[0][1:]
    for first, s_name, s_tag in SERIES:
        if n >= first:
            name, tag = s_name, s_tag
    return name, tag


def info(date: dt.date) -> dict:
    n = (OFFSET + (date - START).days) % len(TOPICS)
    series, tag = series_of(n)
    return {"date": date.isoformat(), "n": n, "day": (date - START).days + 1, "topic": TOPICS[n],
            "series": series, "hashtag": tag, "next": TOPICS[(n + 1) % len(TOPICS)]}


def index_text() -> str:
    lines = ["📌 MULA DI SINI", "",
             "Setiap pagi ada 1 post + 1 video 1 minit tentang forex & gold. "
             "Tekan hashtag untuk cari ikut siri:", ""]
    seen = set()
    for _, name, tag in SERIES:
        if tag in seen:
            continue
        seen.add(tag)
        names = " / ".join(s for _, s, t in SERIES if t == tag)
        lines.append(f"{tag} — {names}")
    lines += ["", "🧠 Kuiz setiap malam pukul 8", "📋 Recap mingguan setiap Sabtu",
              "🟡 Gold Minggu Ni setiap Ahad", "",
              "⚠️ Untuk tujuan pendidikan sahaja. Bukan nasihat kewangan."]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Jadual topik pendidikan forex")
    ap.add_argument("--date", help="YYYY-MM-DD (lalai: hari ini waktu Malaysia)")
    ap.add_argument("--week", action="store_true", help="7 hari terakhir hingga tarikh")
    ap.add_argument("--index", action="store_true", help="teks mesej pin")
    args = ap.parse_args(argv)
    if args.index:
        print(index_text())
        return 0
    try:
        date = (dt.date.fromisoformat(args.date) if args.date
                else dt.datetime.now(zoneinfo.ZoneInfo("Asia/Kuala_Lumpur")).date())
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.week:
        out = [info(date - dt.timedelta(days=k)) for k in range(6, -1, -1)]
    else:
        out = info(date)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
