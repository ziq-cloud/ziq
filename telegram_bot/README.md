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

# Ayat Semangat Pagi untuk Trader

Setiap hari pukul **7:30 pagi (waktu Malaysia)**, `daily_motivation.py` hantar satu ayat semangat ke Telegram:
- Claude tulis ayat **baru setiap hari** ikut tema yang bergilir (32 tema: disiplin, sabar, jaga risiko, emosi dan lain-lain).
- Kalau Claude gagal atau `ANTHROPIC_API_KEY` tiada, ayat diambil dari senarai simpanan 70 ayat (bergilir, tak berulang selama 70 hari).

**Setup:** guna secret yang sama dengan post education (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ANTHROPIC_API_KEY`). Nak hantar ke channel public? Jadikan bot **admin** channel itu, kemudian tambah Variable (Settings, Secrets and variables, Actions, tab Variables) `TELEGRAM_MOTIVATION_CHAT_ID` = `@usernamechannel` (link `https://t.me/usernamechannel` pun boleh). **2 channel:** letak kedua-duanya dipisah koma (`https://t.me/aaa, https://t.me/bbb`), atau tambah variable kedua `TELEGRAM_MOTIVATION_CHAT_ID_2`. Kalau satu channel gagal, channel lain tetap dapat post.

**Uji:** tab Actions, pilih "Telegram daily trader motivation", tekan **Run workflow**.

- **Masa post:** ubah `cron` dalam `.github/workflows/telegram-daily-motivation.yml` (UTC; 7:30 pagi MYT = `30 23 * * *`).
- **Tema / ayat simpanan:** ubah `THEMES` dan `FALLBACK_QUOTES` dalam `daily_motivation.py`.
- **Lihat tanpa hantar:** `python telegram_bot/daily_motivation.py --dry-run --offline`

---

# Auto Signal: Setup Confirmation Kuat → Group Indicator

`auto_signal.py` imbas chart **XAUUSD (gold) sahaja** pada **M5, M15, H1 dan H4** setiap 5 minit (GitHub Actions). Bila jumpa setup, ia hantar **gambar chart (EMA, entry, SL, TP) + caption** ke group indicator.

## Multi-timeframe
| TF entry | Bias trend (EMA50/200) | Confluence TF besar | Sesi | Jejak TP/SL |
|---|---|---|---|---|
| M5 | M15 | H1 | Sepanjang market buka* | 8 jam |
| M15 | H1 | H4 | Sepanjang market buka* | 24 jam |

\* Bot jalan dari market buka (Isnin ~6 pagi MYT) hingga tutup (Sabtu pagi MYT). Untuk hadkan M5/M15 ke sesi London/NY sahaja (15:00–04:00 MYT), set Variable `SIGNAL_SESSIONS=london_ny`. Backtest 20 Nov–8 Dis 2026 terlalu sedikit signal untuk tentukan mana lebih baik.
| H1 | H4 | D1 | 24 jam | 3 hari |
| H4 | D1 | W1 (EMA20) | 24 jam | 7 hari |

Kalau masih ada signal terbuka arah bertentangan, signal baru dilangkau (elak BUY dan SELL serentak). TP/SL dijejak guna candle M5.

## Strategi
Semua strategi: wajib sehala dengan trend TF bias (close > EMA50 > EMA200 untuk BUY), candle confirmation kuat (≥ 0.6 ATR, kecuali retest zon), dan 2 confluence (trend TF paling besar sehala + RSI momentum).

| Kod | Strategi | Syarat entry (BUY; SELL sebaliknya) | SL |
|---|---|---|---|
| `TRENDLINE` | Trendline bounce | Garis dari 2 swing low naik (belum patah), harga sentuh kali ke-3 + pin bar/engulfing | Bawah garis − 0.3 ATR |
| `SR` | Support & Resistance | Level dari ≥2 swing (high/low) dalam 200 candle, harga reject + pin bar/engulfing | Bawah level − 0.3 ATR |
| `DOJI` | Doji reversal | Doji di support/trendline, candle seterusnya tutup atas high doji | Bawah doji − 0.3 ATR |
| `RBR` | Rally Base Rally | Zon demand (rally ≥0.8 ATR, base 1-4 candle kecil, rally ≥1 ATR); retest zon + candle reject, 1 signal setiap zon | Bawah base − 0.3 ATR |
| `DBD` | Drop Base Drop | Zon supply (drop, base, drop); retest + candle reject, SELL sahaja | Atas base + 0.3 ATR |
| `PULLBACK` | Trend pullback EMA | Pullback ke EMA20 + engulfing/pin bar + break high 3 candle | Bawah swing pullback |
| `BREAKOUT` | Breakout | Candle kuat (badan ≥ 60%) tutup pecah level S/R atau high range 20 candle (range ≤ 4 ATR), tak lebih 1 ATR dari level | Bawah candle breakout − 0.3 ATR |
| `RBS` | Resistance jadi Support (SBR untuk SELL) | Level S/R dipecahkan dalam 30 candle, close kekal di seberang, kemudian retest level + engulfing/pin bar | Bawah level − 0.3 ATR |
| `DBR` | Drop Base Rally (demand reversal) | Zon demand (drop, base, rally); retest + candle reject, BUY sahaja | Bawah base − 0.3 ATR |
| `RBD` | Rally Base Drop (supply reversal) | Zon supply (rally, base, drop); retest + candle reject, SELL sahaja | Atas base + 0.3 ATR |

TP1/TP2/TP3 = 1R/2R/3R.

### Trend setiap TF + Scalping
Setiap signal tunjuk trend M5, M15, H1, H4, D1 (🟢 BUY / 🔴 SELL / ⚪ sideways; close & EMA20 vs EMA50).

Bila **TF kecil (M5/M15) lawan trend TF besar** (cth H1 BUY tapi M5 SELL), setup jadi **⚡ SCALPING** ikut arah TF kecil:
- TP lebih dekat: TP1/TP2/TP3 = 1R/1.5R/2R
- Dijejak 4 jam (M5) / 8 jam (M15) sahaja
- Hanya strategi PULLBACK, RBR, DBD (backtest: breakout/SR/trendline lawan trend rugi)
- Matikan dengan Variable `SIGNAL_SCALPING=0`

### Strategi baru (9 Dis 2026): RBS/SBR, DBR, RBD
Backtest H1 Mei–Dis 2026 selepas spread $0.30: RBS 41 signal, win 46%, +0.37R/signal (terbaik); PULLBACK H1 21 signal, −0.22R (dibuang dari H1). H1+H4 keseluruhan: 194 → 217 signal, purata +0.10R → +0.18R (sebelum spread). M5: semua strategi selain PULLBACK/RBR/DBD rugi, jadi M5 tak diubah.

### Setting lebih kerap (default workflow sejak 8 Dis 2026)
Supaya kebanyakan hari ada signal, workflow guna: M15 semua strategi (`SIGNAL_PLAN`), candle confirmation ≥ 0.4 ATR (`SIGNAL_STRONG_CANDLE_ATR`), 1 confluence (`SIGNAL_MIN_CONFLUENCES=1`).

| Setting | Hari ada signal (21 Nov–8 Dis) | Signal sehari | Win / purata (3 minggu) | H1+H4 Mei–Dis |
|---|---|---|---|---|
| Asal (ketat) | 6/15 | 1.1 | 12% / −0.66R | 147 signal, 36%, +0.04R |
| Lebih kerap (default) | 11/15 | 3.7 | 33% / −0.08R | 194 signal, 38%, +0.10R |

Kedua-dua setting rugi dalam 3 minggu terakhir; tiada setting yang diuji untung dan ada signal setiap hari. Untuk kembali ke setting asal, set Variables `SIGNAL_PLAN=M15=PULLBACK,RBR,DBD`, `SIGNAL_STRONG_CANDLE_ATR=0.6`, `SIGNAL_MIN_CONFLUENCES=2`.

### Strategi aktif setiap TF (ikut backtest)
| TF | Strategi | Backtest XAUUSD (spread 0.50 ditolak) |
|---|---|---|
| M5 | PULLBACK, RBR, DBD (+ scalping) | 76 signal (Ogos-Dis 2026), win 53%, +34R |
| M15 | PULLBACK, RBR, DBD (+ scalping) | 19 signal, win 63%, +14R |
| H1 | SR, BREAKOUT, TRENDLINE, DOJI, RBR, DBD, PULLBACK | 353 signal (Sep 2025-Dis 2026), win 39%, +42R |
| H4 | semua | 32 signal, win 50%, +16R |

SR, TRENDLINE, DOJI dan BREAKOUT dimatikan pada M5/M15 sebab rugi atau kosong dalam backtest (SR M5: 379 signal, win 17%; breakout M5: 325 signal, lebih kurang breakeven). Tukar dengan Variable `SIGNAL_PLAN`, cth `M5=PULLBACK,DOJI;H1=SR`.


## Format (gaya channel signal Telegram)
```
🤖🔥 ZIQFX AI SIGNAL KE-55 (NOV 2026) 🤖
📅 19/11/2026 | KHAMIS 📡
📊 XAUUSD — SELL 🔴
💹 Market Price: 3708.31
🎯 Entry Zone: 3707.48 – 3709.14
💰 TAKE PROFIT
🥇 TP1: +209 PIPS (3687.42)
🥈 TP2: +418 PIPS (3666.53)
🥉 TP3: +627 PIPS (3645.64)
🛑 STOP LOSS: -209 PIPS (3729.19)
🤖 AI ANALYTICS
✅ Setup Confirmation: 7/7 lulus  (bilangan syarat setup yang lulus; bukan peluang menang)
💡 AI TRADE REMINDER / ⚠️ RISK DISCLAIMER
```
TP1/TP2/TP3 = 1R/2R/3R, **TP4 = OPEN** (lepas TP3, SL dianjak ke TP2 dan baki dibiar lari). Entry Zone = 30 pips (±15 dari harga). Nombor signal dikira semula setiap bulan.

**SL ikut setup + TF:** SL diletak di sebalik struktur setup (bawah support/trendline/zon/candle) + buffer 0.2-0.3 ATR, dan mesti 0.5-3 ATR. Julat biasa (backtest gold): M5 65-123 pips, M15 112-190, H1 152-280, H4 286-474. SL tetap 30 pips telah diuji dan ditolak: terlalu ketat untuk gold (H1: 77% kena SL dulu).

**Lot:** setiap signal tunjuk `💼 Lot (risk $100)` supaya rugi bila kena SL sama walau SL besar/kecil (gold: 1 pip = $10 setiap 1 lot). Tukar risk dengan Variable `SIGNAL_RISK_USD`.

Bot **reply pada signal asal** dengan mesej alert gaya channel:
```
🤖🔥 ZIQFX AI SIGNAL ALERT
📅 03/12/2026
📡 SIGNAL KE-68 | TF M5
📊 XAUUSD — BUY 🟢
🎯 SIGNAL KE-68 HIT TP1 +50 PIPS (@3741.21)
💡 Alih SL ke entry (BE).
#ZIQFX #XAUUSD #GOLD
```
Urutan: TP1 (SL ke BE) → TP2 (SL ke TP1) → TP3 (SL ke TP2, TP4 open) → TP4 ditutup, atau HIT STOP LOSS / tutup BE / tutup di TP1 / tamat tempoh. Gold: 1 pip = 0.10.

## Setup
1. Daftar API key percuma di https://twelvedata.com (800 request sehari, cukup untuk 1-3 pair).
2. Masukkan bot (yang sama dengan bot education pun boleh) ke **group indicator** dan jadikan admin. Dapatkan Chat ID group itu (cara sama seperti di atas).
3. GitHub, kemudian Settings, Secrets and variables, Actions. **Secrets:**
   - `TWELVEDATA_API_KEY`
   - `TELEGRAM_SIGNAL_CHAT_ID` (Chat ID group indicator)
   - `TELEGRAM_BOT_TOKEN` dan `ANTHROPIC_API_KEY` (dah ada)
4. (Pilihan) Tab **Variables**: `SIGNAL_RISK_USD` (default 100), `SIGNAL_ZONE_PIPS` (default 30), `SIGNAL_PLAN` (strategi setiap TF), `SIGNAL_TIMEFRAMES` (default `M5,M15,H1,H4`), `SIGNAL_BRAND` (nama di atas signal, default `ZIQFX AI SIGNAL`), `SIGNAL_MIN_CONFLUENCES` (`2` = lebih banyak signal tapi lebih lemah), `SIGNAL_SESSIONS` (`all` default = M5/M15 sepanjang market buka; `london_ny` = sesi London/NY sahaja).
5. Uji: tab Actions, pilih "Telegram auto signal", tekan **Run workflow**. Kalau tiada setup, log akan tunjuk `tiada setup` (normal).

## Backtest dulu
```bash
TWELVEDATA_API_KEY=... python telegram_bot/backtest_signal.py --tf M5
TWELVEDATA_API_KEY=... python telegram_bot/backtest_signal.py --tf H1
```
Spread dan komisen tak dikira, jadi keputusan sebenar akan lebih rendah.

Uji tanpa hantar: `python telegram_bot/auto_signal.py --dry-run` (chart disimpan dalam `signal_charts/`).

Nota: GitHub hanya mulakan cron lebih kurang sekali sejam, jadi setiap run imbas berulang setiap 5 minit selama 90 minit (run seterusnya menunggu giliran). Repo ini public, jadi minit GitHub Actions percuma tanpa had. Kredit Twelve Data: 2 request setiap run, lebih kurang 580 sehari (had percuma 800).
