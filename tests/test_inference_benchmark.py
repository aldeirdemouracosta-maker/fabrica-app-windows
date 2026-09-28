
from pathlib import Path
import tempfile

from app.ai.inference_benchmark import (
    InferenceBenchmarkResult, BenchmarkCache
)


def test_cache_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        cache = BenchmarkCache(Path(td) / "bench.json")
        r = InferenceBenchmarkResult(
            provider="ollama",
            model="qwen:test",
            prompt="x",
            success=True,
            ttft_s=0.2,
            total_s=1.0,
            eval_count=20,
            eval_duration_ns=500_000_000,
            tokens_per_second=40.0,
            response_chars=100,
            timestamp="2026-01-01T00:00:00",
        )
        cache.append(r)
        got = cache.latest_for_model("ollama", "qwen:test")
        assert got is not None
        assert got.tokens_per_second == 40.0
        assert got.ttft_s == 0.2


def test_cache_missing_returns_none():
    with tempfile.TemporaryDirectory() as td:
        cache = BenchmarkCache(Path(td) / "bench.json")
        assert cache.latest_for_model("ollama", "missing") is None
