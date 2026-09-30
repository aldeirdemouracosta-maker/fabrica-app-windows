"""Fila de tarefas, salvar/retomar após reiniciar, pendências, segurança e peças na janela."""

import pytest

pytest.importorskip("PySide6")

from fabrica.agent.agent import Agent
from fabrica.core.config import SettingsStore
from fabrica.core.forges import Repo
from fabrica.core.secrets import SecretStore
from fabrica.core.state import load_state
from fabrica.providers.base import ToolCall, Turn
from tests.test_agent import ScriptedProvider
from tests.test_ui import MemoryKeyring, app, wait_until  # noqa: F401  (fixture)


class SavingProvider(ScriptedProvider):
    """Provedor falso com conversa exportável, como os reais."""

    def __init__(self, turns):
        super().__init__(turns)
        self.messages = []

    def add_user(self, text):
        super().add_user(text)
        self.messages.append({"role": "user", "content": text})


def _window(tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.ui.main_window import MainWindow
    return MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))


def test_queue_runs_in_order_and_state_survives_restart(app, tmp_path, monkeypatch):
    project = tmp_path / "projeto"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
    provider = SavingProvider([
        Turn(tool_calls=[ToolCall("1", "write_file", {"path": "a.txt", "content": "A"})], stop="tool_use"),
        Turn(text="Fiz a.", stop="end"),
        Turn(tool_calls=[ToolCall("2", "write_file", {"path": "b.txt", "content": "B"})], stop="tool_use"),
        Turn(text="Fiz b.", stop="end"),
    ])
    window.agent = Agent(provider, project)
    window.add_to_queue(["crie a.txt", "crie b.txt", "crie c.txt"])
    window.queue[2].status = "falhou"   # não deve rodar: só pendentes rodam
    window.process_queue()
    wait_until(app, lambda: not window.queue_running and window.thread is None)

    assert (project / "a.txt").exists() and (project / "b.txt").exists()
    assert [t.status for t in window.queue] == ["concluida", "concluida", "falhou"]
    assert [text for role, text in provider.history if role == "user"] == ["crie a.txt", "crie b.txt"]
    state = load_state(project)
    assert [t.status for t in state.queue] == ["concluida", "concluida", "falhou"]
    assert state.messages[-1]["content"] == "crie b.txt"
    assert "Fiz b." in state.chat_html
    window.close()

    # "desligou o PC": nova janela, mesmo projeto → tudo volta
    again = _window(tmp_path, monkeypatch)
    assert again.project == project.resolve()
    assert "Fiz b." in again.chat.toPlainText()
    assert "Projeto retomado do estado salvo" in again.chat.toPlainText()
    assert [t.status for t in again.queue] == ["concluida", "concluida", "falhou"]
    assert again._resume_messages and again._resume_messages[-1]["content"] == "crie b.txt"

    # Retomar sem pendentes: a conversa salva volta ao agente novo
    resumed = SavingProvider([Turn(text="Continuando.", stop="end")])
    monkeypatch.setattr(again, "_make_agent", lambda: Agent(resumed, project))
    again.resume_project()
    wait_until(app, lambda: again.thread is None)
    sent = [m["content"] for m in resumed.messages]
    assert sent[:2] == ["crie a.txt", "crie b.txt"] and sent[-1].startswith("Retome o trabalho")
    again.close()


def test_interrupted_task_goes_back_to_queue(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.add_to_queue(["tarefa longa"])
    window.queue[0].status = "executando"      # o PC desligou no meio
    window.save_project_state(quiet=True)
    window.close()
    again = _window(tmp_path, monkeypatch)
    assert [t.status for t in again.queue] == ["pendente"]
    assert again.queue_run_btn.isEnabled()
    again.close()


def test_read_only_suggestions_do_not_write(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
    provider = ScriptedProvider([
        Turn(tool_calls=[ToolCall("1", "write_file", {"path": "x.txt", "content": "x"})], stop="tool_use"),
        Turn(text="Sugestões: ...", stop="end"),
    ])
    window.agent = Agent(provider, project)
    window.quick_action("Sugestões")
    wait_until(app, lambda: window.thread is None)
    assert not (project / "x.txt").exists()
    assert "somente análise" in window.chat.toPlainText()
    window.close()


def test_pending_and_security_pages(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    (project / "index.html").write_text('<script src="support.js"></script>\n', encoding="utf-8")
    (project / "app.py").write_text("resultado = eval(texto)  # TODO: remover eval\n", encoding="utf-8")
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.go("pendencias")
    wait_until(app, lambda: window.pending_items)
    kinds = {p.kind for p in window.pending_items}
    assert {"Arquivo ausente", "TODO"} <= kinds
    assert "Pendências (" in window.nav_buttons["pendencias"].text()

    window.pending_table.selectRow(0)
    window._queue_pending(False)
    assert len(window.queue) == 1 and "support.js" in window.queue[0].text

    from fabrica.core import deps
    monkeypatch.setattr(deps, "analyze", lambda root, progress=None, session=None: ([], None))
    window.go("analise")
    window.run_security()
    wait_until(app, lambda: window.security_findings)
    assert window.sec_table.rowCount() >= 1
    assert window.sec_table.item(0, 0).text() == "ALTA"
    window.bg.wait_all(3000)
    window.close()


def test_piece_search_and_download_without_build(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    from fabrica.core import forges
    calls = []

    def fake_search(forge, query, limit=8, session=None, self_hosted_url=None):
        calls.append(forge.name)
        if forge.name == "GitLab":
            raise ConnectionError("offline")
        return [Repo(forge.name, f"{forge.name}/peca", "https://example.org", "desc", 5)] if forge.search else []

    monkeypatch.setattr(forges, "search", fake_search)
    window.profile_combo.setCurrentIndex(window.profile_combo.findData("Global / Enterprise"))
    window.piece_query.setText("login")
    window.search_pieces()
    wait_until(app, lambda: window.piece_btn.isEnabled())
    assert calls == ["GitHub", "GitLab"]
    assert [r.forge for r in window.repos_found] == ["GitHub"]
    assert "GitLab: ConnectionError" in window.profile_why.text()
    assert "bitbucket" in window.profile_why.text().lower()

    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.No)
    window.download_app()
    assert asked and "Ainda não há app construído" in asked[0]
    window.close()
