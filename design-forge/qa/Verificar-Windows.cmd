@echo off
setlocal
cd /d "%~dp0"
set "LOG=%TEMP%\LVCP-Design-Forge-QA-%RANDOM%.txt"
echo LVCP Design Forge Ultimate - QA> "%LOG%"
ver >> "%LOG%"
echo Plataforma %PROCESSOR_ARCHITECTURE% >> "%LOG%"
"Testes-Forge.exe" -test.v -test.timeout=90s >> "%LOG%" 2>&1
set "RESULT=%ERRORLEVEL%"
type "%LOG%"
echo.
echo Resultado %RESULT% - arquivo %LOG%
if /i not "%~1"=="--ci" pause
exit /b %RESULT%
