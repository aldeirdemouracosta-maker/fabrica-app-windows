from pathlib import Path

def test_final_docs_exist():
    root = Path(__file__).resolve().parents[1]
    for rel in [
        "docs/INSTALL-WINDOWS.md",
        "docs/USER-GUIDE.md",
        "docs/SECURITY-NOTES.md",
        "docs/RELEASE-NOTES-2.0.0.md",
        "docs/RELEASE-CHECKLIST.md",
    ]:
        assert (root/rel).exists()
