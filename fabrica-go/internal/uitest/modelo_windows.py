# Teste de tela de programa do Windows com pywinauto: abre o .exe, acha os
# botões pelo nome e clica como uma pessoa. Só roda no Windows.
import sys
import pathlib

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="pywinauto só funciona no Windows")

EXE = pathlib.Path(__file__).resolve().parents[1] / "bin" / "Release" / "MeuApp.exe"  # ajuste o caminho


@pytest.fixture
def app():
    from pywinauto import Application

    a = Application(backend="uia").start(str(EXE))
    yield a
    a.kill()


def test_botao_entrar(app):
    janela = app.window(title_re=".*")  # ajuste para o título da janela
    janela.wait("ready", timeout=15)
    janela.child_window(title="Entrar", control_type="Button").click_input()
    assert janela.child_window(title="Entrou!", control_type="Text").exists(timeout=5)
