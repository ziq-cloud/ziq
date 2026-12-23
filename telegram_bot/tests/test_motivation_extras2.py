import datetime as dt
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_motivation as dm
import gold_recap
import news_alert
import telegram_send
import weekly_tip

MYT = dt.timezone(dt.timedelta(hours=8))


class _Resp:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


# ---------- telegram_send: message id + pin ----------


def test_send_message_returns_id_and_pin_calls():
    calls = []

    def fake(req, timeout):
        calls.append((req.full_url.rsplit("/", 1)[1], json.loads(req.data)))
        return _Resp({"ok": True, "result": {"message_id": 77}})

    with mock.patch.object(telegram_send.urllib.request, "urlopen", fake):
        assert telegram_send.send_message("T", "@c", "hi") == 77
        telegram_send.pin_message("T", "@c", 77)
        telegram_send.unpin_message("T", "@c", 70)
    assert [c[0] for c in calls] == [
        "sendMessage",
        "pinChatMessage",
        "unpinChatMessage",
    ]
    assert calls[1][1] == {
        "chat_id": "@c",
        "message_id": 77,
        "disable_notification": True,
    }


# ---------- gold recap ----------

TD = {
    "status": "ok",
    "values": [
        {
            "datetime": "2026-12-14",
            "open": "3733.23",
            "high": "3747.74",
            "low": "3613.89",
            "close": "3657.02",
        },
        {
            "datetime": "2026-12-07",
            "open": "3794.21",
            "high": "3854.64",
            "low": "3641.45",
            "close": "3730.74",
        },
    ],
}


def test_gold_recap_block():
    block = gold_recap.format_block(TD["values"])
    assert "XAUUSD" in block and "14 Dis" in block
    assert "Close 3,657.02" in block
    assert "-73.72" in block and "-1.98%" in block
    assert "Range 133.85" in block


def test_gold_recap_fetch_error_and_bad_data():
    with mock.patch.object(
        gold_recap.urllib.request, "urlopen", side_effect=OSError("x")
    ):
        assert gold_recap.fetch_weekly("k") == []
    with mock.patch.object(
        gold_recap.urllib.request,
        "urlopen",
        lambda r, timeout: _Resp({"status": "error"}),
    ):
        assert gold_recap.fetch_weekly("k") == []
    assert gold_recap.format_block([]) == ""
    assert gold_recap.format_block(TD["values"][:1]) == ""


# ---------- weekly tip ----------


def test_tip_rotates_weekly():
    wed = dt.date(2026, 12, 23)
    assert wed.weekday() == 2
    assert weekly_tip.pick_topic(wed) != weekly_tip.pick_topic(
        wed + dt.timedelta(weeks=1)
    )
    assert len(weekly_tip.FALLBACK) == len(set(weekly_tip.FALLBACK)) >= 8
    assert weekly_tip.pick_fallback(wed) in weekly_tip.FALLBACK


# ---------- news alert ----------

FF = [
    {
        "title": "CPI m/m",
        "country": "USD",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "High",
        "forecast": "0.3%",
        "previous": "0.2%",
    },
    {
        "title": "Core CPI m/m",
        "country": "USD",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "High",
        "forecast": "0.2%",
        "previous": "0.3%",
    },
    {
        "title": "German Ifo",
        "country": "EUR",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "High",
    },
    {
        "title": "Retail Sales",
        "country": "USD",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "Medium",
    },
    {
        "title": "FOMC",
        "country": "USD",
        "date": "2026-12-23T14:00:00-05:00",
        "impact": "High",
    },
]
NEWS_TIME = dt.datetime(2026, 12, 22, 21, 30, tzinfo=MYT)


def test_due_alerts_window_and_grouping():
    groups = news_alert.due_alerts(
        FF, NEWS_TIME - dt.timedelta(minutes=29), {"USD"}, set()
    )
    assert len(groups) == 1
    when, events = groups[0]
    assert when == NEWS_TIME
    assert [e["title"] for e in events] == ["CPI m/m", "Core CPI m/m"]
    # terlalu awal / terlalu lewat
    assert (
        news_alert.due_alerts(FF, NEWS_TIME - dt.timedelta(minutes=45), {"USD"}, set())
        == []
    )
    assert (
        news_alert.due_alerts(FF, NEWS_TIME - dt.timedelta(minutes=5), {"USD"}, set())
        == []
    )
    # dah dihantar
    sent = {news_alert.event_key(e) for e in events}
    assert (
        news_alert.due_alerts(FF, NEWS_TIME - dt.timedelta(minutes=29), {"USD"}, sent)
        == []
    )


