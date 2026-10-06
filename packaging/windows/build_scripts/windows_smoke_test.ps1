
$ErrorActionPreference = "Stop"

Write-Host "=== FÁBRICA APP - WINDOWS SMOKE TEST ==="

$exe = Join-Path $PSScriptRoot "..\..\..\dist\Fabrica-App\Fabrica-App.exe"
if (-not (Test-Path $exe)) {
    throw "Executável não encontrado: $exe"
}

$p = Start-Process -FilePath $exe -PassThru
Start-Sleep -Seconds 8

if ($p.HasExited) {
    throw "Fábrica App encerrou cedo demais. ExitCode=$($p.ExitCode)"
}

Write-Host "Processo permaneceu ativo por 8s: PASS"
Stop-Process -Id $p.Id -Force
Write-Host "Smoke test concluído."
