"""Deterministic INR risk, tick, and configurable round-trip cost arithmetic."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path
from typing import Any


class CostConfigError(ValueError):
    pass


def round_to_tick(value: float, tick_size: float, direction: str = "nearest") -> float:
    if tick_size <= 0:
        raise ValueError("tick_size must be positive")
    modes = {"down": ROUND_FLOOR, "up": ROUND_CEILING, "nearest": ROUND_HALF_UP}
    if direction not in modes:
        raise ValueError("direction must be down, up, or nearest")
    value_d, tick_d = Decimal(str(value)), Decimal(str(tick_size))
    ticks = (value_d / tick_d).to_integral_value(rounding=modes[direction])
    return float((ticks * tick_d).quantize(tick_d))


def size_position(capital: float, risk_percent: float, stop_distance: float,
                  tick_size: float, *, max_position_value: float | None = None,
                  entry_price: float | None = None) -> dict[str, Any]:
    if capital <= 0 or risk_percent <= 0 or risk_percent > 100:
        raise ValueError("capital and risk_percent must be positive; risk_percent cannot exceed 100")
    if stop_distance < 0 or tick_size <= 0:
        raise ValueError("stop_distance cannot be negative and tick_size must be positive")
    risk_budget = capital * risk_percent / 100.0
    effective_distance = max(stop_distance, tick_size)
    quantity = int(risk_budget // effective_distance)
    if max_position_value is not None:
        if entry_price is None or entry_price <= 0:
            raise ValueError("positive entry_price is required when max_position_value is set")
        quantity = min(quantity, int(max_position_value // entry_price))
    return {
        "capital_inr": round(capital, 2), "risk_budget_inr": round(risk_budget, 2),
        "stop_distance_inr": round(stop_distance, 4), "sizing_distance_inr": round(effective_distance, 4),
        "quantity": max(0, quantity), "estimated_risk_inr": round(max(0, quantity) * effective_distance, 2),
        "reason": "quantity rounds to zero under the configured risk budget" if quantity <= 0 else "sized",
    }


def daily_loss_locked(realized_pnl: float, capital: float, max_daily_loss_percent: float) -> bool:
    if capital <= 0 or not 0 < max_daily_loss_percent <= 100:
        raise ValueError("capital and max_daily_loss_percent must be positive")
    return realized_pnl <= -(capital * max_daily_loss_percent / 100.0)


def load_cost_config(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _required_value(config: dict[str, Any], key: str) -> tuple[float, str]:
    field = config.get(key, {})
    value, basis = field.get("value"), field.get("basis")
    if value is None or basis is None or field.get("verified") is not True:
        raise CostConfigError(f"cost field {key!r} is incomplete; set its value and basis and mark verified after checking official charges")
    value = float(value)
    if value < 0:
        raise CostConfigError(f"cost field {key!r} cannot be negative")
    return value, str(basis)


def round_trip_cost(entry: float, exit: float, quantity: int, tick_size: float,
                    config: dict[str, Any]) -> dict[str, float]:
    """Calculate charges from user-verified values and explicitly verified bases.

    Supported rate bases are configured, not inferred: per_order, buy_turnover,
    sell_turnover, round_trip_turnover, and fees_before_gst.
    """
    if entry <= 0 or exit < 0 or quantity <= 0:
        raise ValueError("entry and quantity must be positive; exit cannot be negative")
    components = ("brokerage", "stt", "exchange_transaction", "sebi", "stamp_duty", "gst")
    notionals = {"buy_turnover": entry * quantity, "sell_turnover": exit * quantity,
                 "round_trip_turnover": (entry + exit) * quantity}
    amounts: dict[str, float] = {}
    for key in components:
        rate, basis = _required_value(config, key)
        if key == "brokerage":
            if basis != "per_order":
                raise CostConfigError("brokerage basis must be per_order")
            amounts[key] = rate * 2
        elif key == "gst":
            if basis != "fees_before_gst":
                raise CostConfigError("GST basis must be fees_before_gst")
            amounts[key] = rate * sum(amounts.get(name, 0) for name in
                                      ("brokerage", "exchange_transaction", "sebi"))
        elif basis in notionals:
            amounts[key] = rate * notionals[basis]
        else:
            raise CostConfigError(f"unsupported or unverified basis {basis!r} for {key}")
    slippage_ticks, slip_basis = _required_value(config, "slippage_ticks_per_side")
    if slip_basis != "per_side":
        raise CostConfigError("slippage basis must be per_side")
    amounts["slippage"] = slippage_ticks * tick_size * quantity * 2
    amounts["total"] = round(sum(amounts.values()), 2)
    amounts["gross_pnl"] = round((exit - entry) * quantity, 2)
    amounts["net_pnl"] = round(amounts["gross_pnl"] - amounts["total"], 2)
    return {key: round(value, 2) for key, value in amounts.items()}