def test_alert_message():
    _, events = news_alert.due_alerts(
        FF, NEWS_TIME - dt.timedelta(minutes=29), {"USD"}, set()
    )[0]
    msg = news_alert.format_alert(
        NEWS_TIME, events, NEWS_TIME - dt.timedelta(minutes=29)
    )
    assert "29 minit lagi" in msg
    assert "9:30 PM" in msg
    assert "USD CPI m/m" in msg and "Forecast 0.3%" in msg and "Previous 0.2%" in msg


def test_news_alert_main_sends_once(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa,@bbb")
    state = tmp_path / "sent.json"
    sent = []
    now = (NEWS_TIME - dt.timedelta(minutes=29)).isoformat()
    with (
        mock.patch.object(news_alert.econ_news, "fetch_week", lambda n, **k: FF),
        mock.patch.object(news_alert, "send_telegram", lambda t, c, m: sent.append(c)),
    ):
        args = ["--now", now, "--state-file", str(state), "--no-image"]
        assert news_alert.main(args) == 0
        assert news_alert.main(args) == 0  # kali kedua tiada hantar
    assert sent == ["@aaa", "@bbb"]


def test_news_alert_sends_photo_with_caption(monkeypatch, tmp_path):
    pytest.importorskip("PIL")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    photos = []
    now = (NEWS_TIME - dt.timedelta(minutes=29)).isoformat()
    with (
        mock.patch.object(news_alert.econ_news, "fetch_week", lambda n, **k: FF),
        mock.patch.object(
            news_alert,
            "send_photo",
            lambda t, c, png, cap: photos.append((c, png, cap)),
        ),
        mock.patch.object(news_alert, "send_telegram", lambda *a: pytest.fail("teks")),
    ):
        assert news_alert.main(["--now", now, "--state-file", str(tmp_path / "s")]) == 0
    ((chat, png, cap),) = photos
    assert chat == "@aaa" and png.startswith(b"\x89PNG")
    assert "News Alert" in cap and "USD CPI m/m" in cap


def test_news_alert_photo_failure_falls_back_to_text(monkeypatch, tmp_path):
    pytest.importorskip("PIL")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    texts = []

    def boom(*a):
        raise RuntimeError("photo down")

    now = (NEWS_TIME - dt.timedelta(minutes=29)).isoformat()
    with (
        mock.patch.object(news_alert.econ_news, "fetch_week", lambda n, **k: FF),
        mock.patch.object(news_alert, "send_photo", boom),
        mock.patch.object(news_alert, "send_telegram", lambda t, c, m: texts.append(c)),
    ):
        assert news_alert.main(["--now", now, "--state-file", str(tmp_path / "s")]) == 0
    assert texts == ["@aaa"]


# ---------- daily_motivation integration ----------


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("TWELVEDATA_API_KEY", "k")


def _patches(log, next_id=None):
    next_id = next_id or [100]

    def fake_msg(t, c, text):
        next_id[0] += 1
        log.append(("msg", c, text, next_id[0]))
        return next_id[0]

    return [
        mock.patch.object(
            dm, "send_telegram", lambda t, c, text: log.append(("text", c, text))
        ),
        mock.patch.object(dm, "send_message", fake_msg),
        mock.patch.object(
            dm, "send_photo", lambda t, c, p, cap: log.append(("photo", c, cap))
        ),
        mock.patch.object(
            dm, "send_poll", lambda t, c, q, o: log.append(("poll", c, q))
        ),
        mock.patch.object(dm, "pin_message", lambda t, c, i: log.append(("pin", c, i))),
        mock.patch.object(
            dm, "unpin_message", lambda t, c, i: log.append(("unpin", c, i))
        ),
        mock.patch.object(dm.econ_news, "fetch_week", lambda now: []),
        mock.patch.object(dm.gold_recap, "fetch_weekly", lambda key: TD["values"]),
    ]


_IDS = [100]


def _run(args, log):
    ps = _patches(log, _IDS)
    for p in ps:
        p.start()
    try:
        return dm.main(args)
    finally:
        for p in ps:
            p.stop()


def test_saturday_includes_gold_recap(env):
    log = []
    assert _run(["--date", "2026-12-19"], log) == 0
    assert log[0][0] == "text" and "XAUUSD" in log[0][2]
    assert log[1][0] == "poll"


def test_wednesday_sends_tip_text(env):
    log = []
    assert _run(["--date", "2026-12-23"], log) == 0
    assert log[0][0] == "text"
    assert log[0][2].startswith(weekly_tip.HEADER)


def test_sunday_pins_and_unpins_previous(env, tmp_path):
    hist = str(tmp_path / "state" / "history.json")
    log = []
    assert _run(["--date", "2026-12-20", "--history-file", hist], log) == 0
    first_id = log[0][3]
    assert ("pin", "@aaa", first_id) in [x[:3] for x in log]
    log2 = []
    assert _run(["--date", "2026-12-27", "--history-file", hist], log2) == 0
    kinds = [x[0] for x in log2]
    assert kinds == ["msg", "pin", "unpin"]
    assert log2[2][2] == first_id


def test_pin_failure_does_not_fail_post(env, tmp_path):
    log = []
    ps = _patches(log)
    for p in ps:
        p.start()

    def bad_pin(*a):
        raise RuntimeError("not enough rights")

    try:
        with mock.patch.object(dm, "pin_message", bad_pin):
            assert (
                dm.main(
                    ["--date", "2026-12-20", "--history-file", str(tmp_path / "h.json")]
                )
                == 0
            )
    finally:
        for p in ps:
            p.stop()
    assert log[0][0] == "msg"


def test_fetch_week_only_this_week_and_quiet_404(capsys):
    import urllib.error

    urls = []

    def fake(req, timeout):
        urls.append(req.full_url)
        if "nextweek" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return _Resp(FF)

    with mock.patch.object(news_alert.econ_news.urllib.request, "urlopen", fake):
        assert len(
            news_alert.econ_news.fetch_week(NEWS_TIME, this_week_only=True)
        ) == len(FF)
        assert len(urls) == 1
        assert len(news_alert.econ_news.fetch_week(NEWS_TIME)) == len(FF)
    err = capsys.readouterr().err
    assert "Amaran" not in err and "belum diterbitkan" in err


def test_news_poster_classify_and_scenarios():
    import news_poster

    assert news_poster.classify("Core PCE Price Index m/m")[:2] == ("PCE", "INFLATION")
    assert news_poster.classify("Unemployment Claims")[2] is True
    assert news_poster.classify("Some New Index m/m")[0] == "SOME NEW INDEX"
    ev = [
        {"country": "USD", "title": "Core PCE Price Index m/m"},
        {"country": "USD", "title": "Final GDP q/q"},
    ]
    assert news_poster.headline(ev) == ("US", "PCE", "INFLATION & GDP WATCH", False)
    green, red, _ = news_poster.scenarios("USD", "PCE", False, True)
    assert green[0] == "PCE LOWER" and green[3] == "BUY"
    assert red[0] == "PCE HIGHER" and red[3] == "SELL"
    # claims: nilai tinggi = USD lemah = emas BUY
    green, red, _ = news_poster.scenarios("USD", "JOBLESS CLAIMS", True, True)
    assert green[0] == "ABOVE FORECAST" and green[3] == "BUY"
    assert news_poster.scenarios("EUR", "SPEECH", False, False)[0][0] == "DOVISH TONE"


@pytest.mark.parametrize("n", [1, 2, 4, 6])
def test_news_poster_renders_any_count(n):
    pytest.importorskip("PIL")
    import news_poster

    events = [
        {
            "country": "USD",
            "title": f"Event {i} m/m",
            "forecast": "0.1%",
            "previous": "0.2%",
        }
        for i in range(n)
    ]
    events[0]["forecast"] = ""
    png = news_poster.render(
        dt.datetime(2027, 1, 8, 21, 30, tzinfo=news_alert.MYT), 20, events
    )
    assert png.startswith(b"\x89PNG") and len(png) > 50_000


def test_lead_text():
    assert news_alert.lead_text(20) == "20 minit lagi"
    assert news_alert.lead_text(70) == "1 jam 10 minit lagi"
    assert news_alert.lead_text(120) == "2 jam lagi"


def test_preview_sends_early_and_does_not_block_alert(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    state = tmp_path / "sent.json"
    msgs = []
    early = (NEWS_TIME - dt.timedelta(minutes=70)).isoformat()
    late = (NEWS_TIME - dt.timedelta(minutes=29)).isoformat()
    with (
        mock.patch.object(news_alert.econ_news, "fetch_week", lambda n, **k: FF),
        mock.patch.object(news_alert, "send_telegram", lambda t, c, m: msgs.append(m)),
    ):
        base = ["--state-file", str(state), "--no-image"]
        assert news_alert.main(["--now", early, *base]) == 0
        assert msgs == []  # luar tempoh amaran biasa
        assert news_alert.main(["--now", early, "--preview-hours", "7", *base]) == 0
        assert "Preview News: 1 jam 10 minit lagi" in msgs[0]
        assert not state.exists()  # preview tak simpan state
        assert news_alert.main(["--now", late, *base]) == 0
    assert "News Alert: 29 minit lagi" in msgs[1]
