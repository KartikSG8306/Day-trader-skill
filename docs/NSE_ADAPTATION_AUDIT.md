# NSE adaptation audit

## Scope and method

Reviewed public upstream `Jakeschincariol/day-trader-skill` at commit `3d0f4ef` on 2026-12-05, then copied its source, skills, fixtures, and tests into this repository. The original 315 tests remain present. The full suite has 365 passing tests, including added journal, paperbot, NSE integration, and safety coverage. The US profile's session and simulator behavior remain covered by the unchanged upstream tests.

This audit records the source assumptions, the adaptation now in place, and the items that still require current exchange or broker verification. The cost model is mapped from Dhan's published retail tariff; reconcile its NSE transaction rate against your contract note. NSE holiday dates remain a template, the one-tick slippage is an initial user assumption, and Dhan historical/broker APIs remain disabled pending verification.

The imported `profiles/ind_nifty50list.csv` contains 50 rows, 50 unique symbols, and only EQ series. `python scripts/import_nse_universe.py profiles/ind_nifty50list.csv` generated `profiles/nse_universe.json` with all tickers in `SYMBOL.NS` form. The 50-symbol Yahoo probe was attempted for every constituent on 2026-12-09; all 50 requests failed at DNS resolution (`getaddrinfo failed`) before reaching Yahoo, so no ticker availability result can be claimed yet. The separate regression check confirms that `M&M.NS` is URL-encoded as `M%26M.NS`. Re-run `python scripts/check_yahoo_universe.py` from a network that can reach Yahoo to obtain availability results.

## Files with US-market assumptions

