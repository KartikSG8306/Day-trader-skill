import unittest
from pathlib import Path

from common.market_math import CostConfigError, daily_loss_locked, round_to_tick, round_trip_cost, size_position
from common.market_math import load_cost_config


ROOT = Path(__file__).resolve().parents[1]


class MarketMathTests(unittest.TestCase):
    def test_tick_rounding_is_directional_and_decimal_safe(self):
        self.assertEqual(round_to_tick(100.03, 0.05, "down"), 100.0)
        self.assertEqual(round_to_tick(100.03, 0.05, "up"), 100.05)
        self.assertEqual(round_to_tick(100.025, 0.05, "nearest"), 100.05)

    def test_sizing_uses_one_tick_for_subtick_stop_and_zero_quantity_is_explicit(self):
        sized = size_position(50000, 1, 0.01, 0.05, entry_price=100, max_position_value=7500)
        self.assertEqual(sized["quantity"], 75)
        self.assertEqual(sized["estimated_risk_inr"], 3.75)
        self.assertEqual(size_position(1, 1, 0.01, 0.05)["quantity"], 0)

    def test_daily_loss_lockout_triggers_at_limit(self):
        self.assertFalse(daily_loss_locked(-999, 50000, 2))
        self.assertTrue(daily_loss_locked(-1000, 50000, 2))
        self.assertTrue(daily_loss_locked(-1001, 50000, 2))

    def test_incomplete_placeholder_cost_file_refuses_costed_result(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        with self.assertRaises(CostConfigError):
            round_trip_cost(100, 110, 10, 0.05, config)

    def test_verified_cost_config_produces_deterministic_round_trip(self):
        config = {
            "brokerage": {"value": 20, "basis": "per_order", "verified": True},
            "stt": {"value": 0.001, "basis": "sell_turnover", "verified": True},
            "exchange_transaction": {"value": 0.0002, "basis": "round_trip_turnover", "verified": True},
            "sebi": {"value": 0.000001, "basis": "round_trip_turnover", "verified": True},
            "stamp_duty": {"value": 0.00003, "basis": "buy_turnover", "verified": True},
            "gst": {"value": 0.18, "basis": "fees_before_gst", "verified": True},
            "slippage_ticks_per_side": {"value": 1, "basis": "per_side", "verified": True},
        }
        costs = round_trip_cost(100, 110, 10, 0.05, config)
        self.assertEqual(costs["total"], 49.83)
        self.assertEqual(costs["gross_pnl"], 100)
        self.assertEqual(costs["net_pnl"], 50.17)


if __name__ == "__main__":
    unittest.main()
