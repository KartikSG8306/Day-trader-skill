#!/usr/bin/env python3
"""Standard-library, local-only paper trade journal with verified-cost accounting."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import statistics
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.market_math import CostConfigError, load_cost_config, round_trip_cost
from common.market_profile import consume_market_argument

DEFAULT_JOURNAL = Path("trader/journal.json")
CAUTION = "Small samples prove nothing; past results do not establish an edge."
IST = ZoneInfo("Asia/Kolkata")


class JournalError(ValueError):
    pass


def read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema_version": 1, "records": []}
    except (OSError, json.JSONDecodeError) as exc:
        raise JournalError(f"cannot read journal {path}: {exc}") from exc
    if not isinstance(value, dict) or not isinstance(value.get("records"), list):
        raise JournalError(f"invalid journal shape: {path}")
    return value


def write_atomic(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _stable_id(plan: dict) -> str:
    keys = ("symbol", "side", "date", "entry", "stop", "target", "entry_time", "setup")
    blob = json.dumps({key: plan.get(key) for key in keys}, sort_keys=True, separators=(",", ":"))
    return "trade-" + hashlib.sha256(blob.encode()).hexdigest()[:16]


def log_plan(plan: dict, data_source: str, records: list[dict], market: str = "nse") -> tuple[dict, bool]:
    if not isinstance(plan, dict) or not plan.get("symbol") or plan.get("entry") is None:
        raise JournalError("plan needs symbol and entry")
    record_id = _stable_id(plan)
    for item in records:
        if item.get("id") == record_id:
            return item, False
    record = {
        "id": record_id, "created_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "date": str(plan.get("date") or dt.datetime.now(IST).date().isoformat()),
        "symbol": str(plan["symbol"]).upper(), "side": str(plan.get("side") or "buy").lower(),
        "setup": str(plan.get("setup") or "unspecified"), "entry": float(plan["entry"]),
        "stop": float(plan["stop"]) if plan.get("stop") is not None else None,
        "target": float(plan["target"]) if plan.get("target") is not None else None,
        "entry_time": plan.get("entry_time"), "quantity": int(plan["quantity"]) if plan.get("quantity") else None,
        "market": market, "data_source": data_source or str(plan.get("data_source") or plan.get("source") or "user-provided"),
        "status": "planned", "exit_price": None, "pnl_before_costs_inr": None,
        "costs_inr": None, "pnl_after_costs_inr": None,
        "cost_in_r": None, "breakeven_move_ticks": None,
    }
    records.append(record)
    return record, True


def close_trade(records: list[dict], record_id: str, exit_price: float, quantity: int,
                costs: dict, at: str | None = None) -> tuple[dict, bool]:
    record = next((item for item in records if item.get("id") == record_id), None)
    if record is None:
        raise JournalError(f"unknown trade id {record_id}")
    if record.get("status") == "closed":
        if record.get("exit_price") == exit_price and record.get("quantity") == quantity:
            return record, False
        raise JournalError("trade is already closed with different exit details")
    if record.get("side") != "buy":
        raise JournalError("NSE cash-equity journal currently supports long-only trades")
    entry = float(record["entry"])
    charge = round_trip_cost(entry, float(exit_price), int(quantity), 0.05, costs)
    risk_inr = abs(entry - float(record["stop"])) * int(quantity) if record.get("stop") is not None else None
    record.update({
        "status": "closed", "closed_at": at or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "exit_price": float(exit_price), "quantity": int(quantity),
        "pnl_before_costs_inr": charge["gross_pnl"], "costs_inr": charge["total"],
        "cost_breakdown_inr": {key: value for key, value in charge.items()
                                if key not in ("gross_pnl", "net_pnl")},
        "pnl_after_costs_inr": charge["net_pnl"],
        "cost_in_r": round(charge["total"] / risk_inr, 4) if risk_inr else None,
        "breakeven_move_ticks": int(math.ceil(charge["total"] / int(quantity) / 0.05)),
    })
    return record, True


def closed_records(records: list[dict]) -> list[dict]:
    return [r for r in records if r.get("status") == "closed" and r.get("pnl_after_costs_inr") is not None]


def summarize(records: list[dict], label: str) -> dict:
    closed = closed_records(records)
    values = [float(r["pnl_after_costs_inr"]) for r in closed]
    return {
        "period": label, "trades": len(closed), "wins": sum(value > 0 for value in values),
        "losses": sum(value < 0 for value in values), "breakeven": sum(value == 0 for value in values),
        "pnl_after_costs_inr": round(sum(values), 2),
        "costs_inr": round(sum(float(r.get("costs_inr") or 0) for r in closed), 2),
        "average_cost_in_r": round(statistics.mean(float(r["cost_in_r"]) for r in closed
                                                    if r.get("cost_in_r") is not None), 4)
        if any(r.get("cost_in_r") is not None for r in closed) else None,
        "average_breakeven_move_ticks": round(statistics.mean(float(r["breakeven_move_ticks"]) for r in closed
                                                               if r.get("breakeven_move_ticks") is not None), 2)
        if any(r.get("breakeven_move_ticks") is not None for r in closed) else None,
        "data_sources": sorted({str(r.get("data_source") or "unknown") for r in closed}),
        "markets": sorted({str(r.get("market") or "unknown") for r in closed}),
        "caution": CAUTION,
    }


def report_for(records: list[dict], period: str, start: dt.date | None = None,
               end: dt.date | None = None) -> dict:
    selected = []
    for record in records:
        day = str(record.get("date") or "")
        try:
            date = dt.date.fromisoformat(day)
        except ValueError:
            continue
        if start and date < start or end and date > end:
            continue
        selected.append(record)
    return summarize(selected, period)


def main(argv: list[str] | None = None) -> int:
    argv, _profile = consume_market_argument(argv)
    if "india" not in _profile.name.lower() and "nse" not in _profile.name.lower():
        print("journal: this INR journal requires --market nse or TRADER_MARKET=nse", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("log-plan", "close", "daily-report", "weekly-report", "stats"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--journal", type=Path, default=DEFAULT_JOURNAL)
    sub.choices["log-plan"].add_argument("--plan", type=Path, required=True)
    sub.choices["log-plan"].add_argument("--data-source", default=None)
    close = sub.choices["close"]
    close.add_argument("--id", required=True)
    close.add_argument("--exit-price", type=float, required=True)
    close.add_argument("--quantity", type=int, required=True)
    close.add_argument("--costs", type=Path, default=ROOT / "profiles" / "nse_costs.json")
    close.add_argument("--at")
    today = dt.datetime.now(IST).date()
    sub.choices["daily-report"].add_argument("--date", default=today.isoformat())
    sub.choices["weekly-report"].add_argument("--week", default=today.isocalendar().week)
    args = parser.parse_args(argv)
    try:
        doc = read(args.journal)
        if args.command == "log-plan":
            plan = json.loads(args.plan.read_text(encoding="utf-8"))
            record, changed = log_plan(plan, args.data_source or plan.get("data_source") or plan.get("source") or "user-provided",
                                       doc["records"], _profile.name)
            if changed:
                write_atomic(args.journal, doc)
            result = {"record": record, "created": changed}
        elif args.command == "close":
            costs = load_cost_config(args.costs)
            record, changed = close_trade(doc["records"], args.id, args.exit_price, args.quantity, costs, args.at)
            if changed:
                write_atomic(args.journal, doc)
            result = {"record": record, "closed": changed}
        elif args.command == "daily-report":
            day = dt.date.fromisoformat(args.date)
            result = report_for(doc["records"], day.isoformat(), day, day)
        elif args.command == "weekly-report":
            year, week = ((today.isocalendar().year, int(args.week)) if isinstance(args.week, int)
                          else (int(str(args.week).split("-W")[0]), int(str(args.week).split("-W")[1])))
            monday = dt.date.fromisocalendar(year, week, 1)
            result = report_for(doc["records"], f"{year}-W{week:02d}", monday, monday + dt.timedelta(days=6))
        else:
            result = report_for(doc["records"], "all time")
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError, CostConfigError) as exc:
        print(f"journal: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
