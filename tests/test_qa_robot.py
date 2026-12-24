"""Robô de QA: núcleo headless em projetos genéricos + ponta a ponta na janela (Qt offscreen)."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time

import pytest
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from app.agent.proposal import FileChange, parse_proposal
from app.agent.transaction import ChangeTransaction
from app.core.paths import default_paths
from app.ui.main_window import MainWindow

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging" / "windows" / "validation"))
from qa_robot import main as robot_main, proposal_json  # noqa: E402
from sample_projects import write_project  # noqa: E402


@pytest.fixture
def window(monkeypatch, tmp_path):
    """Janela real em Qt offscreen, isolada: dados em tmp, sem diálogos, sem rede, sem IA."""
    app = QApplication.instance() or QApplication([])
    paths = default_paths({"HOME": str(tmp_path / "home"), "FABRICA_HOME": str(tmp_path / "fabrica")})
    monkeypatch.setattr(MainWindow, "_show_onboarding_if_needed", lambda s: None)
    monkeypatch.setattr(MainWindow, "_warn_previous_unclean_exit", lambda s: None)
    monkeypatch.setattr(MainWindow, "_restore_previous_session", lambda s: None)
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, lambda *a, **k: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QDialog, "exec", lambda s: QDialog.Rejected)
    win = MainWindow(paths=paths)
    win.timer.stop()
    yield win
    win.close()
    win.deleteLater()
    app.processEvents()


def test_robot_core_on_generic_projects(tmp_path):
    out = tmp_path / "report.json"
    code = robot_main(["--projects", "py_cli_ok,py_syntax_error,py_failing_test,node_app,unicode_names,empty_project",
                       "--out", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    bad = [r for r in data["results"] if r["status"] in {"FAIL", "ERROR"}]
    assert code == 0 and not bad, bad


def test_two_applies_in_same_second_keep_independent_backups(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("original", encoding="utf-8")
    tx = ChangeTransaction(tmp_path)
    t1 = tx.apply([FileChange("a.txt", "v1")])
    t2 = tx.apply([FileChange("a.txt", "v2")])
    assert t1 != t2
    tx.rollback(t2)
    assert f.read_text(encoding="utf-8") == "v1"
    tx.rollback(t1)
    assert f.read_text(encoding="utf-8") == "original"


def _wait(cond, seconds=90):
    end = time.time() + seconds
    while time.time() < end and not cond():
        QApplication.processEvents()
        time.sleep(0.02)
    return cond()


def test_gui_end_to_end_on_generic_project(window, monkeypatch, tmp_path):
    root = write_project(tmp_path, "py_cli_ok")
    target = root / "main.py"
    original = target.read_text(encoding="utf-8")
    new = original + "\n# via GUI\n"

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(root))
    window.open_project()
    assert window.current_project == root.resolve()
    assert "Python" in window.current_stack

    # A proposta chega pelo agente; aqui a injetamos já parseada e testamos o ciclo de aplicação da janela.
    window.pending_proposal = parse_proposal(proposal_json("main.py", new))
    assert target.read_text(encoding="utf-8") == original  # proposta pendente não altera nada

    window.apply_pending_proposal()
    assert target.read_text(encoding="utf-8") == new
    assert window.pending_proposal is None and window.last_transaction_id

    window.rollback_last_transaction()
    assert target.read_text(encoding="utf-8") == original
    assert window.last_transaction_id is None

    window.run_gates()
    assert _wait(lambda: window.gate_thread is None), "gates não terminaram"
    assert window.score.value() > 0 or "/ 100" in window.score.format()
