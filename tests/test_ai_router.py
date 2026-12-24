from pathlib import Path
import tempfile
from app.ai.profiles import ProfileManager
from app.ai.router import AIRouter
from app.ai.task_router import TaskRoutingManager, TaskRoute

def test_router_exposes_active_profile():
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        router = AIRouter(pm)
        assert router.active_profile().name


def test_local_default_does_not_require_key():
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        p = pm.get_active()
        assert p.provider == "openai_compatible"
        assert p.name.startswith("llama.cpp")            # servidor recomendado vem ativo
        assert p.base_url == "http://127.0.0.1:8080/v1"
        assert p.model == "auto"
        assert p.requires_key is False


def test_resolved_target_uses_task_route():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        pm = ProfileManager(td / "profiles.json")
        pm.ensure_defaults()
        profiles = pm.list_profiles()
        target = profiles[1]

        rm = TaskRoutingManager(td / "routes.json")
        rm.set(TaskRoute(task="code", profile_id=target.id, model="coder-x"))

        router = AIRouter(pm, rm)
        p, model = router.resolved_target("code")
        assert p.id == target.id
        assert model == "coder-x"


def test_resolved_target_falls_back_to_active():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        pm = ProfileManager(td / "profiles.json")
        pm.ensure_defaults()
        rm = TaskRoutingManager(td / "routes.json")

        router = AIRouter(pm, rm)
        active = pm.get_active()
        p, model = router.resolved_target("chat")
        assert p.id == active.id
        assert model == active.model


def test_auto_model_uses_model_loaded_on_server(monkeypatch):
    from types import SimpleNamespace
    import app.ai.router as module
    from app.ai.router import AIRouter
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        router = AIRouter(pm)
        gets, posts = [], []
        monkeypatch.setattr(module.requests, "get", lambda url, **kw: gets.append(url) or SimpleNamespace(
            ok=True, raise_for_status=lambda: None, json=lambda: {"data": [{"id": "Qwen2.5-Coder-7B-Q4_K_M.gguf"}]}))
        monkeypatch.setattr(module.requests, "post", lambda url, **kw: posts.append(kw["json"]) or SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {"content": "ok"}}]}))
        assert router.chat("oi") == "ok"
        assert router.chat("de novo") == "ok"
        assert [p["model"] for p in posts] == ["Qwen2.5-Coder-7B-Q4_K_M.gguf"] * 2
        assert [g for g in gets if g.endswith("/models")] == ["http://127.0.0.1:8080/v1/models"]   # consulta uma vez só
