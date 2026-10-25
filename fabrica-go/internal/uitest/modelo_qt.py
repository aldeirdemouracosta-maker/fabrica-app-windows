# Teste de tela com pytest-qt: clica nos botões sem abrir janela (offscreen).
import os
import sys
import pathlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402
from app import Janela  # noqa: E402


def botao(janela, texto):
    for b in janela.findChildren(QPushButton):
        if b.text() == texto:
            return b
    raise AssertionError(f"botão {texto!r} não encontrado")


def test_botao_entrar(qtbot):
    j = Janela()
    qtbot.addWidget(j)
    qtbot.mouseClick(botao(j, "Entrar"), Qt.LeftButton)
    assert j.msg.text() == "Entrou!"


def test_todos_os_botoes_respondem(qtbot):
    j = Janela()
    qtbot.addWidget(j)
    for b in j.findChildren(QPushButton):
        assert b.isEnabled(), f"botão {b.text()!r} desabilitado"
        qtbot.mouseClick(b, Qt.LeftButton)  # não pode dar erro
