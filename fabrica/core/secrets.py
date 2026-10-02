"""
Chaves de API e tokens.

Ordem de busca:
1. cofre do sistema (Gerenciador de Credenciais do Windows; Secret Service/KWallet no Linux);
2. variáveis de ambiente (ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY...), úteis em
   servidores Linux e no terminal; a do Claude tem prioridade sobre o cofre, como antes;
3. arquivo chaves.json na pasta de dados, com permissão só do dono (600), usado apenas quando o
   sistema não tem cofre (servidor sem interface gráfica, WSL, contêiner).

Nunca vão para o arquivo de configuração nem para logs.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

SERVICE = "FabricaApp"
ANTHROPIC_KEY = "anthropic_api_key"


def cloud_key_name(service: str) -> str:
    """Cada serviço (Gemini, OpenAI...) tem a própria chave no cofre."""
    return "cloud_key_" + "".join(c for c in service.lower() if c.isalnum())


ENV_VARS = {
    ANTHROPIC_KEY: ("ANTHROPIC_API_KEY",),
    cloud_key_name("Google Gemini"): ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    cloud_key_name("OpenAI"): ("OPENAI_API_KEY",),
    cloud_key_name("OpenRouter"): ("OPENROUTER_API_KEY",),
    cloud_key_name("Groq"): ("GROQ_API_KEY",),
    "github_token": ("GH_TOKEN", "GITHUB_TOKEN"),
}


class SecretStore:
    def __init__(self, backend=None, fallback_file: Path | None = None):
        if backend is None:
            import keyring
            backend = keyring
        self._kr = backend
        self._file = fallback_file

    def _fallback_path(self) -> Path:
        if self._file is None:
            from fabrica.core.config import data_dir
            self._file = data_dir() / "chaves.json"
        return self._file

    def _env(self, name: str) -> str | None:
        return next((os.environ[v] for v in ENV_VARS.get(name, ()) if os.environ.get(v)), None)

    def _read_file(self) -> dict:
        try:
            return json.loads(self._fallback_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write_file(self, data: dict):
        path = self._fallback_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.chmod(path, 0o600)

    def get(self, name: str) -> str | None:
        if name == ANTHROPIC_KEY and os.environ.get("ANTHROPIC_API_KEY"):
            return os.environ["ANTHROPIC_API_KEY"]
        try:
            value = self._kr.get_password(SERVICE, name)
        except Exception:
            value = None
        return value or self._env(name) or self._read_file().get(name)

    def set(self, name: str, value: str) -> str:
        """Guarda a chave; devolve onde ficou ('cofre' ou o caminho do arquivo)."""
        try:
            self._kr.set_password(SERVICE, name, value)
            return "cofre"
        except Exception:
            data = self._read_file()
            data[name] = value
            self._write_file(data)
            return str(self._fallback_path())

    def delete(self, name: str):
        try:
            self._kr.delete_password(SERVICE, name)
        except Exception:
            pass
        data = self._read_file()
        if data.pop(name, None) is not None:
            self._write_file(data)
