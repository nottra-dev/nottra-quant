# Nottra Quant - one-command setup for Windows (PowerShell).
#
# What it does, in order (each step is printed, and safe to re-run):
#   1. finds Python 3.12-3.14 (py launcher, then python)
#   2. creates .venv if missing and installs requirements-dev.txt into it
#   3. checks the environment (doctor)
#   4. downloads the public Coinbase candles into the local cache
#   5. runs the test suite (ruff + pytest with coverage) - stops if red
#   6. opens the local dashboard on 127.0.0.1:8795
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 [-SkipTests] [-SkipData] [-Port 8900] [-NoOpen]
#
# Nothing here touches real money: the bot is paper trading only, and every
# dashboard write needs the local token in paper\dashboard_token.txt.

param(
    [switch]$SkipTests,
    [switch]$SkipData,
    [int]$Port = 8795,
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Die($msg) { Write-Host "`nERROR: $msg" -ForegroundColor Red; exit 1 }

Say "Checking Python"
$pythonCmd = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $probe = & py -3.13 -c "import sys; print(sys.version)" 2>$null
    if ($LASTEXITCODE -eq 0) { $pythonCmd = @("py", "-3.13") }
}
if (-not $pythonCmd -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $pythonCmd = @("python")
}
if (-not $pythonCmd) {
    Die "no Python found. Install Python 3.13 from python.org (tick 'Add python.exe to PATH'), then re-run .\start.ps1"
}
# version probe: $pythonCmd is an array like @("py","-3.13") or @("python")
function Invoke-Python {
    param([string[]]$Prefix, [string[]]$Rest)
    if ($Prefix.Count -gt 1) { & $Prefix[0] $Prefix[1..($Prefix.Count-1)] @Rest }
    else { & $Prefix[0] @Rest }
}
$version = (Invoke-Python $pythonCmd @("-c", "import sys; print(str(sys.version_info.major) + '.' + str(sys.version_info.minor))"))
if ($LASTEXITCODE -ne 0) { Die "could not run Python. Install Python 3.13 from python.org and re-run." }
$parts = $version.Trim().Split(".")
$major = [int]$parts[0]; $minor = [int]$parts[1]
if (-not (($major -eq 3) -and ($minor -ge 12) -and ($minor -lt 15))) {
    Die "Python $version is not supported (need 3.12 to under 3.15). Install Python 3.13 and re-run."
}
Write-Host "    using Python $version"

Say "Creating the virtual environment (.venv)"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    Invoke-Python $pythonCmd @("-m", "venv", ".venv")
    if ($LASTEXITCODE -ne 0) { Die "could not create .venv. Install Python 3.13 and re-run." }
}
$py = ".venv\Scripts\python.exe"
Write-Host "    python: $(& $py --version)"

Say "Installing dependencies (requirements-dev.txt)"
& $py -m pip install --upgrade pip | Out-Null
& $py -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { Die "pip install failed. See the output above." }

Say "Checking the environment (doctor)"
& $py -m nottra_quant.cli doctor --port $Port
if ($LASTEXITCODE -ne 0) { Write-Host "    doctor found problems above - fix them, then re-run; continuing so you can read the table." }

if (-not $SkipData) {
    Say "Downloading public candles (Coinbase, no key) into user_data\data\coinbase"
    & $py -m nottra_quant.cli data
    if ($LASTEXITCODE -ne 0) { Write-Host "    download failed (network?) - the dashboard can run without the cache; re-run when online." }
} else {
    Say "Skipping the candle download (-SkipData)"
}

if (-not $SkipTests) {
    Say "Running the checks (ruff + pytest with coverage) - same as the CI workflow"
    & $py -m nottra_quant.cli ci
    if ($LASTEXITCODE -ne 0) { Die "the checks failed; the dashboard was NOT started. Fix the failures above and re-run .\start.ps1" }
} else {
    Say "Skipping the test suite (-SkipTests)"
}

Say "Starting the dashboard at http://127.0.0.1:$Port/ (Ctrl+C to stop)"
if ($NoOpen) {
    & $py -m nottra_quant.cli dashboard --port $Port --no-open
} else {
    & $py -m nottra_quant.cli dashboard --port $Port
}
