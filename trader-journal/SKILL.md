---
name: trader-journal
description: Log an intraday cash-equity plan, close a paper trade with a verified cost model, and review daily, weekly, and aggregate results. Use after creating a plan or recording an exit. Records retain their data source and after-cost P&L so the journal can explain realized outcomes. This skill does not place orders, infer missing costs, or claim that a small sample predicts future results.
---

# Trader Journal

Use the local JSON journal to preserve plans and paper fills. The Python program uses only the standard library and never connects to a broker.

## Commands

```text
python trader-journal/journal.py --market nse log-plan --plan trader/plan.json --data-source yahoo
python trader-journal/journal.py --market nse close --id <trade-id> --exit-price 123.45 --quantity 10 --costs profiles/nse_costs.json
python trader-journal/journal.py --market nse daily-report --date 2026-12-09
python trader-journal/journal.py --market nse weekly-report --week 2026-W50
python trader-journal/journal.py --market nse stats
```

The journal defaults to `trader/journal.json`; override it with `--journal`. `log-plan` is idempotent for the same plan. A plan has an ID, symbol, side, plan date, entry, stop, target, entry time, source, data source, status, and `pnl_after_costs_inr` (null until closed). `close` is idempotent when repeated with the same exit details. It refuses to close with an incomplete or unverified cost model.

Closed records include reference and fill prices, quantity, gross P&L, every configured cost, net P&L after costs, cost as a fraction of initial risk (R), break-even move in ticks, exit time, and data source. Keep all amounts in INR for NSE records. Do not mix US and NSE records in one performance interpretation.

## Interpreting reports

Daily and weekly reports show trade count, wins/losses, realized P&L after costs, cost sum, average cost in R, and average break-even move in ticks. Aggregate stats show the same across closed records. Each report states that small samples prove nothing and that past outcomes do not establish an edge. Treat missing or synthetic data as a limitation, not a result.

This is record keeping, not financial advice. It creates no orders and no recommendation.

## Workflow details

1. Read the plan file and confirm its symbol, date, side, and entry before logging it.
2. Choose the data source that produced the plan. Use `synthetic-fixture` for generated bars.
3. Keep the returned stable trade ID. Use that ID when recording the exit.
4. At close, enter the actual paper exit price and filled quantity. Do not estimate either value from a target or stop that was not reached.
5. Review the breakdown for brokerage, taxes, exchange charges, GST, and slippage. The calculator uses the explicit basis in the cost file.
6. Run a daily or weekly report after all expected closes are entered.
7. Use `stats` for an all-time view, and keep separate journals for different markets or strategies when comparisons would otherwise mix them.

## Record rules

- A plan without a close remains `planned`; it has `pnl_after_costs_inr: null`.
- A close cannot be overwritten with a different exit. Correct an erroneous record by editing a reviewed copy of the JSON journal and preserving an audit note.
- Repeating an identical `log-plan` or close command is safe and does not create another trade.
- A data source is mandatory on every record. If the plan has none, the journal records the explicit `user-provided` label.
- Never convert a missing price, fee, or quantity to zero to make a report look complete.
- Daily and weekly periods use the trade's plan date. The all-time report includes closed trades only.
- Wins and losses are determined from after-cost P&L, not the before-cost move.

If a report has no closed trades, it reports zero realized P&L and zero costs. That is not evidence of profitability or safety. Check the underlying records and cost values before sharing a result.

## Corrections and review

Keep a backup before any manual JSON repair.
Write the reason for a correction in a separate dated note.
Do not delete losing trades or failed paper runs from a performance sample.
Check that the selected profile is NSE before recording INR values.
Check that the cost file matches the actual product and order type.
Do not enter an approximate brokerage amount when the broker schedule is unknown.
Reconcile each closed quantity with the paper execution log.
Do not use this file as the only backup of important records.
