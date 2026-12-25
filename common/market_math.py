"""Deterministic INR risk, tick, and configurable round-trip cost arithmetic."""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path
from typing import Any


class CostConfigError(ValueError):
    pass


def _round_charge(value: float, rule: str = "nearest_paisa") -> float:
    modes = {"nearest_paisa": (Decimal("0.01"), ROUND_HALF_UP),
             "nearest_rupee": (Decimal("1"), ROUND_HALF_UP)}
    if rule not in modes:
        raise CostConfigError(f"unsupported rounding rule {rule!r}")
    quantum, mode = modes[rule]
    return float(Decimal(str(value)).quantize(quantum, rounding=mode))


def round_to_tick(value: float, tick_size: float, direction: str = "nearest") -> float:
    if tick_size <= 0:
        raise ValueError("tick_size must be positive")
    modes = {"down": ROUND_FLOOR, "up": ROUND_CEILING, "nearest": ROUND_HALF_UP}
    if direction not in modes:
        raise ValueError("direction must be down, up, or nearest")
    value_d, tick_d = Decimal(str(value)), Decimal(str(tick_size))
    ticks = (value_d / tick_d).to_integral_value(rounding=modes[direction])
    return float((ticks * tick_d).quantize(tick_d))


def _whole_shares(value: float, price: float) -> int:
    return int((Decimal(str(value)) / Decimal(str(price))).to_integral_value(rounding=ROUND_FLOOR))


