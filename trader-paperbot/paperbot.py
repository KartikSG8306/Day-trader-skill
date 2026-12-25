#!/usr/bin/env python3
"""Causal, broker-isolated NSE paper replay and optional Yahoo paper poller."""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.decision_engine import opening_range_signal
from common.market_math import (CostConfigError, cost_to_risk, load_cost_config, size_position,
                                round_to_tick, round_trip_cost)
from common.market_profile import holiday_calendar, load_profile, validate_flat_by
from common.nse_session import BAR, MAX_MISSING, slot_count, slot_for

IST = ZoneInfo("Asia/Kolkata")
DEFAULT_CONFIG = ROOT / "profiles" / "paperbot.json"
CAUTION = "Small samples prove nothing; past results do not establish an edge."


class PaperbotError(ValueError):
    pass


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_timestamp(value: Any) -> dt.datetime:
    if isinstance(value, dt.datetime):
        stamp = value
    else:
        stamp = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)


def load_bars(path: Path, symbol: str | None = None) -> list[dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict) and payload.get("metadata", {}).get("synthetic") is True:
        result = payload["chart"]["result"][0]
        quotes = result["indicators"]["quote"][0]
        raw = []
        for index, epoch in enumerate(result["timestamp"]):
            raw.append({"timestamp": dt.datetime.fromtimestamp(epoch, dt.timezone.utc).astimezone(IST),
                        "open": quotes["open"][index], "high": quotes["high"][index],
                        "low": quotes["low"][index], "close": quotes["close"][index],
                        "volume": quotes["volume"][index], "symbol": result["meta"].get("symbol"),
                        "source": "synthetic-fixture"})
        payload = raw
    elif isinstance(payload, dict) and payload.get("chart", {}).get("result"):
        result = payload["chart"]["result"][0]
        quotes = result.get("indicators", {}).get("quote", [{}])[0]
        timestamps = result.get("timestamp") or []
        payload = [{
            "timestamp": dt.datetime.fromtimestamp(epoch, dt.timezone.utc).astimezone(IST),
            "open": quotes["open"][index], "high": quotes["high"][index],
            "low": quotes["low"][index], "close": quotes["close"][index],
            "volume": (quotes.get("volume") or [0] * len(timestamps))[index],
            "symbol": result.get("meta", {}).get("symbol") or symbol or "UNKNOWN",
            "source": "yahoo",
        } for index, epoch in enumerate(timestamps)
            if all((quotes.get(key) or [None] * len(timestamps))[index] is not None
                   for key in ("open", "high", "low", "close"))]
    elif isinstance(payload, dict):
        payload = payload.get("bars", [])
    if not isinstance(payload, list):
        raise PaperbotError("bar file must contain a list or a Yahoo synthetic fixture")
    bars = []
    for raw in payload:
        bar = dict(raw)
        bar["timestamp"] = parse_timestamp(bar["timestamp"])
        for key in ("open", "high", "low", "close"):
            bar[key] = float(bar[key])
        bar["volume"] = int(bar.get("volume", 0))
        bar["symbol"] = str(bar.get("symbol") or symbol or "UNKNOWN").upper()
        bar["source"] = str(bar.get("source") or "file")
        if not (bar["low"] <= min(bar["open"], bar["close"]) <= max(bar["open"], bar["close"]) <= bar["high"]):
            raise PaperbotError(f"invalid OHLC range at {bar['timestamp'].isoformat()}")
        bars.append(bar)
    bars.sort(key=lambda item: item["timestamp"])
    return bars


def verified_costs(path: Path) -> dict[str, Any]:
    costs = load_cost_config(path)
    # Validate every required field now, before opening any session output.
    round_trip_cost(100.0, 100.0, 1, 0.05, costs)
    return costs


