@echo off
setlocal
cd /d "%~dp0"

rem Launch the long-running dashboard supervisor in a detached hidden PowerShell
rem so double-click/VS Code terminals return immediately. stop_dashboard.bat
rem continues to shut down the owned supervisor and its child processes cleanly.
start "" /min powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0run_dashboard.ps1" %*
exit /b 0
