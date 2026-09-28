@echo off
setlocal
cd /d "%~dp0"
echo ============================================
echo  FABRICA APP 2.0.1 - VALIDACAO WINDOWS
echo ============================================
powershell -NoProfile -ExecutionPolicy Bypass -File ".\validation\validate_release_windows.ps1"
echo.
pause
