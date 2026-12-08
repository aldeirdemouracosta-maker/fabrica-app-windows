
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import os
import platform
import shutil
import sys
import time
import zipfile


SAFE_TEXT_FILES = {
    "validation/environment.txt",
    "logs/run_state.json",
}

SAFE_JSON_GLOBS = [
    "validation/reports/*/summary.json",
    "validation/reports/*/results.json",
    "config/inference_benchmarks.json",
]

EXCLUDED_NAMES = {
    "ai_audit.json",      # may contain error strings from providers
    "api_spend.json",
    "profiles.json",      # profile config is not required for support bundle
    "task_policies.json",
    "global_ai_mode.json",
}


@dataclass
class SupportBundleResult:
    zip_path: str
    files_added: int
    generated_at: str

    def to_dict(self):
        return asdict(self)


class SupportBundleBuilder:
    """
    Produz um pacote de suporte conservador.

    Não inclui:
    - API keys;
    - arquivos do projeto do usuário;
    - conteúdo de prompts/respostas;
    - workspace/projetos;
    - arquivos de configuração sensíveis.
    """

    def __init__(self, app_root: Path, state_root: Path | None = None):
        self.root = Path(app_root).resolve()
        # logs/ e config/ ficam na pasta de dados do usuário (app.core.paths.data_root).
        self.state_root = Path(state_root).resolve() if state_root else self.root

    def _base(self, rel: str) -> Path:
        return self.state_root if rel.split("/")[0] in ("logs", "config") else self.root

    def system_summary(self):
        return {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "platform": platform.platform(),
            "python": sys.version,
            "architecture": platform.machine(),
            "executable": sys.executable,
            "cwd": os.getcwd(),
        }

    def build(self, output_path: Path) -> SupportBundleResult:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        added = 0
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(
                "system-summary.json",
                json.dumps(self.system_summary(), ensure_ascii=False, indent=2),
            )
            added += 1

            for rel in sorted(SAFE_TEXT_FILES):
                p = self._base(rel) / rel
                if p.exists() and p.is_file():
                    z.write(p, rel)
                    added += 1

            for pattern in SAFE_JSON_GLOBS:
                base = self._base(pattern)
                for p in sorted(base.glob(pattern)):
                    if not p.is_file():
                        continue
                    if p.name in EXCLUDED_NAMES:
                        continue
                    try:
                        rel = p.relative_to(base)
                    except ValueError:
                        continue
                    z.write(p, str(rel))
                    added += 1

            # release metadata + app version are safe/useful
            for rel in ("release/release.json", "app/core/app_info.py"):
                p = self.root / rel
                if p.exists() and p.is_file():
                    z.write(p, rel)
                    added += 1

        return SupportBundleResult(
            zip_path=str(output_path),
            files_added=added,
            generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
