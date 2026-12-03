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


def test_format_message():
    msg = A.format_message(sig(), "💬 ulasan")
    assert "BUY XAUUSD" in msg and "Entry : 2000.00" in msg and "TP2   : 2020.00" in msg
    assert msg.endswith(A.DISCLAIMER)
    assert len(A.format_message(sig(), "x" * 3000)) <= A.CAPTION_LIMIT
    assert "17:15 MYT" in msg  # 09:00 UTC buka -> 09:15 tutup -> 17:15 MYT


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
            return json.dumps({"ok": True}).encode()

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["body"] = req.data
        return Resp()

    with mock.patch("urllib.request.urlopen", fake_urlopen):
        A.send_photo("TOKEN", "-100", img, "hello")
    assert captured["url"].endswith("/botTOKEN/sendPhoto")
    assert b"PNGDATA" in captured["body"] and b"hello" in captured["body"] and b"-100" in captured["body"]


def test_main_requires_signal_chat(monkeypatch):
    monkeypatch.delenv("TELEGRAM_SIGNAL_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    assert A.main([]) == 2
