# Block 13 C9 + Block 25 launcher: daily forward register via Windows Task Scheduler.
# Task name (declared): NottraQuant-ForwardDaily
# Runs through scripts/run_task.ps1 (log, 10-min timeout, one retry):
#   nottra-quant forward-paper  (anti-duplicate inside forward.py)
# Verify with: Get-ScheduledTask -TaskName NottraQuant-ForwardDaily
# Task log: logs\tasks\forward.log
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-ForwardDaily'
$Repo = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $PSScriptRoot 'run_task.ps1'
$PowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$LauncherArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$Launcher`" -Name forward -CommandArgs `"-m nottra_quant.cli forward-paper`""
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $LauncherArgs -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Daily -At 08:05
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
