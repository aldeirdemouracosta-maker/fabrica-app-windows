"""Exercise Qt signals with local fixtures; never contact AI or alter user projects."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
import pytest
from PySide6.QtCore import SIGNAL
from PySide6.QtWidgets import QApplication, QPushButton, QDialog, QMessageBox, QFileDialog
from app.ui.main_window import MainWindow
from app.ai.router import AIRouter
from app.gates.runner import GateResult


@pytest.fixture
def window(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    import app.ui.main_window as module
    monkeypatch.setattr(module, "__file__", str(tmp_path / "app" / "ui" / "main_window.py"))
    monkeypatch.setenv("FABRICA_HOME", str(tmp_path / "home"))
    from app.update.checker import UpdateChecker, UpdateInfo
    monkeypatch.setattr(UpdateChecker, "check", lambda s: UpdateInfo("2.0.3", "2.0.3", False, None))
    monkeypatch.setattr(MainWindow, "_show_onboarding_if_needed", lambda s: None)
    monkeypatch.setattr(MainWindow, "_warn_previous_unclean_exit", lambda s: None)
    monkeypatch.setattr(MainWindow, "_restore_previous_session", lambda s: None)
    monkeypatch.setattr(AIRouter, "health", lambda *a: False)
    monkeypatch.setattr(QMessageBox, "information", lambda *a: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    monkeypatch.setattr(QDialog, "exec", lambda s: QDialog.Rejected)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: "")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    win = MainWindow()
    win.timer.stop()
    yield win
    win.close()
    win.deleteLater()
    app.processEvents()


def test_every_main_button_connected_and_clickable(window, monkeypatch):
    errors = []
    import sys
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    buttons = window.findChildren(QPushButton)
    assert len(buttons) >= 30
    for button in buttons:
        assert button.receivers(SIGNAL("clicked(bool)")) > 0, button.text()
        button.click()
    assert not errors, [(str(e[1])) for e in errors]


def test_open_edit_save_export_and_switch(window, monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    source = project / "main.py"
    source.write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(project))
    window.open_project()
    editor = window.editor_tabs.open_file(source)
    editor.editor.setPlainText("x = 2\n")
    editor.save_btn.click()
    assert source.read_text(encoding="utf-8") == "x = 2\n"
    assert not editor.state.dirty
    assert "*" not in window.editor_tabs.tabText(0)
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(output))
    window.build_portable_release()
    assert list(output.glob("*.zip"))
    other = tmp_path / "other"
    other.mkdir()
    window.pending_proposal = object()
    window.last_transaction_id = "old"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(other))
    window.open_project()
    assert window.pending_proposal is None
    assert window.last_transaction_id is None
    assert window.editor_tabs.count() == 0


def test_dirty_close_cancel_and_real_scores(window, monkeypatch, tmp_path):
    source = tmp_path / "main.py"
    source.write_text("x=1", encoding="utf-8")
    editor = window.editor_tabs.open_file(source)
    editor.editor.setPlainText("x=2")
    assert not window.close()
    editor.mark_saved("x=2")
    window.current_project = tmp_path
    results = [GateResult("compile", "PASS", [], 0, 0, "ok"),
               GateResult("test", "FAIL", [], 1, 0, "failed")]
    window._gates_finished(results, "report.json")
    assert window.score.value() == 50
    assert "test: FAIL" in window.conclusion_details.text()


def test_html_preview_and_theme(window, tmp_path):
    source = tmp_path / "index.html"
    source.write_text("<h1>Preview test</h1>", encoding="utf-8")
    window.editor_tabs.open_file(source)
    window.preview_html()
    assert "Preview test" in window.visual_view.toPlainText()
    assert window.content_tabs.currentWidget() is window.visual_view
    original = window.styleSheet()
    window.toggle_theme()
    assert window.styleSheet() != original
    window.toggle_theme()
    assert window.styleSheet() == original


def test_import_zip_and_apply_rollback(window, monkeypatch, tmp_path):
    import zipfile
    from app.agent.proposal import ChangeProposal, FileChange
    archive = tmp_path / "project.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("main.py", "x=1\n")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(archive), "ZIP"))
    window.import_zip()
    assert window.current_project
    source = window.current_project / "main.py"
    assert source.read_text(encoding="utf-8") == "x=1\n"
    window.pending_proposal = ChangeProposal("Change x", [FileChange("main.py", "x=2\n")])
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    window.apply_pending_proposal()
    assert source.read_text(encoding="utf-8") == "x=2\n"
    assert window.last_transaction_id
    window.rollback_last_transaction()
    assert source.read_text(encoding="utf-8") == "x=1\n"
    assert window.last_transaction_id is None


def test_real_background_gates(window, tmp_path):
    from PySide6.QtCore import QEventLoop, QTimer
    project = tmp_path / "python-project"
    project.mkdir()
    (project / "main.py").write_text("x=1\n", encoding="utf-8")
    (project / "requirements.txt").write_text("", encoding="utf-8")
    window._load_project_info(window.workspace.open_project(project))
    window.run_gates()
    assert window.gate_thread is not None
    loop = QEventLoop()
    window.gate_thread.finished.connect(loop.quit)
    QTimer.singleShot(15000, loop.quit)
    loop.exec()
    QApplication.processEvents()
    assert window.gate_thread is None
    assert window.score.value() == 100
    assert window.run_gates_btn.isEnabled()
    assert not window.cancel_gates_btn.isEnabled()


@pytest.mark.parametrize("action", [
    "open_ai_settings", "open_task_routing", "open_checkpoint_history",
    "open_system_diagnostics", "open_hardware_intelligence", "open_inference_benchmark",
    "open_ai_policies", "open_ai_audit", "open_privacy_mode", "open_project_privacy",
    "open_recovery", "open_support_dialog", "open_help",
])
def test_dialog_buttons_click_without_unhandled_errors(window, monkeypatch, tmp_path, action):
    import sys
    from app.ai.inventory import ModelInventory
    from app.ai.model_discovery import ModelDiscovery
    monkeypatch.setattr(ModelInventory, "ollama_models", lambda *a: [])
    monkeypatch.setattr(ModelDiscovery, "discover", lambda *a, **k: [])
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    project = tmp_path / "project"
    project.mkdir()
    (project / "main.py").write_text("x=1", encoding="utf-8")
    window._load_project_info(window.workspace.open_project(project))
    visited = []

    def exercise(dialog):
        for button in dialog.findChildren(QPushButton):
            if button.receivers(SIGNAL("clicked(bool)")):
                visited.append(button.text())
                button.click()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec", exercise)
    getattr(window, action)()
    assert not errors, [str(e[1]) for e in errors]
    # Read-only dialogs (audit/history) can contain no push buttons.


def click(window, text):
    candidates = [b for b in window.findChildren(QPushButton) if b.text() == text]
    assert len(candidates) == 1, text
    candidates[0].click()
    wait_ai(window)


def wait_ai(window, timeout_s=10):
    """As chamadas de IA rodam em segundo plano; espera a resposta chegar à interface."""
    import time
    app = QApplication.instance()
    deadline = time.monotonic() + timeout_s
    if not hasattr(window, "_ai_task"):  # diálogos também usam click()
        return
    while window._ai_task is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert window._ai_task is None, "a IA não terminou a tempo"


def make_project(window, tmp_path):
    project = tmp_path / "source"
    project.mkdir()
    (project / "main.py").write_text("x=1\n", encoding="utf-8")
    window._load_project_info(window.workspace.open_project(project))
    return project


def test_context_menu_new_entries_copy_and_save_shortcut(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QInputDialog, QApplication
    project = make_project(window, tmp_path)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a: ("notes.txt", True))
    click(window, "Novo")
    source = project / "notes.txt"
    assert source.exists()
    editor = window.editor_tabs.current_editor()
    editor.editor.setPlainText("persisted from shortcut")
    next(a for a in window.desktop_actions if a.text() == "Salvar arquivo").trigger()
    assert source.read_text(encoding="utf-8") == "persisted from shortcut"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a: ("resources", True))
    click(window, "Pasta")
    assert (project / "resources").is_dir()
    window.tree.setCurrentItem(window.tree.topLevelItem(0))
    menu = window.explorer_menu()
    next(a for a in menu.actions() if a.text() == "Copiar caminho").trigger()
    assert Path(QApplication.clipboard().text()) == project
    assert not next(a for a in menu.actions() if a.text() == "Abrir no editor").isEnabled()


@pytest.mark.parametrize("name", ["../escape.py", "bad/name.py", "CON", "NUL.txt", ".git", ".fabrica"])
def test_new_file_rejects_invalid_windows_names(window, monkeypatch, tmp_path, name):
    from PySide6.QtWidgets import QInputDialog
    project = make_project(window, tmp_path)
    before = sorted(p.name for p in project.iterdir())
    monkeypatch.setattr(QInputDialog, "getText", lambda *a: (name, True))
    click(window, "Novo")
    assert sorted(p.name for p in project.iterdir()) == before
    assert not (project.parent / "escape.py").exists()


def test_drop_open_rejects_unsupported_and_dirty_project(window, tmp_path):
    project = make_project(window, tmp_path)
    editor = window.editor_tabs.open_file(project / "main.py")
    editor.editor.setPlainText("unsaved")
    other = tmp_path / "other"
    other.mkdir()
    assert not window.open_dropped_project(other)
    assert window.current_project == project
    assert not window.open_dropped_project(project / "main.py")
    editor.mark_saved("unsaved")
    assert window.open_dropped_project(other)
    assert window.current_project == other
    assert window.editor_tabs.count() == 0


def test_panel_toggles_navigation_and_persistence(window):
    window.show()
    QApplication.processEvents()
    window.toggle_assistant()
    assert window.assistant_widget.isHidden()
    window.toggle_explorer()
    assert window.explorer_widget.isHidden()
    window._save_session()
    state = window.session_store.load()
    assert state.assistant_visible is False
    assert state.explorer_visible is False
    window.navigate("Agente IA")
    assert not window.assistant_widget.isHidden()
    window.reset_layout()
    assert not window.explorer_widget.isHidden()
    window.navigate("Alterações")
    assert window.content_tabs.currentWidget() is window.diff_view
    assert window.navigation_buttons["Alterações"].isChecked()


def test_ai_actions_have_real_outcomes_with_controlled_provider(window, monkeypatch, tmp_path):
    import json
    project = make_project(window, tmp_path)
    monkeypatch.setattr(window.ai, "health", lambda task="chat": True)
    calls = []
    def reply(prompt, task="chat"):
        calls.append((task, prompt))
        if task in ("fix", "ui"):
            return json.dumps({"summary": "Update x", "changes": [{"path": "main.py", "content": "x=2\n"}]})
        return "Resposta controlada para " + task
    monkeypatch.setattr(window.external_ai, "chat", reply)
    click(window, "Analisar projeto")
    assert "Resposta controlada para analysis" in window.chat.toPlainText()
    click(window, "Corrigir erros")
    assert window.pending_proposal
    assert "x=2" in window.diff_view.toPlainText()
    assert window.apply_diff_btn.isEnabled()
    click(window, "Rejeitar")
    assert window.pending_proposal is None
    assert not window.apply_diff_btn.isEnabled()
    click(window, "Gerar interface")
    assert calls[-1][0] == "ui"
    assert "Melhore a interface" in calls[-1][1]
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    click(window, "Aplicar DIFF")
    assert (project / "main.py").read_text(encoding="utf-8") == "x=2\n"
    assert window.rollback_btn.isEnabled()
    click(window, "Rollback")
    assert (project / "main.py").read_text(encoding="utf-8") == "x=1\n"
    assert not window.rollback_btn.isEnabled()
    window.editor_tabs.open_file(project / "main.py")
    click(window, "Explicar código")
    assert calls[-1][0] == "code"
    window.prompt.setText("Mensagem de teste")
    click(window, "Enviar")
    assert calls[-1][0] == "chat"
    assert window.prompt.text() == ""
    assert "Resposta controlada para chat" in window.chat.toPlainText()


def test_offline_chat_preserves_prompt_and_editor_prev_search(window, tmp_path):
    project = make_project(window, tmp_path)
    window.prompt.setText("Não perder esta mensagem")
    click(window, "Enviar")
    assert window.prompt.text() == "Não perder esta mensagem"
    editor = window.editor_tabs.open_file(project / "main.py")
    editor.editor.setPlainText("alpha beta alpha")
    editor.search.setText("alpha")
    editor.find_prev()
    assert editor.editor.textCursor().selectionStart() == 11
    editor.find_next()
    assert editor.editor.textCursor().selectionStart() == 0
    editor.mark_saved("alpha beta alpha")


def test_profile_routes_privacy_buttons_persist_settings(window, monkeypatch, tmp_path):
    from app.ai.settings_dialog import AISettingsDialog
    from app.ai.task_routing_dialog import TaskRoutingDialog
    from app.privacy.dialog import PrivacyModeDialog
    from app.privacy.project_dialog import ProjectPrivacyDialog
    project = make_project(window, tmp_path)
    settings = AISettingsDialog(window.profile_manager, window.ai_router, window)
    click(settings, "Novo")
    settings.name.setText("Perfil teste")
    settings.model.setText("test-model")
    click(settings, "Salvar perfil")
    profile = settings.current_profile()
    assert next(p for p in window.profile_manager.list_profiles() if p.id == profile.id).name == "Perfil teste"
    click(settings, "Definir como ativo")
    assert window.profile_manager.get_active().id == profile.id
    routing = TaskRoutingDialog(window.profile_manager, window.task_routing_manager, window.ai_router, window)
    combo, model = routing.rows["code"]
    combo.setCurrentIndex(combo.findData(profile.id))
    model.setCurrentText("code-model")
    click(routing, "Salvar roteamento")
    route = window.task_routing_manager.get("code")
    assert route.profile_id == profile.id
    assert route.model == "code-model"
    privacy = PrivacyModeDialog(window.global_ai_mode_manager, window)
    privacy.offline.setChecked(True)
    click(privacy, "Salvar modo")
    assert window.global_ai_mode_manager.load().mode == "offline"
    policy = ProjectPrivacyDialog(window.project_privacy_store, project, window)
    policy.allow_external.setChecked(False)
    click(policy, "Salvar política do projeto")
    assert not window.project_privacy_store.load(project).allow_external_ai


def test_support_export_creates_zip_from_button(window, monkeypatch, tmp_path):
    import zipfile
    from app.support.dialog import SupportDialog
    dest = tmp_path / "support.zip"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(dest), "ZIP"))
    dialog = SupportDialog(window.app_root, window)
    click(dialog, "Gerar ZIP de suporte")
    assert dest.is_file()
    with zipfile.ZipFile(dest) as archive:
        assert archive.testzip() is None
        assert archive.namelist()


def test_connection_button_does_not_switch_active_profile(window, monkeypatch):
    from app.ai.settings_dialog import AISettingsDialog
    active = window.profile_manager.get_active().id
    dialog = AISettingsDialog(window.profile_manager, window.ai_router, window)
    click(dialog, "Novo")
    selected = dialog.current_profile().id
    checked = []
    monkeypatch.setattr(window.ai_router, "_health_profile", lambda p: checked.append(p.id) or True)
    click(dialog, "Testar conexão")
    assert checked == [selected]
    assert window.profile_manager.get_active().id == active


def test_discover_models_and_policies_buttons(window, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from app.ai.model_discovery import ModelInfo
    from app.ai.settings_dialog import AISettingsDialog
    from app.ai.policy_dialog import AIPolicyDialog
    monkeypatch.setattr(window.ai_router, "discover_models", lambda **k: [ModelInfo("test", "test", "ollama")])
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("test", True))
    dialog = AISettingsDialog(window.profile_manager, window.ai_router, window)
    click(dialog, "Descobrir modelos")
    assert dialog.model.text() == "test"
    policies = AIPolicyDialog(window.profile_manager, window.task_policy_manager, window.budget_manager, window)
    policies.budget_enabled.setChecked(True)
    policies.max_daily.setValue(3.25)
    policies.rows["code"][3].setChecked(False)
    click(policies, "Salvar políticas")
    assert window.budget_manager.load_config().max_daily_usd == 3.25
    assert not window.task_policy_manager.get("code").external_allowed


def test_recovery_button_restores_selected_file(window):
    from app.recovery.dialog import RecoveryDialog
    config = window.home / "config/broken.json"
    config.write_text("broken", encoding="utf-8")
    config.with_suffix(".json.bak").write_text('{"restored": true}', encoding="utf-8")
    dialog = RecoveryDialog(window.config_health_checker, window)
    target = next(dialog.tree.topLevelItem(i) for i in range(dialog.tree.topLevelItemCount())
                  if dialog.tree.topLevelItem(i).text(0) == "broken.json")
    dialog.tree.setCurrentItem(target)
    click(dialog, "Restaurar selecionado")
    import json
    assert json.loads(config.read_text(encoding="utf-8"))["restored"] is True


def test_benchmark_buttons_run_apply_and_export_controlled_results(window, monkeypatch, tmp_path):
    from PySide6.QtCore import QEventLoop, QTimer
    from app.ai.inventory import ModelInventory, InventoryItem
    from app.ai.inference_benchmark import InferenceBenchmark, InferenceBenchmarkResult
    from app.hardware.inference_dialog import InferenceBenchmarkDialog
    import json
    monkeypatch.setattr(ModelInventory, "ollama_models", lambda *a: [InventoryItem("test-model", "ollama", 100_000_000, {})])
    monkeypatch.setattr(InferenceBenchmark, "run", lambda *a, **k: InferenceBenchmarkResult(
        "ollama", "test-model", "controlled", True, .1, .2, 4, 100000000, 40, 20))
    dialog = InferenceBenchmarkDialog(window.ai_router, window.task_routing_manager, tmp_path / "benchmark.json", window)
    for title in ("Benchmark modelo", "Benchmark todos"):
        click(dialog, title)
        assert dialog.thread is not None
        loop = QEventLoop()
        dialog.thread.finished.connect(loop.quit)
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
        QApplication.processEvents()
        assert dialog.thread is None
        assert dialog.results["test-model"].success
        assert dialog.progress.value() == 100
    click(dialog, "Aplicar modo")
    assert window.task_routing_manager.get("chat").model == "test-model"
    dest = tmp_path / "hardware.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(dest), "JSON"))
    click(dialog, "Exportar relatório")
    assert len(json.loads(dest.read_text(encoding="utf-8"))["benchmarks"]) == 2


def test_benchmark_close_waits_for_worker(window, monkeypatch, tmp_path):
    from app.ai.inventory import ModelInventory
    from app.hardware.inference_dialog import InferenceBenchmarkDialog
    from types import SimpleNamespace
    monkeypatch.setattr(ModelInventory, "ollama_models", lambda *a: [])
    dialog = InferenceBenchmarkDialog(window.ai_router, window.task_routing_manager, tmp_path / "benchmark.json", window)
    cancelled = []
    dialog.worker = SimpleNamespace(request_cancel=lambda: cancelled.append(True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    assert not dialog.close()
    assert cancelled == [True]
    dialog.worker = None
    assert dialog.close()


def test_clear_log_preserves_disk_activity_and_preview_is_static(window, tmp_path):
    window.log("[TEST] Persistent event")
    window.show_activity_log()
    click(window, "Limpar")
    assert not window.terminal.toPlainText()
    assert "Persistent event" in window.session_logger.tail()
    assert window.activity_list.count() > 0
    source = tmp_path / "index.html"
    source.write_text("<h1>Static preview</h1><script>document.body.innerHTML='executed'</script>", encoding="utf-8")
    window.editor_tabs.open_file(source)
    click(window, "HTML")
    assert "Static preview" in window.visual_view.toPlainText()
    assert "executed" not in window.visual_view.toPlainText()


@pytest.mark.parametrize("size", [(1180, 720), (1280, 720), (1600, 920)])
def test_layout_stays_within_window_after_opening_editor(window, tmp_path, size):
    project = make_project(window, tmp_path)
    window.resize(*size)
    window.show()
    window.editor_tabs.open_file(project / "main.py")
    window.content_tabs.setCurrentWidget(window.editor_tabs)
    QApplication.processEvents()
    assert window.width() == size[0]
    assert window.height() == size[1]
    assert window.desktop_splitter.geometry().right() <= window.centralWidget().width()
    assert window.lower_splitter.width() <= window.desktop_splitter.width()


def test_keyboard_save_and_actual_drop_events(window, tmp_path):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt, QMimeData, QPoint, QPointF, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    project = make_project(window, tmp_path)
    window.show()
    window.activateWindow()
    editor = window.editor_tabs.open_file(project / "main.py")
    window.content_tabs.setCurrentWidget(window.editor_tabs)
    editor.editor.setFocus()
    QApplication.processEvents()
    editor.editor.setPlainText("saved_by_keyboard=1\n")
    QTest.keyClick(editor.editor, Qt.Key_S, Qt.ControlModifier)
    assert (project / "main.py").read_text(encoding="utf-8") == "saved_by_keyboard=1\n"
    other = tmp_path / "drop-project"
    other.mkdir()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(other))])
    enter = QDragEnterEvent(QPoint(30, 80), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(window, enter)
    assert enter.isAccepted()
    drop = QDropEvent(QPointF(30, 80), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(window, drop)
    assert drop.isAccepted()
    assert window.current_project == other


def test_config_menu_routes_every_action(window, monkeypatch):
    from app.ui.desktop_shell import config_menu
    called = []
    mapping = {
        "IA / APIs":"open_ai_settings", "Modelos por tarefa":"open_task_routing",
        "Políticas e orçamento de IA":"open_ai_policies", "Privacidade":"open_privacy_mode",
        "Privacidade do projeto":"open_project_privacy", "Auditoria de IA":"open_ai_audit",
        "Terminal / agentes com login":"open_terminal",
        "Automação IA…":"open_automation_settings", "Fila de tarefas…":"open_task_queue",
        "Hardware IA":"open_hardware_intelligence", "Benchmark IA":"open_inference_benchmark",
        "Sistema":"open_system_diagnostics", "Validar Windows":"run_windows_validation",
        "Recuperação":"open_recovery", "Suporte":"open_support_dialog",
        "Histórico de checkpoints":"open_checkpoint_history", "Atualização":"check_updates",
        "Explorador de projeto":"toggle_explorer", "Assistente IA":"toggle_assistant",
        "Tela inteira":"toggle_fullscreen", "Restaurar disposição":"reset_layout",
    }
    for method in mapping.values():
        monkeypatch.setattr(window, method, lambda checked=False, name=method: called.append(name))
    menu = config_menu(window)
    actions = []
    for action in menu.actions():
        actions.extend(action.menu().actions() if action.menu() else [action])
    for action in actions:
        if not action.isSeparator():
            action.trigger()
            assert called[-1] == mapping[action.text()]
    assert len(called) == len(mapping)


def test_terminal_launcher_keeps_project_and_config(window, monkeypatch, tmp_path):
    import subprocess
    import os
    import app.ui.desktop_actions as module
    # The UI fixture relocates main_window, while desktop_actions remains in the checkout.
    project = tmp_path / "project with spaces"
    project.mkdir()
    window.current_project = project
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    monkeypatch.setattr(module.QMessageBox, "warning", lambda *a: pytest.fail(str(a)))
    if os.name != "nt":
        import shutil
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/xterm")
    window.open_terminal()
    args, kwargs = calls[0]
    assert args[args.index("--home") + 1] == str(window.home)   # mesma configuração da janela
    assert args[args.index("--project") + 1] == str(project)
    assert kwargs["cwd"] == project


def test_benchmark_cancel_button_finishes_worker(window, monkeypatch, tmp_path):
    from PySide6.QtCore import QEventLoop, QTimer
    from app.ai.inventory import ModelInventory, InventoryItem
    from app.ai.inference_benchmark import InferenceBenchmark, InferenceBenchmarkResult
    from app.hardware.inference_dialog import InferenceBenchmarkDialog
    monkeypatch.setattr(ModelInventory, "ollama_models", lambda *a: [InventoryItem("cancel-model", "ollama", 10000000, {})])
    def wait_for_cancel(self, profile, model, cancel_event=None, **kwargs):
        assert cancel_event.wait(4), "Cancel button did not reach the worker"
        return InferenceBenchmarkResult("ollama", model, "controlled", False, None, None, None, None, None, 0, cancelled=True)
    monkeypatch.setattr(InferenceBenchmark, "run", wait_for_cancel)
    dialog = InferenceBenchmarkDialog(window.ai_router, window.task_routing_manager, tmp_path / "cancel.json", window)
    click(dialog, "Benchmark modelo")
    loop = QEventLoop()
    dialog.thread.finished.connect(loop.quit)
    QTimer.singleShot(40, dialog.cancel_btn.click)
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    QApplication.processEvents()
    assert dialog.thread is None
    assert not dialog.cancel_btn.isEnabled()
    assert dialog.results["cancel-model"].cancelled


def test_save_invalidates_previous_gate_score_and_dirty_gates_are_blocked(window, tmp_path):
    project = make_project(window, tmp_path)
    window.score.setValue(100)
    editor = window.editor_tabs.open_file(project / "main.py")
    editor.editor.setPlainText("x=2\n")
    window.run_gates()
    assert window.gate_thread is None
    editor.save_btn.click()
    assert window.score.value() == 0
    assert window.gate_summary.text() == "Reexecutar"


def test_first_run_all_buttons_and_completion(window, monkeypatch):
    from app.onboarding.dialog import FirstRunDialog
    dialog = FirstRunDialog(window.profile_manager, window.ai_router, window.onboarding_state, window)
    active = window.profile_manager.get_active().id
    assert not dialog.prev_btn.isEnabled()
    click(dialog, "Avançar")
    assert dialog.stack.currentIndex() == 1
    click(dialog, "Executar diagnóstico")
    assert dialog.report is not None
    assert "RAM:" in dialog.scan_output.toPlainText()
    click(dialog, "Voltar")
    assert dialog.stack.currentIndex() == 0
    click(dialog, "Avançar")
    click(dialog, "Avançar")
    assert dialog.stack.currentIndex() == 2
    dialog.profile_combo.setCurrentIndex(dialog.profile_combo.count() - 1)
    selected = dialog.profile_combo.currentData()
    checked = []
    monkeypatch.setattr(window.ai_router, "_health_profile", lambda p: checked.append(p.id) or False)
    click(dialog, "Testar perfil selecionado")
    assert checked == [selected]
    assert window.profile_manager.get_active().id == active
    click(dialog, "Avançar")
    assert window.profile_manager.get_active().id == selected
    click(dialog, "Concluir")
    assert window.onboarding_state.completed()


def test_ai_runs_in_background_window_stays_responsive_and_cancel(window, monkeypatch, tmp_path):
    import time
    from PySide6.QtCore import QTimer
    make_project(window, tmp_path)
    monkeypatch.setattr(window.ai, "health", lambda task="chat": True)
    monkeypatch.setattr(window.external_ai, "chat", lambda prompt, task="chat": time.sleep(0.6) or "pronto")
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(20)
    window.prompt.setText("demora")
    started = time.monotonic()
    click_no_wait = [b for b in window.findChildren(QPushButton) if b.text() == "Enviar"][0]
    click_no_wait.click()
    assert time.monotonic() - started < 0.3          # o clique volta na hora
    assert window.cancel_ai_btn.isEnabled()
    wait_ai(window)
    timer.stop()
    assert len(ticks) >= 10                           # a janela processou eventos durante a espera
    assert "IA: pronto" in window.chat.toPlainText()
    assert not window.cancel_ai_btn.isEnabled()

    window.prompt.setText("outra")
    click_no_wait.click()
    window.cancel_ai()
    assert window._ai_task is None and "pedido cancelado" in window.chat.toPlainText()
    time.sleep(0.8)
    QApplication.instance().processEvents()
    assert window.chat.toPlainText().count("IA: pronto") == 1   # resposta tardia ignorada


def test_ai_errors_are_friendly(window, monkeypatch, tmp_path):
    import requests
    make_project(window, tmp_path)
    monkeypatch.setattr(window.ai, "health", lambda task="chat": True)

    def down(prompt, task="chat"):
        raise requests.exceptions.ConnectionError(
            "HTTPConnectionPool(host='127.0.0.1', port=8080): Max retries exceeded")
    monkeypatch.setattr(window.external_ai, "chat", down)
    window.prompt.setText("oi")
    click(window, "Enviar")
    text = window.chat.toPlainText()
    assert "não respondeu em 127.0.0.1:8080" in text and "HTTPConnectionPool" not in text
    assert window.prompt.text() == "oi"


def test_window_and_terminal_share_config_and_old_config_is_migrated(monkeypatch, tmp_path):
    import json
    from app.core.paths import migrate_legacy_state
    from app.cli import TerminalApp
    old = tmp_path / "programa"
    (old / "config").mkdir(parents=True)
    (old / "config" / "ai_profiles.json").write_text('{"antigo": true}', encoding="utf-8")
    home = tmp_path / "dados"
    (home / "config").mkdir(parents=True)
    (home / "config" / "task_routes.json").write_text('{"novo": true}', encoding="utf-8")
    (old / "config" / "task_routes.json").write_text('{"velho": true}', encoding="utf-8")
    assert migrate_legacy_state(old, home) == ["config/ai_profiles.json"]
    assert json.loads((home / "config/task_routes.json").read_text())["novo"] is True  # não sobrescreve
    assert migrate_legacy_state(old, home) == []                                        # só uma vez

    monkeypatch.setenv("FABRICA_HOME", str(tmp_path / "compartilhado"))
    from app.core.paths import data_root
    terminal = TerminalApp(data_root(), tmp_path)
    terminal.profiles.ensure_defaults()
    assert (tmp_path / "compartilhado" / "config" / "ai_profiles.json").exists()


def test_fix_request_includes_last_gate_failures(window, monkeypatch, tmp_path):
    import json
    project = make_project(window, tmp_path)
    monkeypatch.setattr(window.ai, "health", lambda task="chat": True)
    prompts = []
    def reply(prompt, task="chat"):
        prompts.append(prompt)
        return json.dumps({"summary": "s", "changes": [{"path": "main.py", "content": "x=2\n"}]})
    monkeypatch.setattr(window.external_ai, "chat", reply)
    window.last_gate_results = (project, [GateResult("pytest", "FAIL", ["pytest"], 1, 0.1, "assert -1 == 5")])
    click(window, "Corrigir erros")
    assert "assert -1 == 5" in prompts[-1] and "não remova nem enfraqueça testes" in prompts[-1]
    window.last_gate_results = (tmp_path / "outro", window.last_gate_results[1])
    click(window, "Rejeitar")
    click(window, "Corrigir erros")
    assert "assert -1 == 5" not in prompts[-1]      # falhas de outro projeto não entram
