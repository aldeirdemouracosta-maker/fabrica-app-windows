from pathlib import Path


def test_docs_exist():
    root = Path(__file__).resolve().parents[1]
    for rel in [
        "README.md",
        "AGENTS.md",
        "docs/ROADMAP.md",
        "packaging/linux/install.sh",
        "packaging/windows/README.md",
        "packaging/windows/docs/INSTALL-WINDOWS.md",
    ]:
        assert (root / rel).exists()
