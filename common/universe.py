"""Load a user-maintained JSON or official-site-exported CSV universe."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def load_universe(path: Path) -> list[dict[str, str]]:
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        normalized = []
        for row in rows:
            lowered = {str(key).strip().lower(): (value or "").strip() for key, value in row.items()}
            symbol = lowered.get("symbol") or lowered.get("symbol name") or lowered.get("tradingsymbol")
            if symbol:
                normalized.append({"symbol": symbol.upper(), "name": lowered.get("name", ""),
                                   "sector": lowered.get("sector", "")})
        if not normalized:
            raise ValueError("CSV must have a symbol, Symbol Name, or tradingsymbol column")
        return normalized
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    symbols = data.get("symbols", [])
    if not isinstance(symbols, list):
        raise ValueError("Universe JSON 'symbols' must be a list")
    return [{"symbol": str(row["symbol"]).strip().upper(),
             "name": str(row.get("name", "")), "sector": str(row.get("sector", ""))}
            for row in symbols if isinstance(row, dict) and row.get("symbol")]
