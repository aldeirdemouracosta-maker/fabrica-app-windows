"""Uma janela do Fábrica por vez (por pasta de dados).

Usa QLockFile: se o processo dono da trava morreu (queda, desligamento), a trava
é considerada abandonada e liberada automaticamente.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLockFile


def acquire_instance_lock(data_dir: Path) -> QLockFile | None:
    """Trava da instância (manter a referência enquanto o app roda) ou None se
    outra janela do Fábrica já está aberta."""
    lock = QLockFile(str(Path(data_dir) / "fabrica.lock"))
    lock.setStaleLockTime(0)  # só libera se o processo dono não existir mais
    return lock if lock.tryLock(200) else None
