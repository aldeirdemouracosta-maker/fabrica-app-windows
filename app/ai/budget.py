
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
import json
import time

@dataclass
class BudgetConfig:
    enabled: bool = False
    max_daily_usd: float = 0.0

@dataclass
class SpendRecord:
    timestamp: str
    profile_id: str
    model: str
    task: str
    estimated_cost_usd: float
    input_tokens_est: int
    output_tokens_est: int

class BudgetManager:
    def __init__(self, config_path: Path, ledger_path: Path):
        self.config_path = Path(config_path)
        self.ledger_path = Path(ledger_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)

    def load_config(self) -> BudgetConfig:
        if not self.config_path.exists():
            return BudgetConfig()
        try:
            return BudgetConfig(**json.loads(self.config_path.read_text(encoding="utf-8")))
        except Exception:
            return BudgetConfig()

    def save_config(self, cfg: BudgetConfig):
        self.config_path.write_text(
            json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _load_ledger(self):
        if not self.ledger_path.exists():
            return []
        try:
            raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def record(self, rec: SpendRecord):
        items = self._load_ledger()
        items.append(asdict(rec))
        self.ledger_path.write_text(
            json.dumps(items[-2000:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def spent_today(self) -> float:
        today = time.strftime("%Y-%m-%d")
        return round(sum(
            float(x.get("estimated_cost_usd", 0.0))
            for x in self._load_ledger()
            if str(x.get("timestamp", "")).startswith(today)
        ), 8)

    def ensure_allowed(self):
        cfg = self.load_config()
        if not cfg.enabled or cfg.max_daily_usd <= 0:
            return
        spent = self.spent_today()
        if spent >= cfg.max_daily_usd:
            raise RuntimeError(
                f"Orçamento diário de API atingido: US$ {spent:.4f} / US$ {cfg.max_daily_usd:.4f}"
            )

    @staticmethod
    def estimate_tokens(text: str) -> int:
        # Heurística transparente; não substitui tokenizer do provedor.
        return max(1, round(len(text) / 4))

    @staticmethod
    def estimate_cost(input_tokens: int, output_tokens: int,
                      input_per_million: float, output_per_million: float) -> float:
        return (
            (input_tokens / 1_000_000) * max(0.0, input_per_million)
            + (output_tokens / 1_000_000) * max(0.0, output_per_million)
        )
