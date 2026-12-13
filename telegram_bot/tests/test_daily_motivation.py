import datetime as dt
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_motivation as dm


def test_theme_rotates_daily_and_wraps():
    d0 = dt.date(2026, 1, 1)
    assert dm.pick_theme(d0) != dm.pick_theme(d0 + dt.timedelta(days=1))
    assert dm.pick_theme(d0 + dt.timedelta(days=len(dm.THEMES))) == dm.pick_theme(d0)


def test_fallback_quote_differs_every_day_for_whole_pool():
    d0 = dt.date(2026, 12, 9)
    quotes = [
        dm.pick_fallback(d0 + dt.timedelta(days=i))
        for i in range(len(dm.FALLBACK_QUOTES))
    ]
    assert len(set(quotes)) == len(dm.FALLBACK_QUOTES)


def test_pools_are_unique_and_big_enough():
    assert len(dm.THEMES) == len(set(dm.THEMES)) >= 30
    assert len(dm.FALLBACK_QUOTES) == len(set(dm.FALLBACK_QUOTES)) >= 70


def test_build_message_has_header_and_fits_telegram():
    msg = dm.build_message("Ayat hari ini.", dt.date(2026, 12, 9))
    assert msg.startswith(dm.HEADER)
    assert "9 Disember 2026" in msg
    assert "Ayat hari ini." in msg
    assert len(dm.build_message("x" * 5000, dt.date(2026, 12, 9))) <= dm.TELEGRAM_LIMIT


def test_uses_fallback_when_claude_fails(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    sent = {}
    with (
        mock.patch.object(dm, "generate_quote", side_effect=RuntimeError("down")),
        mock.patch.object(
            dm, "send_telegram", lambda t, c, text: sent.update(chat=c, text=text)
        ),
    ):
        assert dm.main(["--date", "2026-12-21"]) == 0
    assert sent["chat"] == "-100"
    assert any(q in sent["text"] for q in dm.FALLBACK_QUOTES)


def test_motivation_chat_id_overrides(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "-200")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sent = {}
    with mock.patch.object(dm, "send_telegram", lambda t, c, text: sent.update(chat=c)):
        assert dm.main(["--date", "2026-12-21"]) == 0  # tanpa API key guna senarai simpanan
    assert sent["chat"] == "-200"


def test_missing_telegram_env_exits_2(monkeypatch, capsys):
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_MOTIVATION_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert dm.main([]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_normalize_chat_id_accepts_links():
    assert dm.normalize_chat_id("https://t.me/ziqfx") == "@ziqfx"
    assert dm.normalize_chat_id("http://t.me/ziqfx/") == "@ziqfx"
    assert dm.normalize_chat_id("t.me/ziqfx") == "@ziqfx"
    assert dm.normalize_chat_id("https://telegram.me/ziqfx") == "@ziqfx"
    assert dm.normalize_chat_id("ziqfx") == "@ziqfx"
    assert dm.normalize_chat_id("@ziqfx") == "@ziqfx"
    assert dm.normalize_chat_id("-1001234567890") == "-1001234567890"
    assert dm.normalize_chat_id("") == ""


def test_main_sends_link_as_username(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "https://t.me/ziqfx")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sent = {}
    with mock.patch.object(dm, "send_telegram", lambda t, c, text: sent.update(chat=c)):
        assert dm.main(["--date", "2026-12-21"]) == 0
    assert sent["chat"] == "@ziqfx"


def test_parse_chat_ids_multiple_formats():
    assert dm.parse_chat_ids("https://t.me/aaa, @bbb") == ["@aaa", "@bbb"]
    assert dm.parse_chat_ids("t.me/aaa\nt.me/bbb") == ["@aaa", "@bbb"]
    assert dm.parse_chat_ids("@aaa @bbb", "https://t.me/ccc") == [
        "@aaa",
        "@bbb",
        "@ccc",
    ]
    assert dm.parse_chat_ids("@aaa", "t.me/aaa") == ["@aaa"]  # buang duplikat
    assert dm.parse_chat_ids("", "") == []


def _env_two_channels(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100private")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID", "https://t.me/aaa")
    monkeypatch.setenv("TELEGRAM_MOTIVATION_CHAT_ID_2", "https://t.me/bbb")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_main_sends_same_message_to_both_channels(monkeypatch):
    _env_two_channels(monkeypatch)
    sent = []
    with mock.patch.object(
        dm, "send_telegram", lambda t, c, text: sent.append((c, text))
    ):
        assert dm.main(["--date", "2026-12-21"]) == 0
    assert [c for c, _ in sent] == ["@aaa", "@bbb"]
    assert sent[0][1] == sent[1][1]


def test_main_still_sends_second_when_first_fails(monkeypatch):
    _env_two_channels(monkeypatch)
    sent = []

    def fake_send(t, c, text):
        if c == "@aaa":
            raise RuntimeError("chat not found")
        sent.append(c)

    with mock.patch.object(dm, "send_telegram", fake_send):
        assert dm.main([]) == 1
    assert sent == ["@bbb"]
