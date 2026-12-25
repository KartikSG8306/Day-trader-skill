import ast
import datetime as dt
import json
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
import io
from pathlib import Path

from _load import ROOT, load
from common.market_math import size_position

bot = load("trader-paperbot", "paperbot")
journal = load("trader-journal", "journal")


def verified_costs(slip_ticks=1):
    return {
        "brokerage": {"value": 0, "basis": "per_order", "verified": True},
        "stt": {"value": 0, "basis": "sell_turnover", "verified": True},
        "exchange_transaction": {"value": 0, "basis": "round_trip_turnover", "verified": True},
        "sebi": {"value": 0, "basis": "round_trip_turnover", "verified": True},
        "ipft": {"value": 0, "basis": "round_trip_turnover", "verified": True},
        "stamp_duty": {"value": 0, "basis": "buy_turnover", "verified": True},
        "gst": {"value": 0, "basis": "fees_before_gst", "verified": True},
        "slippage_ticks_per_side": {"value": slip_ticks, "basis": "per_side", "verified": True},
    }


def sample_bars():
    start = dt.datetime(2026, 12, 9, 9, 15, tzinfo=bot.IST)
    rows = [
        (100.0, 100.2, 99.8, 100.0),
        (100.0, 100.3, 99.9, 100.2),
        (100.2, 100.5, 100.0, 100.4),  # signal closes over the opening range
        (100.35, 100.6, 100.25, 100.5),  # next bar open is the fill
        (100.5, 101.7, 100.4, 101.5),  # target hit
    ]
    return [{"timestamp": start + dt.timedelta(minutes=5 * i), "open": o, "high": h,
             "low": l, "close": c, "volume": 1000, "symbol": "SYNTHA.NS", "source": "synthetic-fixture"}
            for i, (o, h, l, c) in enumerate(rows)]


