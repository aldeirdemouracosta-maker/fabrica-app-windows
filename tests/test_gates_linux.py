import os
import sys
from pathlib import Path

import pytest

from app.gates.runner import GateRunner
from app.sandbox.network import network_isolation_prefix
from app.sandbox.runner import SandboxPolicy, SandboxRunner


def test_python_for_prefers_project_venv(tmp_path):
    venv_python = tmp_path / ".venv" / "bin" / "python"
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("")
    assert GateRunner.python_for(tmp_path) == str(venv_python.absolute())


def test_python_for_without_venv_uses_running_python(tmp_path):
    assert GateRunner.python_for(tmp_path) == sys.executable


def test_python_for_frozen_app_never_uses_app_executable(tmp_path, monkeypatch):
    import app.gates.runner as runner_mod
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(runner_mod.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert GateRunner.python_for(tmp_path) == "/usr/bin/python3"


def test_missing_tool_is_skip_not_fail(tmp_path, monkeypatch):
    runner = GateRunner(timeout_s=10)
    monkeypatch.setattr(runner, "_command_for", lambda root, gate: ["ferramenta-inexistente-xyz"])
    result = runner.run_gate(tmp_path, "cargo_check")
    assert result.status == "SKIP"
    assert "não encontrada" in result.output


def test_pytest_missing_in_project_python_is_skip(tmp_path, monkeypatch):
    runner = GateRunner(timeout_s=20)
    (tmp_path / "tests").mkdir()
    fake = tmp_path / "py.sh"
    fake.write_text("#!/bin/sh\necho 'No module named pytest' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setattr(GateRunner, "python_for", staticmethod(lambda root: str(fake)))
    if os.name == "nt":
        pytest.skip("script de shell")
    assert runner.run_gate(tmp_path, "pytest").status == "SKIP"


@pytest.mark.skipif(network_isolation_prefix() is None, reason="sem bwrap/unshare funcional")
def test_gate_process_has_no_network(tmp_path):
    code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('1.1.1.1', 53), timeout=2)\n"
        "    print('REDE-ABERTA')\n"
        "except OSError:\n"
        "    print('SEM-REDE')\n"
        "s = socket.socket(); s.bind(('127.0.0.1', 0)); print('LOOPBACK-OK')\n"
    )
    sb = SandboxRunner(SandboxPolicy(timeout_s=20, network_policy="block"))
    result = sb.run([sys.executable, "-c", code], tmp_path)
    assert result.network_enforced is True
    assert "SEM-REDE" in result.stdout
    assert "LOOPBACK-OK" in result.stdout
