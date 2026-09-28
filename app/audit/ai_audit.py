
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import json
import time

@dataclass
class AIAuditRecord:
    timestamp: str
    task: str
    provider: str
    profile_name: str
    model: str
    external: bool
    success: bool
    latency_s: float
    prompt_chars: int
    response_chars: int
    used_fallback: bool = False
    estimated_cost_usd: float = 0.0
    error: str | None = None

class AIAuditLogger:
    """
    Registra metadados, nunca o conteúdo do prompt/resposta.
    """
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, rec: AIAuditRecord):
        items = self.load()
        items.append(asdict(rec))
        self.path.write_text(
            json.dumps(items[-5000:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def load(self):
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []
