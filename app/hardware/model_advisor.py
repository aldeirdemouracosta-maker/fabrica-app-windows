
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable


@dataclass
class ModelCandidate:
    name: str
    size_bytes: int | None
    provider: str = "ollama"


@dataclass
class ModelAssessment:
    name: str
    size_gb: float | None
    fit: str              # EXCELLENT | GOOD | TIGHT | TOO_LARGE | UNKNOWN
    estimated_ram_gb: float | None
    estimated_vram_gb: float | None
    reason: str

    def to_dict(self):
        return asdict(self)


@dataclass
class TaskRecommendation:
    task: str
    model: str | None
    reason: str
    confidence: str

    def to_dict(self):
        return asdict(self)


class ModelAdvisor:
    """
    Heurística local e explicável.

    Não tenta prever TPS exato. Usa tamanho do artefato, RAM e VRAM detectadas
    para evitar recomendar modelos evidentemente grandes demais.
    """

    TASKS = ("chat", "code", "analysis", "ui", "fix", "light")

    def __init__(self, ram_gb: float, vram_gb: float | None):
        self.ram_gb = max(0.0, float(ram_gb or 0))
        self.vram_gb = None if vram_gb is None else max(0.0, float(vram_gb))

    def assess(self, model: ModelCandidate) -> ModelAssessment:
        if not model.size_bytes:
            return ModelAssessment(
                model.name, None, "UNKNOWN", None, None,
                "O tamanho do modelo não foi informado pelo backend."
            )

        size_gb = model.size_bytes / (1024**3)

        # Folga para KV cache, runtime, tensores temporários e SO.
        estimated_ram = round(size_gb * 1.35 + 1.0, 2)
        estimated_vram = round(size_gb * 1.10 + 0.5, 2)

        usable_ram = max(0.0, self.ram_gb - 3.0)
        vram = self.vram_gb or 0.0

        if usable_ram and estimated_ram > usable_ram:
            fit = "TOO_LARGE"
            reason = (
                f"Estimativa de RAM {estimated_ram:.1f} GB excede a folga "
                f"aproximada disponível ({usable_ram:.1f} GB)."
            )
        elif self.vram_gb and estimated_vram <= vram * 0.80:
            fit = "EXCELLENT"
            reason = (
                f"Modelo cabe com boa folga na VRAM estimada "
                f"({estimated_vram:.1f}/{vram:.1f} GB)."
            )
        elif self.vram_gb and estimated_vram <= vram:
            fit = "GOOD"
            reason = (
                f"Modelo provavelmente cabe na VRAM, com folga menor "
                f"({estimated_vram:.1f}/{vram:.1f} GB)."
            )
        elif usable_ram and estimated_ram <= usable_ram * 0.75:
            fit = "GOOD"
            reason = "Modelo parece adequado para RAM do sistema, mesmo sem caber inteiro na VRAM."
        elif usable_ram and estimated_ram <= usable_ram:
            fit = "TIGHT"
            reason = "Modelo pode rodar, mas com pouca folga de memória."
        else:
            fit = "UNKNOWN"
            reason = "Não há dados suficientes para estimar adequação."

        return ModelAssessment(
            name=model.name,
            size_gb=round(size_gb, 2),
            fit=fit,
            estimated_ram_gb=estimated_ram,
            estimated_vram_gb=estimated_vram,
            reason=reason,
        )

    def recommend_for_tasks(self, models: Iterable[ModelCandidate]) -> list[TaskRecommendation]:
        models = list(models)
        assessments = {m.name: self.assess(m) for m in models}
        usable = [
            m for m in models
            if assessments[m.name].fit in {"EXCELLENT", "GOOD", "TIGHT", "UNKNOWN"}
        ]
        if not usable:
            return [
                TaskRecommendation(t, None, "Nenhum modelo local adequado encontrado.", "baixa")
                for t in self.TASKS
            ]

        def score(m: ModelCandidate, task: str):
            a = assessments[m.name]
            fit_score = {
                "EXCELLENT": 40,
                "GOOD": 30,
                "TIGHT": 10,
                "UNKNOWN": 5,
                "TOO_LARGE": -100,
            }.get(a.fit, 0)

            n = m.name.lower()
            s = fit_score

            # Preferências por nome/categoria, sempre secundárias à adequação de memória.
            if task in {"code", "fix"}:
                if any(k in n for k in ("coder", "code", "codestral", "starcoder", "deepseek-coder")):
                    s += 25
            if task == "light":
                if any(k in n for k in ("0.5b", "0.6b", "0.8b", "1b", "1.5b", "mini", "tiny")):
                    s += 25
                if a.size_gb is not None:
                    s += max(0, 12 - a.size_gb)
            if task in {"analysis", "ui"}:
                # Entre modelos que cabem, tamanho maior recebe pequena vantagem.
                if a.size_gb is not None:
                    s += min(18, a.size_gb * 2)
            if task == "chat":
                if a.size_gb is not None:
                    s += min(12, a.size_gb * 1.2)

            # Penaliza modelo apertado para tarefas longas.
            if a.fit == "TIGHT" and task in {"analysis", "ui"}:
                s -= 8

            return s

        out = []
        for task in self.TASKS:
            best = max(usable, key=lambda m: score(m, task))
            a = assessments[best.name]
            confidence = "alta" if a.fit in {"EXCELLENT", "GOOD"} else "média"
            out.append(TaskRecommendation(
                task=task,
                model=best.name,
                reason=f"{a.fit}: {a.reason}",
                confidence=confidence,
            ))
        return out
