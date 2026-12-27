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
                confluences=["RSI momentum naik"], index=5,
                core=["Trend H1 sehala", "Trend M15 sehala", "Pullback ke EMA20", "Bullish Engulfing", "Break high 3 candle"])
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
    assert "Entry Zone: 1998.50 – 2001.50" in msg  # 30 pips
    assert "TP4: OPEN" in msg and "Lot (risk $100): 0.10" in msg
    assert "TP1: +100 PIPS (2010.00)" in msg and "TP3: +300 PIPS (2030.00)" in msg
    assert "STOP LOSS: -100 PIPS (1990.00)" in msg
    assert "✅ Setup Confirmation: 6/8 lulus" in msg and "AI Score" not in msg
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
    assert A.track(rec, [bar(3, 2031, 2025)], now) == [("TP3", 2030.0)] and not rec.get("closed")
    assert rec["stage"] == 3  # TP4 open, SL di TP2
    assert A.track(rec, [bar(4, 2045, 2019)], now) == [("LOCK2", 2020.0)] and rec["closed"]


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
    when = dt.datetime(2026, 12, 3, 12, 20, tzinfo=UTC)
    msg = A.format_update(rec, "TP1", 2010.0, when)
    assert "ALERT</b>" in msg and "📅 03/12/2026" in msg and "📡 SIGNAL KE-3 | TF M15" in msg
    assert "📊 XAUUSD — BUY 🟢" in msg
    assert "<b>🎯 SIGNAL KE-3 HIT TP1 +100 PIPS (@2010.00)</b>" in msg
    assert "HIT TP3 +300 PIPS" in A.format_update(rec, "TP3", 2030.0)
    assert "HIT STOP LOSS -100 PIPS (@1990.00)" in A.format_update(rec, "SL", 1990.0)
    assert "TUTUP DI TP1 +100 PIPS" in A.format_update(rec, "LOCK", 2010.0)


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
    with mock.patch.object(A, "send_message", lambda tok, chat, text, reply, **kw: sent.append((text, reply))):
        assert A.update_open_signals(state, "XAU/USD", [bar(1, 2035, 2001)], T0, False) == 0
    assert [r for _, r in sent] == [77, 77, 77]
    assert len(state["open"]) == 1 and state["open"][0]["stage"] == 3  # TP4 masih open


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
    assert "TF H1" in msg and "Strategy: TREND PULLBACK EMA (H1)" in msg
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


# ---------------------------------------------------------------- strategi baru


def flat(n, price=100.0):
    return [A.Candle(T0 + dt.timedelta(minutes=15 * i), price, price + 1, price - 1, price) for i in range(n)]


def test_is_doji():
    assert A.is_doji(A.Candle(T0, 10, 11, 9, 10.05), 2.0)
    assert not A.is_doji(A.Candle(T0, 10, 11, 9, 10.8), 2.0)
    assert not A.is_doji(A.Candle(T0, 10, 10.2, 9.9, 10), 2.0)  # terlalu kecil


def test_pivots_find_swing_points():
    cs = flat(15)
    cs[7] = A.Candle(cs[7].t, 100, 105, 99, 100)
    cs[10] = A.Candle(cs[10].t, 100, 101, 95, 100)
    highs, lows = A.pivots(cs)
    assert 7 in highs and 10 in lows


def _det(cs, **attrs):
    d = A.Detector.__new__(A.Detector)
    d.c, d.tf = cs, "M15"
    d.atr = [2.0] * len(cs)
    for k, v in attrs.items():
        setattr(d, k, v)
    return d


def test_levels_cluster_needs_two_touches():
    cs = flat(60)
    d = _det(cs, ph=[10, 30], pl=[20])
    cs[10] = A.Candle(cs[10].t, 100, 110.0, 99, 100)
    cs[30] = A.Candle(cs[30].t, 100, 110.3, 99, 100)
    cs[20] = A.Candle(cs[20].t, 100, 101, 90, 100)
    lv = d.levels(59, "BUY")
    assert len(lv) == 1 and abs(lv[0][0] - 110.15) < 1e-9 and lv[0][1] == 2


def test_trendline_projection_and_break():
    cs = flat(40)
    cs[10] = A.Candle(cs[10].t, 100, 101, 90, 100)
    cs[20] = A.Candle(cs[20].t, 100, 101, 95, 100)
    d = _det(cs, pl=[10, 20], ph=[])
    val, pts = d.trendline(30, "BUY")
    assert abs(val - 100.0) < 1e-9 and pts == (10, 90, 20, 95)
    cs[25] = A.Candle(cs[25].t, 90, 91, 89, 90)  # tutup bawah garis = trendline patah
    assert d.trendline(30, "BUY") is None


