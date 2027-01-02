"""Data V2: tick -> candle M1, REST dengan bajet, dan penjagaan candle M1/M5/M15 yang lengkap."""

from __future__ import annotations

import datetime as dt
from collections import deque

import auto_signal as A
from engine.market import market_open

from . import core

UTC = dt.timezone.utc
MIN = dt.timedelta(minutes=1)
KEEP = {"M1": 1500, "M5": 3000}  # candle yang dianalisis
MIN_TICKS = 3  # candle M1 dengan tick kurang dari ini tak dipercayai


def minute_of(epoch: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(epoch // 60 * 60, UTC)


class CandleBuilder:
    """Bina candle M1 dari tick. Candle dianggap lengkap hanya kalau sambungan hidup sejak sebelum ia bermula."""

    def __init__(self):
        self.cur: A.Candle | None = None
        self.ticks = 0
        self.whole = False  # minit semasa dilihat dari awal
        self.closed_until: dt.datetime | None = None

    def reset(self):
        self.cur, self.ticks, self.whole = None, 0, False

    def tick(self, t: dt.datetime, price: float) -> tuple[A.Candle, bool] | None:
        """t = minit tick. Pulangkan (candle, lengkap) bila minit sebelumnya baru tutup."""
        done = None
        if self.cur is not None:
            if t < self.cur.t:
                return None  # tick lewat untuk minit yang dah ditutup
            if t > self.cur.t:
                done = self._close()
        if self.cur is None:
            if self.closed_until is not None and t < self.closed_until:
                return done
            self.cur, self.ticks = A.Candle(t, price, price, price, price), 0
        c = self.cur
        c.h, c.l, c.c = max(c.h, price), min(c.l, price), price
        self.ticks += 1
        return done

    def flush(self, now: dt.datetime, grace: float = 2.0) -> tuple[A.Candle, bool] | None:
        """Tutup candle ikut jam kalau tick minit seterusnya belum sampai."""
        if self.cur is not None and now >= self.cur.t + MIN + dt.timedelta(seconds=grace):
            return self._close()
        return None

    def _close(self) -> tuple[A.Candle, bool]:
        c, ok = self.cur, self.whole and self.ticks >= MIN_TICKS
        self.cur, self.whole, self.closed_until = None, True, c.t + MIN
        return c, ok


class Budget:
    """Had request REST: seminit dan sehari (kongsi kuota 800 dengan bot live)."""

    def __init__(self, state: dict, per_day: int, per_min: int = 4):
        self.state, self.per_day, self.per_min = state, per_day, per_min
        self.recent: deque = deque()
        self.blocked_until = 0.0

    def take(self, now: float) -> bool:
        day = f"{dt.datetime.fromtimestamp(now, UTC):%Y-%m-%d}"
        d, used = self.state.get("rest") or ["", 0]
        used = used if d == day else 0
        while self.recent and now - self.recent[0] >= 60:
            self.recent.popleft()
        if now < self.blocked_until or used >= self.per_day or len(self.recent) >= self.per_min:
            return False
        self.recent.append(now)
        self.state["rest"] = [day, used + 1]
        return True

    def limited(self, now: float):
        self.blocked_until = now + 90


class Book:
    """Candle tutup M1 dan M5; M15 diterbitkan dari M5. Lubang data = `gap()`, signal ditahan hingga diisi."""

    def __init__(self):
        self.m1: list[A.Candle] = []
        self.m5: list[A.Candle] = []

    def merge_m1(self, rows: list[A.Candle], now: dt.datetime):
        """Gabung candle rasmi REST (menggantikan candle binaan tick pada minit sama)."""
        by = {c.t: c for c in self.m1}
        by.update({c.t: c for c in rows if c.t + MIN <= now and market_open(c.t)})
        self.m1 = [by[t] for t in sorted(by)][-5000:]
        self._extend()

    def seed_m5(self, rows: list[A.Candle], now: dt.datetime):
        self.m5 = [c for c in rows if c.t + 5 * MIN <= now and market_open(c.t)]
        self._extend()

    def add(self, c: A.Candle) -> bool:
        if not market_open(c.t) or (self.m1 and c.t <= self.m1[-1].t):
            return False
        self.m1.append(c)
        del self.m1[:-5000]
        self._extend()
        return True

    def _extend(self):
        """Tambah M5 hanya bila kelima-lima candle M1 ada."""
        if not self.m5 or not self.m1:
            return
        by = {c.t: c for c in self.m1[-1500:]}
        t, last = self.m5[-1].t + 5 * MIN, self.m1[-1].t
        while t + 4 * MIN <= last:
            if market_open(t):
                part = [by.get(t + k * MIN) for k in range(5)]
                if None in part:
                    return
                self.m5.append(A.Candle(t, part[0].o, max(x.h for x in part), min(x.l for x in part), part[-1].c))
            t += 5 * MIN
        del self.m5[:-5000]

    def gap(self, look: int = 60) -> bool:
        if len(self.m1) < 2 or not self.m5:
            return True
        tail = self.m1[-look:]
        for a, b in zip(tail, tail[1:]):
            t = a.t + MIN
            while t < b.t:
                if market_open(t):
                    return True
                t += MIN
        due = self.m1[-1].t + MIN - 5 * MIN  # M5 terakhir yang sepatutnya dah tutup
        due = dt.datetime.fromtimestamp(due.timestamp() // 300 * 300, UTC)
        return market_open(due) and self.m5[-1].t < due

    def frames(self) -> dict[str, list]:
        end = self.m1[-1].t + MIN
        m5 = self.m5[-KEEP["M5"]:]
        m15 = [c for c in A.resample(m5, 15) if c.t + 15 * MIN <= end]
        # candle M15 pertama mungkin separuh (tingkap bermula di tengah)
        return {"M1": self.m1[-KEEP["M1"]:], "M5": m5, "M15": m15[1:]}


def evaluate_latest(book: Book, cfg: core.V2Config):
    """Kira semua TF dan nilai candle M1 terakhir. Dijalankan dalam thread."""
    mk = core.build(book.frames())
    ts = core.times(mk)
    close = ts["M1"][-1] + MIN
    i5, i15 = core.closed_index(ts["M5"], 5, close), core.closed_index(ts["M15"], 15, close)
    return mk, core.evaluate(mk, len(ts["M1"]) - 1, i5, i15, cfg)
