
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BackendRecommendation:
    provider: str
    endpoint: str
    reason: str
    confidence: str


def recommend_backend(report) -> BackendRecommendation:
    runtimes = {r["name"]: r for r in report.runtimes}

    if runtimes.get("llama.cpp server", {}).get("found"):
        return BackendRecommendation(
            provider="openai_compatible",
            endpoint="http://127.0.0.1:8080/v1",
            reason="llama.cpp (llama-server) foi detectado. É o backend padrão do Fábrica: "
                   "suporta Vulkan, offload CPU+GPU e saída estruturada.",
            confidence="alta",
        )

    if runtimes.get("Ollama", {}).get("found"):
        return BackendRecommendation(
            provider="ollama",
            endpoint="http://127.0.0.1:11434",
            reason="Ollama foi detectado e possui integração nativa no Fábrica App.",
            confidence="alta",
        )

    if runtimes.get("LM Studio CLI", {}).get("found"):
        return BackendRecommendation(
            provider="openai_compatible",
            endpoint="http://127.0.0.1:1234/v1",
            reason="LM Studio foi detectado; o servidor local é compatível com a API OpenAI.",
            confidence="média",
        )

    return BackendRecommendation(
        provider="openai_compatible",
        endpoint="http://127.0.0.1:8080/v1",
        reason="Nenhum backend local foi detectado. Recomendado: instalar o llama.cpp "
               "(build Vulkan) e iniciar `llama-server -m modelo.gguf --port 8080`.",
        confidence="baixa",
    )
