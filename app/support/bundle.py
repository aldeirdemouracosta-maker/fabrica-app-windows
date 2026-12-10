
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import os
import platform
import sys
import time
import zipfile


SAFE_TEXT_FILES = {
    "packaging/windows/validation/environment.txt",
    "logs/run_state.json",
}

SAFE_JSON_GLOBS = [
    "packaging/windows/validation/reports/*/summary.json",
    "packaging/windows/validation/reports/*/results.json",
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

    def __init__(self, app_root: Path, state_root: Path | None = None,
                 config_dir: Path | None = None, logs_dir: Path | None = None):
        self.root = Path(app_root).resolve()
        # Configurações e logs ficam fora do código (ver app/core/paths.py);
        # no pacote continuam com os prefixos "config/" e "logs/".
        self.state_root = Path(state_root).resolve() if state_root else self.root
        self.config_dir = Path(config_dir) if config_dir else self.state_root / "config"
        self.logs_dir = Path(logs_dir) if logs_dir else self.state_root / "logs"

    def _source(self, rel: str) -> tuple[Path, str]:
        if rel.startswith("config/"):
            return self.config_dir, rel[len("config/"):]
        if rel.startswith("logs/"):
            return self.logs_dir, rel[len("logs/"):]
        return self.root, rel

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
                base, sub = self._source(rel)
                p = base / sub
                if p.exists() and p.is_file():
                    z.write(p, rel)
                    added += 1

            for pattern in SAFE_JSON_GLOBS:
                base, sub = self._source(pattern)
                prefix = pattern[: len(pattern) - len(sub)]
                for p in sorted(base.glob(sub)):
                    if not p.is_file():
                        continue
                    if p.name in EXCLUDED_NAMES:
                        continue
                    try:
                        rel = prefix + p.relative_to(base).as_posix()
                    except ValueError:
                        continue
                    z.write(p, rel)
                    added += 1

            # release metadata + app version are safe/useful
            for rel in ("packaging/windows/release/release.json", "app/core/app_info.py"):
                p = self.root / rel
                if p.exists() and p.is_file():
                    z.write(p, rel)
                    added += 1

        return SupportBundleResult(
            zip_path=str(output_path),
            files_added=added,
            generated_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
