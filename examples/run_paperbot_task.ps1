$ErrorActionPreference = "Stop"

# Edit these paths and symbols before running this registration sample.
$repo = "D:\My Source\Projects\Day-trader-skill"
$python = "python.exe"
$symbols = "RELIANCE.NS,TCS.NS"
$runner = Join-Path $repo "scripts\run_paperbot_task.ps1"

$actionPremarket = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" premarket -Symbols `"$symbols`"" -WorkingDirectory $repo
$actionEod = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" eod -Symbols `"$symbols`"" -WorkingDirectory $repo
$weekdays = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 9:00AM
$close = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 3:40PM
Register-ScheduledTask -TaskName "Day Trader NSE Paperbot Premarket" -Action $actionPremarket -Trigger $weekdays -Description "NSE cash-equity paper premarket check"
Register-ScheduledTask -TaskName "Day Trader NSE Paperbot EOD" -Action $actionEod -Trigger $close -Description "NSE cash-equity paper end-of-day replay"
