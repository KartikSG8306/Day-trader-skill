import io
import json
import os
import tempfile
import unittest
import datetime as dt
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from _load import FIX, load
from common.data_sources import YahooSource

news = load("trader-news", "news")
risk = load("trader-risk", "check")
from common.nse_universe import build_nse_universe, read_nifty50_csv


class NseIntegrationTests(unittest.TestCase):
    def test_official_nifty50_csv_fixture_builds_50_eq_yahoo_symbols(self):
        fixture = os.path.join(FIX, "trader-scanner", "ind_nifty50list.csv")
        rows = read_nifty50_csv(fixture)
        result = build_nse_universe(fixture)
        symbols = [row["symbol"] for row in rows]
        self.assertEqual(len(rows), 50)
        self.assertEqual(len(set(symbols)), 50)
        self.assertTrue(all(row["series"] == "EQ" for row in rows))
        self.assertEqual(result["row_count"], 50)
        self.assertTrue(all(row["yahoo_symbol"] == row["symbol"] + ".NS" for row in rows))
        by_symbol = {row["symbol"]: row["yahoo_symbol"] for row in rows}
        self.assertEqual(by_symbol["BAJAJ-AUTO"], "BAJAJ-AUTO.NS")
        self.assertEqual(by_symbol["M&M"], "M&M.NS")
        self.assertEqual(by_symbol["TMPV"], "TMPV.NS")

    def test_yahoo_source_url_encodes_ampersand_in_m_and_m(self):
        requests = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return b'{"chart":{"result":[{"timestamp":[],"indicators":{"quote":[{}]}}]}}'

        def opener(request, timeout):
            requests.append(request.full_url)
            return Response()

        with tempfile.TemporaryDirectory() as tmp:
            source = YahooSource(cache_dir=Path(tmp), opener=opener, retries=0, cache_seconds=0)
            source.get_bars("M&M.NS", "1d", "5d")
        self.assertEqual(len(requests), 1)
        self.assertIn("M%26M.NS", requests[0])

    def test_news_works_with_ns_tickers_and_offline_fixtures(self):
        self.assertEqual(news.yahoo_symbol("SYNTHA.NS"), "SYNTHA.NS")
        with tempfile.TemporaryDirectory() as tmp:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = news.main(["--market", "nse", "--tickers", "SYNTHA.NS", "--no-sec", "--json",
                                  "--offline", os.path.join(FIX, "trader-news"), "--state",
                                  os.path.join(tmp, "news.json"), "--now", "2026-12-09T04:30:00+00:00"])
            self.assertEqual(code, 0, err.getvalue())
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["items"][0]["ticker"], "SYNTHA.NS")
            self.assertEqual(payload["moves"][0]["ticker"], "SYNTHA.NS")
            self.assertEqual(payload["moves"][0]["price"], 101.0)

    def test_us_pdt_guard_does_not_block_nse_profile_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            def write(name, payload):
                path = os.path.join(tmp, name)
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle)
                return path

            config = {"budget": 100000, "cash_buffer_pct": 0, "max_position_pct": 100,
                      "max_order_usd": 0, "min_order_usd": 0, "max_loss_per_trade_usd": 0,
                      "max_daily_loss_usd": 0, "max_trades_per_day": 0, "max_orders_per_day": 0,
                      "min_reward_risk": 0, "require_stop": False, "no_entries_before": None,
                      "no_entries_after": None, "allow_short": False, "allow_margin": False,
                      "pdt_guard": True, "paper": True}
            orders = {"orders": [{"symbol": "SYNTHA.NS", "side": "buy", "qty": "1", "type": "market",
                                  "time_in_force": "day", "plan": {"entry": 100, "stop": 99, "target": 102}}]}
            portfolio = {"cash": 100000, "positions": []}
            recent = []
            for day, symbol in (("2026-12-09", "AAAA.NS"), ("2026-12-08", "BBBB.NS"),
                                ("2026-12-07", "CCCC.NS")):
                for side in ("buy", "sell"):
                    recent.append({"date": day, "symbol": symbol, "side": side, "status": "filled"})
            paths = [write("config.json", config), write("orders.json", orders),
                     write("portfolio.json", portfolio), write("state.json", {"orders": recent})]
            out, err = io.StringIO(), io.StringIO()
            try:
                with redirect_stdout(out), redirect_stderr(err):
                    code = risk.main(["--market", "nse", "--config", paths[0], "--orders", paths[1],
                                      "--portfolio", paths[2], "--state", paths[3], "--today", "2026-12-09",
                                      "--now", "2026-12-09 10:00", "--no-write", "--json"])
            finally:
                from common.market_profile import activate_profile, load_profile
                activate_profile(risk.__dict__, load_profile("us"))
            self.assertEqual(code, 0, out.getvalue() + err.getvalue())
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["results"][0]["verdict"], "PASS")
            self.assertFalse(any("pdt" in reason.lower() for reason in payload["results"][0]["reasons"]))

    def test_nse_risk_gate_blocks_costs_over_the_stop_risk_limit(self):
        from common.market_profile import activate_profile, load_profile
        original = load_profile("us")
        activate_profile(risk.__dict__, load_profile("nse"))
        try:
            config = {"budget": 100000, "cash_buffer_pct": 0, "max_position_pct": 100,
                      "max_order_usd": 0, "min_order_usd": 0, "max_loss_per_trade_usd": 0,
                      "max_daily_loss_usd": 0, "max_trades_per_day": 0, "max_orders_per_day": 0,
                      "min_reward_risk": 0, "require_stop": True, "no_entries_before": None,
                      "no_entries_after": None, "allow_short": False, "allow_margin": False,
                      "pdt_guard": False, "paper": True, "max_cost_to_risk": 0.20}
            order = {"symbol": "SYNTHA.NS", "side": "buy", "qty": "1", "type": "limit",
                     "time_in_force": "day", "limit_price": "100", "plan": {"entry": 100,
                     "stop": 99.99, "target": 102}}
            result = risk.check([order], config, {"cash": 100000, "positions": []}, {}, {},
                                today="2026-12-09", now=dt.datetime(2026, 12, 9, 4, 30))
        finally:
            activate_profile(risk.__dict__, original)
        self.assertEqual(result["results"][0]["verdict"], "BLOCK")
        self.assertTrue(any("cost-to-risk" in reason for reason in result["results"][0]["reasons"]))


if __name__ == "__main__":
    unittest.main()
