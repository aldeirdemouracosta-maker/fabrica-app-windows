
$ErrorActionPreference = "Stop"

Write-Host "=== FÁBRICA APP - BUILD + INSTALLER ==="

& "$PSScriptRoot\build_windows.ps1"

$possible = @(
  "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
  "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
)

$iscc = $possible | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
  throw "Inno Setup 6 não encontrado. Instale-o e execute novamente."
}

& $iscc "$PSScriptRoot\..\installer\Fabrica-App.iss"

Write-Host ""
Write-Host "Instalador criado em installer\output\"
