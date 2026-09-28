"""Registro de gasto com a API (tokens reais informados pelo provedor) e limite diário."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fabrica.core.config import data_dir


class BudgetExceeded(RuntimeError):
    pass


class UsageLedger:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "gastos.json"

    def _load(self) -> list[dict]:
        try:
            items = json.loads(self.path.read_text(encoding="utf-8"))
            return items if isinstance(items, list) else []
        except (OSError, ValueError):
            return []

    def record(self, model: str, input_tokens: int, output_tokens: int, cost_usd: float):
        items = self._load()
        items.append({
            "data": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "modelo": model,
            "tokens_entrada": input_tokens,
            "tokens_saida": output_tokens,
            "custo_usd": round(cost_usd, 6),
        })
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(items[-5000:], ensure_ascii=False, indent=1), encoding="utf-8")

    def spent_today(self) -> float:
        today = time.strftime("%Y-%m-%d")
        return sum(i.get("custo_usd", 0.0) for i in self._load() if i.get("data", "").startswith(today))

    def ensure_within(self, daily_limit_usd: float):
        if daily_limit_usd and daily_limit_usd > 0:
            spent = self.spent_today()
            if spent >= daily_limit_usd:
                raise BudgetExceeded(
                    f"Limite diário atingido: US$ {spent:.2f} de US$ {daily_limit_usd:.2f}. "
                    "Ajuste em Configurações."
                )
