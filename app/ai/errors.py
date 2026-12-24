"""Erros de IA em linguagem clara (janela e terminal usam as mesmas mensagens)."""
from __future__ import annotations

import re

import requests


class AIUnavailable(RuntimeError):
    """O provedor de IA configurado para a tarefa não respondeu à checagem de saúde."""


def _where(error) -> str:
    match = re.search(r"host='([^']+)', port=(\d+)", str(error))
    return f" em {match.group(1)}:{match.group(2)}" if match else ""


def friendly_ai_error(error) -> str:
    """Troca exceções técnicas (requests/urllib3) por uma frase que diz o que fazer."""
    if isinstance(error, requests.exceptions.ConnectTimeout) or isinstance(error, requests.exceptions.ConnectionError):
        return (f"o servidor de IA não respondeu{_where(error)}. Verifique se o llama-server "
                "(ou Ollama/LM Studio) está aberto e se o endereço em IA / APIs está certo.")
    if isinstance(error, requests.exceptions.Timeout):
        return ("o servidor de IA demorou demais para responder. Tente de novo, use um modelo "
                "menor ou aumente o tempo limite do perfil.")
    if isinstance(error, requests.exceptions.HTTPError) and error.response is not None:
        code = error.response.status_code
        if code in (401, 403):
            return f"o servidor recusou o acesso (HTTP {code}): confira a chave da API do perfil."
        if code == 404:
            return "endereço ou modelo não encontrado (HTTP 404): confira a URL e o nome do modelo do perfil."
        return f"o servidor de IA respondeu com erro HTTP {code}."
    return str(error) or error.__class__.__name__
