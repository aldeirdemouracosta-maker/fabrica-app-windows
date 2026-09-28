"""
Chave de API guardada no cofre do sistema (Gerenciador de Credenciais do Windows).
Ela nunca é gravada em arquivo de configuração nem em log.
"""

from __future__ import annotations

import os

SERVICE = "FabricaApp"
ANTHROPIC_KEY = "anthropic_api_key"


def cloud_key_name(service: str) -> str:
    """Cada serviço (Gemini, OpenAI...) tem a própria chave no cofre."""
    return "cloud_key_" + "".join(c for c in service.lower() if c.isalnum())


class SecretStore:
    def __init__(self, backend=None):
        if backend is None:
            import keyring
            backend = keyring
        self._kr = backend

    def get(self, name: str) -> str | None:
        if name == ANTHROPIC_KEY and os.environ.get("ANTHROPIC_API_KEY"):
            return os.environ["ANTHROPIC_API_KEY"]
        try:
            return self._kr.get_password(SERVICE, name)
        except Exception:
            return None

    def set(self, name: str, value: str):
        self._kr.set_password(SERVICE, name, value)

    def delete(self, name: str):
        try:
            self._kr.delete_password(SERVICE, name)
        except Exception:
            pass
