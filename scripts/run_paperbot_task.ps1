param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("premarket", "eod")]
    [string]$Command,
    [Parameter(Mandatory = $true)]
    [string]$Symbols
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repo
$env:PAPERBOT_SYMBOLS = $Symbols
python (Join-Path $repo "scripts\run_daily.py") $Command
exit $LASTEXITCODE
