# NSE paperbot automation

Automation runs the local, broker-isolated paper workflow only. Use `premarket` to validate configuration and `eod` to archive completed raw bars and replay the session. Both commands skip weekends and dates explicitly listed in `profiles/nse_holidays.json`. The calendar currently has no verified holiday coverage, so populate it before enabling a schedule; an uncovered year warns and must be checked against NSE's official calendar.

## Values to configure first

- Add current holiday dates and special-session close times to `profiles/nse_holidays.json`, and list covered years in `verified_years`.
- `default_flat_by` and paperbot `flat_by` are set to 15:00 IST. Validation requires at least 10 minutes before the earliest configured candidate in `dhan_square_off_candidates` (`15:10`, `15:20`). Recheck Dhan's applicable product/account cutoff before unattended use.
- Review brokerage, STT rounding, exchange transaction, SEBI, IPFT, stamp duty rounding, GST basis, and slippage in `profiles/nse_costs.json` against your Dhan contract note. Dhan's customer pricing page lists the configured NSE exchange rate, while NSE's member tariff is tiered by monthly volume. The configured one-tick slippage is your starting assumption, not a published fee. Commands refuse P&L if any field is marked unverified.
- Review `capital_inr`, `risk_per_trade_percent`, `max_cost_to_risk`, the position caps, `max_trades_per_day`, `max_daily_loss_inr`, `opening_range_bars`, `reward_to_risk`, and `tick_size` in `profiles/paperbot.json`. Quantity is sized from risk and stop distance, not a fixed one-share setting.
- Set `PAPERBOT_SYMBOLS` to a comma-separated list of current NSE cash-equity symbols ending in `.NS`, or pass `--symbol` directly.
- Keep `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in the runner's secret store if you enable notifications. They are optional and never written into the journal.

## Manual commands

```text
python scripts/run_daily.py premarket --symbol RELIANCE.NS TCS.NS
python scripts/run_daily.py eod --symbol RELIANCE.NS TCS.NS
```

For offline checks, pass `--offline tests/fixtures/syntha_synthetic.json.gz --date 2025-09-01` to `eod`. Synthetic fixtures are not historical market data.

## Cron (Linux)

The example assumes the host supports `CRON_TZ`; verify your cron implementation and Python/repository paths.

```cron
CRON_TZ=Asia/Kolkata
0 9 * * 1-5 cd /path/to/day-trader-skill && PAPERBOT_SYMBOLS=RELIANCE.NS,TCS.NS python scripts/run_daily.py premarket >> trader/logs/premarket.log 2>&1
40 15 * * 1-5 cd /path/to/day-trader-skill && PAPERBOT_SYMBOLS=RELIANCE.NS,TCS.NS python scripts/run_daily.py eod >> trader/logs/eod.log 2>&1
```

## Windows Task Scheduler

Run the provided `examples/run_paperbot_task.ps1` as the Windows account that owns the repository. It registers weekday premarket and end-of-day tasks. Review the repository path, Python executable, symbols, account, and local timezone in the sample before registration.

## GitHub Actions

`.github/workflows/paperbot-nse.yml` uses UTC schedules corresponding to 09:00 and 15:40 IST. Set the repository variable `PAPERBOT_SYMBOLS`, keep verified settings in the checkout, and make sure the workflow has permission to save artifacts if you need durable raw-bar archives. Hosted runners are ephemeral by default, so they do not replace a persistent local archive.

All reports include after-cost P&L, a baseline comparison, and this caution: small samples prove nothing. Paper results are not predictions or evidence of an edge. The optional Telegram notifier sends summaries through Telegram's HTTPS API using Python `urllib`; it does not interact with a broker.