def load_controls(path: Path = DEFAULT_CONFIG) -> dict[str, Any]:
    settings = read_json(path)
    for key in ("opening_range_bars", "reward_to_risk", "max_trades_per_day", "max_daily_loss_inr",
                "flat_by", "tick_size", "costs_file", "data_source", "archive_dir", "journal_file"):
        if key not in settings:
            raise PaperbotError(f"paperbot config missing {key}")
    settings.setdefault("max_cost_to_risk", 0.20)
    settings.setdefault("capital_inr", 50000)
    settings.setdefault("risk_per_trade_percent", 1)
    settings.setdefault("max_position_value_inr", None)
    settings.setdefault("max_position_pct_of_capital", 100)
    if "dhan_square_off_candidates" in settings:
        validate_flat_by(settings["flat_by"], settings["dhan_square_off_candidates"])
    return settings


def flat_time(value: str) -> dt.time:
    if value.startswith("VERIFY"):
        raise PaperbotError("set a verified flat-by time in profiles/paperbot.json or pass --flat-by")
    try:
        return dt.time.fromisoformat(value)
    except ValueError as exc:
        raise PaperbotError(f"invalid flat-by time {value!r}; expected HH:MM") from exc


def adverse_price(price: float, side: str, slip_ticks: float, tick_size: float) -> float:
    adjusted = price + (slip_ticks * tick_size * (1 if side == "buy" else -1))
    return round_to_tick(adjusted, tick_size, "up" if side == "buy" else "down")


def _cost_for_trade(reference_entry: float, reference_exit: float, fill_entry: float,
                    fill_exit: float, quantity: int, tick: float, config: dict[str, Any]) -> dict[str, float]:
    charge = round_trip_cost(reference_entry, reference_exit, quantity, tick, config, planning_estimate=True)
    slip = charge["slippage"]
    return {"pnl_before_costs_inr": charge["gross_pnl"], "costs_inr": charge["total"],
            "pnl_after_costs_inr": charge["net_pnl"], "fees_inr": round(charge["total"] - slip, 2),
            "slippage_inr": slip, "fill_entry": round(fill_entry, 4), "fill_exit": round(fill_exit, 4),
            "cost_breakdown_inr": {k: v for k, v in charge.items() if k not in ("gross_pnl", "net_pnl")}}


def _session_baseline(bars: list[dict[str, Any]], cutoff: dt.datetime, quantity: int, tick: float,
                      costs: dict[str, Any], slip: float) -> dict[str, float] | None:
    last = next((bar for bar in reversed(bars) if bar["timestamp"] + dt.timedelta(minutes=5) <= cutoff), None)
    if last is None or not bars:
        return None
    first = bars[0]
    entry_fill = adverse_price(first["open"], "buy", slip, tick)
    exit_fill = adverse_price(last["close"], "sell", slip, tick)
    values = _cost_for_trade(first["open"], last["close"], entry_fill, exit_fill, quantity, tick, costs)
    return {"entry_fill": entry_fill, "exit_fill": exit_fill,
            "pnl_after_costs_inr": values["pnl_after_costs_inr"], "costs_inr": values["costs_inr"]}


