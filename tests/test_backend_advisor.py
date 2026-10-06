
from types import SimpleNamespace

from app.system.backend_advisor import recommend_backend


def make_report(runtimes):
    return SimpleNamespace(runtimes=runtimes)


def test_recommend_ollama_when_found():
    report = make_report([
        {"name": "Ollama", "found": True},
        {"name": "LM Studio CLI", "found": False},
        {"name": "llama.cpp server", "found": False},
    ])
    rec = recommend_backend(report)
    assert rec.provider == "ollama"
    assert rec.endpoint.endswith(":11434")


def test_recommend_lm_studio_when_ollama_missing():
    report = make_report([
        {"name": "Ollama", "found": False},
        {"name": "LM Studio CLI", "found": True},
        {"name": "llama.cpp server", "found": False},
    ])
    rec = recommend_backend(report)
    assert rec.provider == "openai_compatible"
    assert rec.endpoint.endswith(":1234/v1")


def test_llamacpp_preferred_over_ollama():
    report = make_report([
        {"name": "Ollama", "found": True},
        {"name": "LM Studio CLI", "found": False},
        {"name": "llama.cpp server", "found": True},
    ])
    rec = recommend_backend(report)
    assert rec.endpoint == "http://127.0.0.1:8080/v1"


def test_default_recommendation_is_llamacpp():
    rec = recommend_backend(make_report([]))
    assert rec.endpoint == "http://127.0.0.1:8080/v1"
