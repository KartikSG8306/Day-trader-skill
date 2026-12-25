# NSE paper trading quickstart for Windows PowerShell

Run these commands from the repository root in the same PowerShell session.
The replay is simulated cash-equity trading. It does not place orders. Small
samples prove nothing, and paper results do not establish an edge.

## Set up

Replace the first path if your checkout lives elsewhere.

```powershell
Set-Location 'D:\My Source\Projects\Day-trader-skill'
$env:TRADER_MARKET = 'nse'
python scripts/replay_nse.py --help
python trader-journal/journal.py --help
```

These commands work offline. Python needs access to the IANA
`Asia/Kolkata` timezone data. Review the cost, risk, position-cap and
square-off settings and the holiday calendar before relying on results.

## Replay one date or the last five completed dates

These commands need network access to Yahoo. Change the date or the number
of days for your own run.

```powershell
python scripts/replay_nse.py --symbol RELIANCE.NS --date 2026-12-04 --output-dir artifacts/reliance-replay
python scripts/replay_nse.py --universe profiles/nse_universe.json --days 5 --output-dir artifacts/nifty-last-5
```

The second command reads the 50 symbols from the imported universe. It
requests 60 days of five-minute Yahoo bars per symbol and selects the latest
five completed dates present in the data. It reports unavailable symbols,
missing dates and rejected sessions in `reports/stats.json` and exits
nonzero when results are incomplete. Check the date list and errors before
comparing results. Yahoo availability and history limits can vary.

The commands were attempted during preparation of this guide. DNS resolution
failed for Yahoo, so neither online replay could be verified against live
market data here. The offline example below completed successfully.

## Outputs and reports

Each replay output directory contains `paperbot.json` with session journal
records, `raw-bars/YYYY-MM-DD/SYMBOL-5m.json.gz` with daily bars, and
`reports/YYYY-MM-DD.json`, `reports/weekly-report.json` and
`reports/stats.json` with daily, ISO-week and whole-run summaries.
The regular `scripts/run_daily.py` and `trader-paperbot/paperbot.py` workflows
instead use `trader/paperbot.json` and `trader/raw-bars/YYYY-MM-DD/` by default.
The daily runner also copies outputs into a dated folder when given
`--output-dir`.

Reports contain the one-, two- and three-tick per-side cost sensitivity table.
The baseline fields compare strategy P&L with buy-and-hold over sessions
where a baseline exists. Sessions without an accepted trade can have no
baseline. Inspect individual session records for their own sensitivity table
and baseline. For example, after a successful single-symbol run, read
`artifacts/reliance-replay/paperbot.json`.

The separate manual trade journal defaults to `trader/journal.json`.
Its report commands read manually logged records and run offline. They do not
read the paperbot session journal.

```powershell
python trader-journal/journal.py daily-report --date 2025-09-01
python trader-journal/journal.py weekly-report --week 2025-W36
python trader-journal/journal.py stats
```

Use `--journal PATH` on those subcommands to select another manual journal.
They print JSON to the console. An empty journal produces zero trades.

## Offline practice

This example stages one synthetic fixture in a temporary directory. It runs
offline and does not represent real market performance. The fixture may have
no accepted trades or baseline.

```powershell
$env:NSE_DEMO_DIR = Join-Path $env:TEMP ("nse-paper-demo-" + [guid]::NewGuid().ToString())
python -c "import runpy,os,datetime;from pathlib import Path;m=runpy.run_path('trader-paperbot/paperbot.py');b=m['load_bars'](Path('tests/fixtures/syntha_synthetic.json.gz'));m['archive_bars'](Path(os.environ['NSE_DEMO_DIR'])/'raw-bars',datetime.date(2025,9,1),'SYNTHA.NS',b)"
python scripts/replay_nse.py --symbol SYNTHA.NS --date 2025-09-01 --offline --archive-dir "$env:NSE_DEMO_DIR/raw-bars" --output-dir "$env:NSE_DEMO_DIR/result"
Get-Content "$env:NSE_DEMO_DIR/result/reports/2025-09-01.json"
Get-Content "$env:NSE_DEMO_DIR/result/reports/weekly-report.json"
Get-Content "$env:NSE_DEMO_DIR/result/reports/stats.json"
$env:NSE_RESULT = "$env:NSE_DEMO_DIR/result/paperbot.json"
python -c "import json,os;d=json.load(open(os.environ['NSE_RESULT']));s=next(iter(d['sessions'].values()));print(json.dumps({'ticks':s['cost_sensitivity_ticks_per_side'],'baseline':s['baseline']},indent=2))"
```

For a real offline replay, point `--archive-dir` at a populated daily archive
and use `--offline` with the desired symbol or universe. Existing archives
must contain the requested dates. Use a separate output directory for each run
to keep reports and session journals together.

## Configuration hash

This offline command prints the SHA-256 hashes of the individual settings files.

```powershell
Get-FileHash -Algorithm SHA256 profiles/paperbot.json, profiles/nse_costs.json, profiles/nse.json | Format-Table Path, Hash
```

The replay's `reports/stats.json` also records `config_hash_sha256`. It hashes
the sorted, compact JSON map of the three file hashes under the names
`paperbot`, `costs` and `nse`. Changing file bytes changes the hash. The hash
does not identify the downloaded bars or establish the quality of the model.
