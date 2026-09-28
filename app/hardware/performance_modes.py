
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PerformanceMode:
    id: str
    label: str
    description: str
    size_weight: float
    speed_weight: float
    quality_weight: float
    tight_penalty: float


MODES = {
    "economico": PerformanceMode(
        id="economico",
        label="Econômico",
        description="Prioriza baixo uso de RAM/VRAM e respostas rápidas.",
        size_weight=2.2,
        speed_weight=2.0,
        quality_weight=0.5,
        tight_penalty=20,
    ),
    "equilibrado": PerformanceMode(
        id="equilibrado",
        label="Equilibrado",
        description="Equilibra velocidade, memória e capacidade.",
        size_weight=1.0,
        speed_weight=1.5,
        quality_weight=1.2,
        tight_penalty=12,
    ),
    "maximo": PerformanceMode(
        id="maximo",
        label="Máximo",
        description="Prefere o modelo mais capaz que ainda caiba com segurança.",
        size_weight=0.3,
        speed_weight=0.7,
        quality_weight=2.2,
        tight_penalty=8,
    ),
}


def choose_model(assessments, benchmark_map, mode_id: str, task: str):
    mode = MODES.get(mode_id, MODES["equilibrado"])
    candidates = [a for a in assessments if a.fit != "TOO_LARGE"]
    if not candidates:
        return None

    def score(a):
        s = 0.0
        size = a.size_gb or 0.0

        fit_bonus = {
            "EXCELLENT": 40,
            "GOOD": 30,
            "TIGHT": 10,
            "UNKNOWN": 5,
        }.get(a.fit, 0)
        s += fit_bonus
        if a.fit == "TIGHT":
            s -= mode.tight_penalty

        bench = benchmark_map.get(a.name)
        if bench and bench.success and bench.tokens_per_second:
            s += bench.tokens_per_second * mode.speed_weight
        if bench and bench.success and bench.ttft_s is not None:
            s -= bench.ttft_s * 5 * mode.speed_weight

        # capacidade aproximada pelo tamanho, somente entre modelos que cabem
        s += size * mode.quality_weight
        s -= size * mode.size_weight

        n = a.name.lower()
        if task in {"code", "fix"} and any(k in n for k in ("coder", "code", "starcoder")):
            s += 25
        if task == "light" and any(k in n for k in ("0.5b", "0.6b", "0.8b", "1b", "mini", "tiny")):
            s += 22
        return s

    return max(candidates, key=score)
