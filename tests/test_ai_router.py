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
        assert p.base_url == "http://127.0.0.1:8080/v1"  # llama.cpp é o padrão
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
