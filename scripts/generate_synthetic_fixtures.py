"""Regenerate clearly labeled deterministic synthetic NSE-shaped fixtures."""

import gzip
import json
import math
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path


OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
IST = timezone(timedelta(hours=5, minutes=30))


def write_fixture(symbol: str, seed: int, start: date = date(2025, 9, 1), sessions: int = 60) -> None:
    timestamps = []
    columns = {name: [] for name in ("open", "high", "low", "close", "volume")}
    current = start
    session_number = 0
    while session_number < sessions:
        if current.weekday() < 5:
            base = 350.0 + seed * 140 + session_number * (0.17 if seed % 2 else -0.08)
            for index in range(75):
                stamp = datetime.combine(current, time(9, 15), IST) + timedelta(minutes=5 * index)
                wave = math.sin((session_number * 75 + index + seed) / 19.0) * 0.55
                drift = math.cos((index + seed) / 11.0) * 0.12
                opening = base + wave + drift
                closing = opening + math.sin(index / 3.0 + seed) * 0.18
                high = max(opening, closing) + 0.15
                low = min(opening, closing) - 0.15
                timestamps.append(int(stamp.timestamp()))
                columns["open"].append(round(opening, 2))
                columns["high"].append(round(high, 2))
                columns["low"].append(round(low, 2))
                columns["close"].append(round(closing, 2))
                columns["volume"].append(12000 + ((session_number * 31 + index * 17 + seed) % 9000))
            session_number += 1
        current += timedelta(days=1)
    payload = {
        "metadata": {
            "synthetic": True,
            "symbol": symbol,
            "interval": "5m",
            "timezone": "Asia/Kolkata",
            "sessions": sessions,
            "bars_per_session": 75,
            "note": "Generated synthetic data for offline software tests; not real market history.",
        },
        "chart": {
            "result": [{
                "meta": {"symbol": symbol + ".NS", "exchangeTimezoneName": "Asia/Kolkata", "synthetic": True},
                "timestamp": timestamps,
                "indicators": {"quote": [columns]},
            }],
            "error": None,
        },
    }
    OUT.mkdir(parents=True, exist_ok=True)
    destination = OUT / f"{symbol.lower()}_synthetic.json.gz"
    with destination.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            zipped.write(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    print(f"Wrote {destination} ({len(timestamps)} synthetic bars)")


if __name__ == "__main__":
    write_fixture("SYNTHA", 1)
    write_fixture("SYNTHB", 2)
