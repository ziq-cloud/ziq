import datetime as dt
import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_signal as A  # noqa: E402
import market_status  # noqa: E402

UTC = dt.timezone.utc


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def ok(message_id=5):
    return Resp(json.dumps({"ok": True, "result": {"message_id": message_id}}).encode())


# ---------------------------------------------------------------- retry Telegram


def test_send_message_retries_on_connection_reset(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    calls = []

    def fake(req, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))
        return ok(42)

    with mock.patch.object(A.urllib.request, "urlopen", side_effect=fake):
        assert A.send_message("t", "c", "hi") == 42
    assert len(calls) == 3


def test_send_message_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    with mock.patch.object(A.urllib.request, "urlopen", side_effect=TimeoutError("timed out")) as m:
        with pytest.raises(TimeoutError):
            A.send_message("t", "c", "hi")
    assert m.call_count == len(A.TELEGRAM_RETRY_DELAYS) + 1


def test_no_retry_when_telegram_rejects_request(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    err = urllib.error.HTTPError("u", 400, "Bad Request", {}, io.BytesIO(b"{}"))
    with mock.patch.object(A.urllib.request, "urlopen", side_effect=err) as m:
        with pytest.raises(urllib.error.HTTPError):
            A.send_message("t", "c", "hi")
    assert m.call_count == 1


def test_send_photo_retries(monkeypatch, tmp_path):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    img = tmp_path / "c.png"
    img.write_bytes(b"png")
    seq = [urllib.error.URLError("reset"), ok(9)]
    with mock.patch.object(A.urllib.request, "urlopen", side_effect=lambda r, timeout: (
            (_ for _ in ()).throw(seq.pop(0)) if isinstance(seq[0], Exception) else seq.pop(0))):
        assert A.send_photo("t", "c", img, "cap") == 9


# ---------------------------------------------------------------- laporan mingguan


def _sig(key, tf, time, entry=100.0, sl=99.0):
    return {"type": "live_signal", "key": key, "symbol": "XAU/USD", "tf": tf, "side": "BUY", "time": time,
            "entry": entry, "sl": sl, "number": 1}


def _res(key, r, events=None):
    row = {"type": "live_result", "key": key, "r": r}
    if events is not None:
        row["events"] = [[k, 0.0] for k in events]
    return row


def test_weekly_stats_counts_win_loss_open_and_pips():
    now = dt.datetime(2026, 12, 26, 2, 13, tzinfo=UTC)
    rows = [
        _sig("a", "M5", "2026-12-21 08:00"), _res("a", 2.0),  # SL 10 pips -> +20 pips
        _sig("b", "H1", "2026-12-22 09:00"), _res("b", -1.0),  # -10 pips
        _sig("c", "H1", "2026-12-23 09:00"), _res("c", 0.25),
        _sig("d", "H4", "2026-12-24 09:00"),  # masih open
        _sig("old", "M5", "2026-12-10 09:00"), _res("old", 2.0),  # luar tempoh
        {"type": "engine_eval", "key": "x"},
    ]
    st = A.weekly_stats(rows, {"open": [{"key": "d"}]}, now)
    assert (st["total"], st["win"], st["loss"], st["open"]) == (4, 2, 1, 1)
    assert st["pips"] == 20 - 10 + 2 and st["r"] == 1.25
    assert st["by_tf"]["H1"] == {"total": 2, "win": 1, "loss": 1, "open": 0, "pips": -8, "tp1": 1, "tp1_base": 2}
    text = A.format_weekly_report(st)
    for word in ("LAPORAN MINGGUAN", "Total signal: <b>4</b>", "Win: 2", "Loss: 1", "Masih open: 1", "67%",
                 "+12 pips", "M5: 1 signal", "Spread"):
        assert word in text, word
    assert A.visible_len(text) < 4096


def test_weekly_stats_tp1_hit_rate():
    now = dt.datetime(2026, 12, 26, 2, 13, tzinfo=UTC)
    rows = [
        _sig("a", "M5", "2026-12-21 08:00"), _res("a", 2.0, ["TP1", "TP2", "TP3", "LOCK2"]),
        _sig("b", "H1", "2026-12-22 09:00"), _res("b", -1.0, ["SL"]),
        _sig("c", "H1", "2026-12-23 09:00"), _res("c", 0.25, ["TP1", "BE"]),
        _sig("e", "M5", "2026-12-23 10:00"), _res("e", 0.4, ["EXPIRE"]),  # untung tapi TP1 tak kena
        _sig("f", "H1", "2026-12-23 11:00"), _res("f", 0.25),  # rekod lama tanpa events: guna r > 0
        _sig("d", "H4", "2026-12-24 09:00"),  # open, TP1 dah kena
        _sig("g", "H4", "2026-12-24 10:00"),  # open, belum kena apa-apa: tak dikira
    ]
    state = {"open": [{"key": "d", "stage": 1}, {"key": "g", "stage": 0}]}
    st = A.weekly_stats(rows, state, now)
    assert (st["tp1"], st["tp1_base"]) == (4, 6)
    assert st["by_tf"]["H1"]["tp1"] == 2
    text = A.format_weekly_report(st)
    assert "TP1 hit: <b>67%</b> (4/6)" in text
    assert "H1: 3 signal" in text and "TP1 2/3" in text


def test_weekly_report_empty_week():
    st = A.weekly_stats([], {}, dt.datetime(2026, 12, 26, tzinfo=UTC))
    text = A.format_weekly_report(st)
    assert "Total signal: <b>0</b>" in text and "Tiada setup" in text


def test_weekly_report_cli_sends_to_group(tmp_path, monkeypatch):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"sent": [], "open": []}))
    (tmp_path / "history.jsonl").write_text(json.dumps(_sig("a", "M5", "2026-12-21 08:00")) + "\nrosak\n")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    sent = []
    with mock.patch.object(A, "send_message", side_effect=lambda tok, chat, text, *a, **k: sent.append((chat, text))):
        assert A.weekly_report(state, dry_run=False, now=dt.datetime(2026, 12, 26, 2, tzinfo=UTC)) == 0
    assert sent and sent[0][0] == "-100" and "Total signal: <b>1</b>" in sent[0][1]


