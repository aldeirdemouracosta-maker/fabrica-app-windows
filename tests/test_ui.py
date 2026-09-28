"""Teste de ponta a ponta da janela: abre projeto, roda o agente (provedor falso) e desfaz."""

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from fabrica.agent.agent import Agent
from fabrica.agent.history import History
from fabrica.core.config import SettingsStore
from fabrica.core.secrets import SecretStore
from fabrica.providers.base import ToolCall, Turn
from tests.test_agent import ScriptedProvider


class MemoryKeyring:
    def __init__(self):
        self.data = {}

    def get_password(self, service, name):
        return self.data.get((service, name))

    def set_password(self, service, name, value):
        self.data[(service, name)] = value

    def delete_password(self, service, name):
        self.data.pop((service, name), None)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def wait_until(app, cond, timeout=10):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert cond()


def test_window_runs_agent_and_undoes(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.ui.main_window import MainWindow

    project = tmp_path / "projeto"
    project.mkdir()
    window = MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))
    window.open_project(project)

    provider = ScriptedProvider([
        Turn(tool_calls=[ToolCall("1", "write_file", {"path": "index.html", "content": "<h1>Oi</h1>"})],
             stop="tool_use"),
        Turn(text="Criei o index.html.", stop="end"),
    ])
    window.agent = Agent(provider, project)
    window.auto.setChecked(True)
    window.prompt.setPlainText("crie uma página")
    window.send()
    wait_until(app, lambda: window.thread is None)

    assert (project / "index.html").read_text(encoding="utf-8") == "<h1>Oi</h1>"
    transcript = window.chat.toPlainText()
    assert "Criei o index.html." in transcript and "Salvando" in transcript
    [entry] = History(project).entries()
    History(project).rollback(entry.id)
    assert not (project / "index.html").exists()
    window.close()


def test_missing_key_is_explained(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from fabrica.providers.base import ProviderError
    from fabrica.ui.main_window import MainWindow

    window = MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))
    window.project = tmp_path
    with pytest.raises(ProviderError):
        window._make_agent()
    assert "sem chave" in window.status_ai.text()
    window.close()
