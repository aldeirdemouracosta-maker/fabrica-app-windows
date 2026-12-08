
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
from app.core.atomic_json import AtomicJSONStore

TASKS = ("chat", "code", "analysis", "ui", "fix", "light")

# Respostas de código trazem arquivos inteiros: 1024 tokens cortavam o JSON no meio.
TASK_DEFAULTS = {
    "chat": {"max_tokens": 1024, "context_window": 8192},
    "light": {"max_tokens": 512, "context_window": 4096},
    "analysis": {"max_tokens": 2048, "context_window": 16384},
    "code": {"max_tokens": 4096, "context_window": 16384},
    "fix": {"max_tokens": 4096, "context_window": 16384},
    "ui": {"max_tokens": 4096, "context_window": 16384},
}


def default_policy(task: str) -> "TaskPolicy":
    return TaskPolicy(task=task, **TASK_DEFAULTS.get(task, {}))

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
