
from pathlib import Path
import tempfile
import zipfile
import json

from app.support.bundle import SupportBundleBuilder


def test_support_bundle_excludes_projects_and_secrets():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root/"packaging/windows/release").mkdir(parents=True)
        (root/"packaging/windows/release/release.json").write_text('{"version":"x"}', encoding="utf-8")
        (root/"app/core").mkdir(parents=True)
        (root/"app/core/app_info.py").write_text('APP_VERSION="x"', encoding="utf-8")
        (root/"workspace/projetos/demo").mkdir(parents=True)
        (root/"workspace/projetos/demo/secret.py").write_text("TOPSECRET", encoding="utf-8")
        (root/"config").mkdir()
        (root/"config/profiles.json").write_text('{"api_key":"SECRET"}', encoding="utf-8")

        out = root/"support.zip"
        SupportBundleBuilder(root).build(out)

        with zipfile.ZipFile(out, "r") as z:
            names = set(z.namelist())
            assert "packaging/windows/release/release.json" in names
            assert "app/core/app_info.py" in names
            assert not any("workspace/" in n for n in names)
            assert "config/profiles.json" not in names


def test_support_bundle_has_system_summary():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root/"release").mkdir()
        (root/"app/core").mkdir(parents=True)
        out = root/"support.zip"
        SupportBundleBuilder(root).build(out)
        with zipfile.ZipFile(out, "r") as z:
            data = json.loads(z.read("system-summary.json"))
            assert data["platform"]
            assert data["python"]


def test_support_bundle_reads_config_and_logs_from_user_dirs(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    cfg = tmp_path / "cfg"
    logs = tmp_path / "logs"
    cfg.mkdir()
    logs.mkdir()
    (cfg / "inference_benchmarks.json").write_text("[]", encoding="utf-8")
    (cfg / "task_policies.json").write_text("{}", encoding="utf-8")
    (logs / "run_state.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "s.zip"
    SupportBundleBuilder(root, config_dir=cfg, logs_dir=logs).build(out)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
    assert "config/inference_benchmarks.json" in names
    assert "logs/run_state.json" in names
    assert "config/task_policies.json" not in names
