import pytest

import app.ai.router as router_mod
from app.ai.budget import BudgetConfig, BudgetManager, SpendRecord
from app.ai.profiles import AIProfile, ProfileManager
from app.ai.router import AIRouter
from app.ai.task_policy import TaskPolicyManager


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}
        self.ok = status == 200

    def json(self):
        return self._body

    def raise_for_status(self):
        assert self.status_code == 200

    def close(self):
        pass


OK = {"choices": [{"message": {"content": "oi"}}], "usage": {"prompt_tokens": 1234, "completion_tokens": 56}}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Nenhum teste daqui pode tocar a rede (o roteador sonda /props do servidor)."""
    monkeypatch.setattr(router_mod.requests, "get", lambda *a, **k: Resp(404))
    monkeypatch.setattr(router_mod.requests, "post", lambda *a, **k: pytest.fail("POST sem simulação"))


def make(tmp_path, url):
    pm = ProfileManager(tmp_path / "p.json")
    profile = AIProfile.create("x", "openai_compatible", url, "m")
    pm.upsert(profile)
    pm.set_active(profile.id)
    budget = BudgetManager(tmp_path / "b.json", tmp_path / "l.json")
    router = AIRouter(pm, None, TaskPolicyManager(tmp_path / "pol.json"), budget_manager=budget)
    return router, budget


def test_economy_mode_caps_only_external_requests(tmp_path, monkeypatch):
    router, budget = make(tmp_path, "https://api.example.com/v1")
    ctx, out = router.context_budget("code")
    assert ctx - out == 6000 and out == 4096
    budget.save_config(BudgetConfig(economy_external=False))
    assert router.context_budget("code") == (16384, 4096)

    local, _ = make(tmp_path / "local", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(local, "server_context_tokens", lambda p: None)
    assert local.context_budget("code") == (16384, 4096)


def test_records_real_usage_and_blocks_at_daily_token_limit(tmp_path, monkeypatch):
    router, budget = make(tmp_path, "https://api.example.com/v1")
    monkeypatch.setattr(router_mod.requests, "post", lambda *a, **k: Resp(body=OK))
    router.chat("oi")
    assert budget.tokens_today() == (1234, 56)
    budget.save_config(BudgetConfig(max_daily_tokens=1000))
    with pytest.raises(RuntimeError, match="Limite diário de tokens"):
        router.chat("oi")


def test_rate_limit_waits_and_retries(tmp_path, monkeypatch):
    router, _ = make(tmp_path, "https://api.example.com/v1")
    replies = [Resp(429, headers={"Retry-After": "2"}), Resp(body=OK)]
    waits = []
    monkeypatch.setattr(router_mod.requests, "post", lambda *a, **k: replies.pop(0))
    monkeypatch.setattr(router_mod.time, "sleep", waits.append)
    assert router.chat("oi") == "oi" and waits == [2.0]


def test_exhausted_quota_fails_without_waiting(tmp_path, monkeypatch):
    router, _ = make(tmp_path, "https://api.example.com/v1")
    monkeypatch.setattr(router_mod.requests, "post",
                        lambda *a, **k: Resp(429, headers={"Retry-After": "3600"}))
    monkeypatch.setattr(router_mod.time, "sleep", lambda s: pytest.fail("não deve esperar"))
    with pytest.raises(RuntimeError, match="429"):
        router.chat("oi")
