import datetime as dt
import io
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_motivation as dm
import econ_news
import quote_image
import special_days
import telegram_send
import weekend_posts as wp

MYT = dt.timezone(dt.timedelta(hours=8))


# ---------- special days ----------


def test_fixed_special_days_every_year():
    assert special_days.lookup(dt.date(2027, 1, 1))["key"] == "new_year"
    assert special_days.lookup(dt.date(2030, 12, 25))["key"] == "christmas"
    assert special_days.lookup(dt.date(2027, 3, 3)) is None


def test_table_special_days_and_market_note():
    hari_raya = special_days.lookup(dt.date(2027, 3, 10))
    assert hari_raya["key"] == "aidilfitri"
    assert special_days.lookup(dt.date(2027, 2, 9))["key"] == "ramadan"
    xmas = special_days.lookup(dt.date(2026, 12, 25))
    assert "tutup" in xmas["note"].lower()


def test_every_special_day_has_fallback():
    keys = {d["key"] for d in special_days.all_entries()}
    assert keys <= set(special_days.FALLBACK)
    for text in special_days.FALLBACK.values():
        assert "*" not in text and len(text) < 1500


# ---------- economic news ----------

FF_SAMPLE = [
    {
        "title": "CPI m/m",
        "country": "USD",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "High",
    },
    {
        "title": "FOMC Statement",
        "country": "USD",
        "date": "2026-12-23T14:00:00-05:00",
        "impact": "High",
    },
    {
        "title": "Retail Sales",
        "country": "USD",
        "date": "2026-12-22T08:30:00-05:00",
        "impact": "Medium",
    },
    {
        "title": "Bank Holiday",
        "country": "AUD",
        "date": "2026-12-25T00:00:00-05:00",
        "impact": "Holiday",
    },
    {
        "title": "BOE Rate",
        "country": "GBP",
        "date": "2026-12-24T07:00:00-05:00",
        "impact": "High",
    },
    {
        "title": "Old",
        "country": "USD",
        "date": "2026-12-18T08:30:00-05:00",
        "impact": "High",
    },
]


def test_select_high_impact_upcoming_in_myt():
    now = dt.datetime(2026, 12, 20, 7, 30, tzinfo=MYT)
    events = econ_news.select_events(FF_SAMPLE, now)
    assert [e["title"] for e in events] == ["CPI m/m", "FOMC Statement", "BOE Rate"]
    assert events[0]["time"] == dt.datetime(2026, 12, 22, 21, 30, tzinfo=MYT)


def test_format_news_block():
    now = dt.datetime(2026, 12, 20, 7, 30, tzinfo=MYT)
    block = econ_news.format_block(econ_news.select_events(FF_SAMPLE, now))
    assert "waktu Malaysia" in block
    assert "Sel 22 Dis, 9:30 PM | USD CPI m/m" in block
    assert econ_news.format_block([]) == ""


def test_fetch_returns_empty_on_error():
    with mock.patch.object(
        econ_news.urllib.request, "urlopen", side_effect=OSError("x")
    ):
        assert econ_news.fetch_week(dt.datetime(2026, 12, 20, tzinfo=MYT)) == []


# ---------- image ----------


def test_render_quote_image_png_square():
    png = quote_image.render(
        "Market tak bayar orang yang sibuk 💪, ia bayar orang yang sabar.",
        dt.date(2026, 12, 21),
    )
    from PIL import Image

    img = Image.open(io.BytesIO(png))
    assert img.format == "PNG" and img.size == (1080, 1080)


def test_strip_emoji():
    assert quote_image.strip_emoji("Sabar 💪🔥 ya") == "Sabar ya"


# ---------- telegram send ----------


class _Resp:
    def __init__(self, body=b'{"ok": true}'):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def test_send_photo_multipart():
    captured = {}

    def fake(req, timeout):
        captured["url"] = req.full_url
        captured["data"] = req.data
        captured["ctype"] = req.headers["Content-type"]
        return _Resp()

    with mock.patch.object(telegram_send.urllib.request, "urlopen", fake):
        telegram_send.send_photo("T", "@c", b"PNGDATA", "cap")
    assert captured["url"].endswith("/botT/sendPhoto")
    assert b"PNGDATA" in captured["data"] and b"cap" in captured["data"]
    assert captured["ctype"].startswith("multipart/form-data; boundary=")


def test_send_poll_payload():
    captured = {}

    def fake(req, timeout):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data)
        return _Resp()

    with mock.patch.object(telegram_send.urllib.request, "urlopen", fake):
        telegram_send.send_poll("T", "@c", "Q?", ["a", "b"])
    assert captured["url"].endswith("/sendPoll")
    assert captured["body"]["options"] == ["a", "b"]
    assert captured["body"]["is_anonymous"] is True


