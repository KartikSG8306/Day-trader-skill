import importlib.util
import tempfile
import unittest
from pathlib import Path

from _load import ROOT

spec = importlib.util.spec_from_file_location("replay_nse", Path(ROOT) / "scripts/replay_nse.py")
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)


class ReplayNseTests(unittest.TestCase):
    def test_config_hash_is_stable_and_tracks_file_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text("{}", encoding="utf-8")
            first = replay.config_hash({"config": path})
            self.assertEqual(first, replay.config_hash({"config": path}))
            path.write_text('{"x": 1}', encoding="utf-8")
            self.assertNotEqual(first, replay.config_hash({"config": path}))

    def test_summary_compares_only_sessions_with_baselines(self):
        sensitivity = {str(t): {"trades": 1, "pnl_after_costs_inr": -2} for t in (1, 2, 3)}
        session = {"cost_sensitivity_ticks_per_side": sensitivity, "baseline": {"pnl_after_costs_inr": 4},
                   "pnl_after_costs_inr": -2}
        result = replay.summarize([session, dict(session, baseline=None)])
        self.assertEqual(result["baseline_sessions"], 1)
        self.assertEqual(result["strategy_pnl_on_baseline_sessions_inr"], -2)
        self.assertEqual(result["cost_sensitivity_ticks_per_side"]["2"]["trades"], 2)
        self.assertTrue(result["setup_cost_warning"])
