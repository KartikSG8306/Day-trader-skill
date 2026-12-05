# The Day Trader skill

11 Claude skills for day trading: scan thousands of charts, track breaking news, time every entry and exit, and replay every outcome before you risk a dollar.

This repository preserves the upstream US trading skills and adds a separate profile for NSE cash-equity intraday paper trading. The Python tools use the standard library. Nothing sends an order by default.

## Install

The original skills can be installed from `https://github.com/Jakeschincariol/day-trader-skill install skill`, or through Claude Code:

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

## Indian markets (NSE)

Select the profile with `--market nse` or `TRADER_MARKET=nse`. Commands default to the US profile when neither is set. The market loader is in `common/market_profile.py`; profile data is in `profiles/`.

The NSE profile is for NSE cash equity, intraday only. It uses the Asia/Kolkata timezone, 09:15 to 15:30 session, 5-minute bars, INR, and a 0.05 tick. It does not support options, futures, or short selling. At this stage the market profile and Yahoo data foundation are being added; the live Dhan adapter remains disabled until its official fields and rules are verified.

Before relying on any market result:

1. Fill `profiles/nse_holidays.json` from the official NSE holiday and special-session calendar. An empty or uncovered calendar triggers a warning.
2. Replace the clearly labeled sample in `profiles/nse_universe.json` with a current NIFTY 50 list exported from NSE. The loader also accepts CSV exports; the constituents change over time.
3. Fill `profiles/nse_costs.json` using current Dhan brokerage and official tax and fee schedules. Null cost fields mean after-cost results are not ready to interpret.
4. Set `default_flat_by` to a verified time earlier than Dhan's intraday auto-square-off. The shipped value is deliberately unresolved.
5. Use paper mode. No automatic real orders are enabled.

The sample universe and generated test bars are not real constituents or market history. Yahoo is an unofficial, rate-limited source. Synthetic fixtures are marked synthetic and are only for offline software testing.

Most retail day traders lose money. SEBI studies cited in the project request concern individual equity-derivatives traders; derivatives are out of scope here. This tool does not create an edge and is not financial advice.

## Development

The upstream suite is run with:

```bash
python -m unittest discover -s tests
```

Use Python 3.10 or newer. US behavior is retained under `--market us`; `profiles/us.json` and the tests are the compatibility baseline. NSE features are being implemented in phases.

## Fine print

The Time Machine and paper fills are simulations, not predictions or guarantees. Costs, data quality, slippage, and limited samples can change results. Review every warning and verify important values against current official exchange and broker information.
