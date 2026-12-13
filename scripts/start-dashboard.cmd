@echo off
rem Double-click to look at the results again. PowerFactory is not needed and nothing is calculated.
rem Options are passed on, e.g.: start-dashboard.cmd -Database D:\Results\outages.sqlite3
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-dashboard.ps1" %*
set "exitCode=%ERRORLEVEL%"
if not "%exitCode%"=="0" pause
exit /b %exitCode%
