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


ROWS = [
    {"title": "FOMC Statement", "country": "USD", "date": "2026-12-09T14:00:00-05:00", "impact": "High",
     "forecast": "", "previous": ""},
    {"title": "Federal Funds Rate", "country": "USD", "date": "2026-12-09T14:00:00-05:00", "impact": "High",
     "forecast": "4.25%", "previous": "4.00%"},
    {"title": "CPI m/m", "country": "USD", "date": "2026-12-10T08:30:00-05:00", "impact": "High",
     "forecast": "0.0%", "previous": "0.4%"},
    {"title": "Unemployment Claims", "country": "USD", "date": "2026-12-10T08:30:00-05:00", "impact": "High",
     "forecast": "230K", "previous": "220K"},
]


def test_num():
    assert news.num("90K") == 90000 and news.num("-0.1%") == -0.1 and news.num("—") is None and news.num("") is None


def test_next_release_and_expectation():
    now = datetime(2026, 12, 7, 8, 0, tzinfo=market.MYT)
    evs = news.next_release(ROWS, now)
    assert {e["title"] for e in evs} == {"FOMC Statement", "Federal Funds Rate"}
    assert evs[0]["dt"].hour == 3  # Thu 10 Dec 03:00 MYT
    cpi = news.next_release(ROWS, now, ["cpi"])
    assert [e["title"] for e in cpi] == ["CPI m/m"] and news.expectation(cpi[0]) == -1
    claims = [e for e in news.upcoming(ROWS, now, 50) if "Claims" in e["title"]][0]
    assert news.expectation(claims) == -1  # more claims = weaker USD
    assert news.next_release(ROWS, now, ["gdp"]) == []


def test_prediction_text():
    import replies
    z = lambda lo, hi: {"lo": lo, "hi": hi, "touches": 1}
    st = {"atr": 20, "trend": "bullish", "structure": "x"}
    s = {"price": 3800, "main": "BULLISH", "intra": "BULLISH", "states": {"h1": st},
         "h1_res": [z(3836, 3842)], "h1_sup": [z(3774, 3781)],
         "zones": {"h4": ([z(3755, 3760)], [z(3859, 3873)])}, "d1_res": [z(3969, 3983)], "d1_sup": [z(3726, 3738)]}
    now = datetime(2026, 12, 7, 8, 0, tzinfo=market.MYT)
    txt = replies.prediction_text(s, news.next_release(ROWS, now, ["cpi"]))
    assert "CPI m/m" in txt and "3836" in txt and "3781" in txt and "Bukan nasihat" in txt
    assert "lebih lemah" in txt
    assert "Tiada news" in replies.prediction_text(s, [])


def test_fxmacrodata_rows():
    payload = {"data": [
        {"name": "Inflation (CPI)", "announcement_datetime_utc": "2026-12-10T13:30:00+00:00", "market_tier": 1},
        {"name": "Trade Balance", "announcement_datetime_utc": "2026-12-08T13:30:00+00:00", "market_tier": 2},
        {"event_type": "treasury_auction", "announcement_datetime_utc": "2026-12-08T18:00:00+00:00"},
    ]}
    rows = news._from_fxmacrodata(payload)
    assert len(rows) == 2
    now = datetime(2026, 12, 7, 8, 0, tzinfo=market.MYT)
    up = news.upcoming(rows, now)
    assert [r["title"] for r in up] == ["Inflation (CPI)"] and up[0]["dt"].hour == 21
    assert news.next_release(rows, now, ["cpi"])[0]["forecast"] == "—"


def test_scenario_chart_renders():
    import chart
    import replies
    z = lambda lo, hi: {"lo": lo, "hi": hi, "touches": 1}
    st = {"atr": 20}
    s = {"price": 3800, "states": {"h1": st}, "h1_res": [z(3836, 3842)], "h1_sup": [z(3774, 3781)],
         "zones": {"h4": ([z(3755, 3760)], [z(3859, 3873)])}, "d1_res": [z(3969, 3983)], "d1_sup": [z(3726, 3738)]}
    up, dn, sup_z, res_z = replies.scenario_levels(s)
    assert up[0] == 3836 and dn[0] == 3781 and len(sup_z) == 2 and len(res_z) == 2
    bars = [{"t": f"2026-12-04 {h:02d}:00", "o": 3790, "h": 3805, "l": 3785, "c": 3800} for h in range(20)]
    png = chart.render_scenario(bars, sup_z, res_z, up, dn, "CPI • Khamis 10/12", "test")
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------- new commands

