$ErrorActionPreference = "Stop"
Write-Host "=== FÁBRICA APP - BUILD WINDOWS ==="
if (-not (Test-Path ".venv")) { py -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\pip.exe install -r requirements.txt
& .\.venv\Scripts\pip.exe install pyinstaller
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\windows\Fabrica-App.spec
Write-Host "Build concluído em dist\Fabrica-App\"


Write-Host ""
Write-Host "Executando validação estrutural..."
& .\.venv\Scripts\python.exe -c "from pathlib import Path; from app.windows.validator import WindowsValidator; r=WindowsValidator(Path('.')).run(); print(r.to_dict()); raise SystemExit(1 if r.overall == 'FAIL' else 0)"

Write-Host ""
Write-Host "Executando smoke test do executável..."
powershell -ExecutionPolicy Bypass -File ".\packaging\windows\build_scripts\windows_smoke_test.ps1"
