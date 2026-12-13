# Block 16 B6 + Block 25 launcher: weekly report via Windows Task Scheduler, Sunday evening.
# Task name (declared): NottraQuant-WeeklySunday
# Runs through scripts/run_task.ps1 (log, 10-min timeout, one retry):
#   nottra-quant weekly --auto  (writes reports/weekly-YYYY-WW.md)
# Verify with: Get-ScheduledTask -TaskName NottraQuant-WeeklySunday
# Task log: logs\tasks\weekly.log
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-WeeklySunday'
$Repo = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $PSScriptRoot 'run_task.ps1'
$PowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$LauncherArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$Launcher`" -Name weekly -CommandArgs `"-m nottra_quant.cli weekly --auto`""
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $LauncherArgs -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 20:00
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
