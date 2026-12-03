import datetime as dt
import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_signal as A

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 1, 0, 0, tzinfo=UTC)


def mk(i, o, h, l, c):
    return A.Candle(T0 + dt.timedelta(minutes=15 * i), o, h, l, c)


def sig(**kw):
    base = dict(symbol="XAU/USD", side="BUY", time="2026-12-01 09:00", entry=2000.0, sl=1990.0,
                tp1=2010.0, tp2=2020.0, grade="A+", pattern="Bullish Engulfing",
                confluences=["RSI momentum naik"], index=5)
    base.update(kw)
    return A.Signal(**base)


def test_ema_matches_sma_seed_and_converges():
    out = A.ema([1.0] * 10 + [2.0] * 200, 10)
    assert out[8] is None and out[9] == 1.0
    assert abs(out[-1] - 2.0) < 1e-6


def test_rsi_extremes():
    assert A.rsi([float(i) for i in range(30)])[-1] == 100.0
    assert A.rsi([float(30 - i) for i in range(30)])[-1] < 1


def test_atr_constant_range():
    cs = [mk(i, 10, 11, 9, 10) for i in range(30)]
    assert abs(A.atr(cs)[-1] - 2.0) < 1e-9


def test_resample_to_h1():
    cs = [mk(i, 10 + i, 12 + i, 9 + i, 11 + i) for i in range(8)]
    h1 = A.resample(cs, 60)
    assert len(h1) == 2
    assert (h1[0].o, h1[0].h, h1[0].l, h1[0].c) == (10, 15, 9, 14)


def test_htf_uses_only_closed_bars():
    cs = [mk(i, 1, 1, 1, float(i)) for i in range(8)]
    with mock.patch.object(A, "ema", lambda v, p: list(v)):
        res = A._htf_lookup(cs, 15, 60, (50,))
    assert res[2] is None  # H1 pertama belum tutup
    assert res[3] == (3.0, 3.0)  # tutup tepat pada candle ke-4
    assert res[6] == (3.0, 3.0)


def test_patterns():
    prev = mk(0, 10, 10.5, 8.8, 9)
    assert A._pattern(prev, mk(1, 9, 11.2, 8.9, 11), "BUY") == "Bullish Engulfing"
    pin = mk(1, 10.6, 10.9, 8, 10.8)
    assert A._pattern(mk(0, 10, 10.5, 9.5, 10.2), pin, "BUY") == "Bullish Pin Bar"
    assert A._pattern(prev, pin, "SELL") is None
    assert A._pattern(mk(0, 9, 10.5, 8.8, 10), mk(1, 10, 10.2, 8.5, 8.8), "SELL") == "Bearish Engulfing"


def test_check_rejects_outside_session_and_short_history():
    cs = [mk(i, 10, 11, 9, 10) for i in range(5)]
    assert A.Detector(cs).check(4) is None


def test_fresh_signals_skips_stale_dupe_and_open_candle():
    cs = [mk(i, 10, 11, 9, 10) for i in range(40)]
    now = cs[-1].t + dt.timedelta(minutes=5)  # candle terakhir masih terbuka

    def fake_check(self, i, symbol=""):
        return sig(time=self.c[i].t.strftime("%Y-%m-%d %H:%M"), index=i)

    with mock.patch.object(A.Detector, "check", fake_check):
        out = A.fresh_signals(cs, "XAU/USD", now, set())
        assert [s.index for s in out] == [37, 38]
        assert A.fresh_signals(cs, "XAU/USD", now, {A.signal_key(out[1])})[0].index == 37
        late = now + dt.timedelta(hours=2)
        assert A.fresh_signals(cs, "XAU/USD", late, set()) == []


def test_format_message_channel_style():
    msg = A.format_message(sig(atr=5.0, tp3=2030.0), "setup <kuat>", number=7)
    assert "KE-7 (DIS 2026)" in msg
    assert "01/12/2026 | SELASA" in msg and "17:15 MYT" in msg
    assert "<b>XAUUSD — BUY 🟢</b>" in msg
    assert "Entry Zone: 1999.50 – 2000.50" in msg
    assert "TP1: +100 PIPS (2010.00)" in msg and "TP3: +300 PIPS (2030.00)" in msg
    assert "STOP LOSS: -100 PIPS (1990.00)" in msg
    assert "AI Score: 75/100 (6/8 confirmation)" in msg
    assert "setup &lt;kuat&gt;" in msg  # ulasan AI di-escape untuk HTML
    assert A.visible_len(msg) <= A.CAPTION_LIMIT


