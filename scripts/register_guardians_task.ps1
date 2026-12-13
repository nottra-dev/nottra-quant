# Block 21 + Block 25 launcher: guardians twice a day via Windows Task Scheduler.
# Task name (declared): NottraQuant-GuardiansDaily
# Runs through scripts/run_task.ps1 (log, 10-min timeout, one retry):
#   nottra-quant guardians  (checks tasks, register, price, data, disk, clock;
#   sends one ntfy alert per fault per day, dedupe in reports/guardian_alerts.json)
# Times: 08:10 and 20:10 local time. Verify with: Get-ScheduledTask -TaskName NottraQuant-GuardiansDaily
# Task log: logs\tasks\guardians.log
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-GuardiansDaily'
$Repo = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $PSScriptRoot 'run_task.ps1'
$PowerShell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$LauncherArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$Launcher`" -Name guardians -CommandArgs `"-m nottra_quant.cli guardians`""
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $LauncherArgs -WorkingDirectory $Repo
$Trigger1 = New-ScheduledTaskTrigger -Daily -At 08:10
$Trigger2 = New-ScheduledTaskTrigger -Daily -At 20:10
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($Trigger1, $Trigger2) -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
