"""Gera fabrica/legal/AVISOS-DE-TERCEIROS.txt com as bibliotecas instaladas (roda no build)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fabrica.core.notices import write  # noqa: E402

if __name__ == "__main__":
    # --terminal: lista do binário de terminal (sem Qt/PySide6)
    roots = ("anthropic", "requests", "psutil", "keyring") if "--terminal" in sys.argv else None
    kwargs = {"roots": roots} if roots else {}
    path = write(ROOT / "fabrica" / "legal" / "AVISOS-DE-TERCEIROS.txt", **kwargs)
    print(f"Avisos gerados: {path} ({path.stat().st_size // 1024} KB)")
