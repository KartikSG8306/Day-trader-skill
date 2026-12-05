# NSE adaptation audit

## Scope and method

Reviewed public upstream `Jakeschincariol/day-trader-skill` at commit `3d0f4ef` on 2026-12-05, then copied its source, skills, fixtures, and tests into this repository. The original 315 tests remain present and pass alongside 20 added profile/NSE checks (335 total). The US profile's session and simulator behavior were checked against those unchanged upstream tests.

This audit records the source assumptions, the adaptation now in place, and the items that still require current exchange or broker verification. NSE holiday dates, transaction-cost inputs, and Dhan historical/broker API contracts intentionally remain placeholders or disabled until verified.

## Files with US-market assumptions

| File | Assumptions confirmed by reading | Proposed change |
|---|---|---|
| `trader-scanner/scan.py` | Nasdaq Trader symbol downloads and US security filtering; New York/DST conversion; NYSE sessions, holidays and early closes; USD formatting; 5-minute bars | Keep the US path intact behind the US profile. Add NSE universe JSON/CSV loading and NSE session/calendar behavior through the shared profile. |
| `trader-entry/entry.py` | New York/DST time math, NYSE holiday/early-close calendar, 09:30/16:00 session, 09:45/15:30 entry limits; USD display; long-only ORB/level triggers | Preserve US behavior; parameterize timezone, session, entry window, bar interval, tick rounding, and currency. Keep existing setup rules as the strategy baseline. |
| `trader-exit/exit.py` | New York/NYSE calendar, 15:55 flat-by, 09:30/16:00 times, USD parsing/formatting, cent rounding | Preserve US output under `us`; use profile timezone, configured verified flat-by, INR, and profile tick rounding for NSE. |
| `trader-timemachine/timemachine.py` | 78-bar sessions, 5-minute interval, New York conversion, NYSE early closes, 09:30/16:00 bounds, USD output | Use profile-derived bar count/session/tick; retain deterministic US defaults. Add NSE cost model and before/after cost reporting. |
| `trader-budget/size.py` | USD formatting and Alpaca-oriented sizing, US default entry window and flat-by, dollar order caps | Make currency and tick rounding profile-driven; add INR risk-based sizing and config-driven caps while retaining US mode. |
| `trader-budget/config.example.json` | $5,000 budget, USD-sized caps, 09:45/15:30/15:55 New York schedule, Alpaca broker | Keep as US example; add separate NSE paper config and clearly marked values that require verification. |
| `trader-risk/check.py` | USD formatting and `max_order_usd`; New York/NYSE session and holiday rules; US defaults | Read profile-aware currency, risk limits, session/calendar and tick size. Preserve current US checks and behavior. |
| `trader-broker/ticket.py` | Alpaca/IBKR-specific ticket text and tool payloads; dollar values; 15:55 defaults | Keep existing human-approved US ticket paths. Add a separate Dhan dry-run ticket and gated live path only after official docs review. |
| `trader-broker/claude_desktop_config.example.json` | Alpaca MCP and Alpaca credential variable names | Retain for US setup; add no NSE secrets to files. Document Dhan credentials as environment-only. |
| `trader-alerts/alerts.py` | New York/DST and NYSE holiday/early-close calendar; 09:30/16:00; 15:55; USD quote messages; Alpaca/IBKR fallback language | Parameterize timezone/session/calendar/flat-by and currency. Keep connectors documented only for US; use NSE-compatible price source in NSE profile. |
| `trader-news/news.py` | SEC company filings and CIK mapping in addition to Yahoo headlines | Keep usable as a general headline reader if safe; disable SEC filing fetches for NSE or clearly scope them to US-listed issuers. |
| `trader-analyst/facts.py` | SEC EDGAR/XBRL, US GAAP, USD units and EPS display | Disable for NSE profile; do not delete the US skill. |
| `trader-analyst/metrics.example.json` | SEC XBRL source labels and USD examples | Retain for US; exclude from NSE enabled skills. |
| `trader-pelosi/ptr.py` | US House Clerk financial disclosure index and PTR documents | Disable for NSE profile; do not delete the US skill. |
| `trader-scanner/SKILL.md` | Nasdaq Trader, NYSE time/calendar, USD thresholds, US-specific symbols and examples | Document separate US and NSE behavior and state NSE limits. |
| `trader-entry/SKILL.md` | New York times, USD examples, 09:30 opening range and 15:30 cutoff | Document profile-driven times and tick behavior; keep existing US example under US profile. |
| `trader-exit/SKILL.md` | USD examples, US flat-by and early-close behavior | Add NSE instructions and explicit not-for-F&O scope. |
| `trader-timemachine/SKILL.md` | 78 bars, NYSE early close, USD examples | Explain profile-driven simulation and verified cost inputs. |
| `trader-budget/SKILL.md` | Dollar sizing examples, Alpaca order schema and New York time fields | Add INR sizing instructions while preserving US workflow. |
| `trader-risk/SKILL.md` | US calendar, PDT references, dollar risk examples | Keep US-only checks scoped; add NSE-specific configured risk limits and no-live-default guidance. |
| `trader-broker/SKILL.md` | Alpaca/IBKR-specific connectors, credential examples, ticket and approval flow | Preserve the current US workflow. Add Dhan interface docs with dry-run as default and per-order typed confirmation for any live mode. |
| `trader-alerts/SKILL.md` | NYSE calendar, New York time, 15:55 flat-by, USD examples and US brokers | Add profile-aware alert wording and NSE time/calendar source notes. |
| `trader-news/SKILL.md` | SEC filing workflow and US issuer examples | Keep non-filing headline use where appropriate; mark SEC filing behavior US-specific. |
| `trader-analyst/SKILL.md` | SEC/EDGAR and US GAAP | Disable under NSE profile; retain for US. |
| `trader-pelosi/SKILL.md` | House Clerk/PTR and US Congress | Disable under NSE profile; retain for US. |
| `README.md` | US-only universe, USD examples, US brokers, SEC and House disclosures, New York sessions and US tax/PDT text | Add an Indian-market section and keep a clearly scoped US section. Correct the overall claims to reflect the two profiles. |
| `.claude-plugin/plugin.json` | Lists all 11 US-oriented skills as available to the plugin | Include added journal/paperbot skills and ensure NSE-only disabled skills are described/scoped, without deleting US skills. |
| `.claude-plugin/marketplace.json` | Plugin marketplace metadata; no market-specific logic found on initial review | Update only if plugin identity or included skill list needs it. |
| `tests/test_scanner.py` | Nasdaq Trader list rules, NYSE dates/times, USD strings | Keep tests unchanged for US regression; add NSE tests separately. |
| `tests/test_entry.py` | New York/DST, US market calendar, session times and dollar-priced fixtures | Keep unchanged for US regression; add NSE timezone/session/fixture coverage. |
| `tests/test_exit.py` | US session/flat-by and dollar rounding expectations | Keep unchanged; add NSE tick/currency tests. |
| `tests/test_timemachine.py` | 78-bar US sessions, early-close handling and USD examples | Keep unchanged; add NSE 75-bar/cost/tick tests. |
| `tests/test_risk.py` | US holidays, session times, PDT and USD caps | Keep unchanged for US; add NSE daily-loss and currency tests. |
| `tests/test_budget.py` | Dollar account sizing, whole shares and dollar limits | Keep unchanged for US; add INR/tick edge cases. |
| `tests/test_broker.py` | Alpaca/IBKR tickets and USD amounts | Keep unchanged; add fake-client-only Dhan dry-run and gate tests. |
| `tests/test_alerts.py` | US holiday/early close calendar, New York time, USD output | Keep unchanged; add NSE calendar/time/currency coverage. |
| `tests/test_news.py` | SEC EDGAR, CIK mappings and US ticker examples | Keep US tests unchanged; make NSE filing behavior explicitly disabled. |
| `tests/test_analyst.py` | SEC/EDGAR and US GAAP XBRL units | Keep US regression tests; confirm the skill is unavailable under NSE profile. |
| `tests/test_pelosi.py` | House Clerk/PTR data and US members | Keep US regression tests; confirm the skill is unavailable under NSE profile. |
| `tests/test_repo.py` | Repository's US skill/file inventory and docs claims | Update assertions for the additional skills and dual-profile documentation while preserving US checks. |
| `tests/_load.py` | Shared module loader only; no market assumptions found | Leave unless import structure changes. |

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
| `trader-journal` | Add | Local paper-trade record and reporting. |
| `trader-paperbot` | Add | Causal, isolated paper simulation only. |

## Open verification items

- Dhan Data API historical endpoint details: exact route, fields, date limits, throttling, timestamps, adjustment policy, and subscription errors must be verified from current official docs before implementation. If docs are inaccessible or unclear, leave the adapter stubbed.
- Dhan broker API: instrument master format, order fields/enums, product type, order rules, rate limits, sandbox coverage, and all endpoints must be verified before live integration. Live mode remains disabled until then.
- NSE holidays and special sessions: user-maintained from the official NSE calendar; do not infer a missing date is open.
- NSE transaction taxes/fees, Dhan brokerage, and slippage inputs: placeholders only until filled from current published sources.
- Dhan's current intraday auto-square-off timing: user must verify before setting `default_flat_by`.
- Instrument IDs: must come from the user's downloaded Dhan instrument master; no ID can be safely assumed.
- US profile compatibility: the unchanged upstream suite passes as part of the 335-test full run; preserve this check when changing shared profile behavior.
