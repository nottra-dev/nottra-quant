# Block 25: anti-hang launcher for the three scheduled tasks.
# Every task runs through this script, never a bare command:
#   (a) appends to logs\tasks\<name>.log : start time, end time, exit code,
#       and the last output lines of the child;
#   (b) 10-minute timeout (default): kills the child tree, logs "timeout";
#   (c) one retry if the first attempt fails or times out.
# Usage:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_task.ps1 -Name forward -CommandArgs "-m nottra_quant.cli forward-paper"
# -CommandArgs is ONE string of space-separated arguments (paths with
# spaces are not supported; the repo path has none). A PowerShell array
# literal such as @('a','b') passed through -File arrives corrupted, so
# scheduled tasks must use the single-string form.
# Env overrides (used by tests): TASK_TIMEOUT_S, TASK_RETRIES, TASK_LOG_DIR, TASK_PYTHON.
param(
  [Parameter(Mandatory = $true)][string]$Name,
  [Parameter(Mandatory = $true)][string]$CommandArgs,
  [int]$TimeoutS = 600,
  [int]$Retries = 1
)
$ErrorActionPreference = 'Continue'
$Repo = Split-Path -Parent $PSScriptRoot
if ($env:TASK_TIMEOUT_S) { $TimeoutS = [int]$env:TASK_TIMEOUT_S }
if ($env:TASK_RETRIES) { $Retries = [int]$env:TASK_RETRIES }
$LogDir = if ($env:TASK_LOG_DIR) { $env:TASK_LOG_DIR } else { Join-Path $Repo 'logs\tasks' }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "$Name.log"
$Python = $env:TASK_PYTHON
if (-not $Python) {
  $candidate = Join-Path $Repo '.venv\Scripts\python.exe'
  $Python = if (Test-Path $candidate) { $candidate } else { (Get-Command python -ErrorAction Stop).Source }
}

function Write-Log([string]$text) {
  $line = "$(Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz') $text"
  Add-Content -Path $LogFile -Value $line -Encoding UTF8
  Write-Output $line
}

function Stop-Tree([int]$procId) {
  # Kill the child and its descendants so a hung grandchild cannot linger.
  $kids = Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" -ErrorAction SilentlyContinue
  foreach ($k in $kids) { Stop-Tree ([int]$k.ProcessId) }
  Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}

$attempt = 0
$finalCode = 1
do {
  $attempt++
  $started = Get-Date
  Write-Log "START name=$Name attempt=$attempt python=$Python args=$CommandArgs"
  # Direct .NET process: Start-Process loses ExitCode in this PowerShell,
  # and its single-string -ArgumentList mangles quoted arguments.
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $Python
  $psi.Arguments = $CommandArgs
  $psi.UseShellExecute = $false
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.WorkingDirectory = $Repo
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  [void]$proc.Start()
  $finished = $proc.WaitForExit($TimeoutS * 1000)
  $ended = Get-Date
  $secs = [math]::Round(($ended - $started).TotalSeconds, 1)
  if (-not $finished) {
    Stop-Tree $proc.Id
    $finalCode = 124
    Write-Log "TIMEOUT name=$Name attempt=$attempt after ${TimeoutS}s (limit ${TimeoutS}s) pid=$($proc.Id) killed-tree"
  } else {
    $finalCode = $proc.ExitCode
    if ($null -eq $finalCode) { $finalCode = 1 }
    Write-Log "END name=$Name attempt=$attempt exit=$finalCode secs=$secs"
  }
  try {
    $outText = $proc.StandardOutput.ReadToEnd()
    $errText = $proc.StandardError.ReadToEnd()
  } catch {
    $outText = ""; $errText = ""
  }
  foreach ($part in @($errText, $outText)) {
    if ($part) {
      $lines = $part -split "`r?`n" | Where-Object { $_.Trim() }
      $tail = $lines | Select-Object -Last 20
      foreach ($l in $tail) { Write-Log "  OUT $l" }
    }
  }
} while ($finalCode -ne 0 -and $attempt -le $Retries)

if ($finalCode -eq 0) { Write-Log "OK name=$Name attempts=$attempt" }
else { Write-Log "FAIL name=$Name attempts=$attempt exit=$finalCode" }
exit $finalCode
