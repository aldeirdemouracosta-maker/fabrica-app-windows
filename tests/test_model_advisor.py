
from app.hardware.model_advisor import ModelAdvisor, ModelCandidate


def gb(x):
    return int(x * 1024**3)


def test_small_model_excellent_on_8gb_vram():
    a = ModelAdvisor(ram_gb=16, vram_gb=8)
    result = a.assess(ModelCandidate("tiny", gb(1.0)))
    assert result.fit in {"EXCELLENT", "GOOD"}


def test_huge_model_too_large_for_16gb_ram():
    a = ModelAdvisor(ram_gb=16, vram_gb=8)
    result = a.assess(ModelCandidate("huge", gb(20)))
    assert result.fit == "TOO_LARGE"


def test_coder_preferred_for_code():
    a = ModelAdvisor(ram_gb=32, vram_gb=12)
    models = [
        ModelCandidate("general-2b", gb(2)),
        ModelCandidate("qwen-coder-2b", gb(2)),
    ]
    recs = {r.task: r for r in a.recommend_for_tasks(models)}
    assert recs["code"].model == "qwen-coder-2b"
    assert recs["fix"].model == "qwen-coder-2b"


def test_small_model_preferred_for_light():
    a = ModelAdvisor(ram_gb=32, vram_gb=12)
    models = [
        ModelCandidate("model-7b", gb(5)),
        ModelCandidate("mini-0.8b", gb(0.8)),
    ]
    recs = {r.task: r for r in a.recommend_for_tasks(models)}
    assert recs["light"].model == "mini-0.8b"
