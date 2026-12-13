# Block 33: rebuild the public static site from a real fresh scan.
# Runs one real scan first (network refresh allowed), then regenerates site/.
# If the scan fails, this script exits non-zero and site/ keeps the old
# files and their old date: no numbers are invented.
# Log: logs\tasks\site.log (via run_task.ps1 when scheduled).
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python -ErrorAction Stop).Source }

Write-Output "scan: starting real scanner run"
& $Python -m nottra_quant.cli scan --top 17
if ($LASTEXITCODE -ne 0) {
    Write-Output "scan FAILED (exit $LASTEXITCODE): site/ left unchanged with old data"
    exit $LASTEXITCODE
}

Write-Output "site: regenerating from reports/block31.json"
& $Python -m nottra_quant.cli site-build
if ($LASTEXITCODE -ne 0) {
    Write-Output "site-build FAILED (exit $LASTEXITCODE): site/ may hold the previous build"
    exit $LASTEXITCODE
}
Write-Output "site: done"
