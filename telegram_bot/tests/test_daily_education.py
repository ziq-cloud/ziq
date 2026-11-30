import datetime as dt
import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_education as de  # noqa: E402


def test_topic_rotates_daily_and_wraps():
    d0 = dt.date(2026, 1, 1)
    t0 = de.pick_topic(d0)
    t1 = de.pick_topic(d0 + dt.timedelta(days=1))
    assert t0 != t1
    assert de.pick_topic(d0 + dt.timedelta(days=len(de.TOPICS))) == t0


def test_topics_are_unique():
    assert len(de.TOPICS) == len(set(de.TOPICS))
    assert len(de.TOPICS) >= 30


def test_add_disclaimer_and_truncate():
    msg = de.finalize_message("x" * 5000)
    assert len(msg) <= de.TELEGRAM_LIMIT
    assert msg.endswith(de.DISCLAIMER)


def test_send_telegram_builds_request():
    captured = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data)
        captured["timeout"] = timeout
        return Resp()

    with mock.patch.object(de.urllib.request, "urlopen", fake_urlopen):
        de.send_telegram("TOKEN", "-100123", "hello")

    assert captured["url"] == "https://api.telegram.org/botTOKEN/sendMessage"
    assert captured["body"] == {"chat_id": "-100123", "text": "hello"}
    assert captured["timeout"] > 0


def test_send_telegram_raises_on_not_ok():
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": false, "description": "chat not found"}'

    with mock.patch.object(de.urllib.request, "urlopen", lambda r, timeout: Resp()):
        with pytest.raises(RuntimeError, match="chat not found"):
            de.send_telegram("T", "1", "x")


def test_missing_env_exits_2(monkeypatch, capsys):
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert de.main([]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err
