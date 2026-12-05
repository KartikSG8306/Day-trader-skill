import unittest
from datetime import datetime, timezone
from pathlib import Path

from common.market_profile import activate_profile, consume_market_argument, load_profile


ROOT = Path(__file__).resolve().parents[1]


class MarketProfileTests(unittest.TestCase):
    def test_us_profile_has_78_bars(self):
        profile = load_profile("us")
        self.assertEqual(profile.bars_per_session, 78)
        self.assertEqual(profile.timezone.key, "America/New_York")

    def test_nse_profile_has_75_bars_and_ist_times(self):
        profile = load_profile("nse")
        self.assertEqual(profile.bars_per_session, 75)
        self.assertEqual(profile.session_open.isoformat(timespec="minutes"), "09:15")
        self.assertEqual(profile.localize(datetime(2025, 1, 1, 4, 0, tzinfo=timezone.utc)).hour, 9)
        self.assertEqual(profile.timezone.key, "Asia/Kolkata")

    def test_environment_selects_profile_and_explicit_argument_wins(self):
        self.assertEqual(load_profile(environ={"TRADER_MARKET": "nse"}).name,
                         load_profile("nse").name)
        self.assertEqual(load_profile("us", environ={"TRADER_MARKET": "nse"}).name,
                         load_profile("us").name)

    def test_market_flag_is_removed_for_legacy_parsers_and_activates_ist(self):
        args, profile = consume_market_argument(["orb", "--now", "09:45", "--market", "nse"])
        self.assertEqual(args, ["orb", "--now", "09:45"])
        module = {"OPEN": None, "CLOSE": None, "SESSION_BARS": 78, "to_eastern": lambda value: value}
        activate_profile(module, profile)
        self.assertEqual(module["SESSION_BARS"], 75)
        self.assertEqual(module["OPEN"].isoformat(timespec="minutes"), "09:15")
        from datetime import datetime, timezone
        local = module["to_eastern"](datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc))
        self.assertEqual(local.strftime("%H:%M"), "09:30")


if __name__ == "__main__":
    unittest.main()
