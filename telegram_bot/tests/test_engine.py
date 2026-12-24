import datetime as dt
import json
import random
import sys
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auto_signal as A  # noqa: E402
import engine_backtest as B  # noqa: E402
from engine import Engine, EngineConfig, build_markets, drop_closed_market, market_open  # noqa: E402
from engine import modules as M  # noqa: E402
from engine.config import MODULES, from_env  # noqa: E402
from engine.market import Market  # noqa: E402

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 1, 0, 0, tzinfo=UTC)  # Selasa


def bar(i, o, h, l, c, minutes=5):
    return A.Candle(T0 + dt.timedelta(minutes=minutes * i), o, h, l, c)


def walk(n=3000, seed=7, minutes=5, start=T0):
    """Random walk dengan trend berubah-ubah (cukup untuk hasilkan semua jenis setup)."""
    rnd = random.Random(seed)
    out, p, drift = [], 2000.0, 0.0
    t = start
    while len(out) < n:
        if not market_open(t):
            t += dt.timedelta(minutes=minutes)
            continue
        if len(out) % 150 == 0:
            drift = rnd.uniform(-0.6, 0.6)
        o = p
        c = o + drift + rnd.gauss(0, 2.0)
        h = max(o, c) + abs(rnd.gauss(0, 1.2))
        l = min(o, c) - abs(rnd.gauss(0, 1.2))
        out.append(A.Candle(t, round(o, 2), round(h, 2), round(l, 2), round(c, 2)))
        p = c
        t += dt.timedelta(minutes=minutes)
    return out


def mirror(candles, k=4000.0):
    return [A.Candle(c.t, k - c.o, k - c.l, k - c.h, k - c.c) for c in candles]


def frames(m5):
    return {"M5": m5, "M15": A.resample(m5, 15), "H1": A.resample(m5, 60), "H4": A.resample(m5, 240)}


@pytest.fixture(scope="module")
def data():
    return walk()


@pytest.fixture(scope="module")
def eng(data):
    cfg = EngineConfig()
    return Engine(build_markets(frames(data), cfg), cfg)


# ---------------------------------------------------------------- config


def test_default_config_valid_and_volume_off():
    cfg = EngineConfig()
    assert cfg.validate() == []
    assert not cfg.active("volume") and all(cfg.active(m) for m in MODULES if m != "volume")
    assert sum(cfg.weights.values()) == 100


def test_from_env_toggles_weights_and_scalars():
    cfg = from_env({"SIGNAL_ENGINE_MODULES": "-rsi,+volume", "SIGNAL_ENGINE_WEIGHTS": "structure=30",
                    "SIGNAL_ENGINE_MIN_SCORE": "75", "SIGNAL_ENGINE_USE_CONDITION": "0", "SIGNAL_ENGINE_TP_R": "1,2,4"})
    assert not cfg.active("rsi") and cfg.active("volume")
    assert cfg.weights["structure"] == 30 and cfg.min_score == 75 and cfg.use_condition is False
    assert cfg.tp_r == (1.0, 2.0, 4.0)
    only = from_env({"SIGNAL_ENGINE_MODULES": "ema,candle"})
    assert [m for m in MODULES if only.active(m)] == ["ema", "candle"]


@pytest.mark.parametrize("env", [
    {"SIGNAL_ENGINE_HIGH": "60"},  # high < good
    {"SIGNAL_ENGINE_CONDITION_MODE": "loose"},
    {"SIGNAL_ENGINE_MODULES": "nothing"},
    {"SIGNAL_ENGINE_WEIGHTS": "ema=-1"},
    {"SIGNAL_ENGINE_SL_MIN_ATR": "3"},  # min > max
])
def test_from_env_rejects_invalid(env):
    with pytest.raises(ValueError):
        from_env(env)


