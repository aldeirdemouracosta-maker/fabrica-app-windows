
from pathlib import Path
import tempfile
import zipfile
import json

from app.support.bundle import SupportBundleBuilder


def test_support_bundle_excludes_projects_and_secrets():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root/"release").mkdir()
        (root/"release/release.json").write_text('{"version":"x"}', encoding="utf-8")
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
            assert "release/release.json" in names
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
