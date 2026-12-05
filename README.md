# day-trader-skill

Starter workspace for adapting the day-trader-skill project to Indian cash-equity intraday paper trading. The upstream source repository was not present when this scaffold was created, so this is not yet a complete adaptation and does not claim US compatibility.

## Indian markets (NSE)

Market settings are in `profiles/nse.json`; select them in code with `load_profile("nse")`, through `TRADER_MARKET=nse`, or later via the shared `--market nse` command option. The loader defaults to `us` for compatibility, but `profiles/us.json` is only a starter baseline until reconciled with upstream.

Before using results, set `default_flat_by` to a verified time before the broker's intraday auto-square-off; fill `profiles/nse_holidays.json` from the official NSE holiday list; replace the illustrative entries in `profiles/nse_universe.json` with a current official NIFTY 50 export; and fill every placeholder in `profiles/nse_costs.json` from current published schedules. The default data source is Yahoo; Dhan data remains optional and must be verified against official Dhan documentation before implementation.

Start with paper-only workflows. This scaffold contains no order-sending code. Never treat paper fills as equivalent to live fills. Most retail day traders lose money; SEBI studies report losses among individual equity derivatives traders. This tool does not create an edge and is not financial advice. The SEBI observation concerns derivatives, which are out of scope here.

## Development status

The profile loader and starter tests are in place. Scanner, data sources, risk, journal, paperbot, scheduling, and the broker adapter remain to be implemented in the phases described by the task. Complete the file-by-file audit in `docs/NSE_ADAPTATION_AUDIT.md` after bringing in the upstream repository.