| File | Assumptions confirmed by reading | Proposed change |
|---|---|---|
| `trader-scanner/scan.py` | Nasdaq Trader symbol downloads and US security filtering; New York/DST conversion; NYSE sessions, holidays and early closes; USD formatting; 5-minute bars | Keep the US path intact behind the US profile. Add NSE universe JSON/CSV loading and NSE session/calendar behavior through the shared profile. |
| `trader-entry/entry.py` | New York/DST time math, NYSE holiday/early-close calendar, 09:30/16:00 session, 09:45/15:30 entry limits; USD display; long-only ORB/level triggers | Preserve US behavior; parameterize timezone, session, entry window, bar interval, tick rounding, and currency. Keep existing setup rules as the strategy baseline. |
| `trader-exit/exit.py` | New York/NYSE calendar, 15:55 flat-by, 09:30/16:00 times, USD parsing/formatting, cent rounding | Preserve US output under `us`; use profile timezone, configured verified flat-by, INR, and profile tick rounding for NSE. |
| `trader-timemachine/timemachine.py` | 78-bar sessions, 5-minute interval, New York conversion, NYSE early closes, 09:30/16:00 bounds, USD output | Use profile-derived bar count/session/tick; retain deterministic US defaults. Add NSE cost model and before/after cost reporting. |
| `trader-budget/size.py` | USD formatting and Alpaca-oriented sizing, US default entry window and flat-by, dollar order caps | Make currency and tick rounding profile-driven; add INR risk-based sizing and config-driven caps while retaining US mode. |
| `trader-budget/config.example.json` | $5,000 budget, USD-sized caps, 09:45/15:30/15:55 New York schedule, Alpaca broker | Keep as US example; add separate NSE paper config and clearly marked values that require verification. |
| `trader-risk/check.py` | USD formatting and `max_order_usd`; New York/NYSE session and holiday rules; US defaults | `--market nse` accepts `.NS` cash tickers and gates off the US-only PDT check; US PDT behavior remains covered by its tests. |
| `trader-broker/ticket.py` | Alpaca/IBKR-specific ticket text and tool payloads; dollar values; 15:55 defaults | Keep existing human-approved US ticket paths. Add a separate Dhan dry-run ticket and gated live path only after official docs review. |
| `trader-broker/claude_desktop_config.example.json` | Alpaca MCP and Alpaca credential variable names | Retain for US setup; add no NSE secrets to files. Document Dhan credentials as environment-only. |
| `trader-alerts/alerts.py` | New York/DST and NYSE holiday/early-close calendar; 09:30/16:00; 15:55; USD quote messages; Alpaca/IBKR fallback language | Parameterize timezone/session/calendar/flat-by and currency. Keep connectors documented only for US; use NSE-compatible price source in NSE profile. |
| `trader-news/news.py` | SEC company filings and CIK mapping in addition to Yahoo headlines | `.NS` suffixes are preserved in Yahoo symbol construction. Offline fixture integration verifies the `.NS` RSS and chart file paths and parses both headline and quote. This proves local path behavior, not current live Yahoo feed availability. SEC remains issuer/CIK-specific. |
| `trader-analyst/facts.py` | SEC EDGAR/XBRL, US GAAP, USD units and EPS display | Disable for NSE profile; do not delete the US skill. |
| `trader-analyst/metrics.example.json` | SEC XBRL source labels and USD examples | Retain for US; exclude from NSE enabled skills. |
| `trader-pelosi/ptr.py` | US House Clerk financial disclosure index and PTR documents | Disable for NSE profile; do not delete the US skill. |
| `trader-scanner/SKILL.md` | Nasdaq Trader, NYSE time/calendar, USD thresholds, US-specific symbols and examples | Document separate US and NSE behavior and state NSE limits. |
| `trader-entry/SKILL.md` | New York times, USD examples, 09:30 opening range and 15:30 cutoff | Document profile-driven times and tick behavior; keep existing US example under US profile. |
| `trader-exit/SKILL.md` | USD examples, US flat-by and early-close behavior | Add NSE instructions and explicit not-for-F&O scope. |
| `trader-timemachine/SKILL.md` | 78 bars, NYSE early close, USD examples | Explain profile-driven simulation and verified cost inputs. |
| `trader-budget/SKILL.md` | Dollar sizing examples, Alpaca order schema and New York time fields | Add INR sizing instructions while preserving US workflow. |
| `trader-risk/SKILL.md` | US calendar, PDT references, dollar risk examples | Scope the PDT guard to the US profile; NSE CLI integration test confirms three recent day trades do not trigger it. |
| `trader-broker/SKILL.md` | Alpaca/IBKR-specific connectors, credential examples, ticket and approval flow | Preserve the current US workflow. Add Dhan interface docs with dry-run as default and per-order typed confirmation for any live mode. |
| `trader-alerts/SKILL.md` | NYSE calendar, New York time, 15:55 flat-by, USD examples and US brokers | Add profile-aware alert wording and NSE time/calendar source notes. |
| `trader-news/SKILL.md` | SEC filing workflow and US issuer examples | Keep non-filing headline use where appropriate; mark SEC filing behavior US-specific. |
| `trader-analyst/SKILL.md` | SEC/EDGAR and US GAAP | Disable under NSE profile; retain for US. |
| `trader-pelosi/SKILL.md` | House Clerk/PTR and US Congress | Disable under NSE profile; retain for US. |
| `README.md` | US-only universe, USD examples, US brokers, SEC and House disclosures, New York sessions and US tax/PDT text | Dual-market overview now lists all 13 skills, NSE cash-equity limits, verified configuration requirements, and the requested SEBI wording. |
| `.claude-plugin/plugin.json` | Original 11 US-oriented skills | Plugin metadata now reflects all 13 skills. |
| `.claude-plugin/marketplace.json` | Plugin marketplace metadata; no market-specific logic found on initial review | Update only if plugin identity or included skill list needs it. |
| `tests/test_scanner.py` | Nasdaq Trader list rules, NYSE dates/times, USD strings | Keep tests unchanged for US regression; add NSE tests separately. |
| `tests/test_entry.py` | New York/DST, US market calendar, session times and dollar-priced fixtures | Keep unchanged for US regression; add NSE timezone/session/fixture coverage. |
| `tests/test_exit.py` | US session/flat-by and dollar rounding expectations | Keep unchanged; add NSE tick/currency tests. |
| `tests/test_timemachine.py` | 78-bar US sessions, early-close handling and USD examples | Keep unchanged; add NSE 75-bar/cost/tick tests. |
| `tests/test_risk.py` | US holidays, session times, PDT and USD caps | US checks remain; separate NSE CLI integration test proves PDT does not apply under `--market nse`. |
| `tests/test_budget.py` | Dollar account sizing, whole shares and dollar limits | Keep unchanged for US; add INR/tick edge cases. |
| `tests/test_broker.py` | Alpaca/IBKR tickets and USD amounts | Keep unchanged; add fake-client-only Dhan dry-run and gate tests. |
| `tests/test_alerts.py` | US holiday/early close calendar, New York time, USD output | Keep unchanged; add NSE calendar/time/currency coverage. |
| `tests/test_news.py` | SEC EDGAR, CIK mappings and US ticker examples | Existing US tests remain; NSE `.NS` fixture test covers headline and price collection, with live Yahoo availability unverified. |
| `tests/test_analyst.py` | SEC/EDGAR and US GAAP XBRL units | Keep US regression tests; confirm the skill is unavailable under NSE profile. |
| `tests/test_pelosi.py` | House Clerk/PTR data and US members | Keep US regression tests; confirm the skill is unavailable under NSE profile. |
| `tests/test_repo.py` | Repository's US skill/file inventory and docs claims | Update assertions for the additional skills and dual-profile documentation while preserving US checks. |
| `tests/_load.py` | Shared module loader only; no market assumptions found | Leave unless import structure changes. |
| `profiles/paperbot.json`, `trader-paperbot/paperbot.py`, `common/decision_engine.py` | New NSE paper strategy and controls | Implement causal long-only ORB replay, next-bar-open fills, adverse slippage, stop-first bars, open-gap fills, flat-by, full verified costs, daily limits, baseline, stable session IDs, and daily raw archives. |
| `trader-journal/journal.py` | New local paper-trade records | Implement idempotent log-plan/close and daily/weekly/stats reports with source, cost breakdown, realized after-cost INR P&L, and small-sample cautions. |
| `scripts/run_daily.py`, `docs/AUTOMATION_NSE.md`, `.github/workflows/paperbot-nse.yml`, `examples/` | New automation entry points and schedule samples | Add holiday-aware premarket/eod commands, cron, PowerShell Task Scheduler, and scheduled GitHub Actions samples. The host, timezone, symbol list, and durable storage need user configuration. |
| `tests/test_paperbot_journal.py`, `tests/test_daily_runner.py`, `tests/test_nse_integration.py` | New safety and workflow checks | Verify causal no-lookahead, broker/Dhan import isolation, fill ordering, costs, lockouts, idempotency, archive, NSE PDT behavior, `.NS` fixtures, and holiday skip. |