def size_position(capital: float, risk_percent: float, stop_distance: float,
                  tick_size: float, *, max_position_value: float | None = None,
                  entry_price: float | None = None,
                  max_position_pct_of_capital: float = 100.0) -> dict[str, Any]:
    if capital <= 0 or risk_percent <= 0 or risk_percent > 100:
        raise ValueError("capital and risk_percent must be positive; risk_percent cannot exceed 100")
    if stop_distance < 0 or tick_size <= 0:
        raise ValueError("stop_distance cannot be negative and tick_size must be positive")
    risk_budget = capital * risk_percent / 100.0
    effective_distance = max(stop_distance, tick_size)
    quantity = _whole_shares(risk_budget, effective_distance)
    uncapped_quantity = quantity
    percent_cap = capital * max_position_pct_of_capital / 100.0
    if not 0 < max_position_pct_of_capital <= 100:
        raise ValueError("max_position_pct_of_capital must be above 0 and at most 100")
    cap_value = percent_cap
    if max_position_value is not None:
        if entry_price is None or entry_price <= 0:
            raise ValueError("positive entry_price is required when max_position_value is set")
        if max_position_value <= 0:
            raise ValueError("max_position_value must be positive when set")
        cap_value = min(cap_value, max_position_value)
    if entry_price is not None:
        quantity = min(quantity, _whole_shares(cap_value, entry_price))
    return {
        "capital_inr": round(capital, 2), "risk_budget_inr": round(risk_budget, 2),
        "stop_distance_inr": round(stop_distance, 4), "sizing_distance_inr": round(effective_distance, 4),
        "quantity": max(0, quantity), "estimated_risk_inr": round(max(0, quantity) * effective_distance, 2),
        "quantity_before_position_caps": uncapped_quantity,
        "position_value_inr": round(max(0, quantity) * float(entry_price or 0), 2),
        "position_cap_inr": round(cap_value, 2), "cap_reduced_quantity": quantity < uncapped_quantity,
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
                    config: dict[str, Any], *, planning_estimate: bool = False) -> dict[str, float]:
    """Calculate charges from user-verified values and explicitly verified bases.

    Rates are fractions of turnover (0.003% is 0.00003). Supported bases are
    per_order, order_turnover, buy_turnover, sell_turnover,
    round_trip_turnover, and fees_before_gst. Statutory rounding is explicit.
    """
    if entry <= 0 or exit < 0 or quantity <= 0:
        raise ValueError("entry and quantity must be positive; exit cannot be negative")
    components = ("brokerage", "stt", "exchange_transaction", "sebi", "ipft", "stamp_duty")
    notionals = {"buy_turnover": entry * quantity, "sell_turnover": exit * quantity,
                 "round_trip_turnover": (entry + exit) * quantity}
    amounts: dict[str, float] = {}
    for key in components:
        rate, basis = _required_value(config, key)
        if key == "brokerage":
            if basis == "per_order":
                raw = rate * 2
            elif basis == "order_turnover":
                cap = config[key].get("cap_inr")
                if cap is None or float(cap) < 0:
                    raise CostConfigError("brokerage order_turnover basis requires a nonnegative cap_inr")
                raw = min(rate * entry * quantity, float(cap)) + min(rate * exit * quantity, float(cap))
            else:
                raise CostConfigError("brokerage basis must be per_order or order_turnover")
            amounts[key] = _round_charge(raw, config[key].get("rounding", "nearest_paisa"))
        elif basis == "fees_before_gst":
            raise CostConfigError(f"fees_before_gst is only valid for GST, not {key}")
        elif basis in notionals:
            rounding = config[key].get("rounding", "nearest_paisa")
            # Per-trade planning must not erase small STT or stamp duty by rounding to whole rupees.
            if planning_estimate and rounding == "nearest_rupee":
                rounding = "nearest_paisa"
            amounts[key] = _round_charge(rate * notionals[basis], rounding)
        else:
            raise CostConfigError(f"unsupported or unverified basis {basis!r} for {key}")
    gst_rate, gst_basis = _required_value(config, "gst")
    if gst_basis != "fees_before_gst":
        raise CostConfigError("GST basis must be fees_before_gst")
    gst_base = sum(amounts[name] for name in ("brokerage", "exchange_transaction", "sebi", "ipft"))
    amounts["gst"] = _round_charge(gst_rate * gst_base, config["gst"].get("rounding", "nearest_paisa"))
    slippage_ticks, slip_basis = _required_value(config, "slippage_ticks_per_side")
    if slip_basis != "per_side":
        raise CostConfigError("slippage basis must be per_side")
    amounts["slippage"] = slippage_ticks * tick_size * quantity * 2
    amounts["total"] = _round_charge(sum(amounts.values()))
    amounts["gross_pnl"] = round((exit - entry) * quantity, 2)
    amounts["net_pnl"] = round(amounts["gross_pnl"] - amounts["total"], 2)
    return {key: round(value, 2) for key, value in amounts.items()}


def cost_sensitivity(entry: float, exit: float, quantity: int, tick_size: float,
                     config: dict[str, Any], ticks: tuple[int, ...] = (1, 2, 3)) -> dict[str, dict[str, float]]:
    """Return full-cost results for alternative adverse slippage per side."""
    results = {}
    for slip_ticks in ticks:
        alternate = {**config, "slippage_ticks_per_side": {
            **config["slippage_ticks_per_side"], "value": slip_ticks}}
        charge = round_trip_cost(entry, exit, quantity, tick_size, alternate, planning_estimate=True)
        results[str(slip_ticks)] = {"costs_inr": charge["total"], "pnl_after_costs_inr": charge["net_pnl"]}
    return results


def cost_to_risk(entry: float, stop: float, quantity: int, tick_size: float,
                 config: dict[str, Any]) -> dict[str, float]:
    """Compare modeled round-trip cost to the rupee loss at the planned stop."""
    if quantity <= 0 or entry <= 0 or stop >= entry:
        raise ValueError("long trade needs positive quantity and entry above stop")
    charge = round_trip_cost(entry, stop, quantity, tick_size, config, planning_estimate=True)
    risk_inr = round((entry - stop) * quantity, 2)
    return {"cost_inr": charge["total"], "risk_inr": risk_inr,
            "cost_to_risk": round(charge["total"] / risk_inr, 6) if risk_inr else float("inf")}
