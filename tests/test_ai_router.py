
from pathlib import Path
import tempfile

from app.ai.profiles import ProfileManager
from app.ai.router import AIRouter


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
        assert p.name == "llama.cpp Local"            # servidor recomendado vem ativo
        assert p.base_url == "http://127.0.0.1:8080/v1"
        assert p.model == "auto"
        assert p.requires_key is False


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
            raise_for_status=lambda: None, json=lambda: {"data": [{"id": "Qwen2.5-Coder-7B-Q4_K_M.gguf"}]}))
        monkeypatch.setattr(module.requests, "post", lambda url, **kw: posts.append(kw["json"]) or SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {"content": "ok"}}]}))
        assert router.chat("oi") == "ok"
        assert router.chat("de novo") == "ok"
        assert [p["model"] for p in posts] == ["Qwen2.5-Coder-7B-Q4_K_M.gguf"] * 2
        assert gets == ["http://127.0.0.1:8080/v1/models"]   # consulta uma vez só


def test_schema_goes_to_server_and_falls_back_when_refused(monkeypatch):
    from types import SimpleNamespace
    import app.ai.router as module
    from app.ai.router import AIRouter
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        router = AIRouter(pm)
        monkeypatch.setattr(router, "_resolve_model", lambda p, m, h=None: "qwen")
        sent = []
        def post(url, json=None, **kw):
            sent.append(json)
            refused = "response_format" in json and len(sent) == 1 and refuse[0]
            return SimpleNamespace(status_code=400 if refused else 200, raise_for_status=lambda: None,
                                   json=lambda: {"choices": [{"message": {"content": '{"ok": 1}'}}]})
        monkeypatch.setattr(module.requests, "post", post)
        schema = {"type": "object", "properties": {"ok": {"type": "integer"}}}
        refuse = [False]
        assert router.chat("x", task="code", schema=schema) == '{"ok": 1}'
        assert sent[0]["response_format"]["json_schema"]["schema"] == schema
        sent.clear(); refuse[0] = True
        assert router.chat("x", task="code", schema=schema) == '{"ok": 1}'
        assert "response_format" in sent[0] and "response_format" not in sent[1]   # tentou de novo sem
