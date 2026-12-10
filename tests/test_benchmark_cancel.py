
from pathlib import Path
import tempfile

from app.ai.inference_benchmark import InferenceBenchmarkResult, BenchmarkCache


def test_cancelled_result_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        cache = BenchmarkCache(Path(td) / "b.json")
        r = InferenceBenchmarkResult(
            provider="ollama",
            model="x",
            prompt="p",
            success=False,
            ttft_s=None,
            total_s=0.1,
            eval_count=None,
            eval_duration_ns=None,
            tokens_per_second=None,
            response_chars=0,
            error="Benchmark cancelado.",
            timestamp="2026-01-01T00:00:00",
            cancelled=True,
        )
        cache.append(r)
        all_items = cache.load_all()
        assert len(all_items) == 1
        assert all_items[0].cancelled is True


def test_llamacpp_timings_are_used(monkeypatch):
    import app.ai.inference_benchmark as bench
    from types import SimpleNamespace

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": "três frases"}}],
                "usage": {"completion_tokens": 40},
                "timings": {"predicted_per_second": 21.5, "prompt_ms": 350.0,
                            "predicted_ms": 1860.0, "predicted_n": 40},
            }

    monkeypatch.setattr(bench.requests, "post", lambda *a, **k: Resp())
    profile = SimpleNamespace(provider="openai_compatible", base_url="http://x/v1")
    r = bench.InferenceBenchmark().run(profile, "m")
    assert r.success
    assert r.tokens_per_second == 21.5
    assert r.ttft_s == 0.35
    assert r.eval_count == 40
