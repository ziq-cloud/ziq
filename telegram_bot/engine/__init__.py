"""ZIQFX AI Advanced Confirmation Engine.

Modul confirmation (setiap satu boleh ON/OFF dalam EngineConfig):
  ema        EMA 20/50/200: stack, slope, compression
  structure  swing HH/HL/LH/LL, BOS/CHOCH ikut close, false breakout
  zones      supply/demand + order block: fresh/tested, kekuatan, invalidation
  liquidity  BSL/SSL, equal high/low, PDH/PDL, high/low sesi lepas, sweep -> rejection -> shift
  candle     engulfing, hammer, shooting star, pin bar, rejection kuat
  rsi        momentum, divergence, overbought/oversold (sokongan sahaja)
  volume     tick volume (OFF secara default: Twelve Data tiada volume XAU/USD)
  mtf        penjajaran TF confirmation / bias / context
ATR bertindak sebagai penapis risiko (regime, SL dinamik, jangan kejar), bukan mata.
Keadaan pasaran (9 kelas) menentukan sama ada boleh trade langsung.

Semua kiraan guna candle yang dah tutup sahaja dan dikira secara berurutan (tiada look-ahead).
"""

from .config import MODULES, EngineConfig
from .engine import NO_TRADE, Engine, Evaluation, build_markets
from .market import drop_closed_market, market_open

__all__ = ["MODULES", "NO_TRADE", "EngineConfig", "Engine", "Evaluation", "build_markets", "drop_closed_market",
           "market_open"]
