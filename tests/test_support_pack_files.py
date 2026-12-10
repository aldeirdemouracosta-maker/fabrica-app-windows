
from pathlib import Path

def test_support_pack_files_exist():
    root = Path(__file__).resolve().parents[1] / "packaging" / "windows"
    for rel in [
        "GERAR_PACOTE_SUPORTE.bat",
        "support/GERAR_PACOTE_SUPORTE.ps1",
        "support/health_summary.py",
        "docs/SUPPORT-BUNDLE.md",
    ]:
        assert (root / rel).exists()