def test_send_raises_on_not_ok():
    with (
        mock.patch.object(
            telegram_send.urllib.request,
            "urlopen",
            lambda r, timeout: _Resp(b'{"ok": false, "description": "bad"}'),
        ),
        pytest.raises(RuntimeError, match="bad"),
    ):
        telegram_send.send_poll("T", "1", "q", ["a", "b"])


# ---------- polls ----------


def test_weekly_poll_rotates_and_valid():
    assert len(wp.POLLS) >= 4
    for q, opts in wp.POLLS:
        assert len(q) <= 300 and 2 <= len(opts) <= 10
    sat = dt.date(2026, 12, 19)
    assert wp.pick_poll(sat) != wp.pick_poll(sat + dt.timedelta(weeks=1))


# ---------- history ----------


def test_history_roundtrip_and_cap(tmp_path):
    f = tmp_path / "h.json"
    assert dm.load_history(f) == []
    for i in range(70):
        dm.add_history(f, f"ayat {i}")
    hist = dm.load_history(f)
    assert len(hist) == dm.HISTORY_KEEP and hist[-1] == "ayat 69"


def test_corrupt_history_ignored(tmp_path):
    f = tmp_path / "h.json"
    f.write_text("{bad")
    assert dm.load_history(f) == []


# ---------- main flows ----------


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa,@bbb")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def _patch_all(log):
    return (
        mock.patch.object(
            dm, "send_telegram", lambda t, c, text: log.append(("text", c, text))
        ),
        mock.patch.object(
            dm, "send_photo", lambda t, c, png, cap: log.append(("photo", c, cap))
        ),
        mock.patch.object(
            dm, "send_poll", lambda t, c, q, o: log.append(("poll", c, q))
        ),
        mock.patch.object(dm.econ_news, "fetch_week", lambda now: FF_SAMPLE),
    )


def test_weekday_sends_photo_with_caption(env, tmp_path):
    log = []
    p = _patch_all(log)
    with p[0], p[1], p[2], p[3]:
        assert (
            dm.main(
                ["--date", "2026-12-21", "--history-file", str(tmp_path / "h.json")]
            )
            == 0
        )
    assert [(k, c) for k, c, _ in log] == [("photo", "@aaa"), ("photo", "@bbb")]
    assert log[0][2].startswith(dm.HEADER)
    assert len(dm.load_history(tmp_path / "h.json")) == 1


def test_weekday_falls_back_to_text_when_photo_fails(env):
    log = []
    p = _patch_all(log)

    def bad_photo(*a):
        raise RuntimeError("photo fail")

    with p[0], mock.patch.object(dm, "send_photo", bad_photo), p[2], p[3]:
        assert dm.main(["--date", "2026-12-21"]) == 0
    assert [k for k, _, _ in log] == ["text", "text"]


def test_saturday_sends_post_then_poll(env):
    log = []
    p = _patch_all(log)
    with p[0], p[1], p[2], p[3]:
        assert dm.main(["--date", "2026-12-19"]) == 0
    assert [(k, c) for k, c, _ in log] == [
        ("text", "@aaa"),
        ("poll", "@aaa"),
        ("text", "@bbb"),
        ("poll", "@bbb"),
    ]


def test_sunday_appends_news(env):
    log = []
    p = _patch_all(log)
    with (
        p[0],
        p[1],
        p[2],
        p[3],
        mock.patch.object(
            dm, "send_message", lambda t, c, text: log.append(("text", c, text)) or 1
        ),
        mock.patch.object(dm, "pin_message", lambda *a: None),
    ):
        assert dm.main(["--date", "2026-12-20"]) == 0
    text = log[0][2]
    assert "CPI m/m" in text and "FOMC Statement" in text


def test_special_day_overrides_weekday(env):
    log = []
    p = _patch_all(log)
    with p[0], p[1], p[2], p[3]:
        assert dm.main(["--date", "2026-12-25"]) == 0
    assert log[0][0] == "text"
    assert log[0][2] == special_days.FALLBACK["christmas"]


def test_claude_prompt_gets_history(env, monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    f = tmp_path / "h.json"
    dm.add_history(f, "Ayat lama yang unik")
    calls = []
    log = []
    p = _patch_all(log)
    with (
        p[0],
        p[1],
        p[2],
        p[3],
        mock.patch.object(
            dm, "ask_claude", lambda s, u: calls.append(u) or "Ayat baru"
        ),
    ):
        assert dm.main(["--date", "2026-12-21", "--history-file", str(f)]) == 0
    assert "Ayat lama yang unik" in calls[0]
    assert dm.load_history(f)[-1] == "Ayat baru"
