"""Konfigurasi enjin: semua setting indikator, wajaran skor dan threshold di satu tempat.

Override guna env (semua pilihan):
  SIGNAL_ENGINE_MODULES   cth "-volume" (matikan), "+volume" (hidupkan), atau senarai penuh "ema,structure,candle"
  SIGNAL_ENGINE_WEIGHTS   cth "structure=25,rsi=0"
  SIGNAL_ENGINE_<NAMA>    mana-mana medan skalar, cth SIGNAL_ENGINE_MIN_SCORE=75, SIGNAL_ENGINE_SL_MAX_ATR=2
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, replace

MODULES = ("ema", "structure", "zones", "liquidity", "candle", "rsi", "volume", "mtf")
DEFAULT_WEIGHTS = {"ema": 15, "structure": 20, "zones": 15, "liquidity": 15, "candle": 15,
                   "rsi": 5, "volume": 5, "mtf": 10}
# Volume OFF: Twelve Data tiada tick volume untuk XAU/USD. Mata volume diagihkan secara automatik
# (skor = mata lulus / jumlah wajaran modul yang aktif x 100).
DEFAULT_ENABLED = {m: m != "volume" for m in MODULES}


@dataclass
class EngineConfig:
    enabled: dict = field(default_factory=lambda: dict(DEFAULT_ENABLED))
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    # Kumpulan wajib: setiap kumpulan perlu sekurang-kurangnya satu modul aktif yang lulus.
    # Default: candle confirmation + lokasi (zon S&D/OB atau liquidity sweep).
    required: tuple = (("candle",), ("zones", "liquidity"))
    use_condition: bool = True  # klasifikasi pasaran boleh sekat trade (NO TRADE)
    # strict: hanya trade sehala keadaan pasaran. basic: sekat Sideways/Low Vol/volatiliti melampau dan
    # trade lawan Strong Trend sahaja.
    condition_mode: str = "strict"

    # ---- skor
    high: float = 85.0  # High Confluence
    good: float = 70.0  # Good Confluence
    weak: float = 55.0  # Weak Setup; bawah ini NO TRADE
    min_score: float = 70.0  # skor minimum untuk keluarkan signal

    # ---- EMA
    ema_fast: int = 20
    ema_mid: int = 50
    ema_slow: int = 200
    slope_bars: int = 5
    slope_min_atr: float = 0.10  # perubahan EMA50 dalam slope_bars (unit ATR) untuk dikira bertrend
    compression_atr: float = 0.25  # |EMA20-EMA50| < ini x ATR = EMA mampat

    # ---- market structure
    swing_n: int = 3  # swing disahkan selepas n candle di kanan
    break_recent_bars: int = 30
    false_break_bars: int = 3  # close balik ke dalam level dalam n candle = false breakout

    # ---- supply & demand / order block
    zone_impulse_atr: float = 1.0  # badan candle leg-out minimum
    zone_base_max: int = 4
    zone_base_body_atr: float = 0.5
    zone_max_age: int = 300
    zone_max_tests: int = 2  # zon diuji lebih dari ini dianggap lemah, tak digunakan
    zone_touch_atr: float = 0.1
    ob_lookback: int = 10

    # ---- liquidity
    equal_tol_atr: float = 0.1
    liq_lookback: int = 150
    sweep_bars: int = 6  # sweep mesti berlaku dalam n candle terakhir
    sessions: tuple = (("ASIA", 0, 7), ("LONDON", 7, 12), ("NEW YORK", 12, 21))

    # ---- candlestick
    candle_min_range_atr: float = 0.5
    strong_body: float = 0.6
    pin_wick: float = 0.6

    # ---- RSI (sokongan sahaja)
    rsi_period: int = 14
    rsi_ob: float = 70.0
    rsi_os: float = 30.0
    div_lookback: int = 40

    # ---- ATR (penapis, bukan mata)
    atr_period: int = 14
    vol_lookback: int = 200
    low_vol_pct: float = 0.10
    high_vol_pct: float = 0.90
    extreme_vol_pct: float = 0.98
    sl_buffer_atr: float = 0.3
    sl_min_atr: float = 1.2  # backtest Jan-Sep 2026: SL < 1.2 ATR paling banyak kena noise + kos
    sl_max_atr: float = 2.5
    min_risk_price: float = 4.0  # SL minimum 4.0 (40 pips gold) supaya kos (~0.5) tak makan R
    max_chase_atr: float = 1.0
    max_candle_atr: float = 3.0

    # ---- volume (bila data ada)
    vol_avg: int = 20
    vol_spike: float = 1.5
    vol_weak: float = 0.7

    # ---- multi-timeframe
    mtf_block_strong_conflict: bool = True

    # ---- trade
    tp_r: tuple = (1.0, 2.0, 3.0)
    cooldown_bars: int = 6

    def active(self, module: str) -> bool:
        return bool(self.enabled.get(module)) and self.weights.get(module, 0) > 0

    def band(self, score: float) -> str:
        if score >= self.high:
            return "HIGH CONFLUENCE"
        if score >= self.good:
            return "GOOD CONFLUENCE"
        if score >= self.weak:
            return "WEAK SETUP"
        return "NO TRADE"

    def validate(self) -> list[str]:
        errs = []
        unknown = (set(self.enabled) | set(self.weights)) - set(MODULES)
        if unknown:
            errs.append(f"modul tak dikenali: {', '.join(sorted(unknown))}")
        if any(w < 0 for w in self.weights.values()):
            errs.append("wajaran tak boleh negatif")
        if not any(self.active(m) for m in MODULES):
            errs.append("tiada modul aktif")
        if not (0 <= self.weak <= self.good <= self.high <= 100):
            errs.append("threshold mesti 0 <= weak <= good <= high <= 100")
        if not 0 <= self.min_score <= 100:
            errs.append("min_score mesti 0-100")
        if not self.ema_fast < self.ema_mid < self.ema_slow:
            errs.append("EMA mesti fast < mid < slow")
        if not 0 <= self.low_vol_pct < self.high_vol_pct <= self.extreme_vol_pct <= 1:
            errs.append("percentile volatiliti mesti low < high <= extreme (0-1)")
        if self.condition_mode not in ("strict", "basic"):
            errs.append("condition_mode mesti strict / basic")
        if not 0 < self.sl_min_atr <= self.sl_max_atr:
            errs.append("SL ATR mesti 0 < min <= max")
        if not self.tp_r or any(b <= a for a, b in zip(self.tp_r, self.tp_r[1:])) or self.tp_r[0] <= 0:
            errs.append("tp_r mesti menaik dan positif")
        for name in ("rsi_period", "atr_period", "swing_n", "slope_bars", "vol_lookback", "zone_base_max"):
            if getattr(self, name) < 1:
                errs.append(f"{name} mesti >= 1")
        for group in self.required:
            if any(m not in MODULES for m in group):
                errs.append(f"kumpulan wajib tak sah: {group}")
        return errs

    def with_modules(self, modules) -> "EngineConfig":
        """Salinan dengan hanya modul ini aktif (kumpulan wajib ditapis ikut modul aktif)."""
        mods = set(modules)
        return replace(self, enabled={m: m in mods for m in MODULES})


def _cast(value: str, like):
    if isinstance(like, bool):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(like, int):
        return int(value)
    if isinstance(like, float):
        return float(value)
    return value


def from_env(env=None, base: EngineConfig | None = None) -> EngineConfig:
    env = os.environ if env is None else env
    cfg = replace(base or EngineConfig())
    cfg.enabled = dict(cfg.enabled)
    cfg.weights = dict(cfg.weights)
    mods = (env.get("SIGNAL_ENGINE_MODULES") or "").replace(" ", "")
    if mods:
        parts = [p for p in mods.split(",") if p]
        if all(p[0] in "+-" for p in parts):
            for p in parts:
                cfg.enabled[p[1:].lower()] = p[0] == "+"
        else:
            cfg.enabled = {m: m in {p.lower() for p in parts} for m in MODULES}
    for part in (env.get("SIGNAL_ENGINE_WEIGHTS") or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            cfg.weights[k.strip().lower()] = float(v)
    for f in fields(cfg):
        if f.name in ("enabled", "weights", "required", "sessions", "tp_r"):
            continue
        raw = env.get("SIGNAL_ENGINE_" + f.name.upper())
        if raw not in (None, ""):
            setattr(cfg, f.name, _cast(raw, getattr(cfg, f.name)))
    raw = env.get("SIGNAL_ENGINE_TP_R")
    if raw:
        cfg.tp_r = tuple(float(x) for x in raw.split(","))
    errs = cfg.validate()
    if errs:
        raise ValueError("Config enjin tak sah: " + "; ".join(errs))
    return cfg
