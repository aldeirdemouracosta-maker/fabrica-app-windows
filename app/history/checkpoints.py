from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json

@dataclass
class CheckpointInfo:
    path: Path
    timestamp: str
    reason: str
    project: str
    file_count: int

class CheckpointHistory:
    def __init__(self, project_root: Path):
        self.root = Path(project_root).resolve()
        self.dir = self.root / ".fabrica" / "checkpoints"
    def list(self):
        if not self.dir.exists(): return []
        out = []
        for p in sorted(self.dir.glob("*.json"), reverse=True):
            try: data = json.loads(p.read_text(encoding="utf-8"))
            except Exception: continue
            out.append(CheckpointInfo(p, str(data.get("timestamp","")), str(data.get("reason","")), str(data.get("project","")), len(data.get("files",[]))))
        return out
    def load_raw(self, checkpoint):
        return json.loads(checkpoint.path.read_text(encoding="utf-8"))
