@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\validation\validate_release_windows.ps1" -BuildExe -BuildInstaller
echo.
pause
