---
name: trader-paperbot
description: Replay a configurable NSE cash-equity opening-range strategy one completed bar at a time, or optionally poll Yahoo for a live paper session. Uses a shared signal rule, next-bar-open fills with configured slippage, conservative stop-first handling, gap fills, a verified full-cost model, daily loss and trade limits, and a baseline comparison. Idempotent daily sessions archive raw bars. It never imports broker code or sends orders.
---

# Trader Paperbot

The default workflow is a causal replay of completed bars. It signals on a completed bar and fills at the next bar's open, with the configured slippage applied. It assumes the stop fills first if a bar touches stop and target, fills gaps at the bar open, and closes any position by the configured flat-by time. Quantity uses the shared `common.market_math.size_position` code used by `trader-budget`: the default risk budget is 1% of ₹50,000 (₹500), then position caps are applied.

## Run an offline replay

```text
python trader-paperbot/paperbot.py replay --bars tests/fixtures/syntha_synthetic.json.gz --date 2025-09-01 --flat-by 15:10
```

The cost model is mandatory. `profiles/nse_costs.json` is prefilled from Dhan's published retail pricing and the user-selected one-tick slippage assumption. Simulated/planned costs preserve paise on per-trade STT and stamp duty estimates so tiny share quantities do not round those fees to zero; closed journal records use the configured contract-note rounding. Review the exchange-rate caveat and verify values against your contract note. Controls are in `profiles/paperbot.json`, including `max_cost_to_risk` (default 0.20), `max_position_value_inr` (no hard rupee cap unless set), and `max_position_pct_of_capital` (default 100). A rejected signal records its cost-to-risk reason. Results include after-cost sensitivity at one, two, and three slippage ticks per side, a warning when two-tick expectancy is not positive, a same-session buy-and-hold baseline, and an idempotent session key.

## Optional live paper loop

```text
python trader-paperbot/paperbot.py live-paper --symbol RELIANCE.NS --flat-by 15:15
```

This option polls Yahoo chart data using `urllib`, evaluates complete bars only, and writes simulated results. It does not route orders. Raw bars are archived by date. You can set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to receive an optional text summary; credentials are read only from the environment.

## Safety and interpretation

Daily trade-count and realized-loss lockouts come from the paperbot profile. A lockout prevents new signals for the rest of that session. Stop/target outcomes within one bar are ambiguous, so the replay conservatively assumes the stop. Gap exits are filled at the observed open plus configured adverse slippage.

Reports show after-cost results and compare the strategy with a same-day baseline. Synthetic bars are only for software checks. Small samples prove nothing; past results do not establish an edge. This is not financial advice. The paperbot contains no broker imports and must remain disconnected from order execution.

## Replay assumptions

- The opening range is the high and low of the configured first `opening_range_bars` bars.
- A long signal occurs only when a completed bar closes above that opening-range high.
- The decision engine receives bars only through the signal bar. The next bar's open is the first eligible fill price.
- Slippage is adverse by the configured number of ticks on each side.
- The stop is the opening-range low. The target is the configured reward-to-risk multiple from the simulated fill.
- If the next bar opens beyond the stop or target, use that open as the reference fill price.
- If the bar's range touches both stop and target, record the stop first.
- A position that remains open at the configured flat-by time exits at the close of the last bar ending by that time.
- If a complete replay has no bar through flat-by, stop with an error instead of inventing a price.
- At most `max_trades_per_day` trades can open. Once cumulative realized after-cost loss reaches `max_daily_loss_inr`, no later signals can open.

## Data and repeat runs

Replay input can be a JSON bar list or the generated Yahoo-shaped synthetic gzip fixtures. Every bar needs an ISO timestamp, OHLC values, and a volume field. Bars are sorted by timestamp and checked for valid OHLC ranges. The source label travels into each trade record.

Raw daily rows are stored as deterministic gzip JSON under `trader/raw-bars/YYYY-MM-DD/`. A stable session key combines the date, symbol, and strategy settings. Repeating an identical input leaves the saved session untouched; a changed input for the same settings replaces that session record instead of silently doubling its trades.

The baseline buys the first bar's open and exits at the last complete bar close before flat-by, using the same quantity and costs. It is a reference comparison, not a benchmark portfolio or a validated strategy. Compare the number of observations, data sources, and cost assumptions before interpreting a difference.

## Optional paper polling

`live-paper` fetches Yahoo 5-minute bars with a short timeout and processes only rows whose five-minute interval has ended. It replays the current date's complete bars through the shared signal engine and updates the idempotent session record. It does not maintain a broker position and cannot guarantee real fills. Do not use an unfinished bar as a signal.

Telegram summaries are disabled unless both `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` exist in the environment. Never put either value in a command line, profile, source file, log, or journal record.

If no qualifying signal appears, the session records no trades; it must not invent a setup to make a report look active.
Use one symbol per replay file and do not combine instruments into one OHLC sequence.
Avoid changing the configured cost model halfway through an archived session.
Review the archived bar timestamps and symbol before comparing reruns.
If Yahoo returns an empty chart or malformed OHLC, the run fails without an estimated result.
Holiday skipping depends on the user-maintained verified calendar.
An unverified or uncovered holiday year should be resolved before unattended use.