def test_basic_condition_mode_allows_more_than_strict(data):
    strict = EngineConfig()
    basic = replace(EngineConfig(), condition_mode="basic")
    n = {}
    for name, cfg in (("strict", strict), ("basic", basic)):
        eng = Engine(build_markets(frames(data), cfg), cfg)
        n[name] = sum(1 for e in eng.scan("M5", record_rejects=True)
                      if not any(r.startswith("keadaan pasaran") for r in e.reasons))
    assert n["basic"] >= n["strict"]


def test_band_classification():
    cfg = EngineConfig()
    assert [cfg.band(x) for x in (90, 85, 72, 60, 54.9)] == [
        "HIGH CONFLUENCE", "HIGH CONFLUENCE", "GOOD CONFLUENCE", "WEAK SETUP", "NO TRADE"]


# ---------------------------------------------------------------- indikator & data


def test_auto_signal_uses_shared_indicators():
    from engine import indicators

    assert A.ema is indicators.ema and A.rsi is indicators.rsi and A.atr is indicators.atr


def test_weekend_filler_bars_removed():
    fri = dt.datetime(2026, 12, 4, 20, 55, tzinfo=UTC)
    assert market_open(fri) and not market_open(fri + dt.timedelta(minutes=5))
    assert not market_open(dt.datetime(2026, 12, 5, 12, tzinfo=UTC))
    assert not market_open(dt.datetime(2026, 12, 6, 21, 55, tzinfo=UTC))
    assert not market_open(dt.datetime(2026, 12, 6, 22, 55, tzinfo=UTC))  # musim sejuk: buka 18:00 New York
    assert market_open(dt.datetime(2026, 12, 6, 23, 0, tzinfo=UTC))
    assert market_open(dt.datetime(2026, 7, 5, 22, 0, tzinfo=UTC))
    cs = [A.Candle(fri + dt.timedelta(hours=h), 1, 1, 1, 1) for h in range(0, 60)]
    assert all(market_open(c.t) for c in drop_closed_market(cs))


# ---------------------------------------------------------------- struktur


def _flat(n, p=100.0):
    return [(p, p + 0.5, p - 0.5, p)] * n


def _mk(rows, minutes=5):
    return Market([bar(i, *r, minutes=minutes) for i, r in enumerate(rows)], minutes, EngineConfig())


def test_bos_needs_candle_close_not_wick():
    rows = _flat(20) + [(100, 103, 99.5, 102.5)] + [(102, 102.5, 101, 101.5)] * 3 + [(101.5, 101.8, 99, 99.5)] * 4
    # swing high 103 pada indeks 20; wick ke 103.5 tapi close 102.9 -> bukan BOS
    rows += [(100, 103.5, 99.8, 102.9)]
    mk = _mk(rows)
    i = len(rows) - 1
    assert mk.structure[i].wick and mk.structure[i].wick["level"] == 103
    assert mk.structure[i].brk is None or mk.structure[i].brk["idx"] != i
    mk2 = _mk(rows[:-1] + [(100, 104, 99.8, 103.6)])  # close lepas 103 -> BOS bullish
    b = mk2.structure[i].brk
    assert b["idx"] == i and b["side"] == "BUY" and b["level"] == 103 and mk2.structure[i].state == "BUY"


def test_false_breakout_reverts_state():
    rows = _flat(20) + [(100, 103, 99.5, 102.5)] + [(102, 102.5, 101, 101.5)] * 3 + [(101.5, 101.8, 99, 99.5)] * 4
    rows += [(100, 104, 99.8, 103.6), (103.6, 103.7, 101.5, 102.0)]  # BOS kemudian close balik bawah 103
    mk = _mk(rows)
    st = mk.structure[-1]
    assert st.brk["false"] and st.state is None


def test_swing_labels_hh_hl(eng):
    mk = eng.markets["M5"]
    for p, price, label in mk.swing_highs[1:50]:
        prev = [s for s in mk.swing_highs if s[0] < p][-1]
        assert label == ("HH" if price > prev[1] else "LH")


# ---------------------------------------------------------------- candle