def test_base_zones_rbr_and_dbd():
    a = [2.0] * 12
    c = lambda i, o, h, l, cl: A.Candle(T0 + dt.timedelta(minutes=15 * i), o, h, l, cl)  # noqa: E731,E741
    cs = [c(i, 100, 100.5, 99.5, 100) for i in range(6)]
    cs += [c(6, 100, 102.2, 99.9, 102), c(7, 102, 102.6, 101.6, 102.3), c(8, 102.3, 105, 102.2, 104.8)]
    zones = A.base_zones(cs, a)
    assert zones and zones[0]["kind"] == "RBR" and zones[0]["distal"] == 101.6 and zones[0]["proximal"] == 102.3
    cs2 = [c(i, 100, 100.5, 99.5, 100) for i in range(6)]
    cs2 += [c(6, 100, 100.1, 97.8, 98), c(7, 98, 98.4, 97.4, 97.7), c(8, 97.7, 97.8, 95, 95.2)]
    z2 = A.base_zones(cs2, a)
    assert z2 and z2[0]["kind"] == "DBD" and z2[0]["distal"] == 98.4 and z2[0]["proximal"] == 97.7


def test_zone_reject_rule():
    assert A.Detector._zone_reject(A.Candle(T0, 102.4, 103, 101.8, 102.6), "BUY", 102.3, 101.6, 2.0)
    assert not A.Detector._zone_reject(A.Candle(T0, 102.4, 103, 101.0, 101.9), "BUY", 102.3, 101.6, 2.0)


def test_plan_for_env(monkeypatch):
    monkeypatch.delenv("SIGNAL_STRATEGIES", raising=False)
    monkeypatch.setenv("SIGNAL_PLAN", "M5=SR")
    assert A.plan_for("M5") == "SR" and A.plan_for("H1") == A.DEFAULT_PLAN["H1"]
    monkeypatch.setenv("SIGNAL_STRATEGIES", "DOJI")
    assert A.plan_for("H4") == "DOJI"


def test_scan_smoke_all_strategies():
    import math
    cs = [A.Candle(T0 + dt.timedelta(minutes=15 * i), 100 + 5 * math.sin(i / 7) + i * 0.05,
                   102 + 5 * math.sin(i / 7) + i * 0.05, 98 + 5 * math.sin(i / 7) + i * 0.05,
                   100.5 + 5 * math.sin(i / 7) + i * 0.05) for i in range(1500)]
    sigs = A.scan(cs, "XAU/USD", "M15", list(A.STRATEGIES))
    for s in sigs:
        assert s.strategy in A.STRATEGIES and s.core and (s.sl < s.entry) == (s.side == "BUY")
        assert A.visible_len(A.format_message(s)) <= A.CAPTION_LIMIT


# ---------------------------------------------------------------- breakout + scalping + trend map


def test_candle_trend():
    up = [A.Candle(T0 + dt.timedelta(minutes=5 * i), i, i + 1, i - 1, i + 0.5) for i in range(80)]
    down = [A.Candle(c.t, -c.o, -c.l, -c.h, -c.c) for c in up]
    assert A.candle_trend(up) == "BUY" and A.candle_trend(down) == "SELL"
    assert A.candle_trend(up[:30]) is None


def test_trend_map_covers_all_tfs():
    import math
    m5 = [A.Candle(T0 + dt.timedelta(minutes=5 * i), 100 + i * 0.01, 101 + i * 0.01, 99 + i * 0.01, 100 + i * 0.01)
          for i in range(3000)]
    h1 = [A.Candle(T0 + dt.timedelta(hours=i), 200 - i * 0.1, 201 - i * 0.1, 199 - i * 0.1, 200 - i * 0.1 + 0.01 * math.sin(i))
          for i in range(3000)]
    now = h1[-1].t + dt.timedelta(days=1)
    tm = A.trend_map({"5min": m5, "1h": h1}, now)
    assert list(tm) == ["M5", "M15", "H1", "H4", "D1"]
    assert tm["M5"] == "BUY" and tm["H4"] == "SELL" and tm["D1"] == "SELL"


def test_breakout_range():
    cs = [A.Candle(T0 + dt.timedelta(minutes=15 * i), 100, 101, 99, 100) for i in range(30)]
    cs[29] = A.Candle(cs[29].t, 100.2, 102.6, 100.1, 102.5)
    d = _det(cs, ph=[], pl=[])
    res = d._breakout(29, "BUY")
    assert res and res[1][0] == "Breakout range 20 candle" and res[3] == {"level": 101}
    assert abs(res[2] - (100.1 - 0.6)) < 1e-9
    assert d._breakout(29, "SELL") is None
    cs[29] = A.Candle(cs[29].t, 100.2, 105, 100.1, 104.9)  # dah lari > 1 ATR dari level
    assert d._breakout(29, "BUY") is None


