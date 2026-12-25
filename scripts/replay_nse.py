#!/usr/bin/env python3
"""Replay one NSE symbol or the NIFTY 50 over completed sessions."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.market_profile import holiday_calendar, load_profile

spec = importlib.util.spec_from_file_location("nse_paperbot", ROOT / "trader-paperbot" / "paperbot.py")
bot = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(bot)
IST = ZoneInfo("Asia/Kolkata")


def config_hash(paths: dict[str, Path]) -> str:
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def summarize(sessions: list[dict]) -> dict:
    sensitivity = {}
    for ticks in ("1", "2", "3"):
        count = sum(s["cost_sensitivity_ticks_per_side"][ticks]["trades"] for s in sessions)
        pnl = sum(s["cost_sensitivity_ticks_per_side"][ticks]["pnl_after_costs_inr"] for s in sessions)
        sensitivity[ticks] = {"trades": count, "pnl_after_costs_inr": round(pnl, 2),
                              "expectancy_after_costs_inr": round(pnl / count, 2) if count else None}
    baselines = [s["baseline"]["pnl_after_costs_inr"] for s in sessions if s["baseline"]]
    comparable = [s for s in sessions if s["baseline"]]
    expectancy = sensitivity["2"]["expectancy_after_costs_inr"]
    return {"sessions": len(sessions), "cost_sensitivity_ticks_per_side": sensitivity,
            "baseline_sessions": len(baselines), "baseline_pnl_after_costs_inr": round(sum(baselines), 2),
            "strategy_pnl_on_baseline_sessions_inr": round(sum(s["pnl_after_costs_inr"] for s in comparable), 2),
            "setup_cost_warning": ("after-cost expectancy is not positive at 2 ticks"
                                   if expectancy is not None and expectancy <= 0 else None),
            "caution": bot.CAUTION}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--symbol", help="one Yahoo NSE ticker")
    selection.add_argument("--universe", type=Path, help="NIFTY 50 universe JSON")
    window = parser.add_mutually_exclusive_group(required=True)
    window.add_argument("--date", type=dt.date.fromisoformat, help="one completed session date")
    window.add_argument("--days", type=int, help="last N completed dates present in the data")
    parser.add_argument("--offline", action="store_true", help="read local daily archives only")
    parser.add_argument("--archive-dir", type=Path, default=ROOT / "trader/raw-bars")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/nse-replay")
    parser.add_argument("--config", type=Path, default=bot.DEFAULT_CONFIG)
    args = parser.parse_args(argv)
    if args.days is not None and args.days < 1:
        parser.error("--days must be positive")
    try:
        controls = bot.load_controls(args.config)
        costs_path = ROOT / controls["costs_file"]
        costs = bot.verified_costs(costs_path)
        digest = config_hash({"paperbot": args.config, "costs": costs_path, "nse": ROOT / "profiles/nse.json"})
        symbols = ([args.symbol.upper()] if args.symbol else
                   [row["yahoo_symbol"] for row in bot.read_json(args.universe)["symbols"]])
        symbols = [s if s.endswith(".NS") else s + ".NS" for s in symbols]
        calendar = holiday_calendar(load_profile("nse"))
        holidays = {item["date"] for item in calendar.get("holidays", [])}
        now = dt.datetime.now(IST)

        def completed(day: dt.date) -> bool:
            return (day.weekday() < 5 and day.isoformat() not in holidays
                    and (day < now.date() or (day == now.date() and now.time() >= dt.time(15, 30))))

        data, errors = {}, []
        for symbol in symbols:
            try:
                if args.offline:
                    rows = []
                    for file in sorted(args.archive_dir.glob(f"*/{symbol}-5m.json.gz")):
                        rows.extend(bot.load_bars(file, symbol))
                else:
                    rows = bot.fetch_yahoo_bars(symbol, "60d")
                by_day = {}
                for row in rows:
                    day = bot.parse_timestamp(row["timestamp"]).date()
                    if completed(day):
                        by_day.setdefault(day, []).append(row)
                data[symbol] = by_day
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append({"symbol": symbol, "error": str(exc)})
        dates = ([args.date] if args.date else
                 sorted({day for rows in data.values() for day in rows}, reverse=True)[:args.days])
        if any(not completed(day) for day in dates):
            raise ValueError("requested date is not a completed regular trading day")
        if args.days and len(dates) < args.days:
            errors.append({"error": f"only {len(dates)} completed dates available; requested {args.days}"})
        sessions = []
        for day in sorted(dates):
            daily = []
            for symbol in symbols:
                if symbol not in data:
                    continue
                rows = data[symbol].get(day, [])
                try:
                    session = bot.simulate_session(rows, day=day, symbol=symbol,
                                                   data_source=("synthetic-fixture" if args.offline and
                                                                any(r.get("source") == "synthetic-fixture" for r in rows)
                                                                else "offline-file" if args.offline else "yahoo"),
                                                   controls=controls, costs=costs)
                    daily.append(session)
                    bot.archive_bars(args.output_dir / "raw-bars", day, symbol, rows)
                    bot.append_idempotent(args.output_dir / "paperbot.json", session)
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    errors.append({"symbol": symbol, "date": day.isoformat(), "error": str(exc)})
            sessions.extend(daily)
            write_json(args.output_dir / "reports" / f"{day}.json", summarize(daily))
        weeks = {}
        for session in sessions:
            year, week, _ = dt.date.fromisoformat(session["date"]).isocalendar()
            weeks.setdefault(f"{year}-W{week:02d}", []).append(session)
        report = {"config_hash_sha256": digest, "dates": [str(d) for d in sorted(dates)],
                  "stats": summarize(sessions), "weeks": {w: summarize(s) for w, s in weeks.items()},
                  "errors": errors}
        write_json(args.output_dir / "reports" / "weekly-report.json",
                   {w: summarize(s) for w, s in weeks.items()})
        write_json(args.output_dir / "reports" / "stats.json", report)
        print(json.dumps(report, indent=2))
        return 1 if errors or not sessions else 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"replay_nse: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
