# Bot Telegram: Pendidikan Forex Harian (Private Group)

Setiap hari pukul **8:00 pagi (waktu Malaysia)**, GitHub Actions akan:
1. Pilih satu topik dari senarai 60 topik (bergilir, tak berulang selama 60 hari)
2. Minta Claude tulis satu post pendidikan dalam Bahasa Melayu
3. Hantar post itu ke group/channel Telegram, dengan disclaimer

## Setup (sekali sahaja)

1. **Buat bot:** di Telegram, chat dengan @BotFather, taip `/newbot`, kemudian simpan token.
2. **Masukkan bot ke group/channel** dan jadikan bot itu **admin** (perlu kebenaran post).
3. **Dapatkan Chat ID private group:**
   - Lepas bot masuk group, hantar satu mesej dalam group (cth `/start`)
   - Buka `https://api.telegram.org/bot<TOKEN>/getUpdates` dalam browser
   - Cari `"chat":{"id":-100...` (nombor negatif itu ialah Chat ID)
   - Kalau kosong, buang dan masukkan semula bot, kemudian hantar mesej lagi
4. **Dapatkan API key Claude:** https://platform.claude.com, pergi ke API Keys.
5. **Letak 3 secret dalam GitHub:** buka repo, pergi ke Settings, Secrets and variables, Actions, kemudian New repository secret:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - `ANTHROPIC_API_KEY`
6. **Uji:** buka tab Actions, pilih "Telegram daily trading education", tekan **Run workflow**.

## Ubah suai
- **Masa post:** ubah `cron` dalam `.github/workflows/telegram-daily-education.yml` (masa dalam UTC; 8 pagi MYT = `0 0 * * *`).
- **Topik:** ubah senarai `TOPICS` dalam `daily_education.py`.
- **Gaya penulisan:** ubah `SYSTEM_PROMPT`.

## Uji secara lokal
```bash
pip install -r telegram_bot/requirements.txt
ANTHROPIC_API_KEY=... python telegram_bot/daily_education.py --dry-run
python -m pytest telegram_bot/tests -q
```

---

# Auto Signal: Setup Confirmation Kuat → Group Indicator

`auto_signal.py` imbas chart **XAUUSD (gold) sahaja** M15 setiap 15 minit (GitHub Actions). Bila jumpa setup, ia hantar **gambar chart (EMA, entry, SL, TP) + caption** ke group indicator.

## Rules setup (BUY; SELL ialah sebaliknya)
**Wajib semua:**
1. Trend H1: close > EMA50 > EMA200
2. Trend M15: EMA20 > EMA50
3. Pullback ke EMA20 dalam 6 candle terakhir (tak tutup jauh bawah EMA50)
4. Candle confirmation: Bullish Engulfing atau Bullish Pin Bar, tutup semula atas EMA20
5. Candle kuat (range ≥ 0.6 ATR), dalam sesi London/NY (07:00-20:00 UTC)

**Confluence (default wajib 3/3 = Gred A+):** RSI 50-70 dan naik · close break high 3 candle · trend H4 sehala

SL: bawah swing pullback − 0.2 ATR. TP1 = 1R, TP2 = 2R. Kalau ada `ANTHROPIC_API_KEY`, Claude tambah "🧠 Analisis AI" 1-2 ayat.

## Format (gaya channel signal Telegram)
```
🤖🔥 ZIQFX AI SIGNAL KE-55 (NOV 2026) 🤖
📅 19 NOVEMBER 2026 | KHAMIS 📡
📊 XAUUSD — SELL 🔴
💹 Market Price: 3708.31
🎯 Entry Zone: 3707.48 – 3709.14
💰 TAKE PROFIT
🥇 TP1: +209 PIPS (3687.42)
🥈 TP2: +418 PIPS (3666.53)
🥉 TP3: +627 PIPS (3645.64)
🛑 STOP LOSS: -209 PIPS (3729.19)
🤖 AI ANALYTICS  (AI Score = peratus confirmation yang lulus, 8 semuanya)
💡 AI TRADE REMINDER / ⚠️ RISK DISCLAIMER
```
TP1/TP2/TP3 = 1R/2R/3R. Nombor signal dikira semula setiap bulan.

Bot **reply pada signal asal**: 🥇 TP1 HIT (SL ke BE) → 🥈 TP2 HIT (SL ke TP1) → 🥉 TP3 HIT, atau 🛑 SL / 🔒 tutup BE / 🔒 tutup di TP1 / ⏹ tamat 24 jam. Gold: 1 pip = 0.10.

## Setup
1. Daftar API key percuma di https://twelvedata.com (800 request sehari, cukup untuk 1-3 pair).
2. Masukkan bot (yang sama dengan bot education pun boleh) ke **group indicator** dan jadikan admin. Dapatkan Chat ID group itu (cara sama seperti di atas).
3. GitHub, kemudian Settings, Secrets and variables, Actions. **Secrets:**
   - `TWELVEDATA_API_KEY`
   - `TELEGRAM_SIGNAL_CHAT_ID` (Chat ID group indicator)
   - `TELEGRAM_BOT_TOKEN` dan `ANTHROPIC_API_KEY` (dah ada)
4. (Pilihan) Tab **Variables**: `SIGNAL_BRAND` (nama di atas signal, default `ZIQFX AI SIGNAL`), `SIGNAL_MIN_CONFLUENCES` (`2` = lebih banyak signal tapi lebih lemah).
5. Uji: tab Actions, pilih "Telegram auto signal", tekan **Run workflow**. Kalau tiada setup, log akan tunjuk `tiada setup` (normal).

## Backtest dulu
```bash
TWELVEDATA_API_KEY=... python telegram_bot/backtest_signal.py --symbols XAU/USD,EUR/USD
SIGNAL_MIN_CONFLUENCES=2 python telegram_bot/backtest_signal.py --symbols XAU/USD
```
Spread dan komisen tak dikira, jadi keputusan sebenar akan lebih rendah.

Uji tanpa hantar: `python telegram_bot/auto_signal.py --dry-run` (chart disimpan dalam `signal_charts/`).

Nota: workflow jalan lebih kurang 1,200 kali sebulan. Repo private ada had 2,000 minit percuma sebulan, dan setiap run makan lebih kurang 1 minit.
