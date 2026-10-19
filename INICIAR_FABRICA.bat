@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto check_dependencies
py -3 -m venv .venv
if errorlevel 1 goto failed
:check_dependencies
".venv\Scripts\python.exe" -c "import PySide6, psutil, requests, keyring" >nul 2>&1
if not errorlevel 1 goto launch
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
:launch
".venv\Scripts\python.exe" run.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Nao foi possivel iniciar. Confira a mensagem acima.
echo Instale Python 3.10 ou superior com o launcher py.
pause
exit /b 1