@pytest.mark.parametrize("prev,cur,side,name", [
    ((101, 101.2, 99.8, 100), (99.9, 102, 99.8, 101.8), "BUY", "Bullish Engulfing"),
    ((99, 100.2, 98.8, 100), (100.1, 100.2, 98, 98.2), "SELL", "Bearish Engulfing"),
    ((100, 100.5, 99.5, 100), (100, 100.3, 97, 100.2), "BUY", "Bullish Pin Bar"),
    ((100, 100.5, 99.5, 100), (100, 103, 99.7, 99.8), "SELL", "Bearish Pin Bar"),
])
def test_candle_patterns(prev, cur, side, name):
    rows = _flat(30) + [prev, cur]
    mk = _mk(rows)
    pats = [p for p, _ in M.candle_patterns(mk, len(rows) - 1, side)]
    assert name in pats
    other = "SELL" if side == "BUY" else "BUY"
    assert name not in [p for p, _ in M.candle_patterns(mk, len(rows) - 1, other)]


def test_weak_candle_rejected():
    rows = _flat(30) + [(100, 100.1, 99.95, 100.05)]
    c = M.candle(_mk(rows), len(rows) - 1, "BUY")
    assert not c.passed and "lemah" in c.detail


# ---------------------------------------------------------------- zon & liquidity


def test_demand_zone_fresh_then_tested_then_invalid():
    base = [(100, 100.4, 99.6, 100.1)] * 30
    leg = [(100, 100.3, 99.9, 100.2), (100.2, 104, 100.1, 103.8)]  # base 1 candle + impulse naik
    away = [(103.8, 105, 103.5, 104.8)] * 4
    back = [(104, 104.2, 100.2, 100.5)]  # sentuh zon (proximal ~100.2)
    rows = base + leg + away + back
    mk = _mk(rows)
    hit = mk.zone_hits[len(rows) - 1]["BUY"]
    assert hit is not None and hit.kind == "DEMAND" and hit.tests == 0
    rows2 = rows + [(100.5, 102, 100.4, 101.5)] * 2 + [(101.5, 101.6, 100.1, 100.3)]
    rows2 = rows2[:-3] + [(100.5, 102, 100.6, 101.5)] * 2 + [(101.5, 101.6, 100.1, 100.3)]
    mk2 = _mk(rows2)
    hit2 = mk2.zone_hits[len(rows2) - 1]["BUY"]
    assert hit2 is not None and hit2.tests == 1  # kali kedua: dah diuji
    rows3 = rows + [(100.5, 100.6, 99, 99.2)] + [(99.2, 100.3, 99.1, 100.2)]  # close bawah distal -> invalid
    mk3 = _mk(rows3)
    assert mk3.zone_hits[len(rows3) - 1]["BUY"] is None


def test_liquidity_sweep_of_previous_day_low():
    day1 = [(100, 101, 99, 100)] * 288  # Selasa: low 99
    day2 = [(100, 100.6, 99.6, 100.1)] * 20 + [(100, 100.2, 98.5, 99.8)]  # Rabu: wick bawah PDL, close atas
    rows = day1 + day2
    mk = _mk(rows)
    i = len(rows) - 1
    assert mk.day_levels[i] == (101, 99)
    sw = mk.sweeps[i]["BUY"]
    assert sw is not None and sw.name == "PDL" and sw.level == 99 and sw.extreme == 98.5
    rows_break = day1 + day2[:-1] + [(100, 100.2, 98.5, 98.7)]  # close bawah = break, bukan sweep
    assert _mk(rows_break).sweeps[i]["BUY"] is None


# ---------------------------------------------------------------- RSI / volume


def test_volume_module_not_applicable_without_data(eng):
    ev = next(e for e in eng.scan("M5", record_rejects=True) if e.confirmations)
    v = ev.conf("volume")
    assert v["enabled"] is False and v["points"] == 0
    assert "broker" in v["detail"]