def simulate_session(bars: list[dict[str, Any]], *, day: dt.date, symbol: str, data_source: str,
                     controls: dict[str, Any], costs: dict[str, Any], flat_by: str | None = None,
                     tick_size: float | None = None, require_flat: bool = True) -> dict[str, Any]:
    """Causal ORB replay. Each signal uses bar t; entry can only occur at bar t+1 open."""
    tick = float(tick_size or controls["tick_size"])
    cutoff_time = flat_time(flat_by or str(controls["flat_by"]))
    cutoff = dt.datetime.combine(day, cutoff_time, IST)
    slots = slot_count(cutoff_time)
    daily = [b for b in bars if parse_timestamp(b["timestamp"]).date() == day
             and (slot_for(parse_timestamp(b["timestamp"])) is not None)
             and slot_for(parse_timestamp(b["timestamp"])) < slots]
    daily.sort(key=lambda bar: parse_timestamp(bar["timestamp"]))
    daily = [dict(b, timestamp=parse_timestamp(b["timestamp"])) for b in daily]
    if not daily:
        raise PaperbotError(f"no bars for {symbol} on {day}")
    observed = {slot_for(b["timestamp"]) for b in daily}
    if len(observed) != len(daily):
        raise PaperbotError(f"{symbol} {day}: duplicate five-minute bars")
    checked_slots = slots if require_flat else max(observed) + 1
    missing = [i for i in range(checked_slots) if i not in observed]
    if len(missing) > MAX_MISSING or 0 in missing:
        raise PaperbotError(f"{symbol} {day}: gappy day ({len(missing)} missing bars before flat-by)")
    if any(i in missing for i in range(int(controls["opening_range_bars"]))):
        raise PaperbotError(f"{symbol} {day}: opening range has missing bars")
    if require_flat and daily[-1]["timestamp"] + BAR < cutoff:
        raise PaperbotError(f"{symbol} {day}: archive ends before configured flat-by time {cutoff_time}")
    entry_cutoff = flat_time(str(controls.get("entry_cutoff", "14:30")))
    if int(controls["max_trades_per_day"]) < 1:
        raise PaperbotError("max_trades_per_day must be positive")
    rr = float(controls["reward_to_risk"])
    slip = float(costs["slippage_ticks_per_side"]["value"])
    daily_limit = float(controls["max_daily_loss_inr"])
    trade_records: list[dict[str, Any]] = []
    skipped_trades: list[dict[str, Any]] = []
    realized = 0.0
    next_signal_index = 0
    while next_signal_index < len(daily):
        if len(trade_records) >= int(controls["max_trades_per_day"]) or realized <= -daily_limit:
            break
        signal = None
        for index in range(max(1, int(controls["opening_range_bars"])), len(daily) - 1):
            if index < next_signal_index:
                continue
            if daily[index]["timestamp"] + dt.timedelta(minutes=5) > cutoff:
                break
            signal = opening_range_signal(daily, index, int(controls["opening_range_bars"]))
            if signal:
                break
        if signal is None:
            break
        signal_i = int(signal["signal_index"])
        fill_i = int(signal["fill_index"])
        signal_bar, entry_bar = daily[signal_i], daily[fill_i]
        if entry_bar["timestamp"] >= cutoff or entry_bar["timestamp"].time() >= entry_cutoff:
            break
        if entry_bar["timestamp"] != signal_bar["timestamp"] + BAR:
            next_signal_index = fill_i + 1
            continue
        reference_entry = float(entry_bar["open"])
        fill_entry = adverse_price(reference_entry, "buy", slip, tick)
        stop = round_to_tick(float(signal["stop_reference"]), tick, "down")
        if fill_entry <= stop:
            next_signal_index = fill_i + 1
            continue
        risk = fill_entry - stop
        try:
            sizing = size_position(
                float(controls.get("capital_inr", 50000)), float(controls.get("risk_per_trade_percent", 1)), risk, tick,
                max_position_value=(float(controls["max_position_value_inr"])
                                    if controls.get("max_position_value_inr") is not None else None),
                entry_price=fill_entry,
                max_position_pct_of_capital=float(controls["max_position_pct_of_capital"]))
        except ValueError as exc:
            raise PaperbotError(f"cannot size paper trade: {exc}") from exc
        cap_value = sizing["position_cap_inr"]
        requested_quantity = sizing["quantity_before_position_caps"]
        quantity = sizing["quantity"]
        cap_reduced = sizing["cap_reduced_quantity"]
        if quantity < 1:
            skipped_trades.append({"signal_time": signal_bar["timestamp"].isoformat(), "symbol": symbol.upper(),
                                   "reason": "position cap cannot fund one share"})
            next_signal_index = fill_i + 1
            continue
        guard = cost_to_risk(fill_entry, stop, quantity, tick, costs)
        if guard["cost_to_risk"] > float(controls["max_cost_to_risk"]):
            skipped_trades.append({"signal_time": signal_bar["timestamp"].isoformat(), "symbol": symbol.upper(),
                                   "quantity": quantity, "cost_inr": guard["cost_inr"],
                                   "risk_inr": guard["risk_inr"], "cost_to_risk": guard["cost_to_risk"],
                                   "reason": ("cost-to-risk %.4f exceeds max_cost_to_risk %.4f" %
                                              (guard["cost_to_risk"], float(controls["max_cost_to_risk"])))} )
            next_signal_index = fill_i + 1
            continue
        target = round_to_tick(fill_entry + risk * rr, tick, "up")
        exit_bar = None
        exit_reference = None
        outcome = None
        for index in range(fill_i, len(daily)):
            bar = daily[index]
            if bar["timestamp"] >= cutoff:
                break
            opened = float(bar["open"])
            # Opening gaps take precedence and fill at the observed open.
            if opened <= stop:
                outcome, exit_reference, exit_bar = "stop-gap", opened, bar
                break
            if opened >= target:
                outcome, exit_reference, exit_bar = "target-gap", opened, bar
                break
            stop_touched = float(bar["low"]) <= stop
            target_touched = float(bar["high"]) >= target
            if stop_touched:
                outcome, exit_reference, exit_bar = "stop", stop, bar
                break
            if target_touched:
                outcome, exit_reference, exit_bar = "target", target, bar
                break
            if bar["timestamp"] + dt.timedelta(minutes=5) >= cutoff:
                outcome, exit_reference, exit_bar = "flat-by", float(bar["close"]), bar
                break
        if exit_bar is None or exit_reference is None:
            if require_flat:
                raise PaperbotError(f"{symbol} {day}: bars do not reach the configured flat-by time {cutoff_time}")
            trade_records.append({
                "id": "paper-" + hashlib.sha256(
                    f"{symbol}|{day.isoformat()}|{signal_bar['timestamp'].isoformat()}".encode()).hexdigest()[:16],
                "symbol": symbol.upper(), "date": day.isoformat(), "side": "buy",
                "signal_time": signal_bar["timestamp"].isoformat(), "signal_bar_index": signal_i,
                "fill_time": entry_bar["timestamp"].isoformat(), "fill_bar_index": fill_i,
                "quantity": quantity, "reference_entry": reference_entry, "entry_fill": fill_entry,
                "stop": stop, "target": target, "outcome": "open", "exit_price": None,
                "risk_budget_inr": sizing["risk_budget_inr"],
                "estimated_stop_risk_inr": sizing["estimated_risk_inr"],
                "pnl_before_costs_inr": None, "costs_inr": None, "pnl_after_costs_inr": None,
                "data_source": data_source, "cap_reduced_quantity": cap_reduced,
                "quantity_before_position_cap": requested_quantity, "position_cap_inr": round(cap_value, 2),
                "cap_note": (f"position cap reduced quantity from {requested_quantity} to {quantity}"
                             if cap_reduced else None),
            })
            break
        fill_exit = adverse_price(exit_reference, "sell", slip, tick)
        accounting = _cost_for_trade(reference_entry, exit_reference, fill_entry, fill_exit,
                                     quantity, tick, costs)
        realized += accounting["pnl_after_costs_inr"]
        stable = f"{symbol}|{day.isoformat()}|{signal_bar['timestamp'].isoformat()}"
        trade_id = "paper-" + hashlib.sha256(stable.encode()).hexdigest()[:16]
        trade_records.append({
            "id": trade_id, "symbol": symbol.upper(), "date": day.isoformat(), "side": "buy",
            "signal_time": signal_bar["timestamp"].isoformat(), "signal_bar_index": signal_i,
            "fill_time": entry_bar["timestamp"].isoformat(), "fill_bar_index": fill_i,
            "exit_time": exit_bar["timestamp"].isoformat(), "outcome": outcome, "quantity": quantity,
            "reference_entry": reference_entry, "entry_fill": fill_entry, "stop": stop, "target": target,
            "reference_exit": exit_reference, "exit_fill": fill_exit, "data_source": data_source,
            "risk_budget_inr": sizing["risk_budget_inr"],
            "estimated_stop_risk_inr": sizing["estimated_risk_inr"],
            "cap_reduced_quantity": cap_reduced,
            "quantity_before_position_cap": requested_quantity, "position_cap_inr": round(cap_value, 2),
            "cap_note": (f"position cap reduced quantity from {requested_quantity} to {quantity}"
                         if cap_reduced else None),
            "cost_in_r": round(accounting["costs_inr"] / max(risk * quantity, 1e-12), 4),
            "breakeven_move_ticks": int(math.ceil(accounting["costs_inr"] / quantity / tick)),
            **accounting,
        })
        next_signal_index = daily.index(exit_bar) + 1
    baseline_quantity = max((int(t["quantity"]) for t in trade_records), default=0)
    baseline = (_session_baseline(daily, cutoff, baseline_quantity, tick, costs, slip)
                if baseline_quantity else None)
    sensitivity = {}
    for ticks in (1, 2, 3):
        # Re-price every accepted signal/exit at the common alternate slip assumption.
        cfg = {**costs, "slippage_ticks_per_side": {**costs["slippage_ticks_per_side"], "value": ticks}}
        nets = [round_trip_cost(t["reference_entry"], t["reference_exit"], t["quantity"], tick, cfg,
                                planning_estimate=True)["net_pnl"]
                for t in trade_records if t.get("reference_exit") is not None]
        sensitivity[str(ticks)] = {"trades": len(nets), "pnl_after_costs_inr": round(sum(nets), 2),
                                   "expectancy_after_costs_inr": round(sum(nets) / len(nets), 2) if nets else None}
    expectancy_2 = sensitivity["2"]["expectancy_after_costs_inr"]
    source = data_source or str(daily[0].get("source") or "unknown")
    strategy_key = json.dumps({"opening_range_bars": controls["opening_range_bars"], "rr": rr,
                               "max_trades": controls["max_trades_per_day"], "daily_loss": daily_limit,
                               "capital_inr": controls["capital_inr"],
                               "risk_per_trade_percent": controls["risk_per_trade_percent"],
                               "max_position_value_inr": controls.get("max_position_value_inr"),
                               "max_position_pct_of_capital": controls["max_position_pct_of_capital"],
                               "flat_by": cutoff_time.isoformat(), "tick": tick,
                               "costs": costs}, sort_keys=True, separators=(",", ":"))
    session_id = f"{day.isoformat()}|{symbol.upper()}|{hashlib.sha256(strategy_key.encode()).hexdigest()[:12]}"
    payload_hash = hashlib.sha256(json.dumps({
        "data_source": source,
        "bars": [{**b, "timestamp": b["timestamp"].isoformat()} for b in daily],
    }, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "session_id": session_id, "payload_hash": payload_hash, "date": day.isoformat(),
        "symbol": symbol.upper(), "strategy": "opening-range-breakout", "data_source": source,
        "bars": len(daily), "trades": trade_records, "skipped_trades": skipped_trades,
        "capital_inr": float(controls.get("capital_inr", 50000)),
        "risk_per_trade_percent": float(controls.get("risk_per_trade_percent", 1)),
        "cost_sensitivity_ticks_per_side": sensitivity,
        "expectancy_positive_at_2_ticks": expectancy_2 is not None and expectancy_2 > 0,
        "setup_cost_warning": "after-cost expectancy is not positive at 2 ticks per side"
        if expectancy_2 is not None and expectancy_2 <= 0 else None,
        "pnl_after_costs_inr": round(sum(t["pnl_after_costs_inr"] or 0 for t in trade_records), 2),
        "costs_inr": round(sum(t["costs_inr"] or 0 for t in trade_records), 2),
        "baseline": baseline, "max_trades_per_day": int(controls["max_trades_per_day"]),
        "max_daily_loss_inr": daily_limit,
        "daily_loss_locked": realized <= -daily_limit if daily_limit else False,
        "flat_by": cutoff_time.isoformat(), "caution": CAUTION,
    }


def append_idempotent(path: Path, session: dict[str, Any]) -> bool:
    if path.exists():
        doc = read_json(path)
    else:
        doc = {"schema_version": 1, "sessions": {}}
    sessions = doc.setdefault("sessions", {})
    old = sessions.get(session["session_id"])
    if old and old.get("payload_hash") == session["payload_hash"]:
        return False
    sessions[session["session_id"]] = session
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True


def archive_bars(root: Path, day: dt.date, symbol: str, bars: list[dict[str, Any]]) -> Path:
    path = root / day.isoformat() / f"{symbol.upper()}-5m.json.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [{**bar, "timestamp": parse_timestamp(bar["timestamp"]).isoformat()} for bar in bars
               if parse_timestamp(bar["timestamp"]).date() == day]
    encoded = json.dumps({"date": day.isoformat(), "symbol": symbol.upper(), "bars": payload},
                         sort_keys=True, separators=(",", ":")).encode()
    temp = path.with_name(path.name + ".tmp")
    with temp.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            zipped.write(encoded)
    os.replace(temp, path)
    return path


