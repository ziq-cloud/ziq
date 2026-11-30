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
