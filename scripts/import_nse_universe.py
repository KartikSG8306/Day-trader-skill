#!/usr/bin/env python3
"""Import the official 50-row NSE cash-equity constituent CSV into nse_universe.json."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.nse_universe import NseUniverseError, write_nse_universe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="official NSE index CSV, e.g. profiles/ind_nifty50list.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "profiles" / "nse_universe.json")
    args = parser.parse_args(argv)
    try:
        document = write_nse_universe(args.csv, args.output)
    except (OSError, NseUniverseError) as exc:
        print(f"import_nse_universe: {exc}", file=sys.stderr)
        return 2
    special = {row["symbol"]: row["yahoo_symbol"] for row in document["symbols"]
               if row["symbol"] in ("BAJAJ-AUTO", "M&M", "TMPV")}
    print(f"Imported {document['row_count']} unique EQ symbols from {args.csv} -> {args.output}")
    for source, yahoo in special.items():
        print(f"  {source} -> {yahoo}")
    print("Yahoo availability is checked separately: python scripts/check_yahoo_universe.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