def test_volume_module_with_tick_volume():
    cs = walk(400)
    for k, c in enumerate(cs):
        c.v = 100.0
    cs[-1].v = 300.0
    cs[-1].o, cs[-1].c = cs[-1].l + 0.1, cs[-1].h - 0.1
    mk = Market(cs, 5, EngineConfig())
    conf = M.volume(mk, len(cs) - 1, "BUY")
    assert conf.passed and "spike" in conf.detail


# ---------------------------------------------------------------- skor & keputusan


def test_score_is_weighted_and_in_range(eng):
    evs = eng.scan("M5", record_rejects=True)
    assert evs
    cfg = eng.cfg
    for ev in evs[:300]:
        assert 0 <= ev.score <= 100
        active = [c for c in ev.confirmations if c["enabled"]]
        total = sum(c["max"] for c in active)
        assert abs(ev.score - round(100 * sum(c["points"] for c in active) / total, 1)) < 0.2
        assert ev.band == cfg.band(ev.score)
        if ev.is_signal:
            assert ev.score >= cfg.min_score and not ev.reasons
        else:
            assert ev.reasons and ev.explanation.startswith("NO TRADE – WAIT FOR CONFIRMATION")


def test_signals_have_valid_risk(eng):
    sigs = eng.scan("M5") + eng.scan("M15")
    assert sigs, "data ujian patut hasilkan sekurang-kurangnya satu signal"
    for ev in sigs:
        risk = abs(ev.entry - ev.sl)
        floor = max(eng.cfg.sl_min_atr * ev.atr, eng.cfg.min_risk_price)
        assert floor - 1e-9 <= risk <= max(eng.cfg.sl_max_atr * ev.atr, eng.cfg.min_risk_price) + 1e-9
        sign = 1 if ev.side == "BUY" else -1
        assert sign * (ev.sl - ev.entry) < 0
        assert [round(sign * (t - ev.entry) / risk, 6) for t in ev.tps] == list(eng.cfg.tp_r)


def test_required_groups_block_signal():
    cfg = EngineConfig()
    m5 = walk()
    eng = Engine(build_markets(frames(m5), cfg), cfg)
    for ev in eng.scan("M5", record_rejects=True):
        c = {x["name"]: x for x in ev.confirmations}
        if ev.is_signal:
            assert c["candle"]["passed"] and (c["zones"]["passed"] or c["liquidity"]["passed"])


def test_disabling_module_removes_it_from_score(data):
    cfg = EngineConfig().with_modules({"ema", "candle"})
    cfg = replace(cfg, required=(), use_condition=False)
    eng = Engine(build_markets(frames(data), cfg), cfg)
    ev = eng.scan("M5", record_rejects=True)[0]
    assert {c["name"] for c in ev.confirmations if c["enabled"]} == {"ema", "candle"}


# ---------------------------------------------------------------- anti-repaint & MTF


def test_no_repaint_truncated_data_gives_same_evaluation(data):
    cfg = EngineConfig()
    full = Engine(build_markets(frames(data), cfg), cfg)
    for cut in (1500, 2200, 2999):
        part_data = data[:cut]
        part = Engine(build_markets(frames(part_data), cfg), cfg)
        i = cut - 1
        for side in ("BUY", "SELL"):
            a, b = full.evaluate("M5", i, side), part.evaluate("M5", i, side)
            assert (a.score, a.decision, a.reasons, a.sl, a.mtf) == (b.score, b.decision, b.reasons, b.sl, b.mtf)


def test_market_values_do_not_change_with_future_bars(data):
    cfg = EngineConfig()
    full = Market(data, 5, cfg)
    part = Market(data[:2000], 5, cfg)
    for i in range(1900, 2000):
        assert full.structure[i] == part.structure[i]
        assert full.zone_hits[i] == part.zone_hits[i]
        assert full.sweeps[i] == part.sweeps[i]
        assert full.atr_pct[i] == part.atr_pct[i]