class PaperbotTests(unittest.TestCase):
    def setUp(self):
        self.controls = {"opening_range_bars": 2, "reward_to_risk": 2, "max_trades_per_day": 3,
                         "max_daily_loss_inr": 1000, "flat_by": "09:40",
                         "tick_size": 0.05, "costs_file": "", "data_source": "yahoo",
                         "archive_dir": "", "journal_file": "", "max_cost_to_risk": 0.5,
                         "capital_inr": 50000, "risk_per_trade_percent": 1,
                         "max_position_value_inr": None,
                         "max_position_pct_of_capital": 100}

    def test_shipping_config_uses_risk_sizing_and_1500_flat_by(self):
        controls = bot.load_controls()
        self.assertNotIn("quantity", controls)
        self.assertEqual(controls["risk_per_trade_percent"], 1)
        self.assertEqual(controls["capital_inr"], 50000)
        self.assertEqual(controls["flat_by"], "15:00")
        nse = json.loads((Path(ROOT) / "profiles" / "nse.json").read_text(encoding="utf-8"))
        self.assertEqual(nse["default_flat_by"], "15:00")

    def test_missing_bars_are_counted_only_before_flat_by(self):
        start = dt.datetime(2026, 12, 9, 9, 15, tzinfo=bot.IST)
        bars = [{**sample_bars()[0], "timestamp": start + dt.timedelta(minutes=5 * i)}
                for i in range(76)]
        def replay(rows):
            return bot.simulate_session(rows, day=start.date(), symbol="SYNTHA.NS",
                                        data_source="fixture", controls=self.controls,
                                        costs=verified_costs(), flat_by="15:00")
        two_gaps = [b for i, b in enumerate(bars) if i not in (8, 9)]
        self.assertEqual(replay(two_gaps)["bars"], 67)
        with self.assertRaisesRegex(bot.PaperbotError, "gappy day"):
            replay([b for i, b in enumerate(bars) if i not in (8, 9, 10)])

    def test_entry_at_1430_is_blocked(self):
        start = dt.datetime(2026, 12, 9, 9, 15, tzinfo=bot.IST)
        bars = [{**sample_bars()[0], "timestamp": start + dt.timedelta(minutes=5 * i)}
                for i in range(69)]
        def signal(rows, index, opening):
            if rows[index]["timestamp"].time() == dt.time(14, 25):
                return {"signal_index": index, "fill_index": index + 1, "stop_reference": 99}
            return None
        with patch.object(bot, "opening_range_signal", side_effect=signal):
            result = bot.simulate_session(bars, day=start.date(), symbol="SYNTHA.NS",
                                          data_source="fixture", controls=self.controls,
                                          costs=verified_costs(), flat_by="15:00")
        self.assertEqual(result["trades"], [])

    def test_signal_uses_only_the_bar_available_at_signal_time(self):
        bars = sample_bars()
        original = bot.opening_range_signal(bars, 2, 2)
        altered_future = [dict(row) for row in bars]
        altered_future[3].update({"open": 999, "high": 1000, "low": 1, "close": 500})
        altered_future[4].update({"open": 2000, "high": 3000, "low": 1, "close": 2500})
        self.assertEqual(bot.opening_range_signal(altered_future, 2, 2), original)
        self.assertEqual(original["fill_index"], original["signal_index"] + 1)

    def test_next_bar_open_fill_costs_and_baseline(self):
        result = bot.simulate_session(sample_bars(), day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="synthetic-fixture", controls=self.controls,
                                      costs=verified_costs(), flat_by="09:40")
        trade = result["trades"][0]
        self.assertEqual(trade["signal_bar_index"], 2)
        self.assertEqual(trade["fill_bar_index"], 3)
        self.assertEqual(trade["fill_time"], sample_bars()[3]["timestamp"].isoformat())
        self.assertEqual(trade["outcome"], "target")
        self.assertIn("pnl_after_costs_inr", trade)
        self.assertIsNotNone(result["baseline"])
        self.assertEqual(trade["data_source"], "synthetic-fixture")
        self.assertIn("cost_in_r", trade)
        self.assertIn("breakeven_move_ticks", trade)
        self.assertEqual(trade["risk_budget_inr"], 500)
        self.assertEqual(result["risk_per_trade_percent"], 1)
        self.assertEqual(set(result["cost_sensitivity_ticks_per_side"]), {"1", "2", "3"})
        expected = size_position(50000, 1, trade["entry_fill"] - trade["stop"], 0.05,
                                 entry_price=trade["entry_fill"], max_position_pct_of_capital=100)
        self.assertEqual(trade["quantity"], expected["quantity"])

    def test_cost_to_risk_filter_skips_signal_with_reason(self):
        controls = dict(self.controls, max_cost_to_risk=0.10)
        result = bot.simulate_session(sample_bars(), day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="synthetic-fixture", controls=controls,
                                      costs=verified_costs(), flat_by="09:40")
        self.assertEqual(result["trades"], [])
        self.assertIn("cost-to-risk", result["skipped_trades"][0]["reason"])

    def test_position_cap_reduces_quantity_and_is_logged(self):
        controls = dict(self.controls, max_position_value_inr=500)
        result = bot.simulate_session(sample_bars(), day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="synthetic-fixture", controls=controls,
                                      costs=verified_costs(), flat_by="09:40")
        self.assertEqual(result["trades"][0]["quantity"], 4)
        self.assertTrue(result["trades"][0]["cap_reduced_quantity"])

    def test_stop_wins_if_stop_and_target_are_both_touched(self):
        bars = sample_bars()
        bars[4]["low"] = 99.0
        result = bot.simulate_session(bars, day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="fixture", controls=self.controls,
                                      costs=verified_costs(), flat_by="09:40")
        self.assertEqual(result["trades"][0]["outcome"], "stop")

    def test_gap_stop_fills_at_open_and_flat_by_uses_last_close(self):
        bars = sample_bars()
        bars[4].update({"high": 100.8, "low": 100.3, "close": 100.6})
        bars.append({**bars[4], "timestamp": bars[4]["timestamp"] + dt.timedelta(minutes=5),
                     "open": 99.6, "high": 99.8, "low": 99.4, "close": 99.5})
        result = bot.simulate_session(bars, day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="fixture", controls=self.controls,
                                      costs=verified_costs(), flat_by="09:45")
        trade = result["trades"][0]
        self.assertEqual(trade["outcome"], "stop-gap")
        self.assertEqual(trade["reference_exit"], 99.6)

        bars[-1].update({"open": 100.6, "high": 100.8, "low": 100.3, "close": 100.7})
        flat = bot.simulate_session(bars[:5], day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                    data_source="fixture", controls=self.controls,
                                    costs=verified_costs(), flat_by="09:40")
        self.assertEqual(flat["trades"][0]["outcome"], "flat-by")
        self.assertEqual(flat["trades"][0]["reference_exit"], 100.6)

    def test_daily_loss_lockout_prevents_later_trades(self):
        bars = sample_bars()
        bars[4]["low"] = 99.0
        bars.extend([
            {**bars[4], "timestamp": bars[4]["timestamp"] + dt.timedelta(minutes=5),
             "open": 100.5, "high": 100.6, "low": 100.4, "close": 100.5},
            {**bars[4], "timestamp": bars[4]["timestamp"] + dt.timedelta(minutes=10),
             "open": 100.5, "high": 100.7, "low": 100.4, "close": 100.6},
        ])
        controls = dict(self.controls, max_daily_loss_inr=0.01)
        result = bot.simulate_session(bars, day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="fixture", controls=controls,
                                      costs=verified_costs(), flat_by="09:50")
        self.assertTrue(result["daily_loss_locked"])
        self.assertEqual(len(result["trades"]), 1)

    def test_trade_count_limit_prevents_later_entries(self):
        bars = sample_bars()
        bars.extend([
            {**bars[4], "timestamp": bars[4]["timestamp"] + dt.timedelta(minutes=5),
             "open": 100.5, "high": 100.6, "low": 100.4, "close": 100.5},
            {**bars[4], "timestamp": bars[4]["timestamp"] + dt.timedelta(minutes=10),
             "open": 100.5, "high": 100.7, "low": 100.4, "close": 100.6},
        ])
        controls = dict(self.controls, max_trades_per_day=1)
        result = bot.simulate_session(bars, day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="fixture", controls=controls,
                                      costs=verified_costs(), flat_by="09:50")
        self.assertEqual(len(result["trades"]), 1)

    def test_unverified_costs_are_rejected(self):
        config = bot.load_cost_config(Path(ROOT) / "profiles" / "nse_costs.json")
        config["exchange_transaction"]["verified"] = False
        with self.assertRaises(bot.CostConfigError):
            bot.round_trip_cost(100, 101, 1, 0.05, config)

    def test_session_write_is_idempotent_and_raw_archive_is_reproducible(self):
        result = bot.simulate_session(sample_bars(), day=dt.date(2026, 12, 9), symbol="SYNTHA.NS",
                                      data_source="synthetic-fixture", controls=self.controls,
                                      costs=verified_costs(), flat_by="09:40")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.json"
            self.assertTrue(bot.append_idempotent(path, result))
            self.assertFalse(bot.append_idempotent(path, result))
            archived = bot.archive_bars(Path(tmp) / "archive", dt.date(2026, 12, 9), "SYNTHA.NS", sample_bars())
            self.assertEqual(bot.load_bars(archived, "SYNTHA.NS")[0]["timestamp"], sample_bars()[0]["timestamp"])

    def test_paperbot_never_imports_broker_or_dhan_modules(self):
        folder = Path(ROOT) / "trader-paperbot"
        for path in folder.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.lower() for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [(node.module or "").lower()]
                else:
                    continue
                self.assertFalse(any("trader-broker" in name or "dhan" in name for name in names),
                                 f"forbidden import in {path}: {names}")


