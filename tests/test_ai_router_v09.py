
from pathlib import Path
import tempfile

from app.ai.profiles import ProfileManager, AIProfile
from app.ai.task_router import TaskRoutingManager, TaskRoute
from app.ai.router import AIRouter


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