def test_mtf_uses_only_closed_higher_timeframe_bars(eng):
    m5 = eng.markets["M5"]
    for htf in ("M15", "H1", "H4"):
        hi = eng.markets[htf]
        for i in range(0, len(m5), 37):
            j = eng.htf_index("M5", i, htf)
            close = m5.candles[i].t + dt.timedelta(minutes=5)
            if j is None:
                assert hi.candles[0].t + dt.timedelta(minutes=hi.minutes) > close
                continue
            assert hi.candles[j].t + dt.timedelta(minutes=hi.minutes) <= close
            if j + 1 < len(hi):
                assert hi.candles[j + 1].t + dt.timedelta(minutes=hi.minutes) > close


def test_mtf_ladder():
    eng = Engine({}, EngineConfig())
    assert eng.ladder("M5") == {"confirm": "M15", "bias": "H1", "context": "H4"}
    assert eng.ladder("H1") == {"confirm": "H4", "bias": "D1", "context": "W1"}


# ---------------------------------------------------------------- duplicate


def test_no_duplicate_signals_and_cooldown(eng):
    sigs = eng.scan("M5")
    keys = [s.key for s in sigs]
    assert len(keys) == len(set(keys))
    ids = [f"{s.zone}" for s in sigs if s.zone] + [f"{s.sweep}" for s in sigs if s.sweep]
    assert len(ids) == len(set(ids)), "zon/sweep yang sama tak boleh beri dua signal"
    last = {}
    for s in sigs:
        t = dt.datetime.strptime(s.time, "%Y-%m-%d %H:%M")
        if s.side in last:
            assert (t - last[s.side]).total_seconds() / 300 > eng.cfg.cooldown_bars
        last[s.side] = t


def test_memory_prevents_resend_across_runs(eng):
    mem = {}
    first = eng.scan("M5", memory=mem)
    again = eng.scan("M5", memory=mem)
    assert first and not again


# ---------------------------------------------------------------- simetri BUY / SELL


def test_buy_sell_mirror_symmetry(data):
    cfg = replace(EngineConfig(), use_condition=False)
    up = Engine(build_markets(frames(data), cfg), cfg)
    down = Engine(build_markets(frames(mirror(data)), cfg), cfg)
    checked = same = 0
    for i in range(400, len(data), 7):
        for side, other in (("BUY", "SELL"), ("SELL", "BUY")):
            a, b = up.evaluate("M5", i, side), down.evaluate("M5", i, other)
            checked += 1
            pa = [(c["name"], c["passed"]) for c in a.confirmations]
            pb = [(c["name"], c["passed"]) for c in b.confirmations]
            same += pa == pb and abs(a.score - b.score) < 0.5
    assert checked > 500 and same / checked > 0.97


# ---------------------------------------------------------------- simulasi & live shadow


def test_outcome_r_matches_trade_management():
    ev = [("TP1", 101), ("TP2", 102), ("TP3", 103), ("LOCK2", 102)]
    assert A.outcome_r("BUY", 100, 99, ev) == pytest.approx(0.25 + 0.5 + 0.75 + 0.5)
    assert A.outcome_r("BUY", 100, 99, [("SL", 99)]) == -1
    assert A.outcome_r("SELL", 100, 101, [("TP1", 99), ("BE", 100)]) == pytest.approx(0.25)


def test_backtest_simulator_uses_live_tracker(data):
    sim = B.Simulator(data, spread=0, slippage=0, commission=0)
    t = data[100].t.strftime("%Y-%m-%d %H:%M")
    e = data[100].c
    res = sim.run("M5", "BUY", t, e, e - 3, [e + 3, e + 6, e + 9], 8)
    assert res is not None and res["events"]
    assert res["r"] == pytest.approx(res["gross_r"])


def test_backtest_select_applies_threshold_and_dedup(eng):
    evs = B.raw_evaluations(eng, "M15")
    lo, hi = B.select(eng, evs, 55), B.select(eng, evs, 80)
    assert len(hi) <= len(lo)
    assert all(e.score >= 80 for e in hi)


def _sources(m5):
    return {"5min": m5, "1h": A.resample(m5, 60)}


