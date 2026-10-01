"""Ada: estados da tela, confirmação Sim/Não, próximos passos, testes pela conversa, novo/fechar projeto."""

import pytest

from fabrica.agent.agent import Agent, system_prompt
from fabrica.core.appstate import CONFIRM, EXECUTING, FEEDBACK, HOME, IDLE, AppState, asks_confirmation, next_steps
from fabrica.providers.base import ToolCall, Turn
from fabrica.providers.local_provider import local_server_name
from tests.test_agent import ScriptedProvider

FINAL = """✓ Correções concluídas.
2 arquivos alterados, testes 9/9 PASS.

Próximos passos sugeridos:
• Ver o diff completo
• Executar o build.
• Gerar release
• Um quarto que não aparece
"""


# ------------------------------------------------------------------ núcleo

def test_state_machine():
    st = AppState()
    assert st.state == HOME and not st.show_workspace and not st.actions_enabled
    assert not st.start()                    # sem projeto não roda nada
    st.open_project()
    assert st.state == IDLE and st.show_workspace and st.actions_enabled and st.input_enabled
    assert st.start() and st.state == EXECUTING and not st.input_enabled and not st.actions_enabled
    st.finish(True, "Plano: 1) criar tela\nDeseja continuar?")
    assert st.state == CONFIRM and st.awaiting_confirmation
    st.cancel()
    assert st.state == IDLE
    st.start()
    st.finish(True, FINAL)
    assert st.state == FEEDBACK and st.feedback_ok
    assert st.next_steps == ["Ver o diff completo", "Executar o build", "Gerar release"]
    st.start()
    st.finish(False, "erro")
    assert st.state == FEEDBACK and not st.feedback_ok and st.next_steps == []
    st.close_project()
    assert st.state == HOME


def test_parsers():
    assert asks_confirmation("Vou alterar 3 arquivos.\n\nDeseja continuar?")
    assert asks_confirmation("Posso prosseguir com a instalação?")
    assert not asks_confirmation("Deseja continuar? Já terminei.\nPronto.")
    assert not asks_confirmation("Qual banco de dados você prefere?")
    assert next_steps("**Próximos passos:**\n1. Rodar testes\n2) Fazer commit\n\nfim") == ["Rodar testes", "Fazer commit"]
    assert next_steps("sem lista") == []


def test_prompt_has_name_feedback_format_and_confirmation_by_mode(tmp_path):
    manual = system_prompt(tmp_path, "Ada", confirm_first=True)
    auto = system_prompt(tmp_path, "Ada", confirm_first=False)
    assert "Você é Ada" in manual and "Próximos passos sugeridos:" in manual and "Nunca invente" in manual
    assert "Deseja continuar?" in manual and "Deseja continuar?" not in auto
    assert "Você é Lia" in system_prompt(tmp_path, "Lia")
    assert "Você é Ada" in system_prompt(tmp_path, "")


def test_local_server_names():
    assert local_server_name("http://127.0.0.1:8080/v1") == "llama.cpp"
    assert local_server_name("http://127.0.0.1:11434/v1") == "Ollama"
    assert local_server_name("http://pc:1234/v1") == "LM Studio"


# ------------------------------------------------------------------ janela

pytest.importorskip("PySide6")
from tests.test_ui import app, wait_until  # noqa: E402,F401
from tests.test_ui_features import _window  # noqa: E402


def _chip_texts(window):
    out = []
    for i in range(window.chips_lay.count()):
        w = window.chips_lay.itemAt(i).widget()
        if w is None:
            continue
        out += [b.text() for b in ([w] if hasattr(w, "text") else w.findChildren(type(window.send_btn)))]
    return out


