"""Opções da automação (Config → Automação IA). Gravadas em <dados>/config/automation.json."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from pathlib import Path
import json

LEVELS = {
    "sugerir": "Sugerir — a IA faz o ciclo completo e mostra um DIFF para você aprovar",
    "automatico": "Automático — a IA aplica com checkpoint, roda os testes e resume (Rollback desfaz)",
}


@dataclass
class AutomationSettings:
    level: str = "automatico"
    ask_before_start: bool = True        # janela de opções antes de cada execução
    green_mode: bool = True              # corrige até os testes passarem quando houver testes
    max_steps: int = 25
    on_open_analyze: bool = True         # ao abrir projeto: análise automática
    on_open_init: bool = True            # ao abrir projeto sem AGENTS.md: gera um
    on_save_tests: bool = True           # ao salvar: roda os testes em segundo plano
    on_save_autofix: bool = True         # testes quebrados depois de salvar: corrige sozinho
    chat_intents: bool = True            # "roda os testes", "desfaz"... viram ações

    @property
    def automatic(self) -> bool:
        return self.level == "automatico"


class AutomationStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> AutomationSettings:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AutomationSettings()
        known = {f.name for f in fields(AutomationSettings)}
        settings = AutomationSettings(**{k: v for k, v in data.items() if k in known})
        if settings.level not in LEVELS:
            settings.level = "automatico"
        settings.max_steps = max(5, min(60, int(settings.max_steps or 25)))
        return settings

    def save(self, settings: AutomationSettings):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
