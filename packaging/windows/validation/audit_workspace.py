"""Capture real native UI outcomes with temporary project data and no live AI."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PySide6.QtWidgets import QApplication, QPushButton, QFileDialog, QMessageBox, QDialog
from PySide6.QtGui import QFontDatabase
from PySide6.QtCore import Qt, SIGNAL, QEventLoop, QTimer
import app.ui.main_window as module
from app.ai.router import AIRouter


def inventory(window):
    buttons = [{"label": b.text(), "enabled": b.isEnabled(),
                "connected": b.receivers(SIGNAL("clicked(bool)")) > 0}
               for b in window.findChildren(QPushButton)]
    menu = []
    def walk(parent, prefix=""):
        for action in parent.actions():
            if action.menu():
                walk(action.menu(), prefix + action.text() + " / ")
            elif not action.isSeparator():
                menu.append({"label": prefix + action.text(), "enabled": action.isEnabled()})
    if hasattr(window, "config_menu"):
        walk(window.config_menu)
    return {"buttons": buttons, "config_actions": menu,
            "shortcuts": [{"label": a.text(), "key": a.shortcut().toString()} for a in getattr(window, "desktop_actions", [])]}


def main():
    output = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs/audit-desktop").resolve()
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "seguisym.ttf"):
        if (fonts / name).exists():
            QFontDatabase.addApplicationFont(str(fonts / name))
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        os.environ["FABRICA_HOME"] = str(Path(folder) / "home")  # configurações isoladas
        temporary = Path(folder).resolve()
        for name in ("_show_onboarding_if_needed", "_restore_previous_session", "_warn_previous_unclean_exit"):
            stack.enter_context(patch.object(module.MainWindow, name, lambda s: None))
        stack.enter_context(patch.object(module, "__file__", str(temporary / "app/ui/main_window.py")))
        stack.enter_context(patch.object(AIRouter, "health", lambda *a: False))
        stack.enter_context(patch.object(QDialog, "exec", lambda s: QDialog.Rejected))
        for name in ("information", "warning", "critical"):
            stack.enter_context(patch.object(QMessageBox, name, lambda *a: QMessageBox.Ok))
        window = module.MainWindow()
        window.timer.stop()
        window.resize(1280, 720)
        window.show()
        steps = []

        def capture(name, description):
            app.processEvents()
            path = output / name
            assert window.grab().save(str(path)), path
            steps.append({"screenshot": name, "description": description, "size": [window.width(), window.height()]})

        capture("01-inicio.png", "Inicialização sem projeto; indicadores sem dados fictícios")
        catalog = inventory(window)
        window.config_menu.popup(window.config_button.mapToGlobal(window.config_button.rect().bottomLeft()))
        app.processEvents()
        assert window.config_menu.grab().save(str(output / "02-menu-configuracao.png"))
        window.config_menu.hide()
        project = temporary / "meu-projeto"
        project.mkdir()
        source = project / "main.py"
        source.write_text('print("Fábrica pronta")\n', encoding="utf-8")
        (project / "requirements.txt").write_text("", encoding="utf-8")
        with patch.object(QFileDialog, "getExistingDirectory", lambda *a: str(project)):
            next(b for b in window.findChildren(QPushButton) if b.text() == "ABRIR PROJETO").click()
        assert window.current_project == project
        capture("03-projeto.png", "Botão Abrir projeto carrega arquivos e atualiza o projeto atual")
        root = window.tree.topLevelItem(0)
        item = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0) == "main.py")
        window.tree.itemDoubleClicked.emit(item, 0)
        editor = window.editor_tabs.current_editor()
        editor.editor.setPlainText('print("Edição salva")\n')
        editor.save_btn.click()
        assert source.read_text(encoding="utf-8") == 'print("Edição salva")\n'
        capture("04-editor-salvo.png", "Duplo clique abre o editor; Salvar escreve no disco e cria checkpoint")
        window.navigate("Gates e Testes")
        window.run_gates_btn.click()
        if window.gate_thread:
            loop = QEventLoop()
            window.gate_thread.finished.connect(loop.quit)
            QTimer.singleShot(20000, loop.quit)
            loop.exec()
        app.processEvents()
        assert window.gate_thread is None
        assert window.score.value() == 100
        capture("05-gates.png", "Gates reais executados em cópia temporária; score calculado")
        release = temporary / "export"
        release.mkdir()
        with patch.object(QFileDialog, "getExistingDirectory", lambda *a: str(release)):
            window.build_release_btn.click()
        assert list(release.glob("*.zip"))
        window.content_tabs.setCurrentWidget(window.build_view)
        capture("06-exportacao.png", "Gerar ZIP portátil produz arquivo, tamanho e SHA-256 reais")
        window.prompt.setText("Analisar este projeto")
        next(b for b in window.findChildren(QPushButton) if b.text() == "Enviar").click()
        assert window.prompt.text() == "Analisar este projeto"
        capture("07-ia-indisponivel.png", "IA indisponível informa limite e preserva a mensagem")
        catalog["steps"] = steps
        catalog["live_ai_tested"] = False
        from app.onboarding.dialog import FirstRunDialog
        wizard = FirstRunDialog(window.profile_manager, window.ai_router, window.onboarding_state, window)
        wizard.show()
        app.processEvents()
        assert wizard.grab().save(str(output / "10-configuracao-inicial.png"))
        wizard.close()
        (output / "inventario-controles.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{len(catalog['buttons'])} main buttons; {len(catalog['config_actions'])} menu actions; {len(catalog['shortcuts'])} shortcuts")
        print(f"Screenshots and inventory: {output}")
        window.close()


if __name__ == "__main__":
    main()
