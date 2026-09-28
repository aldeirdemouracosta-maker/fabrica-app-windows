
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
from app.core.atomic_json import AtomicJSONStore


TASKS = (
    "chat",
    "code",
    "analysis",
    "ui",
    "fix",
    "light",
)

TASK_LABELS = {
    "chat": "Chat geral",
    "code": "Código",
    "analysis": "Análise",
    "ui": "Interface / UI",
    "fix": "Correção",
    "light": "Tarefas leves",
}


@dataclass
class TaskRoute:
    task: str
    profile_id: str | None = None
    model: str | None = None


class TaskRoutingManager:
    def __init__(self, config_path: Path):
        self.config_path = Path(config_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.store = AtomicJSONStore(self.config_path)
        if not self.config_path.exists():
            self._save({"routes": []})

    def _load(self):
        return self.store.load({"routes": []})

    def _save(self, data):
        self.store.save(data)

    def list_routes(self) -> list[TaskRoute]:
        data = self._load()
        raw = {r["task"]: r for r in data.get("routes", []) if "task" in r}
        return [
            TaskRoute(
                task=t,
                profile_id=raw.get(t, {}).get("profile_id"),
                model=raw.get(t, {}).get("model"),
            )
            for t in TASKS
        ]

    def get(self, task: str) -> TaskRoute:
        for r in self.list_routes():
            if r.task == task:
                return r
        return TaskRoute(task=task)

    def set(self, route: TaskRoute):
        data = self._load()
        routes = [r for r in data.get("routes", []) if r.get("task") != route.task]
        routes.append(asdict(route))
        data["routes"] = routes
        self._save(data)

    def clear(self, task: str):
        self.set(TaskRoute(task=task, profile_id=None, model=None))
