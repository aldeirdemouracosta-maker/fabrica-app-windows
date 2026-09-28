
from types import SimpleNamespace

from app.hardware.performance_modes import choose_model, MODES


def A(name, size, fit="GOOD"):
    return SimpleNamespace(name=name, size_gb=size, fit=fit)


def B(tps=None, ttft=None, success=True):
    return SimpleNamespace(
        success=success,
        tokens_per_second=tps,
        ttft_s=ttft,
    )


def test_modes_exist():
    assert {"economico", "equilibrado", "maximo"} <= set(MODES)


def test_economico_prefers_fast_small_model():
    assessments = [A("small-1b", 1.0), A("large-7b", 5.0)]
    benchmarks = {
        "small-1b": B(tps=30, ttft=0.2),
        "large-7b": B(tps=8, ttft=1.0),
    }
    best = choose_model(assessments, benchmarks, "economico", "chat")
    assert best.name == "small-1b"


def test_coder_bonus_for_code():
    assessments = [A("general-2b", 2.0), A("coder-2b", 2.0)]
    benchmarks = {
        "general-2b": B(tps=20, ttft=0.3),
        "coder-2b": B(tps=20, ttft=0.3),
    }
    best = choose_model(assessments, benchmarks, "equilibrado", "code")
    assert best.name == "coder-2b"


def test_too_large_is_never_chosen():
    assessments = [A("ok", 2.0, "GOOD"), A("huge", 20.0, "TOO_LARGE")]
    benchmarks = {"ok": B(10, 0.5), "huge": B(100, 0.1)}
    best = choose_model(assessments, benchmarks, "maximo", "analysis")
    assert best.name == "ok"
