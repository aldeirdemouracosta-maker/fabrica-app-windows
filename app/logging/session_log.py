
from __future__ import annotations

from pathlib import Path
import time


class SessionLogger:
    def __init__(self, base_dir: Path):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d")
        self.path = self.base_dir / f"fabrica-{stamp}.log"

    def write(self, message: str):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {message}\n")

    def tail(self, max_lines: int = 500) -> str:
        if not self.path.exists():
            return ""
        lines = self.path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(lines[-max_lines:])
