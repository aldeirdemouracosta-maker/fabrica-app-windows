
from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import time


@dataclass
class BenchmarkResult:
    cpu_hash_mb_s: float
    memory_copy_mb_s: float
    duration_s: float

    def to_dict(self):
        return asdict(self)


class LightweightBenchmark:
    """
    Benchmark curto e offline.
    Mede apenas operações simples de CPU/memória; não substitui benchmark de inferência.
    """

    def run(self, seconds_target: float = 0.35) -> BenchmarkResult:
        started = time.perf_counter()

        # CPU/hash
        block = b"FabricaApp" * 8192  # ~80 KiB
        total = 0
        t0 = time.perf_counter()
        deadline = t0 + max(0.05, seconds_target / 2)
        h = hashlib.sha256()
        while time.perf_counter() < deadline:
            h.update(block)
            total += len(block)
        cpu_elapsed = max(1e-6, time.perf_counter() - t0)
        cpu_rate = total / (1024**2) / cpu_elapsed

        # memory copy
        src = bytearray(4 * 1024 * 1024)
        total2 = 0
        t1 = time.perf_counter()
        deadline2 = t1 + max(0.05, seconds_target / 2)
        while time.perf_counter() < deadline2:
            dst = src[:]
            total2 += len(dst)
        mem_elapsed = max(1e-6, time.perf_counter() - t1)
        mem_rate = total2 / (1024**2) / mem_elapsed

        return BenchmarkResult(
            cpu_hash_mb_s=round(cpu_rate, 1),
            memory_copy_mb_s=round(mem_rate, 1),
            duration_s=round(time.perf_counter() - started, 3),
        )
