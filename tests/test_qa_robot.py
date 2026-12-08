"""Robô de QA: núcleo headless em projetos genéricos + ponta a ponta na janela (Qt offscreen)."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import time
from pathlib import Path

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from app.agent.proposal import FileChange
from app.agent.transaction import ChangeTransaction
from test_ui_actions import window  # noqa: F401  (fixture da janela, já isolada de rede/IA)
from validation.qa_robot import ScriptedAI, main as robot_main, proposal_json
from validation.sample_projects import write_project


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


def test_gui_end_to_end_on_generic_project(window, monkeypatch, tmp_path):  # noqa: F811
    root = write_project(tmp_path, "py_cli_ok")
    target = root / "main.py"
    original = target.read_text(encoding="utf-8")
    new = original + "\n# via GUI\n"

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(root))
    window.open_project()
    assert window.current_project == root.resolve()
    assert "Python" in window.current_stack

    window.agent.external_coordinator = None
    window.agent.ai = ScriptedAI(proposal_json("main.py", new))
    monkeypatch.setattr(window.ai, "health", lambda *a, **k: True)

    window.analyze_project()
    window.prompt.setText("corrija")
    window.fix_errors()
    assert window.pending_proposal is not None
    assert "+# via GUI" in window.diff_view.toPlainText()
    assert target.read_text(encoding="utf-8") == original  # DIFF não altera nada

    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    window.apply_pending_proposal()
    assert target.read_text(encoding="utf-8") == new
    window.rollback_last_transaction()
    assert target.read_text(encoding="utf-8") == original

    window.run_gates()
    assert _wait(lambda: window.gate_thread is None), "gates não terminaram"
    assert "PASS" in window.conclusion_details.text() or window.score.value() > 0
