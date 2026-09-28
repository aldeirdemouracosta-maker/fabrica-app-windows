
from pathlib import Path
import tempfile
import threading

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
