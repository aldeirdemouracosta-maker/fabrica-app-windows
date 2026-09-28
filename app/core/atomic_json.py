
from __future__ import annotations

from pathlib import Path
import json
import os
import shutil
import tempfile


class AtomicJSONStore:
    """
    Escrita JSON atômica com backup anterior.

    Fluxo:
    1. serializa;
    2. grava em arquivo temporário na mesma pasta;
    3. fsync;
    4. copia versão atual para .bak;
    5. os.replace() no destino.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_path = self.path.with_suffix(self.path.suffix + ".bak")

    def load(self, default):
        if not self.path.exists():
            return default
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return self.recover(default)

    def save(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=2)

        fd, tmp_name = tempfile.mkstemp(
            prefix=self.path.name + ".",
            suffix=".tmp",
            dir=str(self.path.parent)
        )
        tmp = Path(tmp_name)

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())

            if self.path.exists():
                try:
                    shutil.copy2(self.path, self.backup_path)
                except Exception:
                    pass

            os.replace(tmp, self.path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except Exception:
                    pass

    def recover(self, default):
        if self.backup_path.exists():
            try:
                data = json.loads(self.backup_path.read_text(encoding="utf-8"))
                try:
                    shutil.copy2(self.backup_path, self.path)
                except Exception:
                    pass
                return data
            except Exception:
                pass
        return default
