import importlib.util
import unittest
from pathlib import Path

from _load import ROOT

spec = importlib.util.spec_from_file_location("workflow_mode", Path(ROOT) / "scripts" / "workflow_mode.py")
workflow_mode = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow_mode)


class WorkflowModeTests(unittest.TestCase):
    def test_schedules_select_exact_mode(self):
        self.assertEqual(workflow_mode.select_mode("schedule", "30 3 * * 1-5", ""), "premarket")
        self.assertEqual(workflow_mode.select_mode("schedule", "10 10 * * 1-5", "premarket"), "eod")

    def test_dispatch_uses_requested_mode(self):
        for mode in ("premarket", "eod"):
            self.assertEqual(workflow_mode.select_mode("workflow_dispatch", "", mode), mode)

    def test_unknown_schedule_or_mode_fails(self):
        with self.assertRaises(ValueError):
            workflow_mode.select_mode("schedule", "30 3 * * *", "eod")
        with self.assertRaises(ValueError):
            workflow_mode.select_mode("workflow_dispatch", "", "unknown")


if __name__ == "__main__":
    unittest.main()
