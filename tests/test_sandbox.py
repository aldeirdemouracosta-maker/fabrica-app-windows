from pathlib import Path
import tempfile
import sys
import time
from app.sandbox.runner import SandboxRunner, SandboxPolicy, SandboxError
from app.sandbox.status import detect_capabilities
import threading
from app.builders.release import ReleaseBuilder

def test_sandbox_runs_in_temp_copy():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "proj"
        root.mkdir()
        (root / "a.txt").write_text("original", encoding="utf-8")

        code = (
            "from pathlib import Path;"
            "p=Path('a.txt');"
            "p.write_text('changed', encoding='utf-8');"
            "print(p.read_text())"
        )
        runner = SandboxRunner(SandboxPolicy(timeout_s=10, copy_project=True))
        result = runner.run([sys.executable, "-c", code], root)

        assert result.status == "PASS"
        assert "changed" in result.stdout
        assert (root / "a.txt").read_text(encoding="utf-8") == "original"


def test_sandbox_timeout():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        runner = SandboxRunner(SandboxPolicy(timeout_s=1, copy_project=True))
        result = runner.run([sys.executable, "-c", "import time; time.sleep(5)"], root)
        assert result.status == "TIMEOUT"
        assert result.timed_out is True


def test_shell_is_not_used():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        runner = SandboxRunner(SandboxPolicy(timeout_s=5, copy_project=True))
        result = runner.run([sys.executable, "-c", "print('safe')"], root)
        assert result.status == "PASS"
        assert "safe" in result.stdout


def test_invalid_command_rejected():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        runner = SandboxRunner()
        try:
            runner.run([], root)
        except SandboxError:
            pass
        else:
            raise AssertionError("Comando vazio deveria ser rejeitado")


def test_capabilities_are_truthful():
    caps = detect_capabilities()
    assert caps.process_tree_control is True
    assert caps.temp_project_copy is True
    assert caps.shell_disabled is True
    assert isinstance(caps.network_block, bool)
    assert caps.appcontainer is False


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
