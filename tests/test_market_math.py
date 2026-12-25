import unittest
from pathlib import Path

from common.market_math import (cost_sensitivity, cost_to_risk, daily_loss_locked, round_to_tick,
                                round_trip_cost, size_position)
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
        # Decimal flooring keeps exact ₹500 / ₹0.05 sizing at 10,000 shares.
        self.assertEqual(size_position(50000, 1, 0.05, 0.05)["quantity"], 10000)

    def test_daily_loss_lockout_triggers_at_limit(self):
        self.assertFalse(daily_loss_locked(-999, 50000, 2))
        self.assertTrue(daily_loss_locked(-1000, 50000, 2))
        self.assertTrue(daily_loss_locked(-1001, 50000, 2))

    def test_dhan_profile_rates_reproduce_published_trade_cost(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        # Dhan's published example excludes our separately modeled slippage.
        no_slippage = {**config, "slippage_ticks_per_side": {**config["slippage_ticks_per_side"], "value": 0}}
        charges = round_trip_cost(500, 505, 200, 0.05, no_slippage)
        self.assertEqual(charges["brokerage"], 40.00)
        self.assertEqual(charges["stt"], 25.00)
        self.assertEqual(charges["exchange_transaction"], 6.17)
        self.assertEqual(charges["sebi"], 0.20)
        self.assertEqual(charges["ipft"], 0.00)
        self.assertEqual(charges["gst"], 8.35)
        self.assertEqual(charges["stamp_duty"], 3.00)
        self.assertGreaterEqual(charges["total"], 82.72)
        # Dhan's article convention yields ₹82.72 (GST includes SEBI); its calculator displays ₹82.93,
        # apparently adding unrounded ₹25.25 STT while displaying rounded ₹25.00 and excluding ₹0.04 GST.
        self.assertLessEqual(charges["total"], 82.93)
        self.assertEqual(charges["net_pnl"], 917.28)

    def test_calculator_example_is_within_the_two_documented_rounding_conventions(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        config["slippage_ticks_per_side"]["value"] = 0
        costs = round_trip_cost(1000, 1010, 100, 0.05, config)
        # The ₹82.72 article total rounds STT before summing and includes SEBI in GST;
        # the calculator's ₹82.93 appears to retain paise STT and exclude that GST component.
        self.assertGreaterEqual(costs["total"], 82.72)
        self.assertLessEqual(costs["total"], 82.93)

    def test_one_share_cost_estimate_preserves_stt_paise(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        actual_rounded = round_trip_cost(1000, 1000, 1, 0.05, config)
        planning_estimate = round_trip_cost(1000, 1000, 1, 0.05, config, planning_estimate=True)
        self.assertEqual(actual_rounded["stt"], 0.0)  # contract-note rupee rounding erases ₹0.25
        self.assertEqual(planning_estimate["stt"], 0.25)  # planning retains paise instead
        self.assertEqual(planning_estimate["stamp_duty"], 0.03)

    def test_cost_risk_filter_math_and_position_cap_handle_tight_stop(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        filtered = cost_to_risk(100, 99.95, 1, 0.05, config)
        self.assertGreater(filtered["cost_to_risk"], 0.20)
        sized = size_position(50000, 1, 0.05, 0.05, entry_price=1000,
                              max_position_value=10000, max_position_pct_of_capital=100)
        self.assertEqual(sized["quantity"], 10)
        self.assertEqual(sized["position_value_inr"], 10000)
        self.assertTrue(sized["cap_reduced_quantity"])

    def test_slippage_sensitivity_uses_full_cost_model(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        sensitivity = cost_sensitivity(100, 101, 10, 0.05, config)
        self.assertEqual(set(sensitivity), {"1", "2", "3"})
        self.assertGreater(sensitivity["2"]["costs_inr"], sensitivity["1"]["costs_inr"])
        self.assertGreater(sensitivity["3"]["costs_inr"], sensitivity["2"]["costs_inr"])

    def test_brokerage_percent_cap_and_starting_slippage_are_applied(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        costs = round_trip_cost(500, 505, 200, 0.05, config)
        self.assertEqual(costs["brokerage"], 40.00)
        self.assertEqual(costs["slippage"], 20.00)
        self.assertEqual(costs["total"], 102.72)
        small = round_trip_cost(100, 101, 10, 0.05, config)
        self.assertEqual(small["brokerage"], 0.60)

    def test_stt_and_stamp_duty_round_half_up_to_nearest_rupee(self):
        config = load_cost_config(ROOT / "profiles" / "nse_costs.json")
        costs = round_trip_cost(2500, 100, 20, 0.05, config)
        self.assertEqual(costs["stt"], 1.00)  # ₹0.50 rounds up
        self.assertEqual(costs["stamp_duty"], 2.00)  # ₹1.50 rounds up

    def test_verified_cost_config_produces_deterministic_round_trip(self):
        config = {
            "brokerage": {"value": 20, "basis": "per_order", "verified": True},
            "stt": {"value": 0.001, "basis": "sell_turnover", "verified": True},
            "exchange_transaction": {"value": 0.0002, "basis": "round_trip_turnover", "verified": True},
            "sebi": {"value": 0.000001, "basis": "round_trip_turnover", "verified": True},
            "ipft": {"value": 0.000000001, "basis": "round_trip_turnover", "verified": True},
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
