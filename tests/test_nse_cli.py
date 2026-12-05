import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class NseOfflineCommandTests(unittest.TestCase):
    def test_scanner_runs_causally_from_local_synthetic_charts(self):
        result = subprocess.run([
            sys.executable, "trader-scanner/scan.py", "orb", "--market", "nse",
            "--symbols", "SYNTHA,SYNTHB", "--offline", "tests/fixtures",
            "--now", "2025-11-21 10:15", "--no-write", "--min-price", "0", "--min-volume", "0",
        ], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("10:15 AM IST", result.stdout)
        self.assertIn("09:15 to 9:30 AM", result.stdout)
        self.assertIn("Fetched 2 of 2 charts", result.stdout)
        self.assertNotIn("ET", result.stdout)

    def test_entry_runs_offline_and_reports_ist_inr(self):
        result = subprocess.run([
            sys.executable, "trader-entry/entry.py", "check", "SYNTHA", "--market", "nse",
            "--offline", "tests/fixtures", "--now", "2025-11-21 10:15", "--json",
        ], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)  # waiting is not a trigger
        payload = json.loads(result.stdout)
        self.assertEqual(payload["symbol"], "SYNTHA.NS")
        self.assertEqual(payload["currency"], "INR")
        self.assertEqual(payload["timezone"], "Asia/Kolkata")
        self.assertIn("₹", payload["reason"])


if __name__ == "__main__":
    unittest.main()
