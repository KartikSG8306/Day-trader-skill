import datetime as dt
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from _load import ROOT, FIX

path = Path(ROOT) / "scripts" / "run_daily.py"
spec = importlib.util.spec_from_file_location("run_daily_script", path)
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)


class DailyRunnerTests(unittest.TestCase):
    def test_premarket_command_skips_listed_holiday(self):
        original = daily.holiday_calendar
        daily.holiday_calendar = lambda profile: {
            "verified_years": [2026], "holidays": [{"date": "2026-12-09", "name": "Fixture holiday"}],
            "special_sessions": [],
        }
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = daily.main(["premarket", "--date", "2026-12-09", "--symbol", "SYNTHA.NS"])
        finally:
            daily.holiday_calendar = original
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "Skipping 2026-12-09: holiday: Fixture holiday.")

    def test_weekend_skip_is_one_line(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(daily.main(["eod", "--date", "2026-12-06"]), 0)
        self.assertEqual(out.getvalue().strip(), "Skipping 2026-12-06: weekend.")

    def test_empty_symbols_reports_default(self):
        err = io.StringIO()
        with patch.dict(os.environ, {"PAPERBOT_SYMBOLS": ""}), redirect_stderr(err):
            self.assertEqual(daily.configured_symbols(type("Args", (), {"symbol": None})()), ["RELIANCE.NS"])
        self.assertIn("RELIANCE.NS", err.getvalue())

    def test_eod_offline_command_archives_and_runs_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            costs = {
                "brokerage": {"value": 0, "basis": "per_order", "verified": True},
                "stt": {"value": 0, "basis": "sell_turnover", "verified": True},
                "exchange_transaction": {"value": 0, "basis": "round_trip_turnover", "verified": True},
                "sebi": {"value": 0, "basis": "round_trip_turnover", "verified": True},
                "ipft": {"value": 0, "basis": "round_trip_turnover", "verified": True},
                "stamp_duty": {"value": 0, "basis": "buy_turnover", "verified": True},
                "gst": {"value": 0, "basis": "fees_before_gst", "verified": True},
                "slippage_ticks_per_side": {"value": 0, "basis": "per_side", "verified": True},
            }
            costs_path = root / "costs.json"
            costs_path.write_text(json.dumps(costs), encoding="utf-8")
            config = {"opening_range_bars": 3, "reward_to_risk": 2, "max_trades_per_day": 3,
                      "max_daily_loss_inr": 1000, "capital_inr": 50000,
                      "risk_per_trade_percent": 1, "flat_by": "15:30", "tick_size": 0.05,
                      "costs_file": str(costs_path), "data_source": "yahoo", "archive_dir": str(root / "archive"),
                      "journal_file": str(root / "journal.json")}
            config_path = root / "paperbot.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")
            args = ["eod", "--date", "2025-09-01", "--symbol", "SYNTHA.NS", "--offline",
                    str(Path(FIX) / "syntha_synthetic.json.gz"), "--config", str(config_path), "--costs", str(costs_path),
                    "--output-dir", str(root / "outputs")]
            first, second = io.StringIO(), io.StringIO()
            with redirect_stdout(first):
                self.assertEqual(daily.main(args), 0)
            with redirect_stdout(second):
                self.assertEqual(daily.main(args), 0)
            self.assertIn('"saved": true', first.getvalue())
            self.assertIn('"saved": false', second.getvalue())
            self.assertTrue(list((root / "archive").glob("2025-09-01/*.json.gz")))
            output = root / "outputs" / "2025-09-01"
            self.assertTrue((output / "daily-report.json").is_file())
            self.assertTrue((output / "journal.json").is_file())
            self.assertTrue(list(output.glob("*.json.gz")))


if __name__ == "__main__":
    unittest.main()
