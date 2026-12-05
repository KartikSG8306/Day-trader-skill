"""Read explicitly synthetic fixtures for deterministic offline development."""

from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from common.data_sources import YahooSource


FIXTURE_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


class SyntheticFixtureSource:
    name = "synthetic-fixture"

    def __init__(self, fixture_dir: Path = FIXTURE_DIR):
        self.fixture_dir = fixture_dir

    def get_bars(self, symbol: str, interval: str = "5m", range: str = "60d") -> list[dict[str, Any]]:
        if interval != "5m":
            raise ValueError("Synthetic NSE fixtures contain only 5-minute bars")
        stem = symbol.upper().removesuffix(".NS").lower()
        path = self.fixture_dir / f"{stem}_synthetic.json.gz"
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
        if payload.get("metadata", {}).get("synthetic") is not True:
            raise ValueError(f"Refusing fixture without synthetic marker: {path}")
        normalized = symbol.upper()
        if not normalized.endswith(".NS"):
            normalized += ".NS"
        result = YahooSource._decode(payload, normalized, ZoneInfo("Asia/Kolkata"))
        return [{**bar, "source": self.name} for bar in result]
