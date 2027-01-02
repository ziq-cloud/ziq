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

Setiap pagi pukul **7:30 (waktu Malaysia)**, `daily_motivation.py` hantar post ke channel Telegram:

| Hari | Post |
|---|---|
| Isnin, Selasa, Khamis, Jumaat | **Gambar quote** + ayat semangat (Claude tulis baru setiap hari ikut tema bergilir; simpanan 70 ayat) |
| Rabu | **Tip Trading Rabu** (`weekly_tip.py`: topik bergilir setiap minggu dari senarai education; simpanan 8 tip) |
| Sabtu | **Weekend Reflection** + **rumusan XAUUSD minggu ni** (Twelve Data, fakta sahaja) + **poll mingguan** (6 soalan bergilir) |
| Ahad | **Weekly Preparation** + senarai **news high impact minggu ni** (waktu Malaysia, dari feed kalendar ForexFactory), dan post ini **di-pin** (pin minggu lepas dibuang) |
| Hari istimewa | Post khas menggantikan post biasa: Tahun Baru, Krismas (market tutup), Merdeka, Hari Malaysia, Ramadan, Aidilfitri, Aidiladha, Awal Muharram |

- **Tak berulang:** 60 post terakhir disimpan (Actions cache `motivation-history-*`) dan Claude disuruh elak ayat/idea yang sama.
- **Kalau Claude gagal** atau `ANTHROPIC_API_KEY` tiada: guna teks simpanan. Kalau gambar gagal: hantar teks. Kalau feed news gagal: post Ahad tetap dihantar tanpa senarai news.
- **Tarikh Islam** berubah setiap tahun: kemas kini jadual `DATED` dalam `special_days.py` ikut pengumuman rasmi (tarikh 2027 sedia ada ialah anggaran).

## Amaran news (`news_alert.py`)

Setiap 15 minit (hari bekerja), bot semak feed kalendar news. Bila news high impact akan keluar dalam 8 hingga 31 minit, bot hantar **⚠️ News Alert** ke channel (sekali sahaja untuk setiap news; news pada masa sama digabung dalam satu mesej).

- Matawang: Variable `NEWS_ALERT_CURRENCIES` (default `USD`; contoh `USD,EUR,GBP`).
- Channel lain untuk amaran: Variable `NEWS_ALERT_CHAT_ID` (default: channel ayat semangat).
- Pencetus tepat: buat **cronjob kedua** di cron-job.org (sama macam di bawah) dengan URL `.../actions/workflows/telegram-news-alert.yml/dispatches`, jadual **Every 15 minutes**, dan body `{"ref":"claude/promo-video-tt-telegram-7inya2"}`.

## Setup

1. **Secrets** (Settings, Secrets and variables, Actions): `TELEGRAM_BOT_TOKEN`, `ANTHROPIC_API_KEY`, `TWELVEDATA_API_KEY` (rumusan gold Sabtu) (dan `TELEGRAM_CHAT_ID` untuk post education).
2. **Variable `TELEGRAM_MOTIVATION_CHAT_ID`**: link atau @username channel (link `https://t.me/usernamechannel` pun boleh). **2 channel:** pisahkan dengan koma (`https://t.me/aaa, https://t.me/bbb`), atau tambah variable `TELEGRAM_MOTIVATION_CHAT_ID_2`. Bot mesti **admin** setiap channel, dengan hak **Post messages** dan **Edit messages of others** (diperlukan untuk pin post Ahad). Kalau satu channel gagal, channel lain tetap dapat post.
3. **Amaran bila gagal (pilihan):** chat dengan bot awak di Telegram dan tekan **Start** (wajib, bot tak boleh mesej orang yang belum start). Dapatkan ID Telegram awak dari @userinfobot. Tambah Variable `TELEGRAM_ADMIN_CHAT_ID` = ID itu. Bot akan mesej awak bila post ayat semangat atau education gagal.

## Post tepat 7:30 pagi (cron-job.org)

