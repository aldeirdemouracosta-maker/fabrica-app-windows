
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    $Py = "python"
}

Write-Host "Coletando ambiente Windows..."
powershell -NoProfile -ExecutionPolicy Bypass -File ".\bootstrap\COLLECT_ENVIRONMENT.ps1"

Write-Host "Executando validação..."
powershell -NoProfile -ExecutionPolicy Bypass -File ".\validation\validate_release_windows.ps1"

Write-Host "Gerando pacote de suporte..."
& $Py -c "from pathlib import Path; from app.support.bundle import SupportBundleBuilder; r=SupportBundleBuilder(Path('.')).build(Path('support/Fabrica-App-Support.zip')); print(r.to_dict())"

Write-Host ""
Write-Host "Pacote pronto:"
Write-Host "support\Fabrica-App-Support.zip"
