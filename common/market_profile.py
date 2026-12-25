"""Load and validate market-specific settings for the starter project."""

from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = ROOT / "profiles"
_WARNED_CALENDAR_YEARS: set[tuple[str, int]] = set()
_WARNED_EMPTY_CALENDARS: set[str] = set()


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
    no_entries_before: str | None
    no_entries_after: str | None
    data_source: str
    symbol_suffix: str
    enabled_skills: tuple[str, ...]
    verify: tuple[str, ...]
    source_path: Path
    liquidity_filter: dict[str, Any]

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


def validate_flat_by(flat_by: str, candidates: list[str], field: str = "flat_by") -> None:
    """Require flat-by to precede every candidate square-off by at least 10 minutes."""
    flat = _parse_time(flat_by, field)
    if not candidates:
        raise ValueError("dhan_square_off_candidates must contain at least one time")
    parsed = [_parse_time(candidate, "dhan_square_off_candidates") for candidate in candidates]
    earliest = min(parsed)
    flat_minutes = flat.hour * 60 + flat.minute
    earliest_minutes = earliest.hour * 60 + earliest.minute
    if flat_minutes > earliest_minutes - 10:
        raise ValueError(f"{field} {flat_by} must be at least 10 minutes earlier than earliest Dhan square-off candidate {earliest.isoformat(timespec='minutes')}")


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
        if "dhan_square_off_candidates" in data:
            validate_flat_by(data["default_flat_by"], data["dhan_square_off_candidates"], "default_flat_by")
        return MarketProfile(
            name=data["name"], timezone=zone, session_open=opened,
            session_close=closed, bar_minutes=minutes, bars_per_session=derived,
            currency=data["currency"], currency_symbol=data["currency_symbol"],
            tick_size=float(data["tick_size"]), holiday_file=data["holiday_file"],
            default_flat_by=data["default_flat_by"], data_source=data["data_source"],
            no_entries_before=data.get("no_entries_before"),
            no_entries_after=data.get("no_entries_after"),
            symbol_suffix=data["symbol_suffix"],
            enabled_skills=tuple(data["enabled_skills"]),
            verify=tuple(data.get("verify", [])),
            source_path=path,
            liquidity_filter=dict(data.get("liquidity_filter", {})),
        )
    except KeyError as exc:
        raise ValueError(f"Profile {selected!r} is missing required field {exc.args[0]!r}") from exc


def add_market_argument(parser: argparse.ArgumentParser) -> None:
    """Add the shared market selector to a command-line parser."""
    parser.add_argument("--market", choices=("us", "nse"), help="Market profile (defaults to TRADER_MARKET or us)")


