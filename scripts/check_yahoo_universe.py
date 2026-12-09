#!/usr/bin/env python3
"""Probe every Yahoo ticker in profiles/nse_universe.json and report every failure."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.data_sources import YahooSource
from common.nse_universe import EXPECTED_SYMBOLS, NseUniverseError
from common.universe import load_universe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--universe", type=Path, default=ROOT / "profiles" / "nse_universe.json")
    parser.add_argument("--delay", type=float, default=0.2, help="seconds between requests (default 0.2)")
    args = parser.parse_args(argv)
    try:
        import json
        document = json.loads(args.universe.read_text(encoding="utf-8"))
        symbols = document.get("symbols", [])
        if len(symbols) != EXPECTED_SYMBOLS:
            raise NseUniverseError(f"expected {EXPECTED_SYMBOLS} symbols, found {len(symbols)}")
        tickers = [str(row.get("yahoo_symbol") or (row["symbol"] + ".NS")).upper() for row in symbols]
        if len(set(tickers)) != EXPECTED_SYMBOLS:
            raise NseUniverseError("universe contains duplicate Yahoo symbols")
        if any(not ticker.endswith(".NS") for ticker in tickers):
            raise NseUniverseError("every Yahoo symbol must end in .NS")
    except (OSError, ValueError, KeyError, TypeError, NseUniverseError) as exc:
        print(f"check_yahoo_universe: invalid universe: {exc}", file=sys.stderr)
        return 2
    if args.delay < 0:
        parser.error("--delay cannot be negative")

    failed: list[tuple[str, str]] = []
    passed = 0
    with tempfile.TemporaryDirectory(prefix="nse-yahoo-check-") as cache_dir:
        source = YahooSource(cache_dir=Path(cache_dir), timeout=15, retries=1, cache_seconds=0,
                             display_timezone=ZoneInfo("Asia/Kolkata"))
        for index, ticker in enumerate(tickers):
            try:
                bars = source.get_bars(ticker, "1d", "5d")
                if not bars:
                    raise RuntimeError("Yahoo returned no valid daily bars")
                if bars[0].get("symbol") != ticker:
                    raise RuntimeError(f"Yahoo response symbol mismatch: {bars[0].get('symbol')!r}")
                passed += 1
                print(f"PASS {ticker}: {len(bars)} daily bars")
            except Exception as exc:  # report this symbol and continue checking the remaining rows
                failed.append((ticker, str(exc)))
                print(f"FAIL {ticker}: {exc}")
            if args.delay and index + 1 < len(tickers):
                time.sleep(args.delay)
    print(f"Yahoo check summary: {passed}/{len(tickers)} passed, {len(failed)} failed")
    if failed:
        print("Failed Yahoo symbols:")
        for ticker, reason in failed:
            print(f"  {ticker}: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
