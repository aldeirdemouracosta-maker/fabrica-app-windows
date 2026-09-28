
from pathlib import Path
import tempfile
import sys
import threading
import time

from app.sandbox.runner import SandboxRunner, SandboxPolicy
from app.sandbox.status import detect_capabilities
from app.builders.release import ReleaseBuilder


def test_manual_cancel():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        runner = SandboxRunner(SandboxPolicy(timeout_s=20, copy_project=True))

        result_box = {}

        def work():
            result_box["result"] = runner.run(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                root
            )

        t = threading.Thread(target=work)
        t.start()
        time.sleep(0.5)
        runner.cancel()
        t.join(timeout=10)

        assert "result" in result_box
        assert result_box["result"].status == "CANCELLED"
        assert result_box["result"].cancelled is True


def test_capabilities_report_manual_cancel():
    caps = detect_capabilities()
    assert caps.manual_cancel is True
    if sys.platform.startswith("win"):
        assert caps.windows_job_object is True
        assert caps.memory_limit is True


def test_release_zip_and_manifest():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        proj = td / "proj"
        out = td / "out"
        proj.mkdir()
        (proj / "main.py").write_text("print('ok')\n", encoding="utf-8")
        (proj / ".fabrica").mkdir()
        (proj / ".fabrica" / "secret.txt").write_text("skip", encoding="utf-8")

        artifact = ReleaseBuilder(proj).build_portable_zip(out)
        assert Path(artifact.path).exists()
        assert artifact.sha256
        manifests = list(out.glob("*.manifest.json"))
        assert manifests
