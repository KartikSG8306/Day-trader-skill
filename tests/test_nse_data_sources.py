import json
import tempfile
import unittest
import warnings
from datetime import datetime, timedelta
from pathlib import Path

from common.data_sources import YahooSource, create_data_source, validate_nse_bars
from common.fixtures import SyntheticFixtureSource
from common.market_profile import load_profile
from common.universe import load_universe
from _load import load


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def chart_payload():
    return {"chart": {"error": None, "result": [{
        "timestamp": [1790000000],
        "indicators": {"quote": [{"open": [100], "high": [101], "low": [99], "close": [100.5], "volume": [25]}]},
    }]}}


class NseDataTests(unittest.TestCase):
    def test_yahoo_source_adds_nse_suffix_and_decodes_response(self):
        seen = []

        def opener(request, timeout):
            seen.append((request.full_url, request.get_header("User-agent"), timeout))
            return FakeResponse(chart_payload())

        with tempfile.TemporaryDirectory() as directory:
            src = YahooSource(cache_dir=Path(directory), opener=opener, retries=0)
            bars = src.get_bars("SYNTHA", "5m", "60d")
        self.assertIn("SYNTHA.NS", seen[0][0])
        self.assertIn("day-trader-skill", seen[0][1])
        self.assertEqual(bars[0]["source"], "yahoo")
        self.assertEqual(bars[0]["close"], 100.5)

    def test_fixtures_are_synthetic_v8_shape_and_validate(self):
        profile = load_profile("nse")
        src = SyntheticFixtureSource()
        for symbol in ("SYNTHA", "SYNTHB"):
            bars = src.get_bars(symbol)
            self.assertEqual(len(bars), 60 * 75)
            self.assertEqual(bars[0]["timestamp"].strftime("%H:%M"), "09:15")
            self.assertEqual(bars[0]["source"], "synthetic-fixture")
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                report = validate_nse_bars(bars, profile, expected_sessions=60)
            self.assertEqual(report.sessions, 60)
            self.assertEqual(report.warnings, ())
            self.assertEqual(caught, [])

    def test_validator_warns_about_incomplete_out_of_session_and_zero_volume(self):
        profile = load_profile("nse")
        start = datetime(2026, 1, 5, 9, 15, tzinfo=profile.timezone)
        bars = [{"timestamp": start + timedelta(minutes=5 * i), "volume": 100,
                 "open": 10, "high": 11, "low": 9, "close": 10} for i in range(2)]
        bars[1]["volume"] = 0
        bars.append({"timestamp": start.replace(hour=15, minute=30), "volume": 1,
                     "open": 10, "high": 11, "low": 9, "close": 10})
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = validate_nse_bars(bars, profile)
        self.assertTrue(any("outside session" in item for item in result.warnings))
        self.assertTrue(any("zero-volume" in item for item in result.warnings))
        self.assertTrue(any("expected 75" in item for item in result.warnings))
        self.assertGreaterEqual(len(caught), 3)

    def test_nse_universe_accepts_official_export_csv_column_names(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "symbols.csv"
            path.write_text("Symbol,Company Name\nTESTCO,Test Co\n", encoding="utf-8")
            result = load_universe(path)
        self.assertEqual(result[0]["symbol"], "TESTCO")

    def test_scanner_liquidity_filter_uses_average_completed_sessions(self):
        scanner = load("trader-scanner", "scan")
        start = datetime(2025, 1, 1)
        series = {"t": [], "c": [], "v": []}
        for i in range(22):
            series["t"].append(int((start + timedelta(days=i)).replace(tzinfo=__import__("datetime").timezone.utc).timestamp()))
            series["c"].append(100)
            series["v"].append(1000)
        metrics = scanner.liquidity_metrics(series, start + timedelta(days=23))
        self.assertEqual(metrics["average_daily_volume"], 1000)
        self.assertEqual(metrics["average_daily_traded_value"], 100000)
        passed, _ = scanner.passes_liquidity_filter(series, start + timedelta(days=23), {
            "minimum_average_daily_volume": 900,
            "minimum_average_daily_traded_value_inr": 90000,
        })
        self.assertTrue(passed)

    def test_dhan_selection_falls_back_once_to_yahoo_with_warning(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            source = create_data_source("dhan", load_profile("nse"))
        self.assertEqual(source.name, "yahoo")
        self.assertTrue(any("Falling back to Yahoo" in str(item.message) for item in caught))


if __name__ == "__main__":
    unittest.main()
