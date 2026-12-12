# Block 16 B6: weekly report via Windows Task Scheduler, Sunday evening.
# Task name (declared): NottraQuant-WeeklySunday
# Runs: nottra-quant weekly --auto  (writes reports/weekly-YYYY-WW.md)
# Verify with: Get-ScheduledTask -TaskName NottraQuant-WeeklySunday
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-WeeklySunday'
$Repo = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python -ErrorAction Stop).Source }
$Action = New-ScheduledTaskAction -Execute $Python -Argument '-m nottra_quant.cli weekly --auto' -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 20:00
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