Jadual GitHub (`schedule`) selalu lewat 1 hingga 3 jam, kadang-kadang lebih. Jadi pencetus utama ialah cron-job.org yang panggil "Run workflow" tepat 7:30 pagi. Jadual GitHub kekal sebagai **cadangan** (7:45 pagi) yang hanya post kalau post hari itu belum dihantar.

1. **Buat token GitHub:** https://github.com/settings/personal-access-tokens/new
   - Resource owner: `ziq-cloud`
   - Repository access: Only select repositories, pilih `ziq-cloud/ziq`
   - Permissions, Repository permissions: **Actions = Read and write** (yang lain biar)
   - Expiration: pilih tarikh (contoh 1 tahun) dan ingat untuk buat token baru sebelum tamat
   - Generate, copy token. **Jangan kongsi token ini dengan sesiapa.**
2. **Daftar di https://cron-job.org**, kemudian Create cronjob:
   - URL: `https://api.github.com/repos/ziq-cloud/ziq/actions/workflows/telegram-daily-motivation.yml/dispatches`
   - Execution schedule: Every day, 07:30, timezone **Asia/Kuala_Lumpur**
   - Tab Advanced: Request method **POST**
   - Headers:
     - `Authorization` = `Bearer TOKEN_AWAK`
     - `Accept` = `application/vnd.github+json`
     - `X-GitHub-Api-Version` = `2022-11-28`
     - `Content-Type` = `application/json`
   - Request body: `{"ref":"claude/promo-video-tt-telegram-7inya2","inputs":{"source":"cron"}}`
3. Tekan **Test run** dalam cron-job.org. Jawapan 204 (atau 200) bermaksud berjaya; semak tab Actions dan channel.

`source: cron` dan jadual GitHub langkau kalau post hari ini dah dihantar (tanda `motivation-sent-<tarikh>` dalam Actions cache). **Run workflow** manual dari tab Actions (source `manual`) sentiasa post.

## Ubah suai / uji
- Tema dan ayat simpanan: `THEMES`, `FALLBACK_QUOTES` (`daily_motivation.py`). Sabtu/Ahad: `ANGLES`, `SYSTEM_PROMPTS`, `POLLS` (`weekend_posts.py`). Hari istimewa: `special_days.py`.
- Preview tanpa hantar: `python telegram_bot/daily_motivation.py --dry-run --offline --date 2026-12-19 --save-image quote.png`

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

### Setting longgar M15 dibuang (10 Dis 2026)
Override workflow "lebih kerap" (M15 semua strategi, candle 0.4 ATR, 1 confluence, 24 jam) dibuang. Backtest Ogos–Dis 2026: M15 longgar 506 signal, win 27%, −305R; default 19 signal, win 63%, +14R. Workflow kini guna default kod (Variables kosong = default).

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
4. (Pilihan) Tab **Variables**: `SIGNAL_RISK_USD` (default 100), `SIGNAL_ZONE_PIPS` (default 30), `SIGNAL_PLAN` (strategi setiap TF), `SIGNAL_TIMEFRAMES` (default `M5,M15,H1,H4`), `SIGNAL_BRAND` (nama di atas signal, default `ZIQFX AI SIGNAL`), `SIGNAL_MIN_CONFLUENCES` (`2` = lebih banyak signal tapi lebih lemah), `SIGNAL_SESSIONS` (kosong = M5/M15 sesi London/NY sahaja, 07:00–20:00 UTC; `all` = sepanjang market buka).
5. Uji: tab Actions, pilih "Telegram auto signal", tekan **Run workflow**. Kalau tiada setup, log akan tunjuk `tiada setup` (normal).

## Enjin confirmation baru (mod SHADOW, sejak 10 Dis 2026)
Folder `engine/` ialah enjin confirmation berwajaran. Ia **jalan selari** dengan bot sekarang: setiap run ia menilai candle yang sama, merekod keputusan dan menjejak hasil signal sendiri, tapi **tidak hantar apa-apa ke group**. Selepas 2–4 minggu, bandingkan hasil kedua-dua sistem dalam `history.jsonl` sebelum buat keputusan untuk tukar.

