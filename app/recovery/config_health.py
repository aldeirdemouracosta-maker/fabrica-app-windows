
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import shutil
import time


@dataclass
class ConfigIssue:
    path: str
    status: str
    message: str


class ConfigHealthChecker:
    def __init__(self, config_dir: Path):
        self.config_dir = Path(config_dir)

    def scan(self):
        issues = []
        if not self.config_dir.exists():
            return issues

        for p in sorted(self.config_dir.glob("*.json")):
            try:
                json.loads(p.read_text(encoding="utf-8"))
                issues.append(ConfigIssue(str(p), "OK", "JSON válido"))
            except Exception as e:
                bak = p.with_suffix(p.suffix + ".bak")
                if bak.exists():
                    issues.append(ConfigIssue(
                        str(p), "RECOVERABLE",
                        f"JSON inválido; backup disponível: {e}"
                    ))
                else:
                    issues.append(ConfigIssue(
                        str(p), "BROKEN",
                        f"JSON inválido e sem backup: {e}"
                    ))
        return issues

    def recover_file(self, path: Path):
        path = Path(path)
        bak = path.with_suffix(path.suffix + ".bak")
        if not bak.exists():
            raise FileNotFoundError(f"Backup não encontrado: {bak}")

        json.loads(bak.read_text(encoding="utf-8"))

        corrupt_dir = self.config_dir / "corrupt"
        corrupt_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        if path.exists():
            shutil.copy2(path, corrupt_dir / f"{path.name}.{stamp}.corrupt")

        shutil.copy2(bak, path)
        return path
