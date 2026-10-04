"""Configurações do app, gravadas em JSON na pasta do usuário (nunca a chave de API)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


def data_dir() -> Path:
    """%APPDATA%\\FabricaApp no Windows; ~/.config/fabrica-app nos demais."""
    override = os.environ.get("FABRICA_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home())) / "FabricaApp"
    else:
        base = Path.home() / ".config" / "fabrica-app"
    base.mkdir(parents=True, exist_ok=True)
    return base


APPROVAL_MODES = {
    "leitura": "Somente leitura — só analisa, não altera nada",
    "manual": "Perguntar antes — pede permissão para editar e rodar comandos",
    "auto": "Automático no projeto — edita e roda comandos sem perguntar",
}


@dataclass
class Settings:
    provider: str = "anthropic"          # anthropic | local | cloud
    cloud_service: str = "Google Gemini" # serviço da opção "Outra API na nuvem"
    cloud_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    cloud_model: str = ""
    anthropic_model: str = "claude-opus-5"
    local_base_url: str = "http://127.0.0.1:11434/v1"
    local_model: str = "qwen3-coder:30b"
    approval_mode: str = "manual"        # leitura | manual | auto
    redact_secrets: bool = True          # mascarar segredos antes de enviar à nuvem
    daily_budget_usd: float = 0.0        # 0 = sem limite
    git_auto_commit: bool = True         # commit automático a cada tarefa do agente (se o projeto usa Git)
    assistant_name: str = "Ada"          # nome da assistente de IA (editável em Configurações)
    context_tokens: int = 0              # janela de contexto da IA; 0 = automático (16k local, 128k nuvem)
    last_project: str = ""
    recent_projects: list[str] = field(default_factory=list)

    def remember_project(self, path: str):
        self.last_project = path
        items = [path] + [p for p in self.recent_projects if p != path]
        self.recent_projects = items[:8]


AUTO_COMPACT_AT = 0.8      # fração do contexto que dispara o resumo automático da conversa


def context_limit(settings: Settings) -> int:
    if settings.context_tokens > 0:
        return settings.context_tokens
    return 16_384 if settings.provider == "local" else 128_000


class SettingsStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "configuracoes.json"

    def load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return Settings()
        if raw.get("auto_approve") and "approval_mode" not in raw:  # formato antigo
            raw["approval_mode"] = "auto"
        known = {f.name for f in fields(Settings)}
        s = Settings(**{k: v for k, v in raw.items() if k in known})
        if s.approval_mode not in APPROVAL_MODES:
            s.approval_mode = "manual"
        return s

    def save(self, settings: Settings):
        # Escrita atômica: nunca deixa o arquivo pela metade se o PC desligar.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(settings), fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
