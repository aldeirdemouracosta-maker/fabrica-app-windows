from pathlib import Path


def test_final_docs_exist():
    root = Path(__file__).resolve().parents[1]
    for rel in [
        "docs/USER-GUIDE.md",
        "docs/SECURITY-NOTES.md",
        "packaging/windows/docs/INSTALL-WINDOWS.md",
        "packaging/windows/docs/RELEASE-NOTES-2.0.0.md",
        "packaging/windows/docs/RELEASE-CHECKLIST.md",
    ]:
        assert (root / rel).exists()
