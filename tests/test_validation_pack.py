
from pathlib import Path

def test_windows_validation_pack_exists():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    for rel in [
        "VALIDAR_WINDOWS.bat",
        "VALIDAR_E_GERAR_EXE.bat",
        "VALIDAR_E_GERAR_INSTALADOR.bat",
        "validation/validate_release_windows.ps1",
        "validation/inspect_report.py",
        "docs/NEXT-STEP-WINDOWS.md",
    ]:
        assert (root / rel).exists()

def test_validation_script_collects_core_checks():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    text = (root / "validation/validate_release_windows.ps1").read_text(encoding="utf-8")
    for term in ["PYTEST", "WINDOWS JOB OBJECTS", "OLLAMA", "VULKAN", "BUILD EXE"]:
        assert term in text
