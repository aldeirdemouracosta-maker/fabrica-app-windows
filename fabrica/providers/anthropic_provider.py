"""
Claude (Anthropic) pelo SDK oficial `anthropic`: streaming, chamadas de ferramenta,
cache de prompt, troca automática de modelo em caso de recusa e tokens reais.
"""

from __future__ import annotations

from typing import Callable

import anthropic

from fabrica.agent.tools import TOOL_SPECS
from fabrica.providers.base import Provider, ProviderError, ToolCall, Turn

MODELS = [
    ("claude-opus-5", "Claude Opus 5 — recomendado para programar"),
    ("claude-opus-5-5", "Claude Opus 5.5 — Opus mais novo e mais barato"),
    ("claude-fable-5-1", "Claude Fable 5.1 — o mais capaz (mais caro)"),
    ("claude-sonnet-5", "Claude Sonnet 5 — equilibrado e econômico"),
    ("claude-haiku-4-5", "Claude Haiku 4.5 — rápido e barato"),
]

# US$ por 1M de tokens: (entrada, saída)
PRICING = {
    "claude-fable-5-1": (10.0, 50.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-4-5": (1.0, 5.0),
}

_STOP = {"end_turn": "end", "tool_use": "tool_use", "max_tokens": "max_tokens",
         "refusal": "refusal", "pause_turn": "pause", "stop_sequence": "end"}


def _tools():
    out = []
    for spec in TOOL_SPECS:
        tool = {"name": spec["name"], "description": spec["description"], "input_schema": spec["schema"]}
        if spec.get("large_input"):
            # Conteúdo de arquivo chega aos poucos em vez de tudo no fim.
            tool["eager_input_streaming"] = True
        out.append(tool)
    return out


def request_options(model: str) -> dict:
    opts: dict = {}
    if not model.startswith("claude-haiku"):
        opts["output_config"] = {"effort": "high"}
    if model in ("claude-opus-5", "claude-fable-5-1"):
        # Se este modelo recusar o pedido, o servidor refaz com outro modelo adequado.
        opts["betas"] = ["server-side-fallback-2026-07-01"]
        opts["fallbacks"] = "default"
    return opts


def usage_cost(model: str, usage) -> float:
    price_in, price_out = PRICING.get(model, (0.0, 0.0))
    fresh = getattr(usage, "input_tokens", 0) or 0
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    return (fresh * price_in + cache_write * price_in * 1.25
            + cache_read * price_in * 0.1 + out * price_out) / 1_000_000


def describe_error(err: Exception) -> str:
    if isinstance(err, anthropic.AuthenticationError):
        return "Chave de API do Claude inválida. Confira em Configurações."
    if isinstance(err, anthropic.PermissionDeniedError):
        return "Sua chave não tem permissão para este modelo."
    if isinstance(err, anthropic.NotFoundError):
        return "Modelo não encontrado. Escolha outro em Configurações."
    if isinstance(err, anthropic.RateLimitError):
        return "Limite de uso da API atingido. Aguarde um pouco e tente de novo."
    if isinstance(err, anthropic.BadRequestError):
        return f"Pedido rejeitado pela API: {err.message}"
    if isinstance(err, anthropic.APIStatusError) and err.status_code >= 500:
        return "A API do Claude está instável agora. Tente novamente em instantes."
    if isinstance(err, anthropic.APIConnectionError):
        return "Sem conexão com a API do Claude. Verifique a internet."
    if isinstance(err, anthropic.APIError):
        return f"Erro da API do Claude: {err.message}"
    return str(err)


class AnthropicProvider(Provider):
    is_cloud = True

    def __init__(self, api_key: str, model: str, system_prompt: str, client=None):
        if not api_key and client is None:
            raise ProviderError("Configure a chave de API do Claude em Configurações.")
        self.client = client or anthropic.Anthropic(api_key=api_key, max_retries=4)
        self.model = model
        self.name = f"Claude ({model})"
        self.system = system_prompt
        self.messages: list = []

    def add_user(self, text: str, images: list[dict] | None = None):
        if not images:
            self.messages.append({"role": "user", "content": text})
            return
        parts = [{"type": "image", "source": {"type": "base64", "media_type": img["media_type"],
                                              "data": img["data"]}} for img in images]
        self.messages.append({"role": "user", "content": parts + [{"type": "text", "text": text}]})

    def run_turn(self, on_text: Callable[[str], None], should_stop: Callable[[], bool]) -> Turn:
        try:
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=64000,
                system=self.system,
                tools=_tools(),
                messages=self.messages,
                cache_control={"type": "ephemeral"},
                **request_options(self.model),
            ) as stream:
                for event in stream:
                    if should_stop():
                        return Turn(stop="cancelled")
                    if event.type == "text":
                        on_text(event.text)
                message = stream.get_final_message()
        except ValueError:
            raise  # JSON de ferramenta ilegível: o agente refaz a volta
        except anthropic.APIError as e:
            raise ProviderError(describe_error(e)) from e

        # A resposta inteira (inclusive blocos de raciocínio) volta ao histórico sem mudanças.
        self.messages.append({"role": "assistant", "content": message.content})
        usage = message.usage
        return Turn(
            text="".join(b.text for b in message.content if b.type == "text"),
            tool_calls=[ToolCall(b.id, b.name, b.input) for b in message.content if b.type == "tool_use"],
            stop=_STOP.get(message.stop_reason, "end"),
            input_tokens=(usage.input_tokens or 0) + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens or 0,
            cost_usd=usage_cost(self.model, usage),
        )

    def add_tool_results(self, results):
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": out, **({"is_error": True} if err else {})}
            for tid, out, err in results
        ]})

    def history_len(self) -> int:
        return len(self.messages)

    def truncate_history(self, length: int):
        del self.messages[length:]
