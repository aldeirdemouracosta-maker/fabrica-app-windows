"""Uma única QApplication (com widgets) para toda a sessão de testes.

Sem isso, um teste que cria QCoreApplication antes (ex.: test_background) faz a criação
de qualquer QWidget/MainWindow em outro teste abortar o interpretador.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest


@pytest.fixture(scope="session", autouse=True)
def _qt_application():
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:  # CI só do terminal (requirements-cli): sem Qt
        yield None
        return
    yield QApplication.instance() or QApplication([])
