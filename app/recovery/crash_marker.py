
from __future__ import annotations

from pathlib import Path
import json
import os
import time


class CrashMarker:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def mark_start(self):
        self.path.write_text(
            json.dumps({
                "pid": os.getpid(),
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "clean_exit": False,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def mark_clean_exit(self):
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
            else:
                data = {}
        except Exception:
            data = {}
        data["clean_exit"] = True
        data["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def previous_unclean_exit(self) -> bool:
        if not self.path.exists():
            return False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return not bool(data.get("clean_exit", False))
        except Exception:
            return False
