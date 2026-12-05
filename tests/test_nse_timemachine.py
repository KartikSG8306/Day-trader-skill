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

    def test_nse_defaults_refuse_unverified_cost_model(self):
        config = tm.load_cost_config(__import__("pathlib").Path(__file__).resolve().parents[1]
                                     / "profiles" / "nse_costs.json")
        with self.assertRaises(tm.CostConfigError):
            tm.round_trip_cost(100, 101, 1, 0.05, config)


if __name__ == "__main__":
    unittest.main()
