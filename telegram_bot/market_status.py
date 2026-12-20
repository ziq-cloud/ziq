"""Exit 0 kalau market XAU/USD buka (atau buka dalam --within minit), 1 kalau tutup.

Guna dalam workflow untuk berhenti imbas dan tak sambung run bila market tutup (hujung minggu).
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine.market import market_open  # noqa: E402


def open_soon(now: dt.datetime, within_min: int = 0) -> bool:
    return any(market_open(now + dt.timedelta(minutes=m)) for m in range(0, within_min + 1, 5))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--within", type=int, default=0, help="anggap buka kalau market buka dalam n minit")
    args = p.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    return 0 if open_soon(now, args.within) else 1


if __name__ == "__main__":
    sys.exit(main())
