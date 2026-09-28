
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RegressionStatus:
    model: str
    status: str   # OK | WARNING | REGRESSION | INSUFFICIENT
    delta_percent: float | None
    baseline_tps: float | None
    latest_tps: float | None
    message: str


def detect_regression(history, warning_percent: float = 10.0, regression_percent: float = 20.0):
    if len(history) < 3:
        return RegressionStatus(
            model=history[-1].model if history else "",
            status="INSUFFICIENT",
            delta_percent=None,
            baseline_tps=None,
            latest_tps=history[-1].tokens_per_second if history else None,
            message="São necessários pelo menos 3 benchmarks válidos.",
        )

    valid = [x for x in history if x.tokens_per_second and x.tokens_per_second > 0]
    if len(valid) < 3:
        return RegressionStatus(
            model=history[-1].model if history else "",
            status="INSUFFICIENT",
            delta_percent=None,
            baseline_tps=None,
            latest_tps=history[-1].tokens_per_second if history else None,
            message="Histórico sem dados suficientes de tokens/s.",
        )

    latest = valid[-1].tokens_per_second
    baseline_values = [x.tokens_per_second for x in valid[-6:-1]] or [x.tokens_per_second for x in valid[:-1]]
    baseline = sum(baseline_values) / len(baseline_values)

    delta = ((latest - baseline) / baseline) * 100.0

    if delta <= -regression_percent:
        status = "REGRESSION"
        msg = f"Desempenho caiu {abs(delta):.1f}% em relação à média recente."
    elif delta <= -warning_percent:
        status = "WARNING"
        msg = f"Desempenho caiu {abs(delta):.1f}% em relação à média recente."
    else:
        status = "OK"
        msg = f"Desempenho dentro da faixa esperada ({delta:+.1f}%)."

    return RegressionStatus(
        model=valid[-1].model,
        status=status,
        delta_percent=round(delta, 2),
        baseline_tps=round(baseline, 2),
        latest_tps=round(latest, 2),
        message=msg,
    )
