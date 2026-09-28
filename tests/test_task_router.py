
from pathlib import Path
import tempfile

from app.ai.task_router import TaskRoutingManager, TaskRoute, TASKS


def test_default_routes_exist():
    with tempfile.TemporaryDirectory() as td:
        rm = TaskRoutingManager(Path(td) / "routes.json")
        routes = rm.list_routes()
        assert {r.task for r in routes} == set(TASKS)


def test_set_and_get_route():
    with tempfile.TemporaryDirectory() as td:
        rm = TaskRoutingManager(Path(td) / "routes.json")
        rm.set(TaskRoute(task="code", profile_id="abc", model="coder-model"))
        route = rm.get("code")
        assert route.profile_id == "abc"
        assert route.model == "coder-model"


def test_clear_route():
    with tempfile.TemporaryDirectory() as td:
        rm = TaskRoutingManager(Path(td) / "routes.json")
        rm.set(TaskRoute(task="fix", profile_id="abc", model="m"))
        rm.clear("fix")
        route = rm.get("fix")
        assert route.profile_id is None
        assert route.model is None
