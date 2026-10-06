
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
        assert p.provider == "openai_compatible"
        assert p.base_url == "http://127.0.0.1:8080/v1"  # llama.cpp é o padrão
        assert p.requires_key is False
