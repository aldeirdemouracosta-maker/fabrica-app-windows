@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\support\GERAR_PACOTE_SUPORTE.ps1"
echo.
pause
