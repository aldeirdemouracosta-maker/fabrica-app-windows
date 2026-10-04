"""v3.6 na janela: a assistente pergunta no meio da tarefa, @arquivo e resumo automático do contexto."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QInputDialog

from fabrica.agent.agent import Agent
from fabrica.core.config import SettingsStore
from fabrica.core.secrets import SecretStore
from fabrica.providers.local_provider import LocalProvider
from tests.fake_llm import FakeLLM, text_turn, tool_turn
from tests.test_ui import MemoryKeyring, app, wait_until  # noqa: F401  (fixture)


def test_window_question_mentions_and_auto_compact(app, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.ui.main_window import MainWindow

    project = tmp_path / "projeto"
    project.mkdir()
    (project / "calc.py").write_text("def media(x):\n    return sum(x)\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(QInputDialog, "getItem",
                        lambda parent, title, label, items, *a: asked.append((title, label, items)) or ("pytest", True))
    turns = [text_turn("primeira resposta", prompt_tokens=120_000),       # 94% de 128k
             text_turn("Resumo: o usuário quer a média."),                 # resumo automático
             tool_turn("ask_user", {"question": "Qual biblioteca de testes?", "options": ["pytest", "unittest"]}),
             text_turn("Vou usar pytest.", prompt_tokens=900)]
    window = MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))
    window.open_project(project)
    with FakeLLM(turns) as llm:
        window.agent = Agent(LocalProvider(llm.url, "m", "sistema"), project)
        window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
        window.submit("olá")
        wait_until(app, lambda: window.thread is None)
        assert window._context_used == 120_000
        window.submit("crie testes para @calc.py")
        wait_until(app, lambda: window.thread is None)
        sent = llm.requests
    assert "Não use ferramentas" in sent[1]["messages"][-1]["content"]
    request = sent[2]["messages"]
    assert len(request) == 2 and request[1]["content"].startswith("Resumo da conversa")
    assert "o usuário quer a média" in request[1]["content"] and "return sum(x)" in request[1]["content"]
    assert asked == [("Ada pergunta", "Qual biblioteca de testes?", ["pytest", "unittest"])]
    assert sent[3]["messages"][-1]["content"] == "Resposta do usuário: pytest"
    chat = window.chat.toPlainText()
    assert "anexado: calc.py" in chat and "Sua resposta: pytest" in chat and "resumindo a conversa" in chat
    assert "return sum(x)" not in chat
    assert window._context_used == 900
    window.close()
