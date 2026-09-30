"""Interface comum dos provedores de IA usados pelo agente."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class ToolCall:
    id: str
    name: str
    args: object          # normalmente dict; pode vir inválido da IA


@dataclass
class Turn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    # end | tool_use | max_tokens | refusal | pause
    stop: str = "end"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class ProviderError(RuntimeError):
    """Erro já traduzido para o usuário."""


class Provider:
    name = "provedor"
    model = ""
    is_cloud = False

    def add_user(self, text: str, images: list[dict] | None = None):
        """images: [{"media_type": "image/png", "data": base64}] (mockups, prints de tela)."""
        raise NotImplementedError

    def run_turn(self, on_text: Callable[[str], None], should_stop: Callable[[], bool]) -> Turn:
        """Pede a próxima resposta, transmitindo o texto; registra a resposta no histórico."""
        raise NotImplementedError

    def add_tool_results(self, results: list[tuple[str, str, bool]]):
        """results: (id da chamada, saída, é_erro)."""
        raise NotImplementedError

    def history_len(self) -> int:
        raise NotImplementedError

    def truncate_history(self, length: int):
        raise NotImplementedError

    # Salvar/retomar: a conversa vira JSON puro e volta depois (mesmo após desligar o PC).
    def export_messages(self) -> list:
        return _strip_images(_jsonable(getattr(self, "messages", [])))

    def import_messages(self, messages: list):
        self.messages = list(messages)


IMAGE_PLACEHOLDER = "[imagem anexada nesta mensagem — não fica guardada no estado salvo]"


def _strip_images(messages: list) -> list:
    """Imagens em base64 deixariam o estado salvo enorme; ficam só marcadas."""
    out = []
    for m in messages:
        content = m.get("content") if isinstance(m, dict) else None
        if isinstance(content, list):
            content = [{"type": "text", "text": IMAGE_PLACEHOLDER}
                       if isinstance(c, dict) and c.get("type") in ("image", "image_url") else c for c in content]
            m = {**m, "content": content}
        out.append(m)
    return out


def _jsonable(value):
    if hasattr(value, "model_dump"):  # blocos de conteúdo do SDK da Anthropic
        return _jsonable(value.model_dump(mode="json", exclude_none=True))
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
