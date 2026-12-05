"""Standard-library market data sources and defensive candle checks."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import time as clock
import urllib.error
import urllib.parse
import urllib.request
import warnings
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Protocol

from common.market_profile import MarketProfile


class DataSource(Protocol):
    name: str

    def get_bars(self, symbol: str, interval: str, range: str) -> list[dict[str, Any]]: ...


class YahooSource:
    """Yahoo chart endpoint client with a small disk cache and bounded retries."""

    name = "yahoo"

    def __init__(self, *, cache_dir: Path | None = None, timeout: float = 12.0,
                 retries: int = 2, cache_seconds: int = 600,
                 display_timezone: tzinfo = timezone.utc,
                 opener: Any = urllib.request.urlopen):
        self.cache_dir = cache_dir or Path(__file__).resolve().parent.parent / ".cache" / "yahoo"
        self.timeout = timeout
        self.retries = retries
        self.cache_seconds = cache_seconds
        self.display_timezone = display_timezone
        self.opener = opener

    def get_bars(self, symbol: str, interval: str, range: str) -> list[dict[str, Any]]:
        normalized = symbol.upper()
        if not normalized.endswith(".NS"):
            normalized += ".NS"
        key = hashlib.sha256(f"{normalized}|{interval}|{range}".encode()).hexdigest()
        cache_file = self.cache_dir / f"{key}.json"
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if clock.time() - cached["fetched_at"] <= self.cache_seconds:
                return self._decode(cached["payload"], normalized, self.display_timezone)
        except (OSError, ValueError, KeyError, TypeError):
            pass

        url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(normalized)
        url += "?" + urllib.parse.urlencode({"range": range, "interval": interval, "events": "div,splits"})
        request = urllib.request.Request(url, headers={"User-Agent": "day-trader-skill/0.1 (+offline-first research tool)"})
        last_error: Exception | None = None
        for attempt in __import__("builtins").range(self.retries + 1):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if payload.get("chart", {}).get("error"):
                    raise ValueError(f"Yahoo chart error for {normalized}: {payload['chart']['error']}")
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps({"fetched_at": clock.time(), "payload": payload}), encoding="utf-8")
                return self._decode(payload, normalized, self.display_timezone)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                if attempt < self.retries:
                    clock.sleep(min(0.5 * (2 ** attempt), 2.0))
        raise RuntimeError(f"Yahoo data request failed for {normalized}: {last_error}") from last_error

    @staticmethod
    def _decode(payload: dict[str, Any], symbol: str, display_timezone: tzinfo = timezone.utc) -> list[dict[str, Any]]:
        results = payload.get("chart", {}).get("result") or []
        if not results:
            raise ValueError(f"Yahoo returned no chart rows for {symbol}")
        result = results[0]
        timestamps = result.get("timestamp") or []
        quotes = result.get("indicators", {}).get("quote", [{}])[0]
        bars: list[dict[str, Any]] = []
        for index, epoch in enumerate(timestamps):
            values = {key: (quotes.get(key) or [None] * len(timestamps))[index]
                      for key in ("open", "high", "low", "close", "volume")}
            if any(value is None for value in values.values()):
                continue
            bars.append({
                "timestamp": datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone(display_timezone),
                **{key: float(values[key]) for key in ("open", "high", "low", "close")},
                "volume": int(values["volume"]), "symbol": symbol, "source": "yahoo",
            })
        return bars


class DhanSource:
    """Documented interface placeholder. The endpoint contract is not yet verified."""

    name = "dhan"

    def __init__(self, client: Any | None = None):
        if client is not None:
            self.client = client
        else:
            try:
                importlib.import_module("dhanhq")
            except ImportError as exc:
                raise RuntimeError("Dhan data source requires the optional 'dhanhq' package; install it only if you enable Dhan data") from exc
            if not os.environ.get("DHAN_CLIENT_ID") or not os.environ.get("DHAN_ACCESS_TOKEN"):
                raise RuntimeError("Dhan data source requires DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN environment variables")
            raise RuntimeError("Dhan historical-data adapter is disabled until its official request/response contract is verified")

    def get_bars(self, symbol: str, interval: str, range: str) -> list[dict[str, Any]]:
        raise RuntimeError("Dhan historical-data adapter is not implemented; select Yahoo instead")


def create_data_source(name: str, profile: MarketProfile, *, cache_dir: Path | None = None) -> DataSource:
    """Choose one source for a run; if Dhan is unavailable, warn and use Yahoo."""
    selected = name.lower()
    if selected == "yahoo":
        return YahooSource(cache_dir=cache_dir, display_timezone=profile.timezone)
    if selected == "dhan":
        try:
            return DhanSource()
        except RuntimeError as exc:
            warnings.warn(f"{exc}. Falling back to Yahoo for this run; source will not be mixed.", RuntimeWarning)
            return YahooSource(cache_dir=cache_dir, display_timezone=profile.timezone)
    raise ValueError(f"Unknown data source {name!r}; expected 'yahoo' or 'dhan'")


@dataclass(frozen=True)
class DataWarnings:
    warnings: tuple[str, ...]
    sessions: int


def validate_nse_bars(bars: list[dict[str, Any]], profile: MarketProfile,
                      *, expected_sessions: int | None = None) -> DataWarnings:
    """Report sparse sessions, gaps, zero volume, and out-of-session candles."""
    problems: list[str] = []
    by_day: dict[date, list[datetime]] = {}
    for bar in bars:
        stamp = bar.get("timestamp")
        if not isinstance(stamp, datetime):
            problems.append("bar has no datetime timestamp")
            continue
        local = profile.localize(stamp)
        by_day.setdefault(local.date(), []).append(local)
        if not profile.session_open <= local.time().replace(tzinfo=None) < profile.session_close:
            problems.append(f"bar outside session: {local.isoformat()}")
        try:
            if float(bar.get("volume", 0)) == 0:
                problems.append(f"zero-volume bar: {local.isoformat()}")
        except (TypeError, ValueError):
            problems.append(f"invalid volume: {local.isoformat()}")
    for day, stamps in by_day.items():
        ordered = sorted(stamps)
        if len(ordered) < profile.bars_per_session:
            problems.append(f"{day.isoformat()}: {len(ordered)} bars, expected {profile.bars_per_session}")
        for previous, current in zip(ordered, ordered[1:]):
            if current - previous != timedelta(minutes=profile.bar_minutes):
                problems.append(f"gap or duplicate on {day.isoformat()}: {previous.isoformat()} -> {current.isoformat()}")
    if expected_sessions is not None and len(by_day) < expected_sessions:
        problems.append(f"only {len(by_day)} sessions found, expected {expected_sessions}")
    for item in problems:
        warnings.warn(item, RuntimeWarning)
    return DataWarnings(tuple(problems), len(by_day))
