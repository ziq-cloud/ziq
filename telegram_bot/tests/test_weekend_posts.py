import datetime as dt
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_motivation as dm
import weekend_posts as wp

SAT = dt.date(2026, 12, 19)
SUN = dt.date(2026, 12, 20)
MON = dt.date(2026, 12, 21)


def test_weekend_kind():
    assert wp.weekend_kind(SAT) == "saturday"
    assert wp.weekend_kind(SUN) == "sunday"
    assert wp.weekend_kind(MON) is None
    assert wp.weekend_kind(dt.date(2026, 12, 18)) is None  # Jumaat


def test_angle_changes_every_week_and_pools_unique():
    for kind in ("saturday", "sunday"):
        angles = wp.ANGLES[kind]
        assert len(angles) == len(set(angles)) >= 12
        week = [
            wp.pick_angle(SAT + dt.timedelta(weeks=i), kind) for i in range(len(angles))
        ]
        assert len(set(week)) == len(angles)


def test_fallback_changes_every_week():
    for kind, day in (("saturday", SAT), ("sunday", SUN)):
        pool = wp.FALLBACK[kind]
        assert len(pool) == len(set(pool)) >= 4
        msgs = [
            wp.pick_fallback(day + dt.timedelta(weeks=i), kind)
            for i in range(len(pool))
        ]
        assert len(set(msgs)) == len(pool)


def test_fallback_messages_cover_required_points():
    for msg in wp.FALLBACK["saturday"]:
        low = msg.lower()
        assert "selamat" in low and "revenge" in low and "minggu depan" in low
    for msg in wp.FALLBACK["sunday"]:
        low = msg.lower()
        assert "ahad" in low and "risk" in low and "news" in low
    for msg in wp.FALLBACK["saturday"] + wp.FALLBACK["sunday"]:
        assert len(msg) < 1500
        assert "*" not in msg and "#" not in msg


def test_user_prompt_mentions_date_and_angle():
    p = wp.user_prompt(SAT, "saturday")
    assert "19 Disember 2026" in p
    assert wp.pick_angle(SAT, "saturday") in p


def test_main_weekend_replaces_daily_quote(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa,@bbb")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sent = []
    with mock.patch.object(
        dm, "send_telegram", lambda t, c, text: sent.append((c, text))
    ):
        assert dm.main(["--date", "2026-12-19"]) == 0
    assert [c for c, _ in sent] == ["@aaa", "@bbb"]
    assert sent[0][1] == wp.pick_fallback(SAT, "saturday")
    assert dm.HEADER not in sent[0][1]


def test_main_weekend_uses_claude_text(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    sent = []
    calls = []

    def fake_ask(system, user):
        calls.append((system, user))
        return "Selamat hari Ahad, traders!"

    with (
        mock.patch.object(dm, "ask_claude", fake_ask),
        mock.patch.object(
            dm, "send_message", lambda t, c, text: sent.append(text) or 1
        ),
        mock.patch.object(dm, "pin_message", lambda *a: None),
        mock.patch.object(dm.econ_news, "fetch_week", lambda now: []),
    ):
        assert dm.main(["--date", "2026-12-20"]) == 0
    assert calls[0][0] == wp.SYSTEM_PROMPTS["sunday"]
    assert sent == ["Selamat hari Ahad, traders!"]


def test_main_weekday_still_daily_quote(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "@aaa")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sent = []
    with mock.patch.object(dm, "send_telegram", lambda t, c, text: sent.append(text)):
        assert dm.main(["--date", "2026-12-21"]) == 0
    assert sent[0].startswith(dm.HEADER)
