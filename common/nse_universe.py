"""Validate NSE's official NIFTY 50 CSV and export scanner-ready Yahoo symbols."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any


EXPECTED_SYMBOLS = 50
REQUIRED_COLUMNS = ("company name", "industry", "symbol", "series", "isin code")
SPECIAL_SYMBOLS = {"BAJAJ-AUTO", "M&M", "TMPV"}


class NseUniverseError(ValueError):
    pass


def read_nifty50_csv(path: Path) -> list[dict[str, str]]:
    """Validate official columns/count/series/symbol uniqueness, preserving CSV order."""
    try:
        with Path(path).open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            headers = {str(name or "").strip().lower(): name for name in (reader.fieldnames or [])}
            missing = [name for name in REQUIRED_COLUMNS if name not in headers]
            if missing:
                raise NseUniverseError("NIFTY 50 CSV is missing columns: " + ", ".join(missing))
            raw_rows = list(reader)
    except OSError as exc:
        raise NseUniverseError(f"cannot read NSE CSV {path}: {exc}") from exc

    if len(raw_rows) != EXPECTED_SYMBOLS:
        raise NseUniverseError(f"expected exactly {EXPECTED_SYMBOLS} NIFTY 50 rows, found {len(raw_rows)}")
    entries: list[dict[str, str]] = []
    seen: set[str] = set()
    for line, row in enumerate(raw_rows, start=2):
        values = {key: str(row.get(original) or "").strip() for key, original in headers.items()}
        missing_values = [key for key in REQUIRED_COLUMNS if not values.get(key)]
        if missing_values:
            raise NseUniverseError(f"row {line} has empty required values: " + ", ".join(missing_values))
        symbol = values["symbol"].upper()
        if symbol in seen:
            raise NseUniverseError(f"duplicate NSE symbol {symbol} at row {line}")
        seen.add(symbol)
        if values["series"].upper() != "EQ":
            raise NseUniverseError(f"row {line} symbol {symbol} has series {values['series']!r}; expected EQ")
        entries.append({
            "symbol": symbol,
            "yahoo_symbol": symbol + ".NS",
            "name": values["company name"],
            "industry": values["industry"],
            "sector": values["industry"],
            "series": "EQ",
            "isin": values["isin code"].upper(),
        })
    absent = sorted(SPECIAL_SYMBOLS - seen)
    if absent:
        raise NseUniverseError("CSV is missing expected special tickers: " + ", ".join(absent))
    return entries


def build_nse_universe(input_csv: Path) -> dict[str, Any]:
    entries = read_nifty50_csv(input_csv)
    return {
        "exchange": "NSE",
        "index": "NIFTY 50",
        "source_file": Path(input_csv).name,
        "row_count": len(entries),
        "symbol_format": "Yahoo Finance ticker: SYMBOL.NS; symbol retains the NSE trading symbol",
        "symbols": entries,
    }


def write_nse_universe(input_csv: Path, output_json: Path) -> dict[str, Any]:
    document = build_nse_universe(input_csv)
    destination = Path(output_json)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, destination)
    return document
