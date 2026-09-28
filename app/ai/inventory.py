
from __future__ import annotations

from dataclasses import dataclass, asdict
from app.ai.model_discovery import ModelDiscovery


@dataclass
class InventoryItem:
    name: str
    provider: str
    size_bytes: int | None
    details: dict

    def to_dict(self):
        return asdict(self)


class ModelInventory:
    def __init__(self, router):
        self.router = router

    def for_profile(self, profile=None) -> list[InventoryItem]:
        p = profile or self.router.active_profile()
        models = self.router.discover_models(profile=p)
        return [
            InventoryItem(
                name=m.name,
                provider=m.provider,
                size_bytes=m.size,
                details=m.details or {},
            )
            for m in models
        ]

    def ollama_models(self) -> list[InventoryItem]:
        for p in self.router.profile_manager.list_profiles():
            if p.provider == "ollama":
                try:
                    return self.for_profile(p)
                except Exception:
                    return []
        return []
