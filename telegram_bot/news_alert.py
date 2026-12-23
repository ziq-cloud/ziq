"""Amaran news high impact ~30 minit sebelum ia keluar, ke channel Telegram.

Dicetus setiap 15 minit (cron-job.org -> workflow_dispatch). Hantar amaran bila news
akan keluar dalam MIN_LEAD hingga MAX_LEAD minit, sekali sahaja untuk setiap news
(sejarah disimpan dalam --state-file).

Env:
  TELEGRAM_BOT_TOKEN                       wajib
  NEWS_ALERT_CHAT_ID                       pilihan: channel amaran (default: channel motivasi)
  TELEGRAM_MOTIVATION_CHAT_ID(_2)          channel motivasi
  NEWS_ALERT_CURRENCIES                    default "USD" (cth "USD,EUR,GBP")
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import econ_news
from daily_education import send_telegram
from daily_motivation import parse_chat_ids
from telegram_send import send_photo

MYT = dt.timezone(dt.timedelta(hours=8))
MIN_LEAD = 8  # minit
MAX_LEAD = 31
KEEP = 300
FLAGS = {
    "USD": "🇺🇸", "EUR": "🇪🇺", "GBP": "🇬🇧", "JPY": "🇯🇵", "AUD": "🇦🇺",
    "CAD": "🇨🇦", "CHF": "🇨🇭", "NZD": "🇳🇿", "CNY": "🇨🇳",
}  # fmt: skip


def event_key(e: dict) -> str:
    return f"{e['time'].isoformat()}|{e['country']}|{e['title']}"


def lead_text(mins: int) -> str:
    """20 -> "20 minit lagi", 70 -> "1 jam 10 minit lagi"."""
    h, m = divmod(max(1, mins), 60)
    if not h:
        return f"{m} minit lagi"
    return f"{h} jam {m} minit lagi" if m else f"{h} jam lagi"


def due_alerts(
    raw: list[dict],
    now: dt.datetime,
    currencies: set[str],
    sent: set[str],
    min_lead: float = MIN_LEAD,
    max_lead: float = MAX_LEAD,
):
    events = econ_news.select_events(
        raw,
        now,
        end=now + dt.timedelta(minutes=max_lead),
        currencies=currencies,
        limit=50,
    )
    groups: dict[dt.datetime, list[dict]] = {}
    for e in events:
        mins = (e["time"] - now).total_seconds() / 60
        if min_lead < mins <= max_lead and event_key(e) not in sent:
            groups.setdefault(e["time"], []).append(e)
    return sorted(groups.items())


def format_alert(
    when: dt.datetime, events: list[dict], now: dt.datetime, preview: bool = False
) -> str:
    mins = max(1, round((when - now).total_seconds() / 60))
    hour = when.hour % 12 or 12
    ampm = "AM" if when.hour < 12 else "PM"
    lines = []
    for e in events:
        line = f"{FLAGS.get(e['country'], '•')} {e['country']} {e['title']}"
        extra = []
        if e.get("forecast"):
            extra.append(f"Forecast {e['forecast']}")
        if e.get("previous"):
            extra.append(f"Previous {e['previous']}")
        if extra:
            line += f"\n     {' | '.join(extra)}"
        lines.append(line)
    return (
        ("📅 Preview News: " if preview else "⚠️ News Alert: ") + f"{lead_text(mins)}\n"
        f"🕘 {hour}:{when.minute:02d} {ampm} (waktu Malaysia)\n\n"
        + "\n".join(lines)
        + "\n\nExpect volatility tinggi dan spread melebar. Jaga lot dan SL, "
        "atau tunggu lepas news. Tak trade pun satu keputusan. 🙏"
    )


def time_label(when: dt.datetime) -> str:
    hour = when.hour % 12 or 12
    ampm = "AM" if when.hour < 12 else "PM"
    return f"{hour}:{when.minute:02d} {ampm} (waktu Malaysia)"


def alert_image(
    when: dt.datetime, events: list[dict], now: dt.datetime
) -> bytes | None:
    """Gambar kad amaran; None kalau Pillow tiada atau render gagal."""
    try:
        import news_poster

        mins = max(1, round((when - now).total_seconds() / 60))
        return news_poster.render(when, mins, events)
    except Exception as exc:  # noqa: BLE001
        print(f"Amaran: gambar gagal ({exc}), hantar teks sahaja", file=sys.stderr)
        return None


def load_sent(path: str | None) -> list[str]:
    if not path:
        return []
    try:
        data = json.loads(Path(path).read_text())
        return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--now", type=dt.datetime.fromisoformat, help="paksa masa (ujian)"
    )
    parser.add_argument("--no-image", action="store_true", help="teks sahaja")
    parser.add_argument("--save-image", help="simpan gambar (ujian)")
    parser.add_argument(
        "--preview-hours",
        type=float,
        default=float(os.environ.get("NEWS_PREVIEW_HOURS") or 0),
        help="hantar poster semua news dalam N jam akan datang (tak ganggu amaran)",
    )
    parser.add_argument("--state-file", default=os.environ.get("NEWS_ALERT_STATE_FILE"))
    args = parser.parse_args(argv)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_ids = parse_chat_ids(
        os.environ.get("NEWS_ALERT_CHAT_ID", "")
    ) or parse_chat_ids(
        os.environ.get("TELEGRAM_MOTIVATION_CHAT_ID", ""),
        os.environ.get("TELEGRAM_MOTIVATION_CHAT_ID_2", ""),
    )
    if not args.dry_run and (not token or not chat_ids):
        print("Error: env tiada: TELEGRAM_BOT_TOKEN / channel", file=sys.stderr)
        return 2
    currencies = {
        c.strip().upper()
        for c in os.environ.get("NEWS_ALERT_CURRENCIES", "USD").split(",")
        if c.strip()
    }

    now = (args.now or dt.datetime.now(MYT)).astimezone(MYT)
    sent = load_sent(args.state_file)
    raw = econ_news.fetch_week(now, this_week_only=True)
    preview = args.preview_hours > 0
    if preview:
        groups = due_alerts(raw, now, currencies, set(), 0, args.preview_hours * 60)
    else:
        groups = due_alerts(raw, now, currencies, set(sent))
    if not groups:
        print("Tiada news dalam tempoh " + ("preview." if preview else "amaran."))
        return 0

    failed = 0
    for when, events in groups:
        msg = format_alert(when, events, now, preview)
        png = None if args.no_image else alert_image(when, events, now)
        if png and args.save_image:
            Path(args.save_image).write_bytes(png)
        if args.dry_run:
            print(msg + "\n")
            continue
        ok = False
        for chat_id in chat_ids:
            try:
                if png:
                    try:
                        send_photo(token, chat_id, png, msg)
                    except Exception as exc:  # noqa: BLE001
                        print(f"Amaran: gambar gagal ke {chat_id} ({exc}), hantar teks")
                        send_telegram(token, chat_id, msg)
                else:
                    send_telegram(token, chat_id, msg)
                ok = True
                print(f"Amaran dihantar ke {chat_id}: {[e['title'] for e in events]}")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"Error {chat_id}: {exc}", file=sys.stderr)
        if ok and not preview:
            sent.extend(event_key(e) for e in events)
    if args.state_file and not args.dry_run and not preview:
        Path(args.state_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.state_file).write_text(json.dumps(sent[-KEEP:], ensure_ascii=False))
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a") as f:
                f.write("changed=true\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