| Modul | Fail | Mata |
|---|---|---|
| EMA 20/50/200: susunan, slope, mampat | `modules.ema_trend` | 15 |
| Struktur: swing HH/HL/LH/LL, BOS/CHOCH ikut close, false breakout | `market._structure` | 20 |
| Supply/demand + order block: fresh/diuji, kekuatan, invalid | `market._zones` | 15 |
| Liquidity: BSL/SSL, equal H/L, PDH/PDL, high/low sesi lepas, sweep → rejection → shift | `market._liquidity` | 15 |
| Candle: engulfing, hammer, shooting star, pin bar, rejection kuat | `modules.candle` | 15 |
| RSI 14: momentum, divergence, OB/OS (sokongan sahaja) | `modules.rsi_momentum` | 5 |
| Volume: tick volume | `modules.volume` | 5 (**OFF**: Twelve Data tiada volume XAU/USD) |
| MTF: M5 → M15 confirm, H1 bias, H4 context | `engine.mtf` | 10 |

- Skor = mata lulus ÷ jumlah wajaran modul yang aktif × 100. Modul yang dimatikan tak dikira, jadi 5 mata volume diagihkan sendiri.
- Band: 85+ High, 70–84 Good, 55–69 Weak, bawah 55 NO TRADE. Signal keluar bila skor ≥ `min_score` (70).
- ATR ialah **penapis**, bukan mata:
  - regime rendah/tinggi/melampau;
  - SL ikut struktur (zon / sweep / candle) + 0.3 ATR, minimum 1.2 ATR dan 40 pips, maksimum 2.5 ATR;
  - jangan kejar bila harga > 1 ATR dari level.
- Wajib lulus: candle confirmation, dan sama ada zon S&D/OB atau liquidity sweep.
- Keadaan pasaran (9 kelas): Strong/Weak Bullish/Bearish, Sideways, High/Low Volatility, Potential Reversal, Breakout. Keadaan Sideways, Low Volatility, volatiliti melampau, atau arah lawan keadaan pasaran akan memberi `NO TRADE – WAIT FOR CONFIRMATION`.
- Anti-repaint:
  - candle tutup sahaja; swing disahkan selepas 3 candle; TF besar guna candle yang dah tutup;
  - candle palsu masa market tutup (Jumaat 21:00 – Ahad 18:00 New York, Krismas, Tahun Baru, Good Friday) dibuang; sistem lama pula tak hantar signal dari candle itu;
  - satu signal setiap zon/sweep, cooldown 6 candle.
- Semua setting dalam `engine/config.py`. Boleh override dengan Variables:
  - `SIGNAL_ENGINE_MODE` (`shadow` / `off`)
  - `SIGNAL_ENGINE_MIN_SCORE`
  - `SIGNAL_ENGINE_MODULES` (cth `-rsi` atau `+volume`)
  - `SIGNAL_ENGINE_WEIGHTS` (cth `structure=25`)
  - mana-mana `SIGNAL_ENGINE_<NAMA>`
- Preview: tambah Secret `SIGNAL_ENGINE_CHAT_ID` (chat peribadi/admin) untuk terima signal enjin dengan semua medan. Signal ini tak pergi ke group.
- Sejarah: `signal_state/history.jsonl` simpan:
  - `engine_eval`: signal enjin + calon hampir lulus, dengan setiap confirmation lulus/gagal;
  - `engine_result` dan `live_result`: hasil dalam R.

  Fail ini dimuat naik sebagai artifact `signal-history-*` setiap run.

