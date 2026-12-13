# Block 21: guardians twice a day via Windows Task Scheduler.
# Task name (declared): NottraQuant-GuardiansDaily
# Runs: nottra-quant guardians  (checks tasks, register, price, data, disk;
# sends one ntfy alert per fault per day, dedupe in reports/guardian_alerts.json)
# Times: 08:10 and 20:10 local time. Verify with: Get-ScheduledTask -TaskName NottraQuant-GuardiansDaily
$ErrorActionPreference = 'Stop'
$TaskName = 'NottraQuant-GuardiansDaily'
$Repo = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Repo '.venv\Scripts\python.exe'
if (-not (Test-Path $Python)) { $Python = (Get-Command python -ErrorAction Stop).Source }
$Action = New-ScheduledTaskAction -Execute $Python -Argument '-m nottra_quant.cli guardians' -WorkingDirectory $Repo
$Trigger1 = New-ScheduledTaskTrigger -Daily -At 08:10
$Trigger2 = New-ScheduledTaskTrigger -Daily -At 20:10
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($Trigger1, $Trigger2) -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
