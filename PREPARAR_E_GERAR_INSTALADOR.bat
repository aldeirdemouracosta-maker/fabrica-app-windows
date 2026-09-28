@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\bootstrap\SETUP_FABRICA_APP.ps1" -BuildExe -BuildInstaller
echo.
pause
