"""Enjin confirmation: gabung modul, klasifikasi pasaran, skor 0-100 dan keputusan signal."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

from . import modules as M
from .config import MODULES, EngineConfig
from .market import BUY, SELL, Market

TF_ORDER = ["M5", "M15", "H1", "H4", "D1", "W1"]
TF_MINUTES = {"M5": 5, "M15": 15, "H1": 60, "H4": 240, "D1": 1440, "W1": 10080}
MTF_ROLES = ("confirm", "bias", "context")  # M5 entry -> M15 confirm, H1 bias, H4 context
MTF_WEIGHTS = {"confirm": 0.3, "bias": 0.4, "context": 0.3}

CONDITIONS = {
    "STRONG_BULL": "Strong Bullish Trend", "STRONG_BEAR": "Strong Bearish Trend",
    "WEAK_BULL": "Weak Bullish Trend", "WEAK_BEAR": "Weak Bearish Trend",
    "SIDEWAYS": "Sideways Market", "HIGH_VOL": "High Volatility", "LOW_VOL": "Low Volatility",
    "REVERSAL": "Potential Reversal", "BREAKOUT": "Breakout Condition",
}
NO_TRADE = "NO TRADE – WAIT FOR CONFIRMATION"


@dataclass
class Condition:
    code: str
    side: str | None  # arah keadaan (trend/breakout/reversal), None untuk sideways/volatiliti
    allowed: tuple  # arah yang boleh trade
    note: str = ""

    @property
    def label(self) -> str:
        return CONDITIONS[self.code]


@dataclass
class Evaluation:
    tf: str
    side: str
    time: str  # waktu buka candle confirmation (UTC)
    index: int
    price: float
    score: float
    band: str
    condition: str
    decision: str  # SIGNAL / NO TRADE
    reasons: list = field(default_factory=list)  # sebab NO TRADE
    confirmations: list = field(default_factory=list)  # semua modul (lulus + gagal)
    mtf: dict = field(default_factory=dict)
    entry: float = 0.0
    sl: float = 0.0
    tps: list = field(default_factory=list)
    atr: float = 0.0
    volatility: str = "NORMAL"
    zone: str | None = None
    sweep: str | None = None
    explanation: str = ""

    @property
    def is_signal(self) -> bool:
        return self.decision == "SIGNAL"

    @property
    def key(self) -> str:
        return f"{self.tf}|{self.side}|{self.time}"

    def conf(self, name: str) -> dict | None:
        return next((c for c in self.confirmations if c["name"] == name), None)

    def to_dict(self) -> dict:
        return asdict(self)


def build_markets(candles_by_tf: dict, cfg: EngineConfig) -> dict[str, Market]:
    return {tf: Market(cs, TF_MINUTES[tf], cfg) for tf, cs in candles_by_tf.items() if cs}


class Engine:
    def __init__(self, markets: dict[str, Market], cfg: EngineConfig):
        self.markets = markets
        self.cfg = cfg
        self._maps: dict[tuple, list] = {}

    # ------------------------------------------------------------ MTF

    def ladder(self, tf: str) -> dict[str, str]:
        k = TF_ORDER.index(tf)
        return {role: TF_ORDER[k + 1 + n] for n, role in enumerate(MTF_ROLES) if k + 1 + n < len(TF_ORDER)}

    def htf_index(self, tf: str, i: int, htf: str) -> int | None:
        """Indeks candle HTF terakhir yang dah TUTUP bila candle tf ke-i tutup (tiada look-ahead)."""
        if htf not in self.markets:
            return None
        key = (tf, htf)
        if key not in self._maps:
            lo, hi = self.markets[tf], self.markets[htf]
            step, hstep = dt.timedelta(minutes=lo.minutes), dt.timedelta(minutes=hi.minutes)
            out, j = [], -1
            for c in lo.candles:
                close = c.t + step
                while j + 1 < len(hi.candles) and hi.candles[j + 1].t + hstep <= close:
                    j += 1
                out.append(j if j >= 0 else None)
            self._maps[key] = out
        return self._maps[key][i]

    @staticmethod
    def tf_trend(mk: Market, j: int) -> tuple[str | None, bool]:
        """Trend satu TF: (arah, kuat). Kuat = EMA tersusun penuh + struktur sehala."""
        f, m, s = mk.e_fast[j], mk.e_mid[j], mk.e_slow[j]
        if f is None or m is None:
            return None, False
        c = mk.candles[j].c
        st = mk.structure[j].state
        if c > m and f > m and st != SELL:
            return BUY, (s is None or m > s) and st == BUY
        if c < m and f < m and st != BUY:
            return SELL, (s is None or m < s) and st == SELL
        return None, False

    def mtf(self, tf: str, i: int, side: str) -> tuple[M.Confirmation, bool]:
        """Pulangkan (confirmation, strong_conflict)."""
        score = total = 0.0
        parts, info = [], {}
        against_strong = []
        for role, htf in self.ladder(tf).items():
            j = self.htf_index(tf, i, htf)
            if j is None:
                continue
            trend, strong = self.tf_trend(self.markets[htf], j)
            if trend is None and self.markets[htf].e_mid[j] is None:
                continue  # data HTF tak cukup: tak dinilai
            w = MTF_WEIGHTS[role]
            total += w
            info[htf] = trend
            if trend == side:
                score += w
                parts.append(f"{htf} ✅")
            elif trend is None:
                score += w / 2
                parts.append(f"{htf} ➖")
            else:
                parts.append(f"{htf} ❌")
                if strong and role in ("bias", "context"):
                    against_strong.append(htf)
        if not total:
            return M.Confirmation("mtf", False, 0.0, "data TF besar tiada"), False
        frac = score / total
        conflict = len(against_strong) == 2 or (len(against_strong) == 1 and len(info) == 1)
        detail = " | ".join(parts) + (f" (lawan struktur kuat {'/'.join(against_strong)})" if against_strong else "")
        return M.Confirmation("mtf", frac >= 0.6, round(frac, 3), detail, {"trends": info}), conflict

    # ------------------------------------------------------------ keadaan pasaran

    def condition(self, tf: str, i: int) -> Condition:
        mk, cfg = self.markets[tf], self.cfg
        f, m, s, a = mk.e_fast[i], mk.e_mid[i], mk.e_slow[i], mk.atr[i]
        vol = M.volatility(mk, i)["regime"]
        st = mk.structure[i]
        if None in (f, m, a):
            return Condition("SIDEWAYS", None, (), "data belum cukup")
        if vol == "EXTREME":
            return Condition("HIGH_VOL", None, (), "volatiliti melampau (berita/spike)")
        b = st.brk
        if b and not b["false"] and i - b["idx"] <= 2 and b["kind"] == "BOS" and b["range"] >= 1.2 * (mk.atr[b["idx"]] or a):
            return Condition("BREAKOUT", b["side"], (b["side"],), f"BOS {b['side']} dengan candle kuat")
        if b and not b["false"] and i - b["idx"] <= 10 and b["kind"] == "CHOCH":
            return Condition("REVERSAL", b["side"], (b["side"],), "CHOCH: struktur bertukar")
        for side in (BUY, SELL):
            sw = mk.sweeps[i][side]
            if sw and M._divergence(mk, i, side):
                return Condition("REVERSAL", side, (side,), f"sweep {sw.name} + RSI divergence")
        if vol == "HIGH":
            return Condition("HIGH_VOL", None, (BUY, SELL), "ATR tinggi: perlu skor High Confluence")
        if vol == "LOW":
            return Condition("LOW_VOL", None, (), "ATR rendah: pasaran perlahan")
        slope = (m - mk.e_mid[i - cfg.slope_bars]) / a if i >= cfg.slope_bars and mk.e_mid[i - cfg.slope_bars] else 0
        compressed = abs(f - m) < cfg.compression_atr * a
        price = mk.candles[i].c
        if s is not None:
            if f > m > s and slope >= cfg.slope_min_atr and st.state == BUY and price > s and not compressed:
                return Condition("STRONG_BULL", BUY, (BUY,))
            if f < m < s and slope <= -cfg.slope_min_atr and st.state == SELL and price < s and not compressed:
                return Condition("STRONG_BEAR", SELL, (SELL,))
        if compressed or abs(slope) < cfg.slope_min_atr / 2:
            return Condition("SIDEWAYS", None, (), "EMA mampat / slope rata")
        if f > m and st.state != SELL:
            return Condition("WEAK_BULL", BUY, (BUY,))
        if f < m and st.state != BUY:
            return Condition("WEAK_BEAR", SELL, (SELL,))
        return Condition("SIDEWAYS", None, (), "EMA dan struktur bercanggah")

    # ------------------------------------------------------------ penilaian

    def triggers(self, tf: str, i: int) -> list[str]:
        """Arah calon pada candle i: ada pattern candle atau candle tutup sehala."""
        mk = self.markets[tf]
        if i < 2 or not mk.atr[i]:
            return []
        return [s for s in (BUY, SELL) if M.candle_patterns(mk, i, s) or M.directional(mk, i, s)]

    def evaluate(self, tf: str, i: int, side: str) -> Evaluation:
        cfg, mk = self.cfg, self.markets[tf]
        c, a = mk.candles[i], mk.atr[i]
        confs: list[M.Confirmation] = []
        funcs = {"ema": M.ema_trend, "structure": M.structure, "zones": M.zones, "liquidity": M.liquidity,
                 "candle": M.candle, "rsi": M.rsi_momentum, "volume": M.volume}
        strong_conflict = False
        for name in MODULES:
            if name == "mtf":
                conf, strong_conflict = self.mtf(tf, i, side)
            else:
                conf = funcs[name](mk, i, side)
            confs.append(conf)
        active = {x.name: x for x in confs if cfg.active(x.name) and not x.info.get("na")}
        total_w = sum(cfg.weights[n] for n in active)
        score = 100 * sum(cfg.weights[n] * x.score for n, x in active.items()) / total_w if total_w else 0.0
        score = round(score, 1)
        reasons = []
        for group in cfg.required:
            on = [n for n in group if n in active]
            if on and not any(active[n].passed for n in on):
                reasons.append("wajib: " + " / ".join(on) + " tak lulus")
        cond = self.condition(tf, i)
        vol = M.volatility(mk, i)
        if cfg.use_condition and cfg.condition_mode == "basic":
            blocked = cond.code in ("SIDEWAYS", "LOW_VOL") or (cond.code == "HIGH_VOL" and not cond.allowed)
            against = cond.code in ("STRONG_BULL", "STRONG_BEAR") and cond.side != side
            if blocked or against:
                reasons.append(f"keadaan pasaran {cond.label}" + (f" ({cond.note})" if cond.note else ""))
        elif cfg.use_condition:
            if side not in cond.allowed:
                reasons.append(f"keadaan pasaran {cond.label}" + (f" ({cond.note})" if cond.note else ""))
            if cond.code == "HIGH_VOL" and score < cfg.high:
                reasons.append("volatiliti tinggi: skor bawah High Confluence")
        if "mtf" in active and cfg.mtf_block_strong_conflict and strong_conflict:
            reasons.append("lawan struktur TF besar yang kuat")
        if score < max(cfg.min_score, cfg.weak):
            reasons.append(f"skor {score:.0f} < {max(cfg.min_score, cfg.weak):.0f}")
        # ---- ATR: SL dinamik, jangan kejar
        entry = c.c
        buy = side == BUY
        zone = active.get("zones")
        liq = active.get("liquidity")
        refs = [c.l if buy else c.h]
        anchors = []
        if zone and zone.passed:
            refs.append(zone.info["distal"])
            anchors.append(zone.info["proximal"])
        if liq and liq.passed:
            refs.append(liq.info["extreme"])
            anchors.append(liq.info["level"])
        if not anchors and mk.e_fast[i] is not None:
            anchors.append(mk.e_fast[i])
        sl, tps = 0.0, []
        if a:
            sl = (min(refs) - cfg.sl_buffer_atr * a) if buy else (max(refs) + cfg.sl_buffer_atr * a)
            risk = abs(entry - sl)
            floor = max(cfg.sl_min_atr * a, cfg.min_risk_price)
            if risk < floor:
                sl = entry - floor if buy else entry + floor
                risk = floor
            if risk > max(cfg.sl_max_atr * a, cfg.min_risk_price):
                reasons.append(f"SL terlalu jauh ({risk / a:.1f} ATR)")
            chase = min(abs(entry - x) for x in anchors) if anchors else 0
            if chase > cfg.max_chase_atr * a:
                reasons.append(f"harga dah lari {chase / a:.1f} ATR dari level (jangan kejar)")
            if c.h - c.l > cfg.max_candle_atr * a:
                reasons.append("candle spike terlalu besar")
            sign = 1 if buy else -1
            tps = [entry + sign * r * risk for r in cfg.tp_r]
        else:
            reasons.append("ATR belum cukup data")
        ev = Evaluation(
            tf=tf, side=side, time=c.t.strftime("%Y-%m-%d %H:%M"), index=i, price=c.c, score=score,
            band=cfg.band(score), condition=cond.label, decision="NO TRADE" if reasons else "SIGNAL",
            reasons=reasons,
            confirmations=[{"name": x.name, "enabled": x.name in active, "passed": x.passed,
                            "points": round(cfg.weights[x.name] * x.score, 1) if x.name in active else 0.0,
                            "max": cfg.weights[x.name] if x.name in active else 0, "detail": x.detail,
                            "info": {k: v for k, v in x.info.items() if isinstance(v, (str, int, float, bool, type(None), list, dict))}}
                           for x in confs],
            mtf=next(x.info.get("trends", {}) for x in confs if x.name == "mtf"),
            entry=entry, sl=sl, tps=tps, atr=a or 0.0, volatility=vol["regime"],
            zone=zone.info.get("zone") if zone and zone.passed else None,
            sweep=liq.info.get("sweep") if liq and liq.passed else None,
        )
        ev.explanation = explain(ev)
        return ev

    def scan(self, tf: str, start: int = 0, end: int | None = None, record_rejects: bool = False,
             memory: dict | None = None) -> list[Evaluation]:
        """Imbas candle [start, end). `memory` (pilihan) kekal antara panggilan supaya live tak hantar dua kali."""
        mk = self.markets[tf]
        end = len(mk) if end is None else end
        mem = memory if memory is not None else {}
        out = []
        for i in range(max(start, 2), end):
            for side in self.triggers(tf, i):
                ev = self.evaluate(tf, i, side)
                if ev.is_signal:
                    self.accept(ev, mem)
                if ev.is_signal or record_rejects:
                    out.append(ev)
        return out

    def accept(self, ev: Evaluation, mem: dict) -> bool:
        """Elak signal berulang: cooldown per TF+arah, satu signal setiap zon/sweep. Kemas kini `mem`."""
        last = mem.setdefault("last", {})
        used = mem.setdefault("used", [])
        t = dt.datetime.strptime(ev.time, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
        prev = last.get(f"{ev.tf}|{ev.side}")
        if prev is not None:
            gap = (t - dt.datetime.fromisoformat(prev)).total_seconds() / 60 / TF_MINUTES[ev.tf]
            if gap <= self.cfg.cooldown_bars:  # termasuk candle lama (gap negatif)
                ev.decision = "NO TRADE"
                ev.reasons.append(f"cooldown {self.cfg.cooldown_bars} candle (signal {ev.side} baru keluar)")
        if ev.is_signal and any(x and f"{ev.tf}|{x}" in used for x in (ev.zone, ev.sweep)):
            ev.decision = "NO TRADE"
            ev.reasons.append("zon/sweep ini dah digunakan (elak entry berulang)")
        if not ev.is_signal:
            ev.explanation = explain(ev)
            return False
        last[f"{ev.tf}|{ev.side}"] = t.isoformat()
        used.extend(f"{ev.tf}|{x}" for x in (ev.zone, ev.sweep) if x)
        del used[:-500]
        return True


def explain(ev: Evaluation) -> str:
    ok = [c for c in ev.confirmations if c["enabled"] and c["passed"]]
    bad = [c for c in ev.confirmations if c["enabled"] and not c["passed"]]
    names = {"ema": "EMA", "structure": "struktur", "zones": "zon", "liquidity": "liquidity", "candle": "candle",
             "rsi": "RSI", "volume": "volume", "mtf": "MTF"}
    head = f"{ev.side} {ev.tf} kerana " + "; ".join(f"{names[c['name']]}: {c['detail']}" for c in ok) if ok else ""
    if not ev.is_signal:
        return f"{NO_TRADE}. Sebab: " + "; ".join(ev.reasons)
    tail = (" Belum lulus: " + ", ".join(names[c["name"]] for c in bad) + ".") if bad else ""
    return f"{head}. Keadaan pasaran: {ev.condition}.{tail}"