def test_record_signal_written_on_send():
    A._history.clear()
    s = A.Signal(symbol="XAU/USD", side="SELL", time="2026-12-21 08:00", entry=2000, sl=2010, tp1=1990, tp2=1980,
                 grade="A", pattern="", confluences=[], tp3=1970, tf="H1", strategy="SR")
    A.record_signal(s, 7)
    row = A._history.pop()
    assert row["type"] == "live_signal" and row["key"] == A.signal_key(s) and row["number"] == 7


# ---------------------------------------------------------------- status market (workflow 24/5)


@pytest.mark.parametrize("when,within,expected", [
    (dt.datetime(2026, 12, 21, 3, 0, tzinfo=UTC), 0, True),  # Isnin
    (dt.datetime(2026, 12, 25, 21, 30, tzinfo=UTC), 60, False),  # Jumaat selepas tutup
    (dt.datetime(2026, 12, 20, 12, 0, tzinfo=UTC), 60, False),  # Ahad tengah hari
    (dt.datetime(2026, 12, 20, 22, 10, tzinfo=UTC), 0, False),  # Ahad musim sejuk: buka 23:00 UTC
    (dt.datetime(2026, 12, 20, 22, 1, tzinfo=UTC), 60, True),  # Ahad, buka dalam 60 minit
    (dt.datetime(2026, 7, 5, 22, 10, tzinfo=UTC), 0, True),  # Ahad musim panas: buka 22:00 UTC
    (dt.datetime(2026, 12, 24, 18, 0, tzinfo=UTC), 0, True),
    (dt.datetime(2026, 12, 24, 19, 0, tzinfo=UTC), 60, False),  # Krismas: tutup awal
    (dt.datetime(2025, 12, 25, 12, 0, tzinfo=UTC), 0, False),
    (dt.datetime(2025, 12, 25, 23, 0, tzinfo=UTC), 0, True),
    (dt.datetime(2026, 1, 1, 12, 0, tzinfo=UTC), 0, False),  # Tahun Baru
    (dt.datetime(2026, 4, 3, 12, 0, tzinfo=UTC), 0, False),  # Good Friday 2026
    (dt.datetime(2027, 3, 26, 12, 0, tzinfo=UTC), 0, False),  # Good Friday 2027
    (dt.datetime(2026, 4, 2, 15, 0, tzinfo=UTC), 0, True),
    (dt.datetime(2026, 12, 23, 21, 30, tzinfo=UTC), 0, True),  # rollover harian, market masih buka
])
def test_market_status(when, within, expected):
    assert market_status.open_soon(when, within) is expected


# ---------------------------------------------------------------- kuota data & candle palsu


def _h1(end, n=5):
    return [A.Candle(end - dt.timedelta(hours=n - 1 - i), 1.0, 2.0, 0.5, 1.5) for i in range(n)]


def test_h1_fetched_once_per_hour(tmp_path):
    path = tmp_path / "candles_1h.json"
    t = dt.datetime(2026, 12, 22, 10, 1, tzinfo=UTC)
    calls = []

    def fetch(symbol, interval):
        calls.append(interval)
        return _h1(now.replace(minute=0))  # termasuk candle yang belum tutup

    with mock.patch.object(A, "fetch_candles", side_effect=fetch):
        for k in range(24):  # 2 jam, setiap 5 minit
            now = t + dt.timedelta(minutes=5 * k)
            rows = A.cached_h1(path, "XAU/USD", now)
            assert rows[-1].t == now.replace(minute=0) - dt.timedelta(hours=1)
    assert calls == ["1h", "1h"]


