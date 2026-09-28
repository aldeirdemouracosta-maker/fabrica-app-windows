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
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("auto"))
    window.prompt.setPlainText("crie uma página")
    window.send()
    wait_until(app, lambda: window.thread is None)

    assert (project / "index.html").read_text(encoding="utf-8") == "<h1>Oi</h1>"
    transcript = window.chat.toPlainText()
    assert "Criei o index.html." in transcript and "Salvando" in transcript
    assert "+<h1>Oi</h1>" in window.diff_view.toPlainText()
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
    assert "SEM CHAVE" in window.ai_pill.text()
    window.close()


def test_import_zip_and_gates_from_window(app, tmp_path, monkeypatch):
    import sys
    import zipfile
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.core.workspace import import_zip
    from fabrica.ui.main_window import MainWindow

    z = tmp_path / "calc.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("calc/calc.py", "def soma(a, b):\n    return a + b\n")
    dest = import_zip(z, tmp_path / "projetos")
    window = MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))
    window.open_project(dest)
    wait_until(app, lambda: window.info is not None)
    assert "Python" in window.home_stack.text()
    window.run_gates()
    wait_until(app, lambda: window.gates_job is None, timeout=60)
    assert window.gate_results["Segredos no código"].status == "PASS"
    assert "Compilação Python" in window.gate_results
    for key in ("projeto", "conclusao", "seguranca", "alteracoes", "editor", "gates", "sistema", "inicio"):
        window.go(key)
    window.bg.wait_all()
    window.close()


def test_settings_dialog_saves_gemini(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.core.config import Settings
    from fabrica.core.secrets import cloud_key_name
    from fabrica.ui.dialogs import SettingsDialog

    kr = MemoryKeyring()
    secrets = SecretStore(kr)
    settings = Settings()
    dlg = SettingsDialog(settings, secrets)
    dlg.use_cloud.setChecked(True)
    dlg.cloud_service.setCurrentText("Google Gemini")
    dlg.cloud_key.setText("AIzaSyTESTE123")
    dlg.cloud_model.setCurrentText("gemini-modelo-teste")
    dlg._save()
    assert settings.provider == "cloud" and settings.cloud_model == "gemini-modelo-teste"
    assert "generativelanguage.googleapis.com" in settings.cloud_base_url
    assert secrets.get(cloud_key_name("Google Gemini")) == "AIzaSyTESTE123"
    assert secrets.get("anthropic_api_key") is None


def test_settings_rejects_pasted_text_as_key(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from PySide6.QtWidgets import QMessageBox
    from fabrica.core.config import Settings
    from fabrica.core.secrets import cloud_key_name
    from fabrica.ui.dialogs import SettingsDialog

    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warnings.append(a[2]))
    secrets = SecretStore(MemoryKeyring())
    settings = Settings()
    dlg = SettingsDialog(settings, secrets)
    dlg.use_cloud.setChecked(True)
    dlg.cloud_key.setText("Configurações salvas. A próxima mensagem\nVocê: Analise")
    dlg.cloud_model.setCurrentText("gemini-x")
    dlg._save()
    assert warnings and "não parece uma chave" in warnings[0]
    assert secrets.get(cloud_key_name("Google Gemini")) is None and settings.provider == "anthropic"


def test_busy_indicator_and_batched_text(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from fabrica.ui.main_window import MainWindow

    window = MainWindow(SettingsStore(tmp_path / "cfg.json"), SecretStore(MemoryKeyring()))
    window._set_busy(True)
    assert "Pensando" in window.busy_lbl.text() and window.send_btn.text() == "⏳"
    for word in ("olá ", "mundo"):
        window._assistant_text(word)
    window._set_busy(False)
    assert "olá mundo" in window.chat.toPlainText()
    assert window.busy_lbl.isHidden()
    window.close()


def test_describe_ollama_load():
    from fabrica.providers.local_provider import describe_load
    gb = 1024 ** 3
    assert "processador" in describe_load({"name": "g", "size": 16 * gb, "size_vram": 0})
    assert "placa de vídeo (rápido)" in describe_load({"name": "g", "size": 16 * gb, "size_vram": 16 * gb})
    assert "50% na placa" in describe_load({"name": "g", "size": 16 * gb, "size_vram": 8 * gb})


def test_gemini_key_with_new_format_can_be_saved(app, tmp_path, monkeypatch):
    monkeypatch.setenv("FABRICA_DATA_DIR", str(tmp_path / "dados"))
    from PySide6.QtWidgets import QMessageBox
    from fabrica.core.config import Settings
    from fabrica.core.secrets import cloud_key_name
    from fabrica.ui.dialogs import SettingsDialog

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.Yes)
    secrets = SecretStore(MemoryKeyring())
    settings = Settings()
    dlg = SettingsDialog(settings, secrets)
    dlg.use_cloud.setChecked(True)
    dlg.cloud_key.setText("XYZnovoformato123456")
    dlg.cloud_model.setCurrentText("gemini-x")
    dlg._save()
    assert asked and settings.provider == "cloud"
    assert secrets.get(cloud_key_name("Google Gemini")) == "XYZnovoformato123456"
