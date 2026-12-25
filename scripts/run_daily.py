#!/usr/bin/env python3
"""Premarket checks and end-of-day causal NSE paper runs; known holidays are skipped."""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.market_profile import holiday_calendar, load_profile, session_is_configured

PAPERBOT_PATH = ROOT / "trader-paperbot" / "paperbot.py"
spec = importlib.util.spec_from_file_location("day_trader_paperbot", PAPERBOT_PATH)
paperbot = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(paperbot)
IST = ZoneInfo("Asia/Kolkata")
DEFAULT_SYMBOLS = ["RELIANCE.NS"]


def skip_reason(day: dt.date, holidays: dict) -> str | None:
    if day.weekday() >= 5:
        return "weekend"
    holiday = holidays.get(day.isoformat())
    if holiday:
        return f"holiday: {holiday}"
    return None


def configured_symbols(args: argparse.Namespace) -> list[str]:
    if args.symbol:
        return [item.upper() if item.upper().endswith(".NS") else item.upper() + ".NS" for item in args.symbol]
    env = os.environ.get("PAPERBOT_SYMBOLS", "")
    if env.strip():
        return [item.strip().upper() if item.strip().upper().endswith(".NS") else item.strip().upper() + ".NS"
                for item in env.split(",") if item.strip()]
    print("PAPERBOT_SYMBOLS is empty. Using default RELIANCE.NS.", file=sys.stderr)
    return list(DEFAULT_SYMBOLS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("premarket", "eod"))
    parser.add_argument("--date", help="session date; defaults to today in Asia/Kolkata")
    parser.add_argument("--symbol", nargs="+")
    parser.add_argument("--config", type=Path, default=paperbot.DEFAULT_CONFIG)
    parser.add_argument("--costs", type=Path)
    parser.add_argument("--flat-by")
    parser.add_argument("--offline", type=Path, help="offline bars file for one symbol")
    parser.add_argument("--output-dir", type=Path, help="collect dated journal, report and raw bars here")
    parser.add_argument("--now", help="pin current time for reproducible premarket checks")
    args = parser.parse_args(argv)
    try:
        day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(IST).date()
        profile = load_profile("nse")
        calendar = holiday_calendar(profile)
        holiday_map = {item["date"]: item.get("name", "holiday") for item in calendar.get("holidays", [])}
        session_is_configured(profile, day)
        reason = skip_reason(day, holiday_map)
        if reason:
            print(f"Skipping {day.isoformat()}: {reason}.")
            return 0
        settings = paperbot.load_controls(args.config)
        costs = args.costs or ROOT / settings["costs_file"]
        paperbot.verified_costs(costs)
        symbols = configured_symbols(args)
        if not symbols:
            raise paperbot.PaperbotError("set PAPERBOT_SYMBOLS=SYM1.NS,SYM2.NS or pass --symbol")
        flat_by = args.flat_by or settings["flat_by"]
        cutoff = paperbot.flat_time(flat_by)
        result = {"status": "ready", "command": args.command, "date": day.isoformat(),
                  "timezone": "Asia/Kolkata", "symbols": symbols, "flat_by": cutoff.isoformat(),
                  "data_source": "yahoo", "calendar_coverage_years": calendar.get("verified_years", []),
                  "caution": paperbot.CAUTION}
        specials = {item["date"]: item for item in calendar.get("special_sessions", [])}
        special = specials.get(day.isoformat())
        if special and special.get("close"):
            close_time = dt.time.fromisoformat(special["close"])
            if cutoff > close_time:
                raise paperbot.PaperbotError(
                    f"configured flat-by {cutoff.isoformat()} is after the special-session close {close_time.isoformat()}")
            result["special_session_close"] = close_time.isoformat()
        if args.command == "premarket":
            if args.now:
                now = dt.datetime.fromisoformat(args.now)
                if now.tzinfo is None:
                    now = now.replace(tzinfo=IST)
                result["checked_at"] = now.astimezone(IST).isoformat()
            print(json.dumps(result, indent=2))
            return 0
        summaries = []
        for symbol in symbols:
            if args.offline:
                bars = paperbot.load_bars(args.offline, symbol)
                source = "synthetic-fixture" if any(b.get("source") == "synthetic-fixture" for b in bars) else "offline-file"
            else:
                bars = paperbot.fetch_yahoo_bars(symbol)
                source = "yahoo"
            bars = [bar for bar in bars if paperbot.parse_timestamp(bar["timestamp"]).date() == day]
            session = paperbot.simulate_session(bars, day=day, symbol=symbol, data_source=source,
                                                controls=settings, costs=paperbot.verified_costs(costs),
                                                flat_by=flat_by)
            archive = paperbot.archive_bars(ROOT / settings["archive_dir"], day, symbol, bars)
            saved = paperbot.append_idempotent(ROOT / settings["journal_file"], session)
            try:
                archive_label = str(archive.relative_to(ROOT))
            except ValueError:
                archive_label = str(archive)
            summaries.append({"symbol": symbol, "saved": saved, "raw_archive": archive_label,
                              "closed_trades": len([t for t in session["trades"] if t["outcome"] != "open"]),
                              "pnl_after_costs_inr": session["pnl_after_costs_inr"],
                              "baseline": session["baseline"]})
        result["sessions"] = summaries
        if args.output_dir:
            folder = args.output_dir / day.isoformat()
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "daily-report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            journal = ROOT / settings["journal_file"]
            if journal.exists():
                shutil.copy2(journal, folder / "journal.json")
            for item in summaries:
                archive = Path(item["raw_archive"])
                if not archive.is_absolute():
                    archive = ROOT / archive
                shutil.copy2(archive, folder / archive.name)
        print(json.dumps(result, indent=2))
        paperbot.maybe_notify(f"NSE paperbot EOD {day}: " + "; ".join(
            f"{item['symbol']} ₹{item['pnl_after_costs_inr']:.2f} after costs" for item in summaries) +
            f". {paperbot.CAUTION}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, paperbot.CostConfigError) as exc:
        print(f"run_daily: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
