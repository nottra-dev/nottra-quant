# Block 13 C9: daily forward register via Windows Task Scheduler.
# Task name (declared): NottraQuant-ForwardDaily
# Runs: nottra-quant forward-paper  (anti-duplicate inside forward.py)
# Verify with: Get-ScheduledTask -TaskName NottraQuant-ForwardDaily
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-ForwardDaily'
$Repo = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python -ErrorAction Stop).Source }
$Action = New-ScheduledTaskAction -Execute $Python -Argument '-m nottra_quant.cli forward-paper' -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Daily -At 08:05
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
