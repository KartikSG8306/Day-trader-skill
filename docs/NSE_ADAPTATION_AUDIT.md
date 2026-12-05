# NSE adaptation audit — starter scaffold

## Audit status

The supplied workspace did not contain the upstream `day-trader-skill` repository. This audit is therefore a scaffold, not a completed inventory. No source files were available to inspect, and no US assumptions can be truthfully attributed to particular upstream files yet. Re-run Phase 0 after importing the repository and complete the table before adapting its scripts.

## File inventory

| File | US assumption confirmed by reading | Proposed action |
|---|---|---|
| Upstream files unavailable | Not audited | Search for and read timezone/session/bar-count, currency, data-provider, symbol-universe, and US filing assumptions. Parameterize market-dependent behavior; preserve US behavior in `profiles/us.json`. |

Suggested search terms from the task: `America/New_York`, `ZoneInfo`, `78`, `9, 30`, `16`, `nasdaqtrader`, `alpaca`, `ibkr`, `early`. Search results must be checked in context; matches alone are not evidence.

## Skills

| Skill | NSE profile action | Reason |
|---|---|---|
| `trader-pelosi` | Disable | Based on US congressional filings. |
| `trader-analyst` | Disable | Based on US SEC/company filing sources. |
| Other upstream skills | Pending source review | Preserve US capability and adapt only after reading each skill's implementation and instructions. |

## Open verification items

- Import the upstream repository and compare its current behavior before asserting the US profile is equivalent.
- Fill the NSE holiday file from the official NSE calendar.
- Replace the sample universe with a current official NIFTY 50 constituent export.
- Verify Dhan data and order API details from official documentation before implementing those adapters.
- Verify Dhan's current intraday square-off timing and published charges before setting related configuration.