class JournalTests(unittest.TestCase):
    def test_plan_close_reports_and_idempotency(self):
        plan = {"symbol": "SYNTHA.NS", "side": "buy", "date": "2026-12-09", "entry": 100,
                "stop": 99, "target": 102, "entry_time": "09:30", "setup": "orb"}
        records = []
        record, created = journal.log_plan(plan, "synthetic-fixture", records)
        self.assertTrue(created)
        self.assertFalse(journal.log_plan(plan, "synthetic-fixture", records)[1])
        self.assertIsNone(record["pnl_after_costs_inr"])
        closed, changed = journal.close_trade(records, record["id"], 101, 2, verified_costs(),
                                              "2026-12-09T10:00:00+05:30")
        self.assertTrue(changed)
        self.assertIn("pnl_after_costs_inr", closed)
        self.assertGreaterEqual(closed["cost_in_r"], 0)
        self.assertGreater(closed["breakeven_move_ticks"], 0)
        self.assertIsNotNone(journal.summarize(records, "test")["average_cost_in_r"])
        self.assertIsNotNone(journal.summarize(records, "test")["average_breakeven_move_ticks"])
        self.assertFalse(journal.close_trade(records, record["id"], 101, 2, verified_costs())[1])
        report = journal.report_for(records, "2026-12-09", dt.date(2026, 12, 9), dt.date(2026, 12, 9))
        self.assertEqual(report["trades"], 1)
        self.assertIn("Small samples prove nothing", report["caution"])
        self.assertEqual(report["data_sources"], ["synthetic-fixture"])

    def test_every_logged_record_has_source_and_after_cost_pnl_field(self):
        record, _ = journal.log_plan({"symbol": "X.NS", "entry": 10}, "yahoo", [])
        self.assertIn("data_source", record)
        self.assertIn("pnl_after_costs_inr", record)

    def test_all_journal_cli_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps({"symbol": "SYNTHA.NS", "side": "buy", "date": "2026-12-09",
                                             "entry": 100, "stop": 99, "target": 102}), encoding="utf-8")
            costs_path = root / "costs.json"
            costs_path.write_text(json.dumps(verified_costs()), encoding="utf-8")
            journal_path = root / "journal.json"
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(journal.main(["--market", "nse", "log-plan", "--plan", str(plan_path),
                                               "--data-source", "synthetic-fixture", "--journal", str(journal_path)]), 0)
            record_id = json.loads(out.getvalue())["record"]["id"]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(journal.main(["--market", "nse", "close", "--id", record_id,
                                               "--exit-price", "101", "--quantity", "2", "--costs",
                                               str(costs_path), "--journal", str(journal_path)]), 0)
            for command, args in (("daily-report", ["--date", "2026-12-09"]),
                                  ("weekly-report", ["--week", "2026-W50"]), ("stats", [])):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(journal.main(["--market", "nse", command, *args,
                                                   "--journal", str(journal_path)]), 0)
                payload = json.loads(out.getvalue())
                self.assertEqual(payload["trades"], 1)
                self.assertIn("pnl_after_costs_inr", payload)
                self.assertIn("Small samples prove nothing", payload["caution"])


if __name__ == "__main__":
    unittest.main()
