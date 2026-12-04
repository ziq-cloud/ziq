# ZIQFX Gold Bot (Telegram)

Bot ini menjawab dalam group INDICATOR SUPPORT bila ahli taip command atau tag bot.

| Command | Jawapan |
|---|---|
| `/mapping` | Chart D1 + H1 dengan zon support/resistance |
| `/direction` | Bias gold (D1/H4 + H1), harga semasa, zon BUY/SELL dan target |
| `/zones` | Zon support & resistance harian (D1) |
| `/news` | News high impact USD minggu ini (waktu Malaysia) |
| `/help` | Senarai command |

Boleh juga tag bot, contohnya `@ZIQAGENT mapping gold`, `@ZIQAGENT direction`, `@ZIQAGENT support mana`, atau reply pada mesej bot.

Analisis berasaskan rule, tanpa AI:
- trend EMA20/EMA50;
- struktur swing HH/HL atau LH/LL pada D1, H4 dan H1;
- zon yang dikumpul dari swing high/low.

Data diambil dari Twelve Data dan disimpan sementara (D1 30 minit, H1 10 minit, M15 5 minit) supaya tak lebih had pakej percuma. Setiap jawapan ada disclaimer "bukan nasihat kewangan".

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
- `ALLOWED_CHAT_IDS` dalam `render.yaml` hadkan bot kepada group INDICATOR SUPPORT sahaja. Kosongkan nilai ini kalau nak benarkan semua chat.

## Jalan secara lokal (ujian)

```bash
cd ziq-bot
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=...   # jangan commit
export TWELVEDATA_API_KEY=...
python3 bot.py --poll           # long polling; padam webhook dahulu
python3 -m pytest -q tests
```
