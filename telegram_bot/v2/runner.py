"""Runner V2 (shadow): WebSocket -> candle M1 -> peraturan -> JSON. TIDAK hantar ke Telegram.

Tick hanya kemas kini candle dan semak zon/level (murah). Analisis penuh berjalan bila candle M1 tutup, dalam
thread. Claude dipanggil hanya selepas signal CONFIRMED dikeluarkan, jadi ia tak pernah melambatkan signal.

  python telegram_bot/v2_shadow.py --minutes 340 --state-dir v2_state
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import sys
import time
import urllib.error
from pathlib import Path

import auto_signal as A
from engine.market import BUY, market_open

from . import core
from .feed import MIN, UTC, Book, Budget, CandleBuilder, evaluate_latest, minute_of

WS_URL = "wss://ws.twelvedata.com/v1/quotes/price?apikey="
SYMBOL = "XAU/USD"
STALE_S = 30  # tiada tick selama ini semasa market buka = data lapuk, sambung semula
MAX_AGE = {"ws": 15, "rest": 50}  # saat selepas candle M1 tutup; lebih lama = tak jadi CONFIRMED
TRACK_H = 8


class Runner:
    def __init__(self, state_dir: Path, key: str, cfg: core.V2Config | None = None, url: str = WS_URL,
                 fetch=None, clock=time.time, claude=None):
        self.dir, self.key, self.url, self.clock = state_dir, key, url, clock
        self.cfg = cfg or core.V2Config()
        self.fetch = fetch or (lambda iv, n: A.fetch_candles(SYMBOL, iv, n))
        self.claude = claude
        try:
            self.state = json.loads((state_dir / "state.json").read_text())
        except (OSError, ValueError):
            self.state = {}
        self.mem = core.Memory(self.state.setdefault("memory", {}))
        self.budget = Budget(self.state, int(os.environ.get("V2_REST_PER_DAY") or "150"))
        self.book, self.builder = Book(), CandleBuilder()
        self.mk = None
        self.live_seen: set = set()
        self.connected = False
        self.last_tick = 0.0
        self.need_sync = True
        self.stats = {"tick": 0, "sambung": 0, "sync": 0, "candle": 0, "tertahan": 0}
        self.tasks: set = set()
        self.lock = asyncio.Lock()

    # ------------------------------------------------------------ output

    def now(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.clock(), UTC)

    def emit(self, row: dict, show: bool = True):
        row = {"at": self.now().isoformat(timespec="milliseconds"), **row}
        text = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        self.dir.mkdir(parents=True, exist_ok=True)
        with (self.dir / "events.jsonl").open("a") as f:
            f.write(text + "\n")
        if show:
            print(text, flush=True)

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / "state.tmp"
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.dir / "state.json")

    # ------------------------------------------------------------ REST

    async def rest(self, interval: str, size: int) -> list | None:
        if not self.budget.take(self.clock()):
            return None
        try:
            return await asyncio.wait_for(asyncio.to_thread(self.fetch, interval, size), 35)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                self.budget.limited(self.clock())
            print(f"REST {interval}: HTTP {exc.code}", file=sys.stderr, flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"REST {interval}: {type(exc).__name__}", file=sys.stderr, flush=True)
        return None

    async def sync(self) -> bool:
        """Isi lubang data dengan candle rasmi. Kali pertama: sejarah penuh M1 + M5."""
        if not self.book.m5:
            rows = await self.rest("5min", 5000)
            if rows is None:
                return False
            m1 = await self.rest("1min", 5000)
            if m1 is None:
                return False
            self.book.seed_m5(rows, self.now())
        else:
            m1 = await self.rest("1min", 1500)
            if m1 is None:
                return False
        self.book.merge_m1(m1, self.now())
        self.stats["sync"] += 1
        self.need_sync = self.book.gap()
        return not self.need_sync

    # ------------------------------------------------------------ analisis

    async def on_close(self, source: str):
        """Candle M1 baru tutup: jejak signal terbuka, nilai peraturan, keluarkan JSON."""
        async with self.lock:
            self.stats["candle"] += 1
            if self.need_sync or self.book.gap():
                self.need_sync = True
                self.stats["tertahan"] += 1
                return  # data tak lengkap: tiada signal
            self.follow()
            bar = self.book.m1[-1]
            self.mk, d = await asyncio.to_thread(evaluate_latest, self.book, self.cfg)
            self.live_seen = {x for x in self.live_seen if x[1] >= bar.t - 30 * MIN}
            if d is None or not d.confirmed:
                return
            age = (self.now() - (bar.t + MIN)).total_seconds()
            if age > MAX_AGE[source]:
                self.emit(d.to_json("STALE", age_s=round(age, 1), source=source))
                return
            if not self.mem.accept(d, self.cfg):
                return
            sid = f"V2|{d.side}|{d.time}"
            self.emit(d.to_json("CONFIRMED", id=sid, source=source, latency_s=round(age, 2)))
            self.state.setdefault("open", []).append({
                "key": sid, "side": d.side, "entry": d.entry, "sl": d.sl, "tp1": d.tps[0], "tp2": d.tps[1],
                "tp3": d.tps[2], "stage": 0, "time": d.time, "checked": d.time, "expire_h": TRACK_H, "hist": []})
            self.save()
            if self.claude:
                self.spawn(self.review(sid, d))

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def review(self, sid: str, d: core.Decision):
        """Ulasan Claude: maklumat tambahan sahaja, tak boleh cipta, tukar atau batalkan signal."""
        day = f"{self.now():%Y-%m-%d}"
        used = self.state.get("claude") or ["", 0]
        n = used[1] if used[0] == day else 0
        if n >= int(os.environ.get("V2_CLAUDE_PER_DAY") or "10"):
            return
        self.state["claude"] = [day, n + 1]
        t = time.monotonic()
        try:
            out = await asyncio.wait_for(asyncio.to_thread(self.claude, snapshot(self.mk, d)), 30)
        except Exception as exc:  # noqa: BLE001
            print(f"Ulasan Claude gagal: {type(exc).__name__}", file=sys.stderr, flush=True)
            return
        self.emit({"v": 2, "status": "REVIEW", "id": sid, "ai": out, "took_s": round(time.monotonic() - t, 1)})

    def follow(self):
        keep = []
        for rec in self.state.get("open", []):
            ev = A.track(rec, self.book.m1, self.now())
            rec["hist"] += [[k, round(p, 2)] for k, p in ev]
            if rec.get("closed"):
                self.emit({"v": 2, "status": "RESULT", "id": rec["key"], "events": [k for k, _ in rec["hist"]],
                           "r": round(A.outcome_r(rec["side"], rec["entry"], rec["sl"], rec["hist"]), 2)})
            else:
                keep.append(rec)
        self.state["open"] = keep

    def live(self, price: float):
        """Pengesanan dalam candle: harga masuk zon / lepas level liquidity. Status LIVE, BUKAN signal."""
        if not self.mk or self.need_sync:
            return
        m5, bar = self.mk["M5"], self.builder.cur.t
        side = core.trend(self.mk["M15"], len(self.mk["M15"]) - 1)
        if side is None:
            return
        hits = [(z.zid, f"masuk {z.kind} M5") for z in m5.active_zones
                if z.side == side and min(z.proximal, z.distal) <= price <= max(z.proximal, z.distal)]
        pool = "SSL" if side == BUY else "BSL"
        hits += [(f"{pool}@{lv:.2f}", f"lepas {name} M5 (sweep belum sah)") for lv, name in m5.liq_levels[-1][pool]
                 if (price < lv if side == BUY else price > lv)]
        for key, why in hits:
            if not any(k == key for k, _ in self.live_seen):
                self.live_seen.add((key, bar))
                self.emit({"v": 2, "symbol": SYMBOL, "status": "LIVE", "side": side, "price": round(price, 2),
                           "event": why, "note": "candle belum tutup, bukan signal"}, show=False)

    # ------------------------------------------------------------ sumber data

    async def stream(self):
        """WebSocket dengan sambung semula (backoff 1-60 saat)."""
        import websockets

        wait = 1
        while True:
            try:
                async with websockets.connect(self.url + self.key, open_timeout=20, close_timeout=2) as ws:
                    await ws.send(json.dumps({"action": "subscribe", "params": {"symbols": SYMBOL}}))
                    self.builder.reset()
                    self.last_tick, beat = self.clock(), 0.0
                    while True:
                        if self.clock() >= beat:
                            await ws.send(json.dumps({"action": "heartbeat"}))
                            beat = self.clock() + 10
                        try:
                            msg = json.loads(await asyncio.wait_for(ws.recv(), 2))
                        except asyncio.TimeoutError:
                            msg = {}
                        if msg.get("event") == "price" and msg.get("symbol") == SYMBOL:
                            if not self.connected:
                                self.connected, wait = True, 1
                                self.stats["sambung"] += 1
                            self.last_tick = self.clock()
                            self.on_tick(float(msg["price"]), float(msg["timestamp"]))
                        elif msg.get("event") == "subscribe-status" and msg.get("fails"):
                            raise RuntimeError("langganan ditolak")
                        if self.clock() - self.last_tick > STALE_S and market_open(self.now()):
                            raise TimeoutError("tiada tick")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001  jangan cetak exc: URL mengandungi API key
                print(f"WebSocket putus: {type(exc).__name__}", file=sys.stderr, flush=True)
            self.connected, self.need_sync = False, True
            await asyncio.sleep(wait)
            wait = min(60, wait * 2)

    def on_tick(self, price: float, ts: float):
        self.stats["tick"] += 1
        self.take_bar(self.builder.tick(minute_of(ts), price))
        if self.builder.cur is not None:
            self.live(price)

    def take_bar(self, done):
        if done is None:
            return
        bar, whole = done
        if not whole:
            self.need_sync = True  # candle separuh: tunggu candle rasmi
        elif self.book.add(bar):
            self.spawn(self.on_close("ws"))

    async def housekeeping(self):
        """Tutup candle ikut jam, isi lubang data, dan jadi sumber sandaran bila WebSocket putus."""
        next_poll, next_save = 0.0, self.clock() + 300
        while True:
            await asyncio.sleep(0.5)
            now = self.clock()
            if self.connected:
                self.take_bar(self.builder.flush(self.now()))
            # candle rasmi muncul ~15-25 saat selepas tutup
            if now >= next_poll and now % 60 >= 22 and market_open(self.now()) and (self.need_sync or not self.connected):
                next_poll = now + self.poll_gap()
                before = self.book.m1[-1].t if self.book.m1 else None
                async with self.lock:
                    await self.sync()
                if not self.connected and before and self.book.m1[-1].t > before:
                    await self.on_close("rest")
            if now >= next_save:
                next_save = now + 300
                self.save()

    def poll_gap(self) -> float:
        """REST: setiap minit bila harga dekat zon atau WebSocket hidup tapi perlu isi data; selain itu 10 minit."""
        if self.connected or not self.mk or not self.book.m1:
            return 55
        m5 = self.mk["M5"]
        px, a = self.book.m1[-1].c, m5.atr[-1] or 0
        side = core.trend(self.mk["M15"], len(self.mk["M15"]) - 1)
        in_hours = self.cfg.session[0] <= self.now().hour < self.cfg.session[1]
        near = in_hours and any(z.side == side and abs(px - z.proximal) <= 1.5 * a for z in m5.active_zones)
        return 55 if near else 595

    async def run(self, seconds: float):
        jobs = [asyncio.create_task(self.stream()), asyncio.create_task(self.housekeeping())]
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end and market_open(self.now()):
                done, _ = await asyncio.wait(jobs, timeout=min(5, max(0.01, end - time.monotonic())),
                                             return_when=asyncio.FIRST_EXCEPTION)
                for t in done:
                    t.result()  # bug dalam tugas: gagalkan run, jangan senyap
        finally:
            for t in jobs:
                t.cancel()
            await asyncio.gather(*jobs, *self.tasks, return_exceptions=True)
            self.save()
            self.emit({"v": 2, "status": "RUN", **self.stats, "rest_hari_ini": (self.state.get("rest") or ["", 0])[1],
                       "terbuka": len(self.state.get("open", []))})


# ---------------------------------------------------------------- Claude


def snapshot(mk: dict, d: core.Decision) -> dict:
    """Ringkasan padat untuk Claude: tiada tick mentah."""
    out = {"signal": d.to_json("CONFIRMED"), "tf": {}}
    for tf, m in mk.items():
        st = m.structure[-1]
        out["tf"][tf] = {
            "ohlc": [[round(x, 2) for x in (c.o, c.h, c.l, c.c)] for c in m.candles[-6:]],
            "ema": [core._r(x[-1]) for x in (m.e_fast, m.e_mid, m.e_slow)],
            "rsi": core._r(m.rsi[-1]), "atr": core._r(m.atr[-1]),
            "struktur": st.state, "break": [st.brk["kind"], st.brk["side"], st.brk["false"]] if st.brk else None}
    px, m5 = d.price, mk["M5"]
    out["zon"] = [[z.kind, round(z.proximal, 2), round(z.distal, 2), z.tests]
                  for z in sorted(m5.active_zones, key=lambda z: abs(z.proximal - px))[:4]]
    out["liquidity"] = {k: [[round(p, 2), n] for p, n in sorted(v, key=lambda x: abs(x[0] - px))[:3]]
                        for k, v in m5.liq_levels[-1].items()}
    return out


def ask_claude(data: dict) -> dict:
    import anthropic

    client = anthropic.Anthropic(timeout=25, max_retries=0)
    resp = client.beta.messages.create(
        model=A.MODEL, max_tokens=1500, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": {
            "type": "object", "additionalProperties": False, "required": ["setuju", "risiko"],
            "properties": {"setuju": {"type": "boolean"}, "risiko": {"type": "string"}}}}},
        system="Kau penyemak setup XAUUSD. Peraturan dah luluskan signal; kau tak boleh ubah entry, SL atau TP. "
               "setuju: adakah data menyokong setup. risiko: satu ayat Bahasa Melayu, risiko terbesar.",
        messages=[{"role": "user", "content": json.dumps(data, separators=(",", ":"))}])
    if resp.stop_reason != "end_turn":
        raise RuntimeError(str(resp.stop_reason))
    return json.loads("".join(b.text for b in resp.content if b.type == "text"))
