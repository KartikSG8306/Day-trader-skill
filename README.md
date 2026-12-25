# The Day Trader skill

13 Claude skills for day trading: scan charts, monitor headlines, check entries and exits, record trades, and replay paper strategies.

This repository preserves the upstream US trading skills and adds a separate profile for NSE cash-equity intraday paper trading. The Python tools use the standard library. Nothing sends an order by default.

## Install

The original skills can be installed from `https://github.com/Jakeschincariol/day-trader-skill`, or through Claude Code:

```text
/plugin marketplace add Jakeschincariol/day-trader-skill
/plugin install day-trader-skill@day-trader-skill
```

## The skills

- `/trader-scanner` scans charts for setups.
- `/trader-news` monitors headlines and issuer filings.
- `/trader-entry` checks long-only opening-range and price-level triggers.
- `/trader-exit` plans stops, targets, and a flat-by time.
- `/trader-timemachine` simulates historical outcomes.
- `/trader-risk` checks limits and can veto a trade.
- `/trader-budget` sizes positions.
- `/trader-broker` formats tickets and records approvals.
- `/trader-alerts` tracks price and time alerts.
- `/trader-analyst` reads US SEC filings; disabled for the NSE profile.
- `/trader-pelosi` reads US House disclosures; disabled for the NSE profile.
- `/trader-journal` records plans, fills, and performance reports.
- `/trader-paperbot` runs causal, broker-isolated paper replays and optional paper monitoring.

## Indian markets (NSE)

Select the profile with `--market nse` or `TRADER_MARKET=nse`. Commands default to the US profile when neither is set. The market loader is in `common/market_profile.py`; profile data is in `profiles/`.

The NSE profile is for NSE cash equity, intraday only. It uses the Asia/Kolkata timezone, 09:15 to 15:30 session, 5-minute bars, INR, and a 0.05 tick. It does not support options, futures, or short selling. The journal and causal paperbot use Yahoo and local files; live broker integration remains disabled until its official fields and rules are verified. Paperbot uses the shared risk sizer at 1% of ₹50,000 capital (₹500 risk per trade) by default, then applies the position cap.

Before relying on any market result:

1. Fill `profiles/nse_holidays.json` from the official NSE holiday and special-session calendar. An empty or uncovered calendar triggers a warning.
2. Save NSE's official NIFTY 50 CSV as `profiles/ind_nifty50list.csv` (from the repository root), then run `python scripts/import_nse_universe.py profiles/ind_nifty50list.csv`. This validates 50 unique EQ rows and replaces `profiles/nse_universe.json` with the current list and `SYMBOL.NS` Yahoo tickers. Run `python scripts/check_yahoo_universe.py` to probe every ticker and report failures.
3. Review `profiles/nse_costs.json` against your Dhan tariff and contract note. It is prefilled from Dhan's published retail schedule; reconcile the NSE transaction-rate caveat noted there and review the one-tick slippage assumption.
4. The profile ships with `default_flat_by` set to 15:10 IST. Dhan's [Risk Management Policy](https://dhan.co/risk-management-policy/) lists NSE/BSE cash square-off at 15:20, while a newer [Dhan article](https://blog.dhan.co/blog/stock-market/what-are-the-latest-auto-square-off-timings/) says 15:10 for equity cash; confirm which applies to your product and account.
5. Use paper mode. No automatic real orders are enabled.

`trader-journal/journal.py` records plans and after-cost closes. `trader-paperbot/paperbot.py replay` is the default causal workflow; `live-paper` is an optional Yahoo polling mode. Configure and schedule these workflows only after verifying the values in [Automation for NSE](docs/AUTOMATION_NSE.md).

The sample universe and generated test bars are not real constituents or market history. Yahoo is an unofficial, rate-limited source. Synthetic fixtures are marked synthetic and are only for offline software testing.

SEBI's studies of individual F&O traders found most lose money. This tool covers cash equity only.

## Development

The suite is run with:

```bash
python -m unittest discover -s tests
```

Use Python 3.10 or newer. US behavior is retained under `--market us`; `profiles/us.json` and the tests are the compatibility baseline. NSE workflows use standard-library Python only.

## Fine print

The Time Machine and paper fills are simulations, not predictions or guarantees. Costs, data quality, slippage, and limited samples can change results. Review every warning and verify important values against current official exchange and broker information.
