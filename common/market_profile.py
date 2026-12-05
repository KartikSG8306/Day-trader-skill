"""Load and validate market-specific settings for the starter project."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = ROOT / "profiles"


@dataclass(frozen=True)
class MarketProfile:
    """Validated profile values with derived session length."""

    name: str
    timezone: ZoneInfo
    session_open: time
    session_close: time
    bar_minutes: int
    bars_per_session: int
    currency: str
    currency_symbol: str
    tick_size: float
    holiday_file: str
    default_flat_by: str
    data_source: str
    symbol_suffix: str
    enabled_skills: tuple[str, ...]
    verify: tuple[str, ...]

    def localize(self, value: datetime) -> datetime:
        """Attach the profile timezone to a naive datetime or convert an aware one."""
        if value.tzinfo is None:
            return value.replace(tzinfo=self.timezone)
        return value.astimezone(self.timezone)


def _parse_time(value: str, field: str) -> time:
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def load_profile(name: str | None = None, *, environ: dict[str, str] | None = None,
                 profiles_dir: Path | None = None) -> MarketProfile:
    """Load a profile. Selection precedence: explicit name, TRADER_MARKET, us."""
    env = os.environ if environ is None else environ
    selected = (name or env.get("TRADER_MARKET") or "us").lower()
    if not selected.replace("-", "").isalnum():
        raise ValueError(f"Invalid market profile name: {selected!r}")
    path = (profiles_dir or PROFILES_DIR) / f"{selected}.json"
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"Unknown market profile {selected!r} ({path} not found)") from exc

    try:
        zone = ZoneInfo(data["timezone"])
        opened = _parse_time(data["session_open"], "session_open")
        closed = _parse_time(data["session_close"], "session_close")
        minutes = int(data["bar_minutes"])
        duration = (closed.hour * 60 + closed.minute) - (opened.hour * 60 + opened.minute)
        if duration <= 0 or minutes <= 0 or duration % minutes:
            raise ValueError("Session duration must be positive and divisible by bar_minutes")
        derived = duration // minutes
        if int(data["bars_per_session"]) != derived:
            raise ValueError(
                f"{selected}: bars_per_session is {data['bars_per_session']}, but derives to {derived}"
            )
        return MarketProfile(
            name=data["name"], timezone=zone, session_open=opened,
            session_close=closed, bar_minutes=minutes, bars_per_session=derived,
            currency=data["currency"], currency_symbol=data["currency_symbol"],
            tick_size=float(data["tick_size"]), holiday_file=data["holiday_file"],
            default_flat_by=data["default_flat_by"], data_source=data["data_source"],
            symbol_suffix=data["symbol_suffix"],
            enabled_skills=tuple(data["enabled_skills"]),
            verify=tuple(data.get("verify", [])),
        )
    except KeyError as exc:
        raise ValueError(f"Profile {selected!r} is missing required field {exc.args[0]!r}") from exc


def add_market_argument(parser: argparse.ArgumentParser) -> None:
    """Add the shared market selector to a command-line parser."""
    parser.add_argument("--market", choices=("us", "nse"), help="Market profile (defaults to TRADER_MARKET or us)")
