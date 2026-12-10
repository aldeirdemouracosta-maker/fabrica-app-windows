
from pathlib import Path

def test_bootstrap_files_exist():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    for rel in [
        "bootstrap/SETUP_FABRICA_APP.ps1",
        "bootstrap/COLLECT_ENVIRONMENT.ps1",
        "INSTALAR_DEPENDENCIAS.bat",
        "PREPARAR_E_GERAR_EXE.bat",
        "PREPARAR_E_GERAR_INSTALADOR.bat",
        "COLETAR_AMBIENTE_WINDOWS.bat",
        "docs/QUICKSTART-WINDOWS.md",
    ]:
        assert (root / rel).exists()

def test_bootstrap_contains_required_steps():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    text = (root / "bootstrap/SETUP_FABRICA_APP.ps1").read_text(encoding="utf-8")
    for term in [
        "python -m venv",
        "requirements.txt",
        "pytest",
        "pyinstaller",
        "validate_windows.py",
        "build_windows.ps1",
        "build_installer.ps1",
    ]:
        assert term.lower() in text.lower()
