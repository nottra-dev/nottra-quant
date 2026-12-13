# Block 33: daily public-site rebuild via Windows Task Scheduler.
# Task name (declared): NottraQuant-SiteDaily
# Runs scripts/rebuild_site.ps1 daily at 19:00 when the machine is on.
# This task only rebuilds site/ locally. Publishing to Vercel is a
# manual step (npx vercel --prod --yes in site/): the task never
# deploys by itself, so no account token lives in the task.
# Verify with: Get-ScheduledTask -TaskName NottraQuant-SiteDaily
$ErrorActionPreference = 'Stop'
$TaskName = "NottraQuant-SiteDaily"
$Repo = Split-Path -Parent $PSScriptRoot
$PowerShell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$Rebuild = Join-Path $PSScriptRoot 'rebuild_site.ps1'
$ActionArgs = '-NoProfile -ExecutionPolicy Bypass -File "' + $Rebuild + '"'
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $ActionArgs -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Daily -At 19:00
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null
Write-Output "CREATED $TaskName"
$t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
if ($null -eq $t) { throw "task $TaskName not found after registration" }
Write-Output "VERIFIED TaskName=$($t.TaskName) State=$($t.State)"
