
from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import json

@dataclass
class ProjectPrivacyPolicy:
    allow_external_ai: bool = True
    confirm_each_external_call: bool = True
    redact_secrets: bool = True

class ProjectPrivacyStore:
    FILENAME = ".fabrica/privacy.json"

    @staticmethod
    def path_for(project_root: Path) -> Path:
        return Path(project_root).resolve() / ProjectPrivacyStore.FILENAME

    def load(self, project_root: Path) -> ProjectPrivacyPolicy:
        path = self.path_for(project_root)
        if not path.exists():
            return ProjectPrivacyPolicy()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return ProjectPrivacyPolicy(**data)
        except Exception:
            return ProjectPrivacyPolicy()

    def save(self, project_root: Path, policy: ProjectPrivacyPolicy):
        path = self.path_for(project_root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(policy), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