def test_shadow_engine_never_posts_to_group(tmp_path, monkeypatch, data):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setenv("TELEGRAM_SIGNAL_CHAT_ID", "-100")
    monkeypatch.delenv("SIGNAL_ENGINE_CHAT_ID", raising=False)
    state = {}
    sent = []
    eng_sigs = 0
    with mock.patch.object(A, "send_message", side_effect=lambda *a, **k: sent.append(a)):
        for cut in range(2400, 3000, 3):  # simulasi run setiap candle baru
            m5 = data[:cut]
            now = m5[-1].t + dt.timedelta(minutes=6)
            A.run_engine(state, "XAU/USD", _sources(m5), now, ["M5", "M15"], dry_run=False)
    eng_sigs = sum(1 for r in A._history if r["type"] == "engine_eval" and r["decision"] == "SIGNAL")
    assert not sent
    keys = [r["time"] + r["tf"] + r["side"] for r in A._history if r["type"] == "engine_eval"]
    assert len(keys) == len(set(keys)), "setiap candle dinilai sekali sahaja"
    assert eng_sigs == len(state.get("engine_open", [])) + sum(1 for r in A._history if r["type"] == "engine_result")
    A._history.clear()


def test_shadow_preview_goes_only_to_preview_chat(monkeypatch, data):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setenv("SIGNAL_ENGINE_CHAT_ID", "777")
    cfg = EngineConfig()
    eng = Engine(build_markets(frames(data), cfg), cfg)
    sig = eng.scan("M5")[-1]
    cut = sig.index + 1
    now = data[cut - 1].t + dt.timedelta(minutes=6)
    sent = []
    with mock.patch.object(A, "send_message", side_effect=lambda tok, chat, text, *a, **k: sent.append(chat)):
        A.run_engine({}, "XAU/USD", _sources(data[:cut]), now, ["M5"], dry_run=False)
    assert sent and set(sent) == {"777"}
    A._history.clear()


def test_engine_message_has_all_fields(eng):
    sig = eng.scan("M5")[0]
    text = A.format_engine_message(sig, "XAU/USD")
    for word in ("XAUUSD", sig.side, "Market Price", "Entry Zone", "Stop Loss", "TP1", "TP2", "TP3",
                 "TP4: OPEN / TRAILING STOP", "Risk:Reward", "AI Confidence", "Market Condition", "EMA",
                 "Structure", "Liquidity", "Candle", "RSI", "Volume", "MTF", "SHADOW"):
        assert word in text, word
    assert A.visible_len(text) < 4096  # had mesej teks Telegram


def test_history_file_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "HISTORY_MAX", 5)
    p = tmp_path / "h.jsonl"
    A.append_history(p, [{"n": i} for i in range(3)])
    A.append_history(p, [{"n": i} for i in range(3, 9)])
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    assert [r["n"] for r in rows] == [4, 5, 6, 7, 8]


def test_live_results_recorded_on_close():
    A._history.clear()
    rec = {"key": "k", "symbol": "XAU/USD", "tf": "M5", "side": "BUY", "entry": 100.0, "sl": 99.0, "tp1": 101.0,
           "tp2": 102.0, "tp3": 103.0, "time": "2026-12-01 09:00", "checked": "2026-12-01 09:04", "stage": 0,
           "expire_h": 8, "msg_id": None}
    cs = [bar(109, 100, 101.5, 99.9, 101.2), bar(110, 101.2, 101.3, 99.8, 99.9)]  # TP1 kemudian BE
    A.update_open_signals({"open": [rec]}, "XAU/USD", cs, cs[-1].t + dt.timedelta(minutes=5), dry_run=True)
    row = A._history[-1]
    assert row["type"] == "live_result" and row["r"] == pytest.approx(0.25)
    A._history.clear()


def test_engine_mode_env(monkeypatch):
    monkeypatch.setenv("SIGNAL_ENGINE_MODE", "off")
    assert A.engine_mode() == "off"
    monkeypatch.setenv("SIGNAL_ENGINE_MODE", "")
    assert A.engine_mode() == "shadow"
