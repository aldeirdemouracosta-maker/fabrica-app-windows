"""Cria o provedor de IA a partir das configurações (usado pelo app de janela e pelo terminal)."""

from __future__ import annotations

from fabrica.core.config import Settings
from fabrica.core.secrets import ANTHROPIC_KEY, SecretStore, cloud_key_name
from fabrica.providers.base import Provider, ProviderError


def make_provider(settings: Settings, secrets: SecretStore, prompt: str) -> Provider:
    from fabrica.providers.anthropic_provider import AnthropicProvider
    from fabrica.providers.local_provider import LocalProvider, local_server_name

    s = settings
    if s.provider == "local":
        if not s.local_model:
            raise ProviderError("Escolha o modelo local (no terminal: /modelos e /ia local <modelo>).")
        return LocalProvider(s.local_base_url, s.local_model, prompt, label=local_server_name(s.local_base_url))
    if s.provider == "cloud":
        key = secrets.get(cloud_key_name(s.cloud_service))
        if not key or not s.cloud_model:
            raise ProviderError(f"Configure a chave e o modelo do {s.cloud_service}.")
        if any(c.isspace() for c in key):
            raise ProviderError(f"A chave do {s.cloud_service} salva é inválida (tem espaços ou quebras de "
                                "linha). Remova e cole a chave correta.")
        return LocalProvider(s.cloud_base_url, s.cloud_model, prompt, api_key=key, label=s.cloud_service)
    return AnthropicProvider(secrets.get(ANTHROPIC_KEY) or "", s.anthropic_model, prompt)
