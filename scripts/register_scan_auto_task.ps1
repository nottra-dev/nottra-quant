# Block 51: daily autonomous scan via Windows Task Scheduler.
# Task name (declared): NottraQuant-ScanAuto
# Runs scripts/run_task.ps1 daily at 08:20 when the machine is on.
# The launcher writes start/end/exit to logs/tasks/scan-auto.log.
$ErrorActionPreference = 'Stop'
$TaskName = "NottraQuant-ScanAuto"
$Repo = Split-Path -Parent $PSScriptRoot
$PowerShell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$Runner = Join-Path $PSScriptRoot 'run_task.ps1'
$ActionArgs = '-NoProfile -ExecutionPolicy Bypass -File "' + $Runner + '" -Name scan-auto -CommandArgs "-m nottra_quant.cli scan --auto"'
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $ActionArgs -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Daily -At 08:20
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"