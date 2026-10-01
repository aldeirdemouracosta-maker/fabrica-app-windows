"""Gera fabrica/legal/AVISOS-DE-TERCEIROS.txt com as bibliotecas instaladas (roda no build)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fabrica.core.notices import write  # noqa: E402

if __name__ == "__main__":
    path = write(ROOT / "fabrica" / "legal" / "AVISOS-DE-TERCEIROS.txt")
    print(f"Avisos gerados: {path} ({path.stat().st_size // 1024} KB)")