def test_pips():
    assert A.pips("XAU/USD", 4.2) == 42
    assert A.pips("EUR/USD", 0.0025) == 25
    assert A.pips("USD/JPY", 0.5) == 50


def _rec():
    return A.open_record(sig(time="2026-12-01 00:00", tp3=2030.0), 77, 3)


def bar(i, h, l):  # noqa: E741
    return mk(i, (h + l) / 2, h, l, (h + l) / 2)


def test_track_runs_tp1_tp2_tp3():
    rec = _rec()
    now = T0 + dt.timedelta(hours=2)
    assert A.track(rec, [bar(0, 2050, 1950), bar(1, 2011, 2001)], now) == [("TP1", 2010.0)]
    assert rec["stage"] == 1 and not rec.get("closed")
    assert A.track(rec, [bar(2, 2021, 2005)], now) == [("TP2", 2020.0)]
    assert A.track(rec, [bar(3, 2031, 2015)], now) == [("TP3", 2030.0)] and rec["closed"]


def test_track_stops_by_stage():
    rec = _rec()
    assert A.track(rec, [bar(1, 2015, 1985)], T0) == [("SL", 1990.0)] and rec["closed"]
    rec = _rec()
    assert A.track(rec, [bar(1, 2012, 2003), bar(2, 2005, 1999)], T0) == [("TP1", 2010.0), ("BE", 2000.0)]
    rec = _rec()
    assert A.track(rec, [bar(1, 2022, 2003), bar(2, 2015, 2009)], T0) == [
        ("TP1", 2010.0), ("TP2", 2020.0), ("LOCK", 2010.0)]


def test_track_expires_after_24h():
    rec = _rec()
    ev = A.track(rec, [bar(1, 2005, 1995)], T0 + dt.timedelta(hours=25))
    assert ev == [("EXPIRE", 2000.0)] and rec["closed"]


def test_format_update():
    rec = _rec()
    assert "TP1 HIT +100 PIPS" in A.format_update(rec, "TP1", 2010.0)
    assert "Signal KE-3" in A.format_update(rec, "TP1", 2010.0)
    assert "TP3 HIT +300 PIPS" in A.format_update(rec, "TP3", 2030.0)
    assert "-100 PIPS" in A.format_update(rec, "SL", 1990.0)
    assert "+100 PIPS" in A.format_update(rec, "LOCK", 2010.0)


def test_next_number_per_month():
    st = {}
    d = dt.datetime(2026, 12, 3)
    assert [A.next_number(st, d) for _ in range(3)] == [1, 2, 3]
    assert A.next_number(st, dt.datetime(2027, 1, 1)) == 1


def test_post_signal_falls_back_when_caption_too_long(tmp_path):
    img = tmp_path / "c.png"
    img.write_bytes(b"x")
    calls = []
    with mock.patch.object(A, "send_photo", lambda *a, **k: calls.append(("photo", k)) or 9), \
            mock.patch.object(A, "send_message", lambda *a, **k: calls.append(("msg", k)) or 5):
        assert A.post_signal("t", "c", img, "short") == 9
        calls.clear()
        assert A.post_signal("t", "c", img, "x" * 2000) == 5
    assert [c[0] for c in calls] == ["msg", "photo"] and calls[1][1]["reply_to"] == 5


def test_update_open_signals_replies_and_closes(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "c")
    state = {"open": [_rec()]}
    sent = []
    with mock.patch.object(A, "send_message", lambda tok, chat, text, reply: sent.append((text, reply))):
        assert A.update_open_signals(state, "XAU/USD", [bar(1, 2035, 2001)], T0, False) == 0
    assert [r for _, r in sent] == [77, 77, 77]
    assert state["open"] == []


