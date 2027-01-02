"""Analisis berurutan satu timeframe: indikator, struktur, zon dan liquidity.

Setiap nilai pada indeks i hanya guna candle 0..i (candle i dah tutup). Swing pada p hanya
diketahui selepas candle p+n tutup. Jadi memotong data selepas i tidak mengubah nilai pada i
(anti-repaint; diuji dalam tests/test_engine.py).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from .config import EngineConfig
from .indicators import atr, ema, rolling_percentile, rsi

BUY, SELL = "BUY", "SELL"
NEW_YORK = ZoneInfo("America/New_York")


@dataclass
class Structure:
    state: str | None = None  # BUY = struktur bullish, SELL = bearish
    brk: dict | None = None  # break terakhir: kind BOS/CHOCH, side, idx, level, false
    high: tuple | None = None  # swing high terakhir (idx, harga, label HH/LH)
    low: tuple | None = None  # swing low terakhir (idx, harga, label HL/LL)
    prev_high: tuple | None = None
    prev_low: tuple | None = None
    wick: dict | None = None  # wick lepas swing tapi close tak lepas (bukan BOS)


@dataclass
class Zone:
    zid: str
    side: str
    kind: str  # DEMAND / SUPPLY / BULLISH OB / BEARISH OB
    proximal: float
    distal: float
    created: int
    strength: float
    tests: int = 0
    last_touch: int = -10
    alive: bool = True


@dataclass
class Sweep:
    sid: str
    side: str  # arah trade selepas sweep: BUY = sweep SSL (low)
    level: float
    name: str  # PDL, SESSION LOW, EQL, SWING LOW ...
    idx: int
    extreme: float  # wick paling jauh
    trigger_high: float  # high/low candle sweep (untuk structure shift)


@dataclass
class Market:
    candles: list
    minutes: int
    cfg: EngineConfig
    volumes: list | None = None
    e_fast: list = field(default_factory=list)
    e_mid: list = field(default_factory=list)
    e_slow: list = field(default_factory=list)
    rsi: list = field(default_factory=list)
    atr: list = field(default_factory=list)
    atr_pct: list = field(default_factory=list)
    structure: list = field(default_factory=list)
    swing_highs: list = field(default_factory=list)  # (idx, harga, label) ikut masa disahkan
    swing_lows: list = field(default_factory=list)
    zone_hits: list = field(default_factory=list)  # setiap bar: {BUY: Zone|None, SELL: Zone|None}
    zone_near: list = field(default_factory=list)
    sweeps: list = field(default_factory=list)  # setiap bar: {BUY: Sweep|None, SELL: Sweep|None}
    liq_levels: list = field(default_factory=list)  # setiap bar: {"BSL": [...], "SSL": [...]}
    day_levels: list = field(default_factory=list)  # setiap bar: (PDH, PDL)
    active_zones: list = field(default_factory=list)  # zon yang masih sah selepas bar terakhir

    def __post_init__(self):
        c, cfg = self.candles, self.cfg
        closes = [x.c for x in c]
        self.e_fast = ema(closes, cfg.ema_fast)
        self.e_mid = ema(closes, cfg.ema_mid)
        self.e_slow = ema(closes, cfg.ema_slow)
        self.rsi = rsi(closes, cfg.rsi_period)
        self.atr = atr(c, cfg.atr_period)
        self.atr_pct = rolling_percentile(self.atr, cfg.vol_lookback)
        vols = [getattr(x, "v", None) for x in c]
        self.volumes = vols if any(v for v in vols) else None
        self._structure()
        self._zones()
        self._liquidity()

    def __len__(self):
        return len(self.candles)

    # ------------------------------------------------------------ struktur

    def _structure(self):
        c, n, cfg = self.candles, self.cfg.swing_n, self.cfg
        st = Structure()
        broken_h = broken_l = None  # idx swing yang dah dipecahkan
        for i in range(len(c)):
            p = i - n
            if p >= n:
                win = c[p - n : i + 1]
                if c[p].h >= max(x.h for x in win) and c[p].h > max(x.h for x in c[p - n : p]):
                    prev = st.high
                    label = "HH" if prev is None or c[p].h > prev[1] else "LH"
                    st.prev_high, st.high = prev, (p, c[p].h, label)
                    self.swing_highs.append(st.high)
                if c[p].l <= min(x.l for x in win) and c[p].l < min(x.l for x in c[p - n : p]):
                    prev = st.low
                    label = "HL" if prev is None or c[p].l > prev[1] else "LL"
                    st.prev_low, st.low = prev, (p, c[p].l, label)
                    self.swing_lows.append(st.low)
            x = c[i]
            st.wick = None
            # false breakout: close balik ke dalam level selepas BOS/CHOCH
            b = st.brk
            if b and not b["false"] and 0 < i - b["idx"] <= cfg.false_break_bars:
                if (x.c < b["level"]) if b["side"] == BUY else (x.c > b["level"]):
                    b = dict(b, false=True, false_idx=i)
                    st.brk, st.state = b, b["prev_state"]
            if st.high and broken_h != st.high[0] and x.h > st.high[1]:
                if x.c > st.high[1]:
                    kind = "CHOCH" if st.state == SELL else "BOS"
                    st.brk = {"kind": kind, "side": BUY, "idx": i, "level": st.high[1], "false": False,
                              "prev_state": st.state, "range": x.h - x.l}
                    st.state = BUY
                    broken_h = st.high[0]
                else:
                    st.wick = {"side": SELL, "level": st.high[1], "idx": i}  # wick sahaja: bukan BOS
            if st.low and broken_l != st.low[0] and x.l < st.low[1]:
                if x.c < st.low[1]:
                    kind = "CHOCH" if st.state == BUY else "BOS"
                    st.brk = {"kind": kind, "side": SELL, "idx": i, "level": st.low[1], "false": False,
                              "prev_state": st.state, "range": x.h - x.l}
                    st.state = SELL
                    broken_l = st.low[0]
                else:
                    st.wick = {"side": BUY, "level": st.low[1], "idx": i}
            self.structure.append(Structure(st.state, st.brk, st.high, st.low, st.prev_high, st.prev_low, st.wick))

    # ------------------------------------------------------------ zon S&D + order block

    def _zones(self):
        c, cfg = self.candles, self.cfg
        active: list[Zone] = []
        for i in range(len(c)):
            x, a = c[i], self.atr[i]
            hits = {BUY: None, SELL: None}
            near = {BUY: None, SELL: None}
            if a:
                for z in active:
                    if not z.alive or z.created >= i:
                        continue
                    buy = z.side == BUY
                    touched = (x.l <= z.proximal + cfg.zone_touch_atr * a) if buy else (x.h >= z.proximal - cfg.zone_touch_atr * a)
                    holds = (x.c > z.distal) if buy else (x.c < z.distal)
                    if touched and holds and z.tests < cfg.zone_max_tests:
                        best = hits[z.side]
                        if best is None or (z.tests, -z.strength) < (best.tests, -best.strength):
                            hits[z.side] = Zone(**{k: getattr(z, k) for k in z.__dataclass_fields__})
                    dist = (x.c - z.proximal) if buy else (z.proximal - x.c)
                    if 0 <= dist <= a and (near[z.side] is None or dist < near[z.side][1]):
                        near[z.side] = (z.kind, dist)
                    # kemas kini selepas bacaan (keadaan sebelum bar ini yang dipakai)
                    if touched:
                        if z.last_touch != i - 1:
                            z.tests += 1
                        z.last_touch = i
                    if not holds and touched:
                        z.alive = False  # close tembus distal = zon invalid
            self.zone_hits.append(hits)
            self.zone_near.append(near)
            if a:
                active.extend(self._new_zones(i, a, active))
            active = [z for z in active if z.alive and i - z.created <= cfg.zone_max_age]
        self.active_zones = [z for z in active if z.tests < cfg.zone_max_tests]

    def _new_zones(self, k: int, a: float, active: list[Zone]) -> list[Zone]:
        c, cfg = self.candles, self.cfg
        out = []
        x = c[k]
        body = x.c - x.o
        t = x.t.strftime("%Y%m%d%H%M")
        if abs(body) >= cfg.zone_impulse_atr * a:
            for nb in range(1, cfg.zone_base_max + 1):
                if k - nb < 1:
                    break
                base = c[k - nb : k]
                if any(abs(b.c - b.o) > cfg.zone_base_body_atr * a for b in base):
                    break
                hi, lo = max(b.h for b in base), min(b.l for b in base)
                if hi - lo > 1.5 * a:
                    continue
                if body > 0 and x.c > hi:
                    dep = (x.c - hi) / a
                    out.append(Zone(f"D@{t}", BUY, "DEMAND", max(max(b.o, b.c) for b in base), lo, k,
                                    min(1.0, 0.3 + dep / 3)))
                    break
                if body < 0 and x.c < lo:
                    dep = (lo - x.c) / a
                    out.append(Zone(f"S@{t}", SELL, "SUPPLY", min(min(b.o, b.c) for b in base), hi, k,
                                    min(1.0, 0.3 + dep / 3)))
                    break
        # order block: candle lawan terakhir sebelum pergerakan yang buat BOS/CHOCH pada bar ini
        b = self.structure[k].brk
        if b and b["idx"] == k:
            buy = b["side"] == BUY
            for j in range(k - 1, max(0, k - cfg.ob_lookback) - 1, -1):
                cj = c[j]
                if (cj.c < cj.o) if buy else (cj.c > cj.o):
                    dep = ((x.c - cj.h) if buy else (cj.l - x.c)) / a
                    if dep > 0:
                        out.append(Zone(f"OB@{t}", b["side"], "BULLISH OB" if buy else "BEARISH OB",
                                        cj.h if buy else cj.l, cj.l if buy else cj.h, k,
                                        min(1.0, 0.5 + dep / 3)))
                    break
        # elak zon bertindih (simpan yang lama)
        keep = []
        for z in out:
            lo, hi = sorted((z.proximal, z.distal))
            dup = False
            for o in active:
                if o.side != z.side or not o.alive:
                    continue
                olo, ohi = sorted((o.proximal, o.distal))
                inter = min(hi, ohi) - max(lo, olo)
                if inter > 0.5 * max(1e-9, min(hi - lo, ohi - olo)):
                    dup = True
                    break
            if not dup:
                keep.append(z)
        return keep

    # ------------------------------------------------------------ liquidity

    def _session(self, t) -> str | None:
        for name, start, end in self.cfg.sessions:
            if start <= t.hour < end:
                return name
        return None

    def _liquidity(self):
        c, cfg = self.candles, self.cfg
        day = None
        day_hi = day_lo = None
        pdh = pdl = None
        sess = None
        s_hi = s_lo = None
        prev_sess = None  # (nama, high, low)
        sh_ptr = sl_ptr = 0
        bsl: list[list] = []  # [harga, nama, idx, swept]
        ssl: list[list] = []
        recent = {BUY: None, SELL: None}
        taken_day = set()
        for i, x in enumerate(c):
            a = self.atr[i] or (x.h - x.l) or 1e-9
            d = x.t.date()
            if d != day:
                if day is not None:
                    pdh, pdl = day_hi, day_lo
                day, day_hi, day_lo = d, x.h, x.l
                taken_day = set()
            name = self._session(x.t)
            if name != sess:
                if sess is not None and s_hi is not None:
                    prev_sess = (sess, s_hi, s_lo)
                sess, s_hi, s_lo = name, x.h, x.l
            # swing baru yang disahkan pada bar ini jadi kolam liquidity
            while sh_ptr < len(self.swing_highs) and self.swing_highs[sh_ptr][0] + cfg.swing_n <= i:
                p, price, _ = self.swing_highs[sh_ptr]
                eq = any(not s[3] and abs(s[0] - price) <= cfg.equal_tol_atr * a for s in bsl)
                for s in bsl:
                    if not s[3] and abs(s[0] - price) <= cfg.equal_tol_atr * a:
                        s[1] = "EQUAL HIGHS"
                if not eq:
                    bsl.append([price, "SWING HIGH", p, False])
                sh_ptr += 1
            while sl_ptr < len(self.swing_lows) and self.swing_lows[sl_ptr][0] + cfg.swing_n <= i:
                p, price, _ = self.swing_lows[sl_ptr]
                eq = any(not s[3] and abs(s[0] - price) <= cfg.equal_tol_atr * a for s in ssl)
                for s in ssl:
                    if not s[3] and abs(s[0] - price) <= cfg.equal_tol_atr * a:
                        s[1] = "EQUAL LOWS"
                if not eq:
                    ssl.append([price, "SWING LOW", p, False])
                sl_ptr += 1
            bsl = [s for s in bsl if not s[3] and i - s[2] <= cfg.liq_lookback]
            ssl = [s for s in ssl if not s[3] and i - s[2] <= cfg.liq_lookback]
            levels_b = [(s[0], s[1]) for s in bsl]
            levels_s = [(s[0], s[1]) for s in ssl]
            if pdh is not None:
                if "PDH" not in taken_day:
                    levels_b.append((pdh, "PDH"))
                if "PDL" not in taken_day:
                    levels_s.append((pdl, "PDL"))
            if prev_sess is not None:
                tag = prev_sess[0]
                if "SH" + tag not in taken_day:
                    levels_b.append((prev_sess[1], f"HIGH SESI {tag}"))
                if "SL" + tag not in taken_day:
                    levels_s.append((prev_sess[2], f"LOW SESI {tag}"))
            self.liq_levels.append({"BSL": levels_b, "SSL": levels_s})
            # sweep: wick lepas level tapi close balik (rejection). Close tembus = break, bukan sweep.
            t = x.t.strftime("%Y%m%d%H%M")
            best = {BUY: None, SELL: None}
            for price, nm in levels_s:
                if x.l < price:
                    if x.c > price and (best[BUY] is None or _rank(nm) > _rank(best[BUY].name)):
                        best[BUY] = Sweep(f"SSL@{t}", BUY, price, nm, i, x.l, x.h)
                    _take(ssl, taken_day, price, nm, prev_sess)
            for price, nm in levels_b:
                if x.h > price:
                    if x.c < price and (best[SELL] is None or _rank(nm) > _rank(best[SELL].name)):
                        best[SELL] = Sweep(f"BSL@{t}", SELL, price, nm, i, x.h, x.l)
                    _take(bsl, taken_day, price, nm, prev_sess)
            for side in (BUY, SELL):
                if best[side]:
                    recent[side] = best[side]
                r = recent[side]
                if r is not None:
                    gone = (x.c < r.extreme) if side == BUY else (x.c > r.extreme)
                    if gone or i - r.idx > cfg.sweep_bars:
                        recent[side] = None  # sweep gagal (close tembus wick) atau dah lama
            self.sweeps.append(dict(recent))
            self.day_levels.append((pdh, pdl))
            if x.h > day_hi:
                day_hi = x.h
            if x.l < day_lo:
                day_lo = x.l
            if s_hi is not None:
                s_hi, s_lo = max(s_hi, x.h), min(s_lo, x.l)


_RANK = {"PDH": 5, "PDL": 5, "EQUAL HIGHS": 4, "EQUAL LOWS": 4}


def _rank(name: str) -> int:
    if name.startswith(("HIGH SESI", "LOW SESI")):
        return 3
    return _RANK.get(name, 1)


def _take(pool: list, taken_day: set, price: float, name: str, prev_sess) -> None:
    for s in pool:
        if s[0] == price:
            s[3] = True
    if name in ("PDH", "PDL"):
        taken_day.add(name)
    elif name.startswith(("HIGH SESI", "LOW SESI")) and prev_sess:
        taken_day.add(("SH" if name.startswith("HIGH") else "SL") + prev_sess[0])


def _easter(year: int) -> dt.date:
    """Ahad Easter (algoritma Gregorian tanpa nama)."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    month, day = divmod(h + k - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def holiday_closed(t) -> bool:
    """Cuti penuh pasaran emas (UTC): Krismas, Tahun Baru dan Good Friday."""
    md, h = (t.month, t.day), t.hour
    if (md == (12, 24) and h >= 19) or (md == (12, 25) and h < 23):  # 24 Dis tutup awal
        return True
    if (md == (12, 31) and h >= 22) or (md == (1, 1) and h < 23):
        return True
    good_friday = _easter(t.year) - dt.timedelta(days=2)
    return t.date() == good_friday or (t.date() == good_friday - dt.timedelta(days=1) and h >= 21)


def market_open(t) -> bool:
    """XAU/USD dagang Ahad 18:00 New York (22:00 UTC musim panas, 23:00 UTC musim sejuk) hingga Jumaat
    21:00 UTC, kecuali cuti. Twelve Data hantar candle mendatar (palsu) di luar waktu ini."""
    wd, h = t.weekday(), t.hour
    if wd == 5:
        return False
    if wd == 4 and h >= 21:
        return False
    if wd == 6 and (h < 22 or t.astimezone(NEW_YORK).hour < 18):
        return False
    return not holiday_closed(t)


def drop_closed_market(candles: list) -> list:
    return [c for c in candles if market_open(c.t)]
