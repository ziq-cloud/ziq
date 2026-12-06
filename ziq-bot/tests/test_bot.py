import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import bot  # noqa: E402
import market  # noqa: E402
import news  # noqa: E402

bot.BOTNAME = "ZIQAGENT"


def msg(text, reply_user=None):
    m = {"text": text, "chat": {"id": 1}, "message_id": 5}
    if reply_user:
        m["reply_to_message"] = {"from": {"username": reply_user}}
    return m


def test_commands():
    assert bot.parse(msg("/mapping")) == "mapping"
    assert bot.parse(msg("/direction@ZIQAGENT")) == "direction"
    assert bot.parse(msg("/zones@otherbot")) is None
    assert bot.parse(msg("/news")) == "news"
    assert bot.parse(msg("/start")) == "help"


def test_mentions():
    assert bot.parse(msg("@ZIQAGENT mapping gold")) == "mapping"
    assert bot.parse(msg("@ziqagent minta direvtion gold")) == "direction"
    assert bot.parse(msg("@ZIQAGENT support mana")) == "zones"
    assert bot.parse(msg("@ZIQAGENT ada news?")) == "news"
    assert bot.parse(msg("@ZIQAGENT hello")) == "help"
    assert bot.parse(msg("mapping gold")) is None
    assert bot.parse(msg("chart pls", reply_user="ZIQAGENT")) == "mapping"


def bars_from(points):
    return [{"t": f"2026-11-{i + 1:02d}", "o": o, "h": h, "l": l, "c": c} for i, (o, h, l, c) in enumerate(points)]


def test_zones_split_around_price():
    pts = []
    for i in range(40):
        base = 100 + (10 if (i // 5) % 2 else 0)
        pts.append((base, base + 3, base - 3, base + 1))
    bs = bars_from(pts)
    sup, res = market.zones(bs, 2, 40)
    price = bs[-1]["c"]
    assert all((z["lo"] + z["hi"]) / 2 < price for z in sup)
    assert all((z["lo"] + z["hi"]) / 2 >= price for z in res)
    assert all(z["hi"] >= z["lo"] for z in sup + res)


def test_market_open():
    assert market.market_open("2026-12-04 21:30")
    assert not market.market_open("2026-12-05 08:00")
    assert not market.market_open("2026-12-06")
    assert not market.market_open("2026-12-07 06:00")


def test_news_filter():
    rows = [
        {"title": "Non-Farm Employment Change", "country": "USD", "date": "2026-12-04T08:30:00-05:00",
         "impact": "High", "forecast": "90K", "previous": "165K"},
        {"title": "CPI", "country": "EUR", "date": "2026-12-04T05:00:00-05:00", "impact": "High"},
        {"title": "Old", "country": "USD", "date": "2026-12-01T08:30:00-05:00", "impact": "High"},
        {"title": "Low", "country": "USD", "date": "2026-12-04T10:00:00-05:00", "impact": "Low"},
    ]
    now = datetime(2026, 12, 4, 20, 0, tzinfo=market.MYT)
    out = news.upcoming(rows, now)
    assert [r["title"] for r in out] == ["Non-Farm Employment Change"]
    assert out[0]["dt"].hour == 21 and out[0]["dt"].minute == 30
    assert news.fmt_time(out[0]["dt"]) == "Jumaat 4/12 • 9:30 PM"


def test_status_has_no_secret():
    bot.TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef"
    txt = bot.status_text()
    assert "123456" in txt and "ABCDEF" not in txt


def test_clean_token_undoes_smart_dash():
    assert bot.clean_token(" 123:AB\u2014cd\n") == "123:AB--cd"
    assert bot.clean_token("'123:AB-cd'") == "123:AB-cd"


def test_find_tfs():
    assert bot.find_tfs("/mapping h4") == ["h4"]
    assert bot.find_tfs("@ZIQAGENT mapping m15 dan d1") == ["d1", "m15"]
    assert bot.find_tfs("/mapping") == []
