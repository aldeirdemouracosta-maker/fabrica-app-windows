@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "rattle\ubuntu-local.sh" exit /b 1
where wsl.exe >nul 2>&1 || goto nowSL
echo Espaco no disco de origem
powershell.exe -NoProfile -Command "Get-PSDrive -Name (Get-Location).Drive.Name | Format-Table Name,@{n='GiB livres';e={[math]::Round($_.Free/1GB,1)}}"
wsl.exe --list --verbose
set "DISTRO="
set /p "DISTRO=Digite o nome do Ubuntu listado acima [Ubuntu]: "
if not defined DISTRO set "DISTRO=Ubuntu"
powershell.exe -NoProfile -Command "if ($env:DISTRO -notmatch '^Ubuntu[-.a-zA-Z0-9_]*$') { exit 1 }" || exit /b 1
echo 1. Diagnostico de memoria e disco
echo 2. Testes do aplicativo, janela e comparacao com C
echo 3. Compilar Rattle com as ferramentas instaladas no Ubuntu
choice /c 123 /n /m "Escolha 1, 2 ou 3: "
if errorlevel 255 exit /b 1
if errorlevel 3 (set "MODE=compilar") else if errorlevel 2 (set "MODE=teste") else (set "MODE=diagnostico")
set "LOG=ubuntu-%MODE%-%RANDOM%-%RANDOM%.txt"
wsl.exe --distribution "%DISTRO%" --exec bash rattle/ubuntu-local.sh "%MODE%" > "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
type "%LOG%"
echo Codigo de saida %RC%. Registro em "%CD%\%LOG%".
pause
exit /b %RC%
:nowSL
echo Instale primeiro o WSL 2 com Ubuntu.
pause
exit /b 1
