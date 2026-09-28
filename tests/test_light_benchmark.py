
from app.hardware.benchmark import LightweightBenchmark


def test_benchmark_runs_quickly():
    r = LightweightBenchmark().run(seconds_target=0.1)
    assert r.cpu_hash_mb_s > 0
    assert r.memory_copy_mb_s > 0
    assert r.duration_s < 2
