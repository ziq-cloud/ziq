"""Jalankan V2 dalam mod shadow: rekod JSON ke v2_state/events.jsonl. Tak hantar apa-apa ke Telegram."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datetime as dt  # noqa: E402

from market_status import open_soon  # noqa: E402
from v2.runner import Runner, ask_claude  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--minutes", type=float, default=340)
    p.add_argument("--state-dir", default="v2_state")
    a = p.parse_args(argv)
    key = os.environ.get("TWELVEDATA_API_KEY", "").strip()
    if not key:
        print("Error: TWELVEDATA_API_KEY tiada", file=sys.stderr)
        return 2
    os.environ["TWELVEDATA_API_KEY"] = key
    end = time.monotonic() + a.minutes * 60
    while not open_soon(dt.datetime.now(dt.timezone.utc)):
        left = (end - time.monotonic()) / 60
        if left < 2 or not open_soon(dt.datetime.now(dt.timezone.utc), int(left)):
            print("Market tutup")
            return 0
        time.sleep(60)
    use_ai = bool(os.environ.get("ANTHROPIC_API_KEY")) and os.environ.get("V2_CLAUDE", "1") != "0"

    async def go():
        await Runner(Path(a.state_dir), key, claude=ask_claude if use_ai else None).run(end - time.monotonic())

    asyncio.run(go())
    return 0


if __name__ == "__main__":
    sys.exit(main())