def _scalp_det(local, bias, tf="M5"):
    cs = [A.Candle(T0 + dt.timedelta(minutes=5 * i), 100, 103, 97, 100) for i in range(20)]
    cs = [A.Candle(c.t.replace(hour=10), c.o, c.h, c.l, c.c) for c in cs]
    d = _det(cs, tf=tf, cfg=A.TIMEFRAMES[tf], rsi=[50.0] * 20, strategies=["PULLBACK", "SR"])
    d.atr = [4.0] * 20
    d.bias = lambda i: bias
    d.local_trend = lambda i: local
    d.optional = lambda i, side: [f"RSI momentum {'naik' if side == 'BUY' else 'turun'}", "Trend H1 sehala"]
    d.trend_label = "Trend M15 sehala"
    sl = lambda side: 100 + (4 if side == "SELL" else -4)  # noqa: E731
    d._pullback = lambda i, side: ("Bearish Pin Bar", ["x"], sl(side), {})
    d._sr = lambda i, side: ("Bearish Pin Bar", ["y"], sl(side), {})
    return d


def test_scalping_mode_when_small_tf_opposes_big_tf():
    sigs = _scalp_det("SELL", "BUY").check_all(19)
    assert [s.strategy for s in sigs] == ["PULLBACK"]  # SR tak dibenarkan scalping
    s = sigs[0]
    assert s.mode == "SCALPING" and s.side == "SELL"
    assert s.confluences == ["RSI momentum turun"] and s.total == len(s.core) + 1
    assert abs(s.tp2 - (100 - 1.5 * 4)) < 1e-9 and abs(s.tp3 - (100 - 2 * 4)) < 1e-9
    assert A.expire_hours(s) == 4


def test_no_scalping_on_h1_and_normal_when_aligned():
    assert _scalp_det("SELL", "BUY", tf="H1").check_all(19) == []
    sigs = _scalp_det("BUY", "BUY").check_all(19)
    assert {s.mode for s in sigs} == {"NORMAL"} and {s.side for s in sigs} == {"BUY"}


def test_format_scalping_and_trend_map():
    s = sig(mode="SCALPING", side="SELL", entry=2000.0, sl=2010.0, tp1=1990.0, tp2=1985.0, tp3=1980.0, tf="M5",
            trends={"M5": "SELL", "M15": "SELL", "H1": "BUY", "H4": "BUY", "D1": None})
    msg = A.format_message(s)
    assert "SELL SCALP ⚡" in msg and "| ⚡ SCALPING" in msg
    assert "TP2: +150 PIPS" in msg and "TP3: +200 PIPS" in msg
    assert "📈 Trend: M5 🔴 | M15 🔴 | H1 🟢 | H4 🟢 | D1 ⚪" in msg
    assert "Scalping lawan trend M15" in msg


def test_lot_size():
    assert A.lot_size("XAU/USD", 100, 100) == 0.10
    assert A.lot_size("XAU/USD", 85, 100) == 0.11
    assert A.lot_size("XAU/USD", 346, 100) == 0.02
    assert A.lot_size("XAU/USD", 5000, 100) == 0.01  # minimum


def test_tp4_runner_expiry_message():
    rec = _rec()
    rec["stage"] = 3
    msg = A.format_update(rec, "EXPIRE", 2040.0)
    assert "TP4 DITUTUP +400 PIPS" in msg
    assert "TP4 OPEN" in A.format_update(rec, "TP3", 2030.0)


