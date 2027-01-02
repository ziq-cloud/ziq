"""Uji sama ada pelan Twelve Data benarkan WebSocket untuk XAU/USD. Cetak jawapan server sahaja, bukan API key."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time

URL = "wss://ws.twelvedata.com/v1/quotes/price?apikey="


async def check(key: str, symbols: str, seconds: int) -> int:
    import websockets

    ticks: dict[str, list[tuple[float, float]]] = {}
    async with websockets.connect(URL + key, open_timeout=20) as ws:
        print("sambungan: OK")
        await ws.send(json.dumps({"action": "subscribe", "params": {"symbols": symbols}}))
        end = beat = time.time()
        end += seconds
        while time.time() < end:
            if time.time() >= beat:
                await ws.send(json.dumps({"action": "heartbeat"}))
                beat = time.time() + 10
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            except asyncio.TimeoutError:
                continue
            if msg.get("event") == "price":
                seen = ticks.setdefault(msg["symbol"], [])
                seen.append((time.time(), time.time() - msg["timestamp"]))
                if len(seen) <= 3:
                    print(json.dumps(msg))
            elif msg.get("event") != "heartbeat":
                print(json.dumps(msg))
    for sym, t in ticks.items():
        lag = sorted(x[1] for x in t)
        print(f"{sym}: {len(t)} tick dalam {seconds}s, kelewatan median {lag[len(lag) // 2]:.1f}s")
    return 0 if "XAU/USD" in ticks else 3


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols", default="XAU/USD,BTC/USD")
    p.add_argument("--seconds", type=int, default=60)
    a = p.parse_args(argv)
    key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    if not key:
        print("Error: TWELVEDATA_API_KEY tiada", file=sys.stderr)
        return 2
    try:
        return asyncio.run(check(key, a.symbols, a.seconds))
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {type(exc).__name__}: {str(exc).replace(key, '***')}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
