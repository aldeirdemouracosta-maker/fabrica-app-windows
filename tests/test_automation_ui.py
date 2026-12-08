"""Automação na janela com uma IA simulada (nunca chama rede nem altera projetos reais)."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time

from PySide6.QtWidgets import QApplication, QDialog

from tests.test_ui_actions import window, make_project, wait_ai  # noqa: F401  (fixture e utilitários)

STEPS_MEDIA = [
    {"thought": "ler", "action": "read_file", "path": "main.py"},
    {"thought": "acrescentar", "action": "edit_file", "path": "main.py", "old": "",
     "new": "def media(lista):\n    return sum(lista) / len(lista) if lista else 0\n"},
    {"thought": "testar", "action": "run_gates"},
    {"thought": "pronto", "action": "finish", "summary": "media adicionada"},
]


def fake_ai(window, monkeypatch, steps=None, analysis="Análise: projeto pequeno.", agents_md="# AGENTS.md\nregras\n"):
    queue = [json.dumps(s) for s in (steps or STEPS_MEDIA)]
    calls = []

    def chat(prompt, task="chat", schema=None):
        calls.append((task, schema is not None))
        if task == "code":
            return queue.pop(0) if len(queue) > 1 else queue[0]
        if "Escreva o arquivo AGENTS.md" in prompt:
            return agents_md
        return analysis

    monkeypatch.setattr(window.ai, "health", lambda task="chat": True)
    monkeypatch.setattr(window.external_ai, "chat", chat)
    monkeypatch.setattr(window.ai_router, "chat_confirmed_external", chat)
    window.automation.ask_before_start = False
    window.automation.on_open_analyze = window.automation.on_open_init = False
    return calls


def wait_gates(window, timeout_s=20):
    deadline = time.monotonic() + timeout_s
    while window.gate_thread is not None and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()


def wait_all(window):
    for _ in range(3):
        wait_ai(window, 30)
        wait_gates(window)


def test_objective_in_chat_runs_full_cycle_and_applies_automatically(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    calls = fake_ai(window, monkeypatch)
    window.prompt.setText("adicione uma função media(lista) em main.py")
    window.send_prompt()
    wait_all(window)
    assert "def media" in (project / "main.py").read_text()          # aplicado sem clicar
    assert window.last_transaction_id and window.pending_proposal is None
    assert "Aplicado automaticamente" in window.chat.toPlainText()
    assert "Passo 3: edit_file" in window.agent_log.toPlainText()     # passo 1: testes iniciais
    assert all(schema for task, schema in calls if task == "code")   # JSON garantido
    assert "testes depois de aplicar" in window.chat.toPlainText()
    window.rollback_last_transaction = lambda: None


def test_suggest_level_leaves_diff_for_approval(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    fake_ai(window, monkeypatch)
    window.automation.level = "sugerir"
    window.run_objective("adicione media", ask=False)
    wait_all(window)
    assert "def media" not in (project / "main.py").read_text()
    assert window.pending_proposal is not None and "+def media" in window.diff_view.toPlainText()


def test_options_window_before_start_can_cancel(window, monkeypatch, tmp_path):
    make_project(window, tmp_path)
    fake_ai(window, monkeypatch)
    window.automation.ask_before_start = True
    shown = []
    monkeypatch.setattr(QDialog, "exec", lambda self: shown.append(type(self).__name__) or QDialog.Rejected)
    assert window.run_objective("adicione media") is None
    assert shown == ["AutomationOptionsDialog"] and window._ai_task is None


def test_chat_requests_become_actions(window, monkeypatch, tmp_path):
    make_project(window, tmp_path)
    fake_ai(window, monkeypatch)
    done = []
    monkeypatch.setattr(window, "run_gates", lambda: done.append("gates"))
    monkeypatch.setattr(window, "rollback_last_transaction", lambda: done.append("undo"))
    for text in ("roda os testes", "desfaz"):
        window.prompt.setText(text)
        window.send_prompt()
    window.prompt.setText("o que é este projeto?")
    window.send_prompt()
    wait_ai(window)
    assert done == ["gates", "undo"]
    assert "Análise: projeto pequeno." in window.chat.toPlainText()   # pergunta foi para o chat


def test_project_open_analyzes_and_creates_agents_md(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    fake_ai(window, monkeypatch)
    window.automation.on_open_analyze = window.automation.on_open_init = True
    window._automation_project = None
    window.automation_project_opened()
    wait_all(window)
    assert "análise automática" in window.chat.toPlainText()
    assert (project / "AGENTS.md").read_text() == "# AGENTS.md\nregras\n"
    window.automation_project_opened()                  # mesmo projeto: não repete
    assert window._ai_task is None


def test_save_runs_tests_and_autofixes_when_broken(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    (project / "tests").mkdir()
    (project / "tests" / "test_main.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parents[1]))\n"
        "import main\n\ndef test_x():\n    assert main.x == 2\n")
    window._load_project_info(window.workspace.inspect_project(project))
    fake_ai(window, monkeypatch, steps=[
        {"thought": "", "action": "read_file", "path": "main.py"},
        {"thought": "", "action": "edit_file", "path": "main.py", "old": "x=1", "new": "x=2"},
        {"thought": "", "action": "run_gates"},
        {"thought": "", "action": "finish", "summary": "x corrigido"}])
    started = []
    original = window.run_objective
    monkeypatch.setattr(window, "run_objective", lambda *a, **k: started.append(k) or original(*a, **k))
    window.automation_file_saved(project / "main.py")
    window._save_timer.stop()
    window._tests_after_save()                          # sem esperar o atraso de 1,5 s
    wait_all(window)
    assert started and started[0]["green"] is True
    assert (project / "main.py").read_text() == "x=2\n"
    assert "Corrigindo" in window.chat.toPlainText()


def test_task_queue_runs_in_sequence_and_writes_report(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    fake_ai(window, monkeypatch, steps=[{"thought": "", "action": "finish", "summary": "nada a fazer"}])
    window.start_task_queue(["primeira tarefa de teste", "segunda tarefa de teste"])
    deadline = time.monotonic() + 60       # a fila emenda uma tarefa na outra: espera a fila toda
    while (window._queue is not None or window._ai_task is not None) and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    wait_gates(window)
    reports = list((project / ".fabrica" / "relatorios").glob("*.md"))
    assert len(reports) == 1 and "segunda tarefa de teste" in reports[0].read_text()
    assert "fila concluída" in window.chat.toPlainText()


def test_cancel_during_queue_finishes_with_report(window, monkeypatch, tmp_path):
    project = make_project(window, tmp_path)
    fake_ai(window, monkeypatch)
    window.start_task_queue(["adicione media", "outra tarefa"])
    assert window._ai_task is not None
    window.cancel_ai()
    wait_all(window)
    assert window._queue is None and window._ai_task is None
    report = next((project / ".fabrica" / "relatorios").glob("*.md")).read_text()
    assert "cancelado" in report and "outra tarefa" in report
