import os
import pytest

from app.core.paths import default_paths, migrate_legacy_config, AppPaths


@pytest.mark.skipif(os.name == "nt", reason="XDG é do Linux; no Windows vale LOCALAPPDATA")
def test_xdg_paths(tmp_path):
    env = {"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "d")}
    p = default_paths(env)
    assert p.config_dir == tmp_path / "d" / "fabrica-app" / "config"
    assert p.data_dir == tmp_path / "d" / "fabrica-app"
    assert p.logs_dir == tmp_path / "d" / "fabrica-app" / "logs"


@pytest.mark.skipif(os.name == "nt", reason="XDG é do Linux; no Windows vale LOCALAPPDATA")
def test_xdg_defaults_under_home(tmp_path):
    p = default_paths({"HOME": str(tmp_path)})
    assert p.config_dir == tmp_path / ".local" / "share" / "fabrica-app" / "config"
    assert p.workspace_dir == tmp_path / ".local" / "share" / "fabrica-app" / "workspace"


def test_portable_mode(tmp_path):
    p = default_paths({"HOME": "/nada", "FABRICA_HOME": str(tmp_path)})
    assert p.config_dir == tmp_path.resolve() / "config"
    assert p.logs_dir == tmp_path.resolve() / "logs"


def test_migration_copies_once_without_overwriting_or_deleting(tmp_path):
    legacy = tmp_path / "old"
    legacy.mkdir()
    (legacy / "ai_profiles.json").write_text("antigo", encoding="utf-8")
    (legacy / "session.json").write_text("antigo", encoding="utf-8")
    (legacy / "app.json").write_text("exemplo", encoding="utf-8")
    paths = AppPaths(tmp_path / "cfg", tmp_path / "data")
    paths.config_dir.mkdir()
    (paths.config_dir / "session.json").write_text("novo", encoding="utf-8")

    copied = migrate_legacy_config(legacy, paths)
    assert copied == ["ai_profiles.json"]
    assert (paths.config_dir / "session.json").read_text() == "novo"
    assert not (paths.config_dir / "app.json").exists()
    assert (legacy / "ai_profiles.json").exists()  # nada é apagado

    (legacy / "task_routes.json").write_text("x", encoding="utf-8")
    assert migrate_legacy_config(legacy, paths) == []  # só uma vez


@pytest.mark.skipif(os.name != "nt", reason="caminho específico do Windows")
def test_windows_paths_use_localappdata(tmp_path):
    p = default_paths({"HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path / "l")})
    assert p.config_dir == tmp_path / "l" / "FabricaApp" / "config"
