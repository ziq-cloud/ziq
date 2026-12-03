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
        res = A._htf_lookup(cs, 60, (50,))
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


def test_format_message_tele_style():
    msg = A.format_message(sig(), "setup cantik")
    assert msg.startswith("🤖 ")
    assert "XAUUSD BUY NOW @ 2000.00" in msg
    assert "TP1 : 2010.00  (+100 pips)" in msg and "TP2 : 2020.00  (+200 pips)" in msg
    assert "SL  : 1990.00  (-100 pips)" in msg
    assert "Confirmation 6/8" in msg and "Analisis AI: setup cantik" in msg
    assert msg.endswith(A.DISCLAIMER)
    assert len(A.format_message(sig(), "x" * 3000)) <= A.CAPTION_LIMIT
    assert "17:15 MYT" in msg  # 09:00 UTC buka -> 09:15 tutup -> 17:15 MYT


def test_pips():
    assert A.pips("XAU/USD", 4.2) == 42
    assert A.pips("EUR/USD", 0.0025) == 25
    assert A.pips("USD/JPY", 0.5) == 50


def _rec():
    return A.open_record(sig(time="2026-12-01 00:00"), 77)


def bar(i, h, l):  # noqa: E741
    return mk(i, (h + l) / 2, h, l, (h + l) / 2)


def test_track_tp1_then_tp2():
    rec = _rec()
    now = T0 + dt.timedelta(hours=2)
    assert A.track(rec, [bar(0, 2050, 1950), bar(1, 2011, 2001)], now) == [("TP1", 2010.0)]
    assert rec["tp1_hit"] and not rec.get("closed")
    assert A.track(rec, [bar(1, 2011, 2001), bar(2, 2021, 2005)], now) == [("TP2", 2020.0)]
    assert rec["closed"]


def test_track_sl_wins_same_candle_and_breakeven():
    rec = _rec()
    assert A.track(rec, [bar(1, 2015, 1985)], T0) == [("SL", 1990.0)] and rec["closed"]
    rec = _rec()
    assert A.track(rec, [bar(1, 2012, 2003), bar(2, 2005, 1999)], T0) == [("TP1", 2010.0), ("BE", 2000.0)]


def test_track_expires_after_24h():
    rec = _rec()
    ev = A.track(rec, [bar(1, 2005, 1995)], T0 + dt.timedelta(hours=25))
    assert ev == [("EXPIRE", 2000.0)] and rec["closed"]


def test_format_update():
    rec = _rec()
    assert "TP1 HIT +100 pips" in A.format_update(rec, "TP1", 2010.0)
    assert "TP2 HIT +200 pips" in A.format_update(rec, "TP2", 2020.0)
    assert "-100 pips" in A.format_update(rec, "SL", 1990.0)
    assert "breakeven" in A.format_update(rec, "BE", 2000.0)


def test_update_open_signals_replies_and_closes(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "c")
    state = {"open": [_rec()]}
    sent = []
    with mock.patch.object(A, "send_message", lambda tok, chat, text, reply: sent.append((text, reply))):
        assert A.update_open_signals(state, "XAU/USD", [bar(1, 2025, 2001)], T0, False) == 0
    assert [r for _, r in sent] == [77, 77]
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
