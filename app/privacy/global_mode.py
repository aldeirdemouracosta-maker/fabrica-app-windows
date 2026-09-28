
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import json
from app.core.atomic_json import AtomicJSONStore

@dataclass
class GlobalAIMode:
    mode: str = "hybrid"  # offline | hybrid | cloud
    confirm_external_calls: bool = True
    redact_secrets: bool = True

class GlobalAIModeManager:
    VALID = {"offline", "hybrid", "cloud"}

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store = AtomicJSONStore(self.path)

    def load(self) -> GlobalAIMode:
        if not self.path.exists():
            return GlobalAIMode()
        try:
            data = self.store.load({})
            mode = data.get("mode", "hybrid")
            if mode not in self.VALID:
                mode = "hybrid"
            return GlobalAIMode(
                mode=mode,
                confirm_external_calls=bool(data.get("confirm_external_calls", True)),
                redact_secrets=bool(data.get("redact_secrets", True)),
            )
        except Exception:
            return GlobalAIMode()

    def save(self, cfg: GlobalAIMode):
        if cfg.mode not in self.VALID:
            raise ValueError("Modo global inválido.")
        self.store.save(asdict(cfg))