def fetch_yahoo_bars(symbol: str, range_: str = "1d") -> list[dict[str, Any]]:
    ticker = symbol.upper()
    if not ticker.endswith(".NS"):
        ticker += ".NS"
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(ticker)
    url += "?" + urllib.parse.urlencode({"range": range_, "interval": "5m", "events": "div,splits"})
    request = urllib.request.Request(url, headers={"User-Agent": "day-trader-skill paperbot/1.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    result = (payload.get("chart", {}).get("result") or [None])[0]
    if not result:
        raise PaperbotError(f"Yahoo returned no bars for {ticker}")
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    rows = []
    for index, epoch in enumerate(result.get("timestamp", [])):
        if any((quote.get(key) or [None] * len(result["timestamp"]))[index] is None
               for key in ("open", "high", "low", "close")):
            continue
        rows.append({"timestamp": dt.datetime.fromtimestamp(epoch, dt.timezone.utc).astimezone(IST),
                     "open": quote["open"][index], "high": quote["high"][index],
                     "low": quote["low"][index], "close": quote["close"][index],
                     "volume": (quote.get("volume") or [0] * len(result["timestamp"]))[index],
                     "symbol": ticker, "source": "yahoo"})
    return rows


def maybe_notify(text: str) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true"}).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("replay", "live-paper"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--symbol", default="SYNTHA.NS" if name == "replay" else "RELIANCE.NS")
        cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
        cmd.add_argument("--costs", type=Path)
        cmd.add_argument("--flat-by")
        if name == "replay":
            cmd.add_argument("--bars", type=Path, required=True)
            cmd.add_argument("--date", required=True)
        else:
            cmd.add_argument("--poll-seconds", type=int, default=60)
            cmd.add_argument("--date")
    args = parser.parse_args(argv)
    try:
        profile = load_profile("nse")
        settings = load_controls(args.config)
        cost_path = args.costs or (ROOT / settings["costs_file"])
        costs = verified_costs(cost_path)
        day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(IST).date()
        if args.command == "replay":
            bars = load_bars(args.bars, args.symbol)
            source = str(bars[0].get("source") or "file") if bars else "file"
            session = simulate_session(bars, day=day, symbol=args.symbol, data_source=source,
                                       controls=settings, costs=costs, flat_by=args.flat_by)
            archive_bars(ROOT / settings["archive_dir"], day, args.symbol, bars)
            changed = append_idempotent(ROOT / settings["journal_file"], session)
            print(json.dumps({"session": session, "saved": changed}, indent=2))
            return 0
        if args.poll_seconds < 5:
            raise PaperbotError("--poll-seconds must be at least 5")
        while True:
            now = dt.datetime.now(IST)
            if now.date() != day:
                break
            bars = fetch_yahoo_bars(args.symbol)
            complete = [b for b in bars if parse_timestamp(b["timestamp"]) + dt.timedelta(minutes=5) <= now]
            todays = [b for b in complete if parse_timestamp(b["timestamp"]).date() == day]
            if todays:
                session = simulate_session(todays, day=day, symbol=args.symbol, data_source="yahoo",
                                           controls=settings, costs=costs, flat_by=args.flat_by,
                                           require_flat=now.time() >= flat_time(args.flat_by or settings["flat_by"]))
                archive_bars(ROOT / settings["archive_dir"], day, args.symbol, todays)
                changed = append_idempotent(ROOT / settings["journal_file"], session)
                if changed:
                    maybe_notify(f"Paper update {args.symbol} {day}: {len(session['trades'])} closed trades; "
                                 f"after-cost P&L ₹{session['pnl_after_costs_inr']:.2f}. {CAUTION}")
                print(json.dumps({"session_id": session["session_id"], "saved": changed,
                                  "completed_bars": len(todays), "closed_trades": len(session["trades"])}))
            if now.time() >= flat_time(args.flat_by or settings["flat_by"]):
                break
            time.sleep(args.poll_seconds)
        return 0
    except (OSError, ValueError, KeyError, TypeError, CostConfigError) as exc:
        print(f"paperbot: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
