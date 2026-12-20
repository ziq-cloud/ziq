"""Rumusan XAUUSD mingguan (Twelve Data, candle 1week) untuk post Sabtu. Fakta sahaja, tiada signal."""

from __future__ import annotations

import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

URL = "https://api.twelvedata.com/time_series"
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


def fetch_weekly(api_key: str) -> list[dict]:
    """Pulangkan candle mingguan terbaru dahulu. [] kalau gagal (post tetap dihantar)."""
    params = {
        "symbol": "XAU/USD",
        "interval": "1week",
        "outputsize": 2,
        "timezone": "UTC",
    }
    if api_key:
        params["apikey"] = api_key
    try:
        with urllib.request.urlopen(
            f"{URL}?{urllib.parse.urlencode(params)}", timeout=20
        ) as resp:
            data = json.loads(resp.read())
    except Exception as exc:  # noqa: BLE001
        print(f"Amaran: data gold gagal: {exc}", file=sys.stderr)
        return []
    if not isinstance(data, dict) or data.get("status") != "ok":
        print(f"Amaran: data gold tak sah: {str(data)[:200]}", file=sys.stderr)
        return []
    values = data.get("values")
    return values if isinstance(values, list) else []


def _num(x: float) -> str:
    return f"{x:,.2f}"


def format_block(values: list[dict]) -> str:
    if len(values) < 2:
        return ""
    try:
        cur, prev = values[0], values[1]
        o, h, lo, c = (float(cur[k]) for k in ("open", "high", "low", "close"))
        prev_close = float(prev["close"])
        week = dt.date.fromisoformat(cur["datetime"][:10])
    except (KeyError, TypeError, ValueError):
        return ""
    change = c - prev_close
    pct = change / prev_close * 100 if prev_close else 0.0
    arrow = "🟢" if change >= 0 else "🔴"
    return (
        f"📊 XAUUSD minggu ni (minggu {week.day} {MONTHS[week.month - 1]}):\n"
        f"Open {_num(o)} | High {_num(h)}\n"
        f"Low {_num(lo)} | Close {_num(c)}\n"
        f"Perubahan {change:+,.2f} ({pct:+.2f}%) {arrow} | Range {_num(h - lo)}\n"
        "Data untuk rujukan sahaja, bukan signal."
    )
