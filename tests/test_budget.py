
from pathlib import Path
import tempfile, time
from app.ai.budget import BudgetManager, BudgetConfig, SpendRecord

def test_cost_estimation():
    cost = BudgetManager.estimate_cost(1_000_000, 500_000, 2.0, 4.0)
    assert abs(cost - 4.0) < 1e-9

def test_budget_blocks_when_spent():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        b = BudgetManager(td/"c.json", td/"l.json")
        b.save_config(BudgetConfig(enabled=True, max_daily_usd=1.0))
        b.record(SpendRecord(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            profile_id="p", model="m", task="chat",
            estimated_cost_usd=1.1,
            input_tokens_est=1, output_tokens_est=1,
        ))
        try:
            b.ensure_allowed()
        except RuntimeError:
            pass
        else:
            raise AssertionError("Orçamento deveria bloquear")

def test_token_estimate_nonzero():
    assert BudgetManager.estimate_tokens("abc") >= 1
