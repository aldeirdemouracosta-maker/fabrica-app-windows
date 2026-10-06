
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
from app.core.atomic_json import AtomicJSONStore

TASKS = ("chat", "code", "analysis", "ui", "fix", "light")

# Tarefas que devolvem arquivos completos precisam de respostas longas.
DEFAULT_MAX_TOKENS = {"code": 4096, "ui": 4096, "fix": 4096}

@dataclass
class TaskPolicy:
    task: str
    temperature: float = 0.2
    max_tokens: int = 1024
    context_window: int = 8192
    external_allowed: bool = True
    fallback_enabled: bool = False
    fallback_profile_id: str | None = None
    fallback_model: str | None = None

def default_policy(task: str) -> TaskPolicy:
    return TaskPolicy(task=task, max_tokens=DEFAULT_MAX_TOKENS.get(task, 1024))


class TaskPolicyManager:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store = AtomicJSONStore(self.path)
        if not self.path.exists():
            self._save({"policies": []})

    def _load(self):
        return self.store.load({"policies": []})

    def _save(self, data):
        self.store.save(data)

    def get(self, task: str) -> TaskPolicy:
        for item in self._load().get("policies", []):
            if item.get("task") == task:
                base = asdict(default_policy(task))
                base.update(item)
                return TaskPolicy(**base)
        return default_policy(task)

    def set(self, policy: TaskPolicy):
        data = self._load()
        items = [x for x in data.get("policies", []) if x.get("task") != policy.task]
        items.append(asdict(policy))
        data["policies"] = items
        self._save(data)

    def list_all(self):
        return [self.get(t) for t in TASKS]