def test_home_switches_between_welcome_and_workspace(app, tmp_path, monkeypatch):
    window = _window(tmp_path, monkeypatch)
    assert window.home_views.currentIndex() == 0          # sem projeto: só boas-vindas
    assert not any(b.isEnabled() for b in window.action_tiles)
    assert window.ada_name.text() == "Ada" and "Ada" in window.prompt.placeholderText()
    project = tmp_path / "p"
    project.mkdir()
    window.open_project(project)
    assert window.home_views.currentIndex() == 1
    assert all(b.isEnabled() for b in window.action_tiles)
    window.close_project()
    assert window.home_views.currentIndex() == 0 and window.project is None
    assert window.store.load().last_project == ""
    window.close()


def test_new_project_creates_folder_and_asks_ada(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    from fabrica.core import workspace
    monkeypatch.setattr(workspace, "projects_dir", lambda: tmp_path / "Projetos")
    import fabrica.ui.main_window as mw
    monkeypatch.setattr(mw, "projects_dir", lambda: tmp_path / "Projetos")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Loja da Ana", True))
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("catálogo de bolos", True))
    window = _window(tmp_path, monkeypatch)
    sent = []
    monkeypatch.setattr(window, "submit", lambda text, **k: sent.append(text) or True)
    window.new_project()
    dest = tmp_path / "Projetos" / "Loja da Ana"
    assert window.project == dest.resolve()
    assert "catálogo de bolos" in (dest / "README.md").read_text(encoding="utf-8")
    assert sent and "catálogo de bolos" in sent[0]
    window.close()


def test_confirmation_then_yes_runs_with_approval_and_shows_next_steps(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("manual"))
    asked = []
    window._approval = lambda name, detail: asked.append(name)   # não deve ser chamado depois do Sim
    provider = ScriptedProvider([
        Turn(text="Vou criar o index.html com a tela de login.\n\nDeseja continuar?", stop="end"),
        Turn(tool_calls=[ToolCall("1", "write_file", {"path": "index.html", "content": "<h1>login</h1>"})],
             stop="tool_use"),
        Turn(text=FINAL, stop="end"),
    ])
    window.agent = Agent(provider, project)
    window.submit("crie a tela de login")
    wait_until(app, lambda: window.thread is None)
    assert window.appstate.awaiting_confirmation
    assert any("Sim, continuar" in t for t in _chip_texts(window))
    assert not window.chips_big.isHidden()                  # também na conversa em tela cheia
    assert not (project / "index.html").exists()

    window.confirm_yes()
    wait_until(app, lambda: window.thread is None)
    assert (project / "index.html").exists() and asked == []
    assert window.appstate.state == FEEDBACK
    chips = _chip_texts(window)
    assert chips == ["→  Ver o diff completo", "→  Executar o build", "→  Gerar release"]
    assert "Ada" in window.chat.toPlainText()
    window.close()


def test_no_cancels(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    window.agent = Agent(ScriptedProvider([Turn(text="Plano.\nDeseja continuar?", stop="end")]), project)
    window.submit("faça algo")
    wait_until(app, lambda: window.thread is None)
    window.confirm_no()
    assert window.appstate.state == IDLE and not window.chips.isVisibleTo(window)
    assert "não vou continuar" in window.chat.toPlainText()
    window.close()


def test_run_tests_from_chat_reports_real_result(app, tmp_path, monkeypatch):
    project = tmp_path / "p"
    project.mkdir()
    (project / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (project / "quebrado.py").write_text("def f(:\n", encoding="utf-8")
    window = _window(tmp_path, monkeypatch)
    window.open_project(project)
    wait_until(app, lambda: window.info is not None)
    window.run_tests_from_chat()
    wait_until(app, lambda: window.gates_job is None and not window._tests_from_chat, timeout=60)
    text = window.chat.toPlainText()
    assert "Executar os testes" in text and "Testes executados" in text and "Falharam" in text
    assert window.gates_fail.isVisibleTo(window)
    assert "Corrigir os erros automaticamente" in " ".join(_chip_texts(window))
    window.bg.wait_all(3000)
    window.close()
