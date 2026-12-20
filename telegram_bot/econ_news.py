"""Senarai news high impact minggu ini untuk post Ahad (sumber: feed kalendar ForexFactory)."""

from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.error
import urllib.request

FEEDS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://nfs.faireconomy.media/ff_calendar_nextweek.json",
]
CURRENCIES = {"USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "CNY"}
MAX_EVENTS = 12
MYT = dt.timezone(dt.timedelta(hours=8))
DAYS = ["Isn", "Sel", "Rab", "Kha", "Jum", "Sab", "Ahd"]
MONTHS = [
    "Jan",
    "Feb",
    "Mac",
    "Apr",
    "Mei",
    "Jun",
    "Jul",
    "Ogo",
    "Sep",
    "Okt",
    "Nov",
    "Dis",
]


def fetch_week(now: dt.datetime, this_week_only: bool = False) -> list[dict]:
    """Ambil feed minggu ini + minggu depan. Pulangkan [] kalau gagal (post tetap dihantar)."""
    events: list[dict] = []
    for url in FEEDS[:1] if this_week_only else FEEDS:
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0 (telegram-bot)"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
            if isinstance(data, list):
                events.extend(e for e in data if isinstance(e, dict))
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and "nextweek" in url:
                print(
                    "Info: feed minggu depan belum diterbitkan (404)", file=sys.stderr
                )
            else:
                print(f"Amaran: feed news gagal ({url}): {exc}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f"Amaran: feed news gagal ({url}): {exc}", file=sys.stderr)
    return events


def select_events(
    events: list[dict],
    now: dt.datetime,
    end: dt.datetime | None = None,
    currencies: set[str] | None = None,
    limit: int = MAX_EVENTS,
) -> list[dict]:
    end = end or now + dt.timedelta(days=7)
    currencies = currencies or CURRENCIES
    out, seen = [], set()
    for e in events:
        if e.get("impact") != "High" or e.get("country") not in currencies:
            continue
        try:
            when = dt.datetime.fromisoformat(e["date"]).astimezone(MYT)
        except (KeyError, TypeError, ValueError):
            continue
        key = (when, e.get("country"), e.get("title"))
        if now <= when < end and key not in seen:
            seen.add(key)
            out.append(
                {
                    "time": when,
                    "country": e["country"],
                    "title": str(e.get("title", "")),
                    "forecast": str(e.get("forecast") or ""),
                    "previous": str(e.get("previous") or ""),
                }
            )
    out.sort(key=lambda x: x["time"])
    return out[:limit]


def _fmt(when: dt.datetime) -> str:
    hour = when.hour % 12 or 12
    ampm = "AM" if when.hour < 12 else "PM"
    return f"{DAYS[when.weekday()]} {when.day} {MONTHS[when.month - 1]}, {hour}:{when.minute:02d} {ampm}"


def format_block(events: list[dict]) -> str:
    if not events:
        return ""
    lines = [f"• {_fmt(e['time'])} | {e['country']} {e['title']}" for e in events]
    return (
        "📅 High impact news minggu ni (waktu Malaysia):\n"
        + "\n".join(lines)
        + "\n\nMasa boleh berubah, semak semula economic calendar sebelum trade."
    )
