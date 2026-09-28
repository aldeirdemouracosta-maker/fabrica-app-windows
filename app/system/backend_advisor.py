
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

    if runtimes.get("Ollama", {}).get("found"):
        return BackendRecommendation(
            provider="ollama",
            endpoint="http://127.0.0.1:11434",
            reason="Ollama foi detectado e já possui integração nativa no Fábrica App.",
            confidence="alta",
        )

    if runtimes.get("LM Studio CLI", {}).get("found"):
        return BackendRecommendation(
            provider="openai_compatible",
            endpoint="http://127.0.0.1:1234/v1",
            reason="LM Studio foi detectado; o servidor local é compatível com a API OpenAI.",
            confidence="média",
        )

    if runtimes.get("llama.cpp server", {}).get("found"):
        return BackendRecommendation(
            provider="openai_compatible",
            endpoint="http://127.0.0.1:8080/v1",
            reason="llama.cpp server foi detectado e pode fornecer endpoint local OpenAI-compatible.",
            confidence="média",
        )

    return BackendRecommendation(
        provider="ollama",
        endpoint="http://127.0.0.1:11434",
        reason="Nenhum backend local conhecido foi detectado. Ollama é a opção local inicial mais simples para configurar.",
        confidence="baixa",
    )
