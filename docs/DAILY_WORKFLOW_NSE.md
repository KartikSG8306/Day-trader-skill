# Daily workflow — NSE cash equity paper trading

All times below are Indian Standard Time (Asia/Kolkata). This is a starter checklist; it does not send orders.

## Before the session

- Confirm the date is a trading day using the maintained holiday and special-session calendar.
- Refresh the user-maintained symbol universe and check its source date.
- Check data source status, timestamp timezone, missing bars, and zero-volume bars.
- Confirm `default_flat_by`, costs, risk settings, and paper mode are configured and reviewed.

## Session flow

1. After 09:15, scan the configured universe using completed bars only.
2. Review each signal and its data-quality warnings.
3. Plan entry, stop, target, and size using the configured INR risk limit and tick size.
4. Compare historical odds with costs and record the plan in the journal.
5. If using the paper bot, allow only its paper mode and review its run log; it must not access broker credentials.

## End of day

- At or after the configured flat-by time, reconcile paper positions and log exits.
- Review gross and after-cost results, baseline comparison, data source, and warnings.
- Treat small samples as inconclusive; a paper result is not evidence of a live edge.