import content  # noqa: E402

OUTLOOK = """📊 ZIQFX | XAUUSD MARKET OUTLOOK
🔴 ZONE 1 — RESISTANCE 3693–3698

📉 SELL confirmation:
• Tunggu rejection.

🎯 Target: 3688 → 3683 → 3675

━━━━━━━━━━━━━━━━━━

🟢 ZONE 3 — SUPPORT 3688–3683

📈 BUY confirmation:
• Reclaim.

🎯 Target: 3698 → 3706 → 3716

🔻 SELL continuation:
• M15 close di bawah 3683.

🎯 Target: 3675 → 3671 → 3662

━━━━━━━━━━━━━━━━━━

🎯 MAIN MARKET SCENARIO
Target: 1 → 2
"""


def bar(t, o, h, l, c):
    return {"t": t, "o": o, "h": h, "l": l, "c": c}


def test_new_command_aliases():
    for text, cmd in [("/price", "price"), ("/harga", "price"), ("/outlook", "outlook"),
                      ("/session", "session"), ("/sesi", "session"), ("/lot 1000 1 5", "lot")]:
        assert bot.parse(msg(text)) == cmd
    assert bot.parse(msg("@ZIQAGENT harga gold berapa")) == "price"


def test_outlook_zones_parse():
    zs = content.outlook_zones(OUTLOOK)
    assert [(z["num"], z["kind"], z["lo"], z["hi"]) for z in zs] == [(1, "RESISTANCE", 3693, 3698), (3, "SUPPORT", 3683, 3688)]
    assert zs[1]["blocks"] == [("BUY confirmation", "3698 → 3706 → 3716"), ("SELL continuation", "3675 → 3671 → 3662")]


def test_new_touches_first_touch_only_and_stateless():
    zs = content.outlook_zones(OUTLOOK)
    day = "2026-12-18"
    m5 = [bar("2026-12-18 07:00", 3680, 3681, 3679, 3680), bar("2026-12-18 07:05", 3680, 3684, 3680, 3684)]
    sent = set()
    hits = content.new_touches(m5, zs, day, sent)
    assert [z["num"] for z in hits] == [3]
    # restart (empty state): the next bar inside the same zone is not a first touch
    m5.append(bar("2026-12-18 07:10", 3684, 3686, 3683, 3685))
    assert content.new_touches(m5, zs, day, set()) == []
    # price already in a zone on the day's first bar is not alerted
    assert content.new_touches([bar("2026-12-18 07:00", 3695, 3696, 3694, 3695)], zs, day, set()) == []
    assert "ZONE 3" in content.alert_text(hits[0], 3684.0) and "NO ENTRY" in content.alert_text(hits[0], 3684.0)


def test_lot_reply():
    r = content.lot_reply("/lot 1000 1 5")
    assert "0.02 lot" in r and "$10.00" in r
    r = content.lot_reply("/lot 10000 2% 10")
    assert "0.20 lot" in r
    assert "kurang dari 0.01" in content.lot_reply("/lot 100 1 20")
    assert "Format" in content.lot_reply("/lot")
    assert "Format" in content.lot_reply("/lot abc 1 5")
    assert "Format" in content.lot_reply("/lot 1000 1 0")


def test_trading_days_and_latest_posts():
    now = datetime(2026, 12, 19, 10, 0, tzinfo=market.MYT)  # Saturday
    assert content.trading_days(now, 2) == ["2026-12-18", "2026-12-17"]
    early = datetime(2026, 12, 22, 5, 0, tzinfo=market.MYT)  # Tue 05:00 -> Monday still current
    assert content.trading_days(early, 1) == ["2026-12-21"]
    files = {"outlooks/2026-12-18.md": "OUT18", "updates/2026-12-18-london.md": "LDN18"}
    get = files.get
    assert "OUT18" in content.outlook_reply(now, get) and "Outlook terkini" not in content.outlook_reply(now, get)
    mon = datetime(2026, 12, 21, 9, 0, tzinfo=market.MYT)
    assert "Outlook terkini (2026-12-18)" in content.outlook_reply(mon, get)
    assert content.session_reply(now, get).startswith("LDN18")
    assert "belum tersedia" in content.session_reply(now, {}.get)


def test_price_text():
    m5 = [bar("2026-12-18 06:55", 1, 1, 1, 1), bar("2026-12-18 07:00", 3690, 3700, 3685, 3695),
          bar("2026-12-18 07:05", 3695, 3696, 3680, 3682.5)]
    t = content.price_text(m5)
    assert "3682.50" in t and "turun 7.50" in t and "3700.00" in t and "3680.00" in t