def test_h1_retries_until_new_candle_arrives_and_survives_bad_cache(tmp_path):
    path = tmp_path / "candles_1h.json"
    path.write_text("rosak")
    now = dt.datetime(2026, 12, 22, 10, 1, tzinfo=UTC)
    late = _h1(dt.datetime(2026, 12, 22, 8, tzinfo=UTC))
    with mock.patch.object(A, "fetch_candles", return_value=late) as f:
        A.cached_h1(path, "XAU/USD", now)
        A.cached_h1(path, "XAU/USD", now + dt.timedelta(minutes=5))
        assert f.call_count == 2


@pytest.mark.parametrize("start,expected", [
    (dt.datetime(2026, 12, 20, 21, tzinfo=UTC), 0),  # Ahad sebelum buka: candle palsu
    (dt.datetime(2026, 12, 25, 10, tzinfo=UTC), 0),  # Krismas
    (dt.datetime(2026, 12, 21, 10, tzinfo=UTC), 1),
])
def test_no_signal_from_closed_market_candle(start, expected):
    s = A.Signal(symbol="XAU/USD", side="SELL", time=start.strftime("%Y-%m-%d %H:%M"), entry=1, sl=2, tp1=0, tp2=0,
                 grade="", pattern="", confluences=[], tf="H1")
    cs = _h1(start)
    with mock.patch.object(A, "Detector") as det:
        det.return_value.check.side_effect = lambda i, sym: s if i == len(cs) - 1 else None
        got = A.fresh_signals(cs, "XAU/USD", start + dt.timedelta(minutes=61), set(), "H1")
    assert len(got) == expected


# ---------------------------------------------------------------- kelajuan: candle segar + ulasan menyusul


def _m5(end):
    return [A.Candle(end - dt.timedelta(minutes=5 * (4 - i)), 1.0, 2.0, 0.5, 1.5) for i in range(5)]


def test_fetch_fresh_retries_only_until_closed_candle_appears(monkeypatch):
    naps = []
    monkeypatch.setattr(A.time, "sleep", naps.append)
    now = dt.datetime(2026, 12, 22, 10, 5, 20, tzinfo=UTC)
    old, new = _m5(now.replace(minute=55, hour=9, second=0)), _m5(now.replace(minute=0, second=0))
    state = {}
    seq = iter([old, new])
    assert A.fetch_fresh(lambda: next(seq), 5, now, state) is new
    assert naps == [A.FRESH_RETRY_S] and state["extra_fetch"] == ["2026-12-22", 1]
    assert A.fetch_fresh(lambda: new, 5, now, state) is new and len(naps) == 1


def test_fetch_fresh_respects_daily_cap_and_closed_market(monkeypatch):
    monkeypatch.setattr(A.time, "sleep", lambda s: None)
    now = dt.datetime(2026, 12, 22, 10, 5, 20, tzinfo=UTC)
    calls = []
    old = _m5(now - dt.timedelta(hours=1))
    state = {"extra_fetch": ["2026-12-22", A.FRESH_EXTRA_PER_DAY]}
    A.fetch_fresh(lambda: calls.append(1) or old, 5, now, state)
    assert len(calls) == 1
    A.fetch_fresh(lambda: calls.append(1) or old, 5, now, {"extra_fetch": ["2026-12-21", 999]})
    assert len(calls) == 1 + 1 + A.FRESH_RETRIES  # kuota hari baru
    calls.clear()
    A.fetch_fresh(lambda: calls.append(1) or old, 5, dt.datetime(2026, 12, 25, 10, tzinfo=UTC), {})
    assert len(calls) == 1


def test_signal_is_sent_and_saved_before_claude_comment(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    monkeypatch.setenv("SIGNAL_ENGINE_MODE", "off")
    now = dt.datetime.now(UTC)
    s = A.Signal(symbol="XAU/USD", side="SELL", time=now.strftime("%Y-%m-%d %H:%M"), entry=2000, sl=2010, tp1=1990,
                 tp2=1980, grade="", pattern="Pin", confluences=[], tp3=1970, tf="M5", index=3)
    order, state = [], tmp_path / "state.json"
    sends = []

    def comment(_):
        order.append("claude")
        assert A.signal_key(s) in json.loads(state.read_text())["sent"]
        return "kuat <b>"

    with mock.patch.object(A, "fetch_candles", return_value=_m5(now)), \
            mock.patch.object(A, "fetch_fresh", side_effect=lambda f, *a: f()), \
            mock.patch.object(A, "fresh_signals", side_effect=lambda c, y, n, sent, tf: [s] if tf == "M5" else []), \
            mock.patch.object(A, "render_chart", return_value=tmp_path / "c.png"), \
            mock.patch.object(A, "post_signal", side_effect=lambda *a: order.append("signal") or 77), \
            mock.patch.object(A, "claude_comment", side_effect=comment), \
            mock.patch.object(A, "send_message", side_effect=lambda *a, **k: sends.append(a)):
        assert A.main(["--state-file", str(state), "--chart-dir", str(tmp_path)]) == 0
    assert order == ["signal", "claude"]
    assert sends[0][2] == "🧠 kuat &lt;b&gt;" and sends[0][3] == 77
