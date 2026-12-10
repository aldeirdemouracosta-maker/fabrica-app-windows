"""Junta as verificações de melhorias e controla a verificação diária."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from app.core.atomic_json import AtomicJSONStore
from app.update.dependencies import Dependency, check_dependencies
from app.update.self_update import SelfUpdater, SelfUpdateStatus
from app.update.watched_repos import RepoStatus, WatchedRepoStore, check_repo

CHECK_INTERVAL = timedelta(hours=24)


@dataclass
class UpdateReport:
    checked_at: str = ""
    app: SelfUpdateStatus | None = None
    project: str = ""
    deps: list[Dependency] = field(default_factory=list)
    repos: list[RepoStatus] = field(default_factory=list)

    def count(self) -> int:
        """Quantidade de novidades que merecem atenção (para o contador do botão)."""
        n = 1 if (self.app and self.app.available) else 0
        n += sum(1 for d in self.deps if d.vulns or d.outdated)
        n += sum(1 for r in self.repos if r.new_tag)
        return n


def run_checks(app_root: Path, project_root: Path | None, repo_store: WatchedRepoStore) -> UpdateReport:
    report = UpdateReport(checked_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    report.app = SelfUpdater(app_root).check()
    if project_root:
        report.project = Path(project_root).name
        report.deps = check_dependencies(Path(project_root))
    report.repos = [check_repo(r) for r in repo_store.list()]
    return report


def automatic_checks_allowed(global_mode) -> bool:
    """No modo 100% Offline o Fábrica nunca acessa a internet sozinho."""
    return getattr(global_mode, "mode", "hybrid") != "offline"


class UpdateSchedule:
    def __init__(self, path: Path):
        self.store = AtomicJSONStore(Path(path))

    def last_check(self) -> datetime | None:
        raw = self.store.load({}).get("last_check")
        try:
            return datetime.fromisoformat(raw) if raw else None
        except ValueError:
            return None

    def due(self, now: datetime | None = None) -> bool:
        last = self.last_check()
        return last is None or (now or datetime.now()) - last >= CHECK_INTERVAL

    def mark_checked(self, when: datetime | None = None):
        self.store.save({"last_check": (when or datetime.now()).isoformat(timespec="seconds")})
