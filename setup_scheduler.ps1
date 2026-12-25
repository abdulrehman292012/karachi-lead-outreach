<#
.SYNOPSIS
Sets up a daily Windows Task Scheduler job for the Karachi Lead Outreach System.
Enables "Run task as soon as possible after a scheduled start is missed" for power outages.
#>
param(
    [string]$RunTime = "11:35AM"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = (Get-Command python).Source
$MainPy = Join-Path $ScriptDir "main.py"
$TaskName = "KarachiLeadOutreachDaily"

Write-Host "Setting up Task Scheduler job: $TaskName" -ForegroundColor Cyan
Write-Host "Python : $PythonExe"
Write-Host "Script : $MainPy"
Write-Host "Time   : Daily at $RunTime (runs asap if missed during load-shedding/sleep)"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$MainPy`"" -WorkingDirectory $ScriptDir
$Trigger = New-ScheduledTaskTrigger -Daily -At $RunTime
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -WakeToRun `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Daily 5-lead Karachi web dev outreach via ADB WhatsApp and Gmail SMTP." `
    -Force | Out-Null

Write-Host "`nSUCCESS! Daily task '$TaskName' is registered." -ForegroundColor Green
Write-Host "To run it manually right now: Start-ScheduledTask -TaskName '$TaskName'"
