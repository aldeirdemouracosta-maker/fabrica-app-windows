
$ErrorActionPreference = "Continue"
# Scripts ficam em packaging\windows\<pasta>; a raiz do repositório está 3 níveis acima.
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$Pack = Join-Path $Root "packaging\windows"
Set-Location $Root

$Py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    $Py = "python"
}

Write-Host "Coletando ambiente Windows..."
powershell -NoProfile -ExecutionPolicy Bypass -File ".\packaging\windows\bootstrap\COLLECT_ENVIRONMENT.ps1"

Write-Host "Executando validação..."
powershell -NoProfile -ExecutionPolicy Bypass -File ".\packaging\windows\validation\validate_release_windows.ps1"

Write-Host "Gerando pacote de suporte..."
& $Py -c "from pathlib import Path; from app.support.bundle import SupportBundleBuilder; r=SupportBundleBuilder(Path('.')).build(Path('Fabrica-App-Support.zip')); print(r.to_dict())"

Write-Host ""
Write-Host "Pacote pronto:"
Write-Host "Fabrica-App-Support.zip (na raiz do repositorio)"
