"""Senarai news high impact minggu ini untuk post Ahad (sumber: feed kalendar ForexFactory)."""

from __future__ import annotations

import datetime as dt
import json
import sys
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


def fetch_week(now: dt.datetime) -> list[dict]:
    """Ambil feed minggu ini + minggu depan. Pulangkan [] kalau gagal (post tetap dihantar)."""
    events: list[dict] = []
    for url in FEEDS:
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0 (telegram-bot)"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read())
            if isinstance(data, list):
                events.extend(e for e in data if isinstance(e, dict))
        except Exception as exc:  # noqa: BLE001
            print(f"Amaran: feed news gagal ({url}): {exc}", file=sys.stderr)
    return events


def select_events(events: list[dict], now: dt.datetime) -> list[dict]:
    end = now + dt.timedelta(days=7)
    out, seen = [], set()
    for e in events:
        if e.get("impact") != "High" or e.get("country") not in CURRENCIES:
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
                }
            )
    out.sort(key=lambda x: x["time"])
    return out[:MAX_EVENTS]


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