US-only fixture files under `tests/fixtures/` contain US tickers, SEC/House documents, and New York-timestamped bars. They are test data, not runtime configuration. Preserve them so the existing US suite remains reproducible; keep them distinct from synthetic NSE fixtures.

## Skill disposition for the NSE profile

| Skill | NSE disposition | Reason |
|---|---|---|
| `trader-scanner` | Adapt | US universe source and US session logic must be replaced/profiled; preserve signal rules unless changed by explicit tests. |
| `trader-news` | Adapt/scope | Yahoo headlines can remain; SEC filing lookup is US-specific. |
| `trader-entry` | Adapt | Existing long-only ORB and level setups are reusable after session/time/tick profile work. |
| `trader-exit` | Adapt | Replace US currency/session/flat-by assumptions with configured NSE values. |
| `trader-timemachine` | Adapt | Parameterize 78-bar session and add configured cost model. |
| `trader-budget` | Adapt | INR risk sizing, tick rounding, and NSE caps. |
| `trader-risk` | Adapt | Keep existing vetoes; make settings and calendar profile-aware; daily loss lockout. |
| `trader-broker` | Adapt cautiously | Paper/dry-run only by default; Dhan adapter is gated and cannot be implemented until official docs fields/rules are confirmed. |
| `trader-alerts` | Adapt | Profile-aware times, calendar, and currency. |
| `trader-pelosi` | Disable for NSE, retain for US | US House disclosure source. |
| `trader-analyst` | Disable for NSE, retain for US | SEC/US GAAP source. |
| `trader-journal` | Implemented | Local idempotent plan/close records, after-cost INR P&L, daily/weekly reports, and stats. |
| `trader-paperbot` | Implemented | Causal bar replay, optional Yahoo paper polling, complete verified costs, archive, baseline and lockouts; static AST test forbids broker/Dhan imports. |

## Open verification items

- Dhan Data API historical endpoint details: exact route, fields, date limits, throttling, timestamps, adjustment policy, and subscription errors must be verified from current official docs before implementation. If docs are inaccessible or unclear, leave the adapter stubbed.
- Dhan broker API: instrument master format, order fields/enums, product type, order rules, rate limits, sandbox coverage, and all endpoints must be verified before live integration. Live mode remains disabled until then.
- NSE holidays and special sessions: user-maintained from the official NSE calendar; do not infer a missing date is open.
- Cost schedule: Dhan's [published cash-intraday customer rates](https://dhan.co/pricing/) are populated and verified in `profiles/nse_costs.json`; the NSE exchange rate is flagged for reconciliation against a contract note because NSE's [member charges](https://nsearchives.nseindia.com/content/circulars/FA61137.pdf) use monthly-volume tiers. Slippage is a user-selected starting assumption.
- Cost arithmetic test: Dhan's [published example](https://blog.dhan.co/blog/intraday-trading/intraday-trading-charges/) and calculator can produce INR 82.72–82.93 for 100 shares bought at INR 1,000 and sold at INR 1,010 before slippage. The range captures the article's GST/STT rounding convention and the calculator's apparent use of unrounded STT. The unit test documents both; contract notes remain authoritative.
- Cost sensitivity: trader-timemachine and trader-paperbot report after-cost expectancy at one, two, and three slippage ticks per side, with a warning when two-tick expectancy is not positive. Both the NSE plan sizer and paperbot apply `max_cost_to_risk` before accepting a trade.
- Small-order cost estimates: contract-note mode retains configured nearest-rupee STT/stamp rounding, which can show zero for one share. Planning estimates retain paise instead; a regression test confirms one-share STT is ₹0.25 in estimation mode.
- Flat-by schedule: both `profiles/nse.json` and `profiles/paperbot.json` now use 15:10 IST. Dhan's [Risk Management Policy](https://dhan.co/risk-management-policy/) lists NSE/BSE cash at 15:20, making this 10 minutes earlier; a newer Dhan [square-off article](https://blog.dhan.co/blog/stock-market/what-are-the-latest-auto-square-off-timings/) reports 15:10 for equity cash. This source conflict means the user should confirm the applicable broker product/account timing and add a buffer if needed.
- Instrument IDs: must come from the user's downloaded Dhan instrument master; no ID can be safely assumed.
- Paperbot controls to verify: opening-range bar count, reward-to-risk, 1% risk per trade, ₹50,000 capital, maximum daily trades, maximum daily loss in INR, maximum position value/percentage, flat-by time, tick size, symbol universe, Yahoo suitability for each symbol, and cron/Task Scheduler/GitHub Actions execution times and storage. Position quantity is calculated from risk and stop distance using the shared position sizer.
