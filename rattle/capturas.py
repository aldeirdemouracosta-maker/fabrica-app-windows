"""Capturas Qt com projeto temporário e respostas de demonstração sem servidor de IA."""
import json
import os
from pathlib import Path
import sys
import tempfile

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.paths import default_paths
from app.onboarding.state import OnboardingState
from app.ui.main_window import MainWindow
from app.agent.session import AgentSession
from app.agent.overlay import Overlay


def main(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        os.environ["FABRICA_HOME"] = str(home / "perfil")
        app = QApplication([])
        paths = default_paths().ensure()
        OnboardingState(paths.config("onboarding.json")).mark_completed()
        win = MainWindow(paths)
        win.show()
        def capture(name):
            QTest.qWait(160)
            app.processEvents()
            img = win.grab()
            if img.isNull() or not img.save(str(folder / (name + '.png'))):
                raise RuntimeError(name)
            print(name, app.platformName(), img.width(), img.height(), flush=True)

        capture('01-Inicio')
        project = home / 'Oficina-STEAM'
        project.mkdir()
        old = '    return sum(notas) / len(notas)'
        source = project / 'medias.py'
        original = '"""Oficina de matemática • média da turma."""\n\n\ndef media(notas):\n' + old + '\n\n\nnotas = [7, 8, 9]\nprint(media(notas))\n'
        source.write_text(original, encoding='utf-8')
        (project/'README.md').write_text('# Oficina STEAM', encoding='utf-8')
        win._load_project_info(win.workspace.open_project(project))
        win.editor_tabs.open_file(source)
        win.center_tabs.setCurrentWidget(win.editor_tabs)
        win.resize(1920,1080)
        capture('02-Editor')
        answers = iter([dict(action='read_file', path=source.name),
                        dict(action='edit_file', path=source.name, old=old,
                             new='    if not notas:\n        return None\n    total = sum(notas)\n    return total / len(notas)'),
                        dict(action='finish', summary='Demonstração local. Tratar lista vazia antes da divisão.')])
        win.agent_log.clear()
        result = AgentSession(lambda _: json.dumps(next(answers)), Overlay(project)).run('Tratar a lista vazia')
        assert result.status == 'finished' and len(result.changes) == 1
        win._agent_finished((project, result))
        assert 'return None' in win.diff_view.toPlainText()
        capture('03-Revisao')
        win.resize(1366,768)
        capture('04-Tela-compacta')
        assert source.read_text(encoding='utf-8') == original
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        win.resize(1600, 950)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            win.apply_pending_proposal()
            assert source.read_text(encoding="utf-8") == original
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), patch.object(
                QMessageBox, "critical") as errors:
            source.write_text(original + "# edição manual", encoding="utf-8")
            from PySide6.QtCore import QTimer
            def show_conflict(parent, title, message):
                dialog = QMessageBox(QMessageBox.Critical, title, message, QMessageBox.Ok, parent)
                def grab_dialog():
                    dialog.grab().save(str(folder / "05-Conflito.png"))
                    dialog.accept()
                QTimer.singleShot(180, grab_dialog)
                dialog.exec()
            errors.side_effect = show_conflict
            win.apply_pending_proposal()
            assert errors.called and "mudou" in errors.call_args.args[-1]
            assert (folder / "05-Conflito.png").stat().st_size > 0
            assert source.read_text(encoding="utf-8").endswith("# edição manual")
            win.log("[BANCADA] Conflito detectado. Edição manual preservada.")
            print("05-Conflito Qt")
            source.write_text(original, encoding="utf-8")
            errors.reset_mock()
            win.apply_pending_proposal()
            assert not errors.called and win.last_transaction_id
            assert "return None" in source.read_text(encoding="utf-8")
            win.center_tabs.setCurrentWidget(win.editor_tabs)
            capture("06-Aplicado")
            win.rollback_last_transaction()
            assert not errors.called and not win.last_transaction_id
            assert source.read_bytes() == original.encode("utf-8")
            win.center_tabs.setCurrentWidget(win.editor_tabs)
            capture("07-Rollback")
        print("Cancelamento, conflito, aplicação e restauração integral conferidos.")
        win.hide()


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
