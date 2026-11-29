# setup-startup.ps1 — start Home Media Management in the system tray at login.
#
# Registers a per-user scheduled task ("HomeMediaManagement") that runs
#   .venv\Scripts\pythonw.exe tray.py
# each time you log in: no console window, no browser, just the tray icon.
# Same approach as shigsdev/windesktopmgr's setup-startup.ps1.
#
#   powershell -ExecutionPolicy Bypass -File setup-startup.ps1           # register
#   powershell -ExecutionPolicy Bypass -File setup-startup.ps1 -Remove   # unregister
#
# Run start.bat once first so the .venv exists with its dependencies.

param([switch]$Remove)

$ErrorActionPreference = "Stop"
$TaskName = "HomeMediaManagement"
$AppDir   = $PSScriptRoot
$PyW      = Join-Path $AppDir ".venv\Scripts\pythonw.exe"
$Tray     = Join-Path $AppDir "tray.py"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed the '$TaskName' startup task (if it existed)." -ForegroundColor Green
    exit 0
}

if (-not (Test-Path $PyW)) {
    Write-Host "ERROR: $PyW not found. Run start.bat once to create the .venv." -ForegroundColor Red
    exit 1
}
& (Join-Path $AppDir ".venv\Scripts\python.exe") -c "import flask, pystray, PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: the .venv is missing dependencies. Run start.bat once, then re-run this." -ForegroundColor Red
    exit 1
}

$User      = "$env:USERDOMAIN\$env:USERNAME"
$Action    = New-ScheduledTaskAction -Execute $PyW -Argument "`"$Tray`"" -WorkingDirectory $AppDir
$Trigger   = New-ScheduledTaskTrigger -AtLogOn -User $User
$Settings  = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Hours 0) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -Priority 5 `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger `
    -Settings $Settings -Principal $Principal -Force `
    -Description "Home Media Management in the system tray (http://127.0.0.1:5055)" | Out-Null

Write-Host "Registered '$TaskName': the tray icon will start each time you log in." -ForegroundColor Green
Write-Host ""
Write-Host "Start it now without logging out:"
Write-Host "  Start-ScheduledTask -TaskName $TaskName"
Write-Host "Remove it:"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Remove"
