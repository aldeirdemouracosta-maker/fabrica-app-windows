
param(
    [switch]$BuildExe,
    [switch]$BuildInstaller,
    [switch]$SkipValidation
)

$ErrorActionPreference = "Stop"
# Scripts ficam em packaging\windows\<pasta>; a raiz do repositório está 3 níveis acima.
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Pack = Join-Path $Root "packaging\windows"
Set-Location $Root

Write-Host "============================================"
Write-Host " FÁBRICA APP 2.0.2 - WINDOWS BOOTSTRAP"
Write-Host "============================================"
Write-Host ""

function Require-Command($Name, $InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name não encontrado. $InstallHint"
    }
}

Require-Command "python" "Instale Python 3.10+ e marque 'Add Python to PATH'."

$pyver = python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
Write-Host "Python: $pyver"

if (-not (Test-Path ".venv")) {
    Write-Host "Criando ambiente virtual..."
    python -m venv .venv
}

$Py = Join-Path $Root ".venv\Scripts\python.exe"
$Pip = Join-Path $Root ".venv\Scripts\pip.exe"

Write-Host "Atualizando pip..."
& $Py -m pip install --upgrade pip wheel setuptools

Write-Host "Instalando dependências..."
& $Pip install -r requirements.txt

Write-Host "Garantindo ferramentas de build/teste..."
& $Pip install "pytest>=8,<9" "pyinstaller>=6,<7"

Write-Host ""
Write-Host "Executando teste rápido de importação..."
& $Py -c "import PySide6, requests, psutil; print('Imports principais: PASS')"

if (-not $SkipValidation) {
    Write-Host ""
    Write-Host "Executando validação Windows..."
    & $Py packaging\windows\validate_windows.py
    if ($LASTEXITCODE -ne 0) {
        throw "A validação encontrou FAIL. Consulte o relatório antes de continuar."
    }

    Write-Host ""
    Write-Host "Executando testes..."
    & $Py -m pytest -q tests
    if ($LASTEXITCODE -ne 0) {
        throw "A suíte de testes falhou."
    }
}

if ($BuildExe) {
    Write-Host ""
    Write-Host "Gerando EXE..."
    powershell -NoProfile -ExecutionPolicy Bypass -File ".\packaging\windows\build_scripts\build_windows.ps1"
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao gerar EXE."
    }
}

if ($BuildInstaller) {
    Write-Host ""
    Write-Host "Gerando instalador..."
    powershell -NoProfile -ExecutionPolicy Bypass -File ".\packaging\windows\build_scripts\build_installer.ps1"
    if ($LASTEXITCODE -ne 0) {
        throw "Falha ao gerar instalador. Confirme se o Inno Setup 6 está instalado."
    }
}

Write-Host ""
Write-Host "============================================"
Write-Host " BOOTSTRAP CONCLUÍDO"
Write-Host "============================================"
Write-Host ""
Write-Host "Para iniciar pelo código-fonte:"
Write-Host "  .venv\Scripts\python.exe run.py"
if (Test-Path ".\dist\Fabrica-App\Fabrica-App.exe") {
    Write-Host "Executável:"
    Write-Host "  dist\Fabrica-App\Fabrica-App.exe"
}
