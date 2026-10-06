@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\bootstrap\COLLECT_ENVIRONMENT.ps1"
echo.
pause
