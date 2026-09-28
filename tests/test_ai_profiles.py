
from pathlib import Path
import tempfile

from app.ai.profiles import ProfileManager, AIProfile


def test_default_profiles_created():
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        profiles = pm.list_profiles()
        assert len(profiles) >= 4
        assert any(p.provider == "ollama" for p in profiles)
        assert any(p.requires_key for p in profiles)


def test_switch_active_profile():
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        pm.ensure_defaults()
        profiles = pm.list_profiles()
        target = profiles[-1]
        pm.set_active(target.id)
        assert pm.get_active().id == target.id


def test_add_custom_profile():
    with tempfile.TemporaryDirectory() as td:
        pm = ProfileManager(Path(td) / "ai_profiles.json")
        p = AIProfile.create(
            "Servidor local",
            "openai_compatible",
            "http://localhost:9999/v1",
            "modelo-x",
            False
        )
        pm.upsert(p)
        got = [x for x in pm.list_profiles() if x.id == p.id]
        assert got
        assert got[0].model == "modelo-x"


def test_profile_json_does_not_contain_api_key_field():
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "ai_profiles.json"
        pm = ProfileManager(path)
        pm.ensure_defaults()
        raw = path.read_text(encoding="utf-8")
        assert "api_key" not in raw.lower()
        assert "secret" not in raw.lower()
