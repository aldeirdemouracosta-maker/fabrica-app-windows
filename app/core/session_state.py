
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json


@dataclass
class SessionState:
    project_path: str | None = None
    open_files: list[str] | None = None
    active_file: str | None = None
    window_width: int = 1600
    window_height: int = 920
    desktop_sizes: list[int] | None = None
    explorer_sizes: list[int] | None = None
    assistant_visible: bool = True
    explorer_visible: bool = True
    light_theme: bool = False

    def __post_init__(self):
        if self.open_files is None:
            self.open_files = []


class SessionStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> SessionState:
        if not self.path.exists():
            return SessionState()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return SessionState(**data)
        except Exception:
            return SessionState()

    def save(self, state: SessionState):
        self.path.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