def holiday_calendar(profile: MarketProfile) -> dict[str, Any]:
    """Read a profile holiday file and warn when it is empty or incomplete."""
    holiday_path = (profile.source_path.parent.parent / profile.holiday_file).resolve()
    try:
        holiday_path.relative_to(ROOT.resolve())
    except ValueError as exc:
        raise ValueError("Holiday file must stay inside the project directory") from exc
    try:
        data = json.loads(holiday_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        warnings.warn(f"Holiday calendar missing: {holiday_path}; session dates may be wrong", RuntimeWarning)
        return {"holidays": [], "special_sessions": []}
    if not data.get("holidays") and str(holiday_path) not in _WARNED_EMPTY_CALENDARS:
        _WARNED_EMPTY_CALENDARS.add(str(holiday_path))
        warnings.warn(
            f"Holiday calendar {holiday_path} has no dates; calendar may be incomplete",
            RuntimeWarning,
        )
    return data


def consume_market_argument(argv: list[str] | None = None) -> tuple[list[str], MarketProfile]:
    """Remove shared --market syntax from any CLI position and return its profile."""
    args = list(sys.argv[1:] if argv is None else argv)
    market = None
    index = 0
    while index < len(args):
        item = args[index]
        if item == "--market":
            if index + 1 >= len(args):
                raise ValueError("--market needs a profile name (us or nse)")
            market = args[index + 1]
            del args[index:index + 2]
        elif item.startswith("--market="):
            market = item.split("=", 1)[1]
            del args[index]
        else:
            index += 1
    return args, load_profile(market)


def consume_data_source_argument(argv: list[str]) -> tuple[list[str], str | None]:
    """Remove optional --data-source syntax from a legacy tool argument list."""
    args = list(argv)
    source = None
    index = 0
    while index < len(args):
        item = args[index]
        if item == "--data-source":
            if index + 1 >= len(args):
                raise ValueError("--data-source needs a name (yahoo or dhan)")
            source = args[index + 1]
            del args[index:index + 2]
        elif item.startswith("--data-source="):
            source = item.split("=", 1)[1]
            del args[index]
        else:
            index += 1
    return args, source


def activate_profile(namespace: dict[str, Any], profile: MarketProfile) -> None:
    """Apply common calendar, timezone, interval, and session values to a legacy tool."""
    calendar = holiday_calendar(profile)
    holidays = {item["date"]: item.get("name", "holiday") for item in calendar.get("holidays", [])}
    specials = {item["date"]: item.get("name", item.get("close", "special session"))
                for item in calendar.get("special_sessions", [])}
    namespace["MARKET_PROFILE"] = profile
    namespace["CURRENCY"] = profile.currency
    namespace["CURRENCY_SYMBOL"] = profile.currency_symbol
    namespace["TIME_LABEL"] = "IST" if profile.timezone.key == "Asia/Kolkata" else "ET"
    namespace["TIMEZONE_NAME"] = "IST" if profile.timezone.key == "Asia/Kolkata" else "New York"
    namespace["DATA_SOURCE_NAME"] = profile.data_source
    namespace["LIQUIDITY_FILTER"] = profile.liquidity_filter
    namespace["NYSE_HOLIDAYS"] = holidays
    namespace["NYSE_EARLY_CLOSE"] = specials
    for name, value in (("OPEN", profile.session_open), ("CLOSE", profile.session_close),
                        ("SESSION_BARS", profile.bars_per_session),
                        ("BAR_MIN", profile.bar_minutes), ("BAR_MINUTES", profile.bar_minutes),
                        ("INTERVAL", profile.bar_minutes * 60),
                        ("OPEN_MIN", profile.session_open.hour * 60 + profile.session_open.minute),
                        ("CLOSE_MIN", profile.session_close.hour * 60 + profile.session_close.minute)):
        if name in namespace:
            namespace[name] = value
    if "EARLY" in namespace:
        first_special = next(iter(calendar.get("special_sessions", [])), None)
        namespace["EARLY"] = _parse_time(first_special["close"], "special session close") if first_special and first_special.get("close") else profile.session_close
    else:
        first_special = next(iter(calendar.get("special_sessions", [])), None)
    if "EARLY_MIN" in namespace:
        early_time = _parse_time(first_special["close"], "special session close") if first_special and first_special.get("close") else profile.session_close
        namespace["EARLY_MIN"] = early_time.hour * 60 + early_time.minute
    if "TICK_SIZE" in namespace:
        namespace["TICK_SIZE"] = profile.tick_size
    defaults = namespace.get("DEFAULTS")
    if isinstance(defaults, dict):
        if profile.no_entries_before is not None:
            defaults["no_entries_before"] = profile.no_entries_before
        if profile.no_entries_after is not None:
            defaults["no_entries_after"] = profile.no_entries_after
        if "flat_by" in defaults:
            flat_by = profile.default_flat_by
            defaults["flat_by"] = flat_by if ":" in flat_by else None
    if profile.timezone.key == "Asia/Kolkata" and "DEFAULT_UNIVERSE" in namespace:
        namespace["DEFAULT_UNIVERSE"] = "profiles/nse_universe.json"
    if profile.timezone.key == "Asia/Kolkata":
        def yahoo_nse_symbol(symbol: str) -> str:
            upper = symbol.upper()
            return upper if upper.endswith(".NS") else upper + ".NS"
        if "to_yahoo" in namespace:
            namespace["to_yahoo"] = yahoo_nse_symbol
        if "yahoo_symbol" in namespace:
            namespace["yahoo_symbol"] = yahoo_nse_symbol

    def utc_to_local(value: datetime) -> datetime:
        aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
        return aware.astimezone(profile.timezone).replace(tzinfo=None)

    def local_to_utc(value: datetime) -> datetime:
        return value.replace(tzinfo=profile.timezone).astimezone(timezone.utc).replace(tzinfo=None)

    if "to_eastern" in namespace:
        namespace["to_eastern"] = utc_to_local
    if "eastern_to_utc" in namespace:
        namespace["eastern_to_utc"] = local_to_utc
    if "ts_to_eastern" in namespace:
        namespace["ts_to_eastern"] = lambda ts: utc_to_local(datetime.fromtimestamp(ts, tz=timezone.utc))

    original_day_check = namespace.get("_profile_base_trading_day", namespace.get("trading_day"))
    if callable(original_day_check):
        namespace["_profile_base_trading_day"] = original_day_check

        def profile_day_check(day: date) -> Any:
            session_is_configured(profile, day)
            return original_day_check(day)

        namespace["trading_day"] = profile_day_check


def session_is_configured(profile: MarketProfile, day: date) -> bool:
    """Warn for NSE calendar years without an official/user supplied entry."""
    if profile.name.lower().startswith("india") or profile.timezone.key == "Asia/Kolkata":
        calendar = holiday_calendar(profile)
        covered = set(calendar.get("verified_years", []))
        key = (profile.timezone.key, day.year)
        if day.year not in covered and key not in _WARNED_CALENDAR_YEARS:
            _WARNED_CALENDAR_YEARS.add(key)
            warnings.warn(
                f"NSE calendar has no verified coverage for {day.year}; it may be incomplete (checked {day.isoformat()})",
                RuntimeWarning,
            )
    return day.weekday() < 5