def test_parse_candles_sorts_and_errors():
    payload = {"status": "ok", "values": [
        {"datetime": "2026-12-01 00:15:00", "open": "1", "high": "2", "low": "0.5", "close": "1.5"},
        {"datetime": "2026-12-01 00:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.2"},
    ]}
    cs = A.parse_candles(payload)
    assert cs[0].c == 1.2 and cs[0].t.tzinfo is not None
    try:
        A.parse_candles({"status": "error", "message": "bad key"})
    except RuntimeError as e:
        assert "bad key" in str(e)
    else:
        raise AssertionError


def test_state_roundtrip(tmp_path):
    p = tmp_path / "s" / "state.json"
    assert A.load_state(p) == {"sent": []}
    A.save_state(p, {"sent": [str(i) for i in range(300)]})
    assert len(A.load_state(p)["sent"]) == 200


def test_send_photo_multipart(tmp_path):
    img = tmp_path / "c.png"
    img.write_bytes(b"PNGDATA")
    captured = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"ok": True, "result": {"message_id": 5}}).encode()

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["body"] = req.data
        return Resp()

    with mock.patch("urllib.request.urlopen", fake_urlopen):
        assert A.send_photo("TOKEN", "-100", img, "hello") == 5
    assert captured["url"].endswith("/botTOKEN/sendPhoto")
    assert b"PNGDATA" in captured["body"] and b"hello" in captured["body"] and b"-100" in captured["body"]


def test_main_requires_signal_chat(monkeypatch):
    monkeypatch.delenv("TELEGRAM_SIGNAL_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    assert A.main([]) == 2


def test_week_resample_starts_sunday():
    sun = dt.datetime(2026, 11, 29, 22, 0, tzinfo=UTC)  # Ahad malam
    cs = [A.Candle(sun + dt.timedelta(hours=h), 1, 2, 0.5, 1.5) for h in (0, 30, 7 * 24)]
    w = A.resample(cs, A.WEEK)
    assert [c.t.weekday() for c in w] == [6, 6] and len(w) == 2


def test_timeframe_config_and_labels():
    assert set(A.TIMEFRAMES) == {"M5", "M15", "H1", "H4"}
    s = sig(tf="H1", confluences=["Trend D1 sehala"])
    assert A.trend_text(s) == "D1 + H4 + H1"
    msg = A.format_message(s, number=1)
    assert "TF H1" in msg and "TREND PULLBACK H1" in msg
    assert A.signal_key(s) == "XAU/USD|H1|BUY|2026-12-01 09:00"


def test_open_record_tracks_after_signal_candle_closes():
    rec = A.open_record(sig(tf="H1", time="2026-12-01 00:00", tp3=2030.0), 1)
    assert rec["expire_h"] == 72 and rec["tf"] == "H1"
    # Candle M5 dalam tempoh candle H1 signal tak dikira
    assert A.track(rec, [bar(2, 2050, 1950)], T0) == []  # 00:30, masih dalam candle H1
    assert A.track(rec, [bar(4, 2011, 2001)], T0) == [("TP1", 2010.0)]  # 01:00


def test_fresh_signals_respects_tf_max_age():
    cs = [A.Candle(T0 + dt.timedelta(minutes=5 * i), 10, 11, 9, 10) for i in range(40)]
    now = cs[-1].t + dt.timedelta(minutes=5 + 20)  # 20 minit selepas tutup: M5 dah basi (max 12)

    def fake_check(self, i, symbol=""):
        return sig(time=self.c[i].t.strftime("%Y-%m-%d %H:%M"), index=i, tf=self.tf)

    with mock.patch.object(A.Detector, "check", fake_check):
        assert A.fresh_signals(cs, "XAU/USD", now, set(), "M5") == []


def test_conflicts_blocks_opposite_side_only():
    state = {"open": [{"symbol": "XAU/USD", "side": "SELL"}]}
    assert A.conflicts(state, sig(side="BUY"))
    assert not A.conflicts(state, sig(side="SELL"))


def test_main_rejects_unknown_timeframe():
    assert A.main(["--dry-run", "--timeframes", "M1"]) == 2