### Backtest enjin (A/B/C/D)
```bash
python telegram_bot/engine_backtest.py --json XAU_5min.json --tf M5,M15,H1,H4 --oos-from 2026-10-01 --out reports/
```
Ciri backtest:
- Kos: spread 0.35 + slippage 0.10 (entry dan setiap exit stop) + komisen $7/lot.
- Pengurusan trade sama dengan bot live (TP1→BE, TP2→SL TP1, TP3→SL TP2, TP4 lari; 25% setiap TP), dijejak pada candle M5.
- Walk-forward: threshold dipilih dari 3 bulan sebelum, diuji pada bulan seterusnya.
- Keputusan penuh: `reports/engine_backtest_2026-12-10.md`.

## Backtest dulu
```bash
TWELVEDATA_API_KEY=... python telegram_bot/backtest_signal.py --tf M5
TWELVEDATA_API_KEY=... python telegram_bot/backtest_signal.py --tf H1
```
Spread dan komisen tak dikira, jadi keputusan sebenar akan lebih rendah.

Uji tanpa hantar: `python telegram_bot/auto_signal.py --dry-run` (chart disimpan dalam `signal_charts/`).

Kelajuan: imbasan bermula 20 saat selepas candle M5 tutup (cuba semula kalau candle belum diterbitkan), signal dihantar dahulu dan ulasan Claude menyusul sebagai reply. Ahad, run dicetus awal (17:00 UTC) dan menunggu market buka.

Nota: GitHub sering terlepas jadual cron (14–18 Dis: ada hari bot jalan ~1.4 jam sahaja). Kini setiap run imbas setiap 5 minit selama ~5.7 jam, kemudian mulakan sendiri run seterusnya selagi market buka (24/5). Cron hanya sandaran, contohnya Ahad 22:00 UTC bila market buka semula. Untuk hentikan bot: tab Actions → "Telegram auto signal" → "..." → Disable workflow. Hantar Telegram yang gagal (sambungan putus/timeout) dicuba semula 2 kali secara automatik. Repo ini public, jadi minit GitHub Actions percuma. Kredit Twelve Data: ~312 request sehari (had percuma 800): 5min setiap imbasan, 1h sekali sejam (cache `signal_state/candles_1h.json`).

## Laporan mingguan
Setiap Sabtu 10:13 pagi MYT, workflow "Telegram laporan mingguan signal" hantar ke group: total signal, win, loss, open, win rate, TP1 hit rate (peratus signal yang sampai TP1) dan pips (7 hari lepas). Pips dikira ikut pengurusan signal: 25% di setiap TP, SL dianjak selepas TP1. Spread belum ditolak. Data diambil dari `signal_state/history.jsonl` (signal yang dihantar mulai 20 Dis 2026). Untuk tengok dulu tanpa hantar: Actions → "Telegram laporan mingguan signal" → Run workflow (preview ditanda) → baca log.

## ZIQFX V2 (M1/M5/M15, mod shadow)

Berjalan berasingan dalam workflow "ZIQFX V2 shadow". **Tiada token Telegram**, jadi ia tak boleh hantar ke group.

- **Data:** tick WebSocket XAU/USD dibina jadi candle M1, kemudian M5 dan M15. Kalau sambungan putus atau ada minit hilang, REST mengisi candle rasmi (had 150 request sehari, `V2_REST_PER_DAY`). Selagi ada lubang data, tiada signal.
- **Peraturan (`v2/core.py`), semua wajib lulus:** trend + struktur M15 sehala; struktur M5 sehala; harga di zon S&D/OB atau selepas liquidity sweep M5; BOS/CHOCH M1 sehala; candle confirmation M1; RSI, volatiliti, sesi dan jarak OK. SL ikut M5.
- **Status JSON:** `LIVE` = pengesanan dalam candle, bukan signal. `CONFIRMED` = candle M1 dah tutup dan semua syarat lulus. `STALE` = lulus tapi data lewat, tak dikira. `REVIEW` = ulasan Claude (selepas signal, maks 10 sehari). `RESULT` = hasil. `RUN` = ringkasan run.
- **Backtest:** `python telegram_bot/v2_backtest.py --m1 m1.json --m5 m5.json` guna peraturan yang sama.
