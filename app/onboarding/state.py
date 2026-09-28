
from __future__ import annotations
from pathlib import Path
import json


class OnboardingState:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def completed(self) -> bool:
        if not self.path.exists():
            return False
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return bool(data.get("completed"))
        except Exception:
            return False

    def mark_completed(self):
        self.path.write_text(
            json.dumps({"completed": True}, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def reset(self):
        if self.path.exists():
            self.path.unlink()
