"""Exercita a janela em processo isolado para evitar travar a suíte em diálogos."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


def test_desktop_project(tmp_path):
    pytest.importorskip("PySide6")
    code = """
import os
from pathlib import Path
from PySide6.QtWidgets import QApplication
from app.core.paths import default_paths
from app.onboarding.state import OnboardingState
from app.ui.main_window import MainWindow
app = QApplication([])
paths = default_paths().ensure()
OnboardingState(paths.config('onboarding.json')).mark_completed()
project = Path(os.environ['DEMO_PROJECT'])
project.mkdir()
source = project / 'exemplo.py'
original = 'print("Olá, Ubuntu")'
source.write_text(original, encoding='utf-8')
win = MainWindow(paths)
win.show()
win._load_project_info(win.workspace.open_project(project))
editor = win.editor_tabs.open_file(source)
app.processEvents()
assert win.isVisible() and win.project_label.text() == project.name
assert win.tree.topLevelItem(0).childCount() >= 1
assert editor.editor.toPlainText() == original
editor.editor.insertPlainText('# ')
app.processEvents()
assert editor.editor.toPlainText() != original
assert source.read_text(encoding='utf-8') == original
assert not win.grab().isNull()
print(app.platformName(), win.windowTitle(), win.size())
win.hide()
"""
    env = dict(os.environ, FABRICA_HOME=str(tmp_path / 'profile'),
               DEMO_PROJECT=str(tmp_path / 'projeto'), PYTHONUTF8='1')
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    subprocess.run([sys.executable, '-c', code], cwd=Path(__file__).resolve().parents[1],
                   check=True, timeout=45, env=env)
