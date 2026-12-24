# ZIQFX Gold Bot (Telegram)

Bot ini menjawab dalam group CLUBHOUSE TRADE bila ahli taip command atau tag bot.

| Command | Jawapan |
|---|---|
| `/mapping` | 6 chart (D1, H4, H1, M30, M15, M5) dengan zon support/resistance setiap TF |
| `/mapping h4` | Chart satu TF sahaja (d1, h4, h1, m30, m15, m5; boleh lebih dari satu, contoh `/mapping h1 m15`) |
| `/direction` | Bias utama (D1/H4), intraday (H1/M30), entry timing (M15/M5), struktur setiap TF, zon BUY/SELL dan target |
| `/zones` | Zon support & resistance harian (D1) |
| `/news` | News high impact USD minggu ini (waktu Malaysia) |
| `/prediction` | Senario gold untuk news high impact seterusnya: forecast vs previous, jangkaan pasaran, target naik/turun dari zon live (`/prediction cpi`, `/prediction fomc`, `/prediction nfp`) |
| `/price` | Harga gold sekarang, naik/turun sejak buka hari ini (7:00 pagi), high/low hari ini |
| `/outlook` | Outlook harian ZIQFX hari ini (sama dengan post 6:10 pagi) |
| `/session` | Outlook sesi terkini: Asia, London atau New York |
| `/lot 1000 1 5` | Kalkulator lot: modal $1000, risk 1%, SL 5 point → 0.02 lot (1.00 lot = $100 setiap point) |
| `/help` | Senarai command |

### Alert zon (automatik)
Setiap 15 minit semasa market buka, bot semak harga M5 dengan zon dalam outlook harian hari ini. Bila harga **pertama kali** masuk satu zon, bot hantar alert ke group (zon, setup dan target dari outlook, dengan peringatan "tunggu confirmation"). Satu zon hanya dapat satu alert sehari. Zon yang harga dah berada di dalamnya bila market buka tidak di-alert.
- `ZONE_ALERTS=off` dalam Render Environment untuk matikan alert.
- `ALERT_EVERY_MIN` tukar selang semakan (default 15). Setiap semakan guna 1 kredit Twelve Data (~90 sehari). Had percuma 800 kredit sehari dikongsi dengan outlook automatik, jadi jangan set terlalu kerap.
- Supaya alert jalan, bot ping URL sendiri setiap 10 minit supaya Render tak tidurkan bot. Satu servis yang hidup 24 jam guna ~744 jam sebulan, bawah had percuma Render 750 jam (jika tiada servis percuma lain).

### Alert sebelum news (automatik)
Bot post ke group **30 minit** dan **5 minit** sebelum setiap news high impact USD (waktu Malaysia). Post tu ada nama news, forecast dan previous, jangkaan kesan pada USD/gold, harga sekarang dengan support dan resistance terdekat dari outlook hari ini, dan peringatan elak entry 15 minit sebelum/selepas news. News yang keluar serentak (contoh CPI + Claims) digabung dalam satu post. Kalau bot terlambat bangun, ia hantar satu alert sahaja dengan minit yang betul.
- Kalendar diambil dari feed news yang sama dengan `/news` (cache 30 minit). Setiap alert guna paling banyak 1 request Twelve Data untuk harga M5 (2 sehari bagi setiap news), jauh dalam had percuma.
- `NEWS_ALERTS=off` dalam Render Environment untuk matikan.
- `NEWS_ALERT_LEADS` tukar masa alert, contoh `60,15,5` (default `30,5`).

Boleh juga tag bot, contohnya `@ZIQAGENT mapping gold`, `@ZIQAGENT direction`, `@ZIQAGENT support mana`, atau reply pada mesej bot.

Analisis berasaskan rule, tanpa AI:
- trend EMA20/EMA50;
- struktur swing HH/HL atau LH/LL pada D1, H4, H1, M30, M15 dan M5;
- zon yang dikumpul dari swing high/low.

Data diambil dari Twelve Data dan disimpan sementara (D1 60 minit, H4 30 minit, H1/M30 15 minit, M15 10 minit, M5 5 minit; maksimum 7 request seminit) supaya tak lebih had pakej percuma. Setiap jawapan ada disclaimer "bukan nasihat kewangan".

## Pasang di Render (percuma)

1. Daftar di https://render.com guna akaun GitHub.
2. Klik **New → Blueprint**, pilih repo `ziq-cloud/ziq` dan branch `claude/xauusd-market-outlook-video-dlsbl6`. Render akan baca `render.yaml` dari root repo.
3. Render akan minta dua nilai rahsia. Isi dalam borang Render sahaja, jangan hantar dalam chat:
   - `TELEGRAM_BOT_TOKEN`: token bot dari @BotFather.
   - `TWELVEDATA_API_KEY`: API key Twelve Data (https://twelvedata.com → Dashboard → API Keys).
4. Klik **Apply**. Bila status jadi **Live**, bot akan daftar webhook Telegram sendiri.
5. Uji dalam group: taip `/mapping`.

Pastikan bot ialah **admin** dalam group. Kalau tidak, bot tak nampak mesej yang tag dia. Command `/xxx@ZIQAGENT` tetap berfungsi walaupun bot bukan admin.

### Nota pakej percuma Render
- Bot akan tidur selepas 15 minit tiada mesej. Mesej pertama selepas tidur mungkin ambil 30–60 saat untuk dijawab. Selepas itu jawapan laju.
- `ALLOWED_CHAT_IDS` dalam `render.yaml` hadkan bot kepada group CLUBHOUSE TRADE (`-1003846220767`) sahaja. Kosongkan nilai ini kalau nak benarkan semua chat.

## Jalan secara lokal (ujian)

```bash
cd ziq-bot
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=...   # jangan commit
export TWELVEDATA_API_KEY=...
python3 bot.py --poll           # long polling; padam webhook dahulu
python3 -m pytest -q tests
```
