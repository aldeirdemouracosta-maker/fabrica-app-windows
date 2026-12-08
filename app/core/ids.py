"""Identificadores ordenáveis por data (sessões do agente, relatórios)."""
from __future__ import annotations

from pathlib import Path
import re
import time


def unique_id(parent: Path, suffix: str = "") -> str:
    """Identificador ordenável por data e único dentro de ``parent``."""
    base = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    suffix = re.sub(r"[^A-Za-z0-9_-]+", "-", suffix).strip("-")[:40]
    candidate = f"{base}-{suffix}" if suffix else base
    n = 1
    while (parent / candidate).exists() or (parent / f"{candidate}.json").exists():
        n += 1
        candidate = f"{base}-{n}-{suffix}" if suffix else f"{base}-{n}"
    return candidate