def test_chatid_answers_in_any_chat(monkeypatch):
    sent = []
    monkeypatch.setattr(bot, "send_text", lambda chat, text, reply_to=None: sent.append((chat, text)))
    monkeypatch.setattr(bot, "ALLOWED", {"-100111"})
    bot.handle_update({"message": {"text": "/chatid@ZIQAGENT", "chat": {"id": -100222, "title": "CLUBHOUSE"}, "message_id": 1}})
    assert sent and "-100222" in sent[0][1] and "belum aktif" in sent[0][1]
    sent.clear()
    bot.handle_update({"message": {"text": "/price", "chat": {"id": -100222}, "message_id": 2}})
    assert sent == []


# ---------------------------------------------------------------- news countdown alerts

def test_due_alerts_30_then_5_minutes():
    from datetime import timedelta
    t = datetime(2026, 12, 10, 21, 30, tzinfo=market.MYT)  # CPI + Claims, 8:30 ET
    sent = set()
    assert news.due_alerts(ROWS, t - timedelta(minutes=31), sent) == []
    due = news.due_alerts(ROWS, t - timedelta(minutes=30), sent)
    assert len(due) == 1 and due[0]["lead"] == 30 and due[0]["mins"] == 30
    assert {e["title"] for e in due[0]["events"]} == {"CPI m/m", "Unemployment Claims"}
    sent.update(due[0]["keys"])
    assert news.due_alerts(ROWS, t - timedelta(minutes=20), sent) == []  # no repeat
    due = news.due_alerts(ROWS, t - timedelta(minutes=5), sent)
    assert [d["lead"] for d in due] == [5]
    sent.update(due[0]["keys"])
    assert news.due_alerts(ROWS, t - timedelta(minutes=2), sent) == []
    assert news.due_alerts(ROWS, t, sent) == []  # released: nothing


def test_due_alerts_late_start_sends_only_nearest():
    from datetime import timedelta
    t = datetime(2026, 12, 10, 21, 30, tzinfo=market.MYT)
    sent = set()
    due = news.due_alerts(ROWS, t - timedelta(minutes=4), sent)  # bot woke up late
    assert [d["lead"] for d in due] == [5] and due[0]["mins"] == 4
    sent.update(due[0]["keys"])
    assert news.due_alerts(ROWS, t - timedelta(minutes=3), sent) == []


def test_news_alert_text():
    now = datetime(2026, 12, 10, 21, 0, tzinfo=market.MYT)
    due = news.due_alerts(ROWS, now, set())[0]
    zones = [{"num": 1, "kind": "RESISTANCE", "lo": 2660, "hi": 2665, "rng": "2660–2665", "blocks": []},
             {"num": 2, "kind": "SUPPORT", "lo": 2630, "hi": 2635, "rng": "2630–2635", "blocks": []},
             {"num": 3, "kind": "SUPPORT", "lo": 2600, "hi": 2605, "rng": "2600–2605", "blocks": []}]
    txt = news.news_alert_text(due, price=2648.5, zones=zones)
    assert "30 MINIT LAGI" in txt and "9:30 PM" in txt
    assert "CPI m/m" in txt and "Forecast 0.0%" in txt and "Previous 0.4%" in txt
    assert "2660–2665" in txt and "2630–2635" in txt and "2600–2605" not in txt  # nearest each side
    assert "2648.50" in txt and "Bukan nasihat kewangan" in txt
    bare = news.news_alert_text(news.due_alerts(ROWS, now.replace(minute=26), set())[0])
    assert "4 MINIT LAGI" in bare and "Harga sekarang" not in bare


def test_news_alert_check_posts_once(monkeypatch):
    sent = []
    monkeypatch.setattr(news, "_load", lambda: ROWS)
    monkeypatch.setattr(bot, "_zones_and_price", lambda now: ((), None))
    monkeypatch.setattr(bot, "send_text", lambda chat, text, reply_to=None: sent.append(text))
    monkeypatch.setattr(bot, "_news_sent", set())
    now = datetime(2026, 12, 10, 21, 0, tzinfo=market.MYT)
    assert bot.news_alert_check(now) == 1 and "30 MINIT LAGI" in sent[0]
    assert bot.news_alert_check(now.replace(minute=10)) == 0
    assert bot.news_alert_check(now.replace(minute=25)) == 1 and "5 MINIT LAGI" in sent[1]
