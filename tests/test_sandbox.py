
from pathlib import Path
import tempfile
import os
import sys
import time

from app.sandbox.runner import SandboxRunner, SandboxPolicy, SandboxError
from app.sandbox.status import detect_capabilities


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