def test_test_telegram_sends_one_message_and_skips_scan(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    with mock.patch.object(A, "send_message", return_value=1) as sm, \
            mock.patch.object(A, "fetch_candles", side_effect=AssertionError("no scan")) as fs:
        assert A.main(["--test-telegram"]) == 0
    sm.assert_called_once()
    assert sm.call_args.args[:2] == ("t", "-100")
    fs.assert_not_called()


def test_test_telegram_reports_failure(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    with mock.patch.object(A, "send_message", side_effect=RuntimeError("chat not found")):
        assert A.main(["--test-telegram"]) == 1


def test_secrets_with_trailing_newline_are_stripped(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t\n")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", " -100 \n")
    with mock.patch.object(A, "send_message", return_value=1) as sm:
        assert A.main(["--test-telegram"]) == 0
    assert sm.call_args.args[:2] == ("t", "-100")


def test_token_shape_does_not_leak_token():
    good = "1234567890:" + "A" * 35
    out = A.token_shape(good)
    assert "nampak betul" in out and good not in out and "A" * 35 not in out
    assert "SALAH" in A.token_shape("@mybot")


def test_chat_id_shape():
    assert "nampak macam" in A.chat_id_shape("-1001234567890")
    assert "BUKAN" in A.chat_id_shape("@mygroup")


def test_session_hours_switch(monkeypatch):
    monkeypatch.delenv("SIGNAL_SESSIONS", raising=False)
    assert A.session_hours() == A.SESSION_UTC
    monkeypatch.setenv("SIGNAL_SESSIONS", "all")
    assert A.session_hours() == (0, 24)
    monkeypatch.setenv("SIGNAL_SESSIONS", "london_ny")
    assert A.session_hours() == A.SESSION_UTC


def test_demo_signal_is_labelled_and_untracked(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    s = sig(atr=5.0, tp3=2030.0)
    cs = [mk(i, 10, 11, 9, 10) for i in range(60)]
    s.index = 50
    state_file = tmp_path / "state.json"
    with mock.patch.object(A, "fetch_candles", return_value=cs), \
            mock.patch.object(A, "latest_past_signal", return_value=(s, cs)), \
            mock.patch.object(A, "render_chart", return_value=tmp_path / "d.png"), \
            mock.patch.object(A, "post_signal", return_value=1) as ps:
        assert A.main(["--demo-signal", "--state-file", str(state_file), "--chart-dir", str(tmp_path)]) == 0
    text = ps.call_args.args[3]
    assert text.startswith("🧪") and "JANGAN ENTRY" in text and "#DEMO" in text and "KE-0" not in text
    assert not state_file.exists()


def test_base_zones_reversal_dbr_and_rbd():
    a = [2.0] * 12
    c = lambda i, o, h, l, cl: A.Candle(T0 + dt.timedelta(minutes=15 * i), o, h, l, cl)  # noqa: E731,E741
    # drop (leg-in turun) -> base -> rally (leg-out naik) = DBR (demand reversal)
    cs = [c(i, 100, 100.5, 99.5, 100) for i in range(6)]
    cs += [c(6, 100, 100.1, 97.8, 98), c(7, 98, 98.4, 97.4, 97.9), c(8, 97.9, 100.5, 97.8, 100.2)]
    z = A.base_zones(cs, a)
    assert z and z[0]["kind"] == "DBR" and z[0]["side"] == "BUY" and z[0]["distal"] == 97.4
    # rally -> base -> drop = RBD (supply reversal)
    cs2 = [c(i, 100, 100.5, 99.5, 100) for i in range(6)]
    cs2 += [c(6, 100, 102.2, 99.9, 102), c(7, 102, 102.6, 101.6, 102.1), c(8, 102.1, 102.2, 99.4, 99.6)]
    z2 = A.base_zones(cs2, a)
    assert z2 and z2[0]["kind"] == "RBD" and z2[0]["side"] == "SELL" and z2[0]["distal"] == 102.6


def test_rbs_flip_retest():
    # resistance ~105 disentuh 2x, pecah ke atas, kemudian retest dari atas + bullish engulfing
    c = lambda i, o, h, l, cl: A.Candle(T0 + dt.timedelta(minutes=15 * i), o, h, l, cl)  # noqa: E731,E741
    cs = [c(i, 100, 101, 99, 100) for i in range(40)]
    d = A.Detector.__new__(A.Detector)
    d.c = cs + [c(40, 104, 104.5, 103.5, 104), c(41, 104, 106.5, 103.9, 106.2),
                c(42, 106.2, 106.8, 105.6, 106.4), c(43, 106.4, 106.5, 105.3, 105.4),
                c(44, 105.3, 106.9, 104.9, 106.7)]
    d.atr = [2.0] * len(d.c)
    d.levels = lambda i, side: [(105.0, 2)]
    res = d._flip(44, "BUY")
    assert res and "Resistance jadi Support" in res[1][0] and res[2] < 105.0
    assert d._flip(44, "SELL") is None
    # tiada breakout sebelum ini -> bukan RBS
    d.c[41] = c(41, 104, 104.8, 103.9, 104.5)
    d.c[42] = c(42, 104.5, 104.8, 104.0, 104.6)
    d.c[43] = c(43, 104.6, 104.9, 104.2, 104.3)
    assert d._flip(44, "BUY") is None


def test_stacked_signal_warning():
    s = sig(atr=5.0, tp3=2030.0)
    rec = {"symbol": "XAU/USD", "side": "BUY"}
    state = {"open": [rec, rec, {"symbol": "EUR/USD", "side": "BUY"}, {"symbol": "XAU/USD", "side": "SELL"}]}
    assert A.nth_open(state, s) == 3 and A.nth_open({}, s) == 1
    assert "Signal BUY ke-3 yang masih terbuka. Kecilkan lot." in A.format_message(s, nth_open=3)
    assert "Kecilkan lot" not in A.format_message(s, nth_open=2)
