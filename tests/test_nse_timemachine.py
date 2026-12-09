import unittest

from _load import load
from common.market_profile import activate_profile, load_profile


tm = load("trader-timemachine", "timemachine")


class NseTimeMachineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        activate_profile(tm.__dict__, load_profile("nse"))

    def test_plan_prices_round_to_nse_tick(self):
        plan = tm.normalize_plan({
            "symbol": "reliance", "side": "buy", "date": "2026-10-19",
            "entry": 100.03, "stop": 99.98, "target": 100.08,
            "entry_time": "10:00", "interval": "5m",
        })
        self.assertEqual((plan["symbol"], plan["entry"], plan["stop"], plan["target"]),
                         ("RELIANCE.NS", 100.05, 99.95, 100.1))

    def test_nse_cash_profile_rejects_short_entry(self):
        with self.assertRaisesRegex(tm.TMError, "long-only"):
            tm.normalize_plan({
                "symbol": "reliance", "side": "sell", "date": "2026-10-19",
                "entry": 100, "stop": 101, "target": 98,
                "entry_time": "10:00", "interval": "5m",
            })

    def test_nse_profile_cost_model_applies_tax_and_slippage(self):
        config = tm.load_cost_config(__import__("pathlib").Path(__file__).resolve().parents[1]
                                     / "profiles" / "nse_costs.json")
        costs = tm.round_trip_cost(100, 101, 1, 0.05, config)
        self.assertEqual(costs["slippage"], 0.1)
        self.assertIn("ipft", costs)
        self.assertGreater(costs["total"], 0)

    def test_after_cost_sensitivity_reports_one_two_three_ticks_and_flags_nonpositive(self):
        config = tm.load_cost_config(__import__("pathlib").Path(__file__).resolve().parents[1]
                                     / "profiles" / "nse_costs.json")
        result = tm.simulate([[(1, 1, 1, 1)] for _ in range(3)], 100, 99, 102, 0, 2,
                             replays=20, seed=1, window=0, cost_config=config, quantity=1)
        self.assertEqual(set(result["cost_sensitivity_ticks_per_side"]), {"1", "2", "3"})
        self.assertGreater(result["cost_sensitivity_ticks_per_side"]["1"]["expectancy_after_costs_inr"],
                           result["cost_sensitivity_ticks_per_side"]["3"]["expectancy_after_costs_inr"])
        self.assertFalse(result["expectancy_positive_at_2_ticks"])
        self.assertTrue(result["setup_cost_warning"])


if __name__ == "__main__":
    unittest.main()
