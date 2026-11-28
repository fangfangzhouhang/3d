param(
    [Parameter(Mandatory=$true)][string]$Pythonw,
    [string]$TaskName = "MicroCleaningVision-WebKiosk",
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$true
    return
}
if (!(Test-Path -LiteralPath $Pythonw -PathType Leaf)) { throw "Supply the existing project pythonw.exe" }
$Launcher = Join-Path $PSScriptRoot "launcher.py"
$Project = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Action = New-ScheduledTaskAction -Execute (Resolve-Path -LiteralPath $Pythonw).Path -Argument ('"' + $Launcher + '"') -WorkingDirectory $Project
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "MCV local Mock Web Kiosk; interactive user logon" -RunLevel Limited
Write-Output "Manual deployment checklist (no system settings changed):"
Write-Output "1. Verify display orientation, resolution and touch alignment."
Write-Output "2. Decide taskbar auto-hide, sleep and Windows update policy."
Write-Output "3. Generate a local PIN in ignored kiosk.local.json; test long-press maintenance exit."
Write-Output "4. Verify dedicated Edge process recovery and bridge recovery on the actual kiosk."
Write-Output "5. Keep hardware disconnected: this release supports Mock only."

