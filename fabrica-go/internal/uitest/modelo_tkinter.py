# Teste de tela com tkinter: acha os botões pelo texto e chama invoke().
import sys
import pathlib
import tkinter as tk

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app import App  # noqa: E402  (troque pelo nome real da classe/janela)


def widgets(root):
    for w in root.winfo_children():
        yield w
        yield from widgets(w)


def botao(root, texto):
    for w in widgets(root):
        if isinstance(w, tk.Button) and w.cget("text") == texto:
            return w
    raise AssertionError(f"botão {texto!r} não encontrado")


@pytest.fixture
def janela():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela disponível para o tkinter")
    root.withdraw()  # não mostra a janela
    app = App(root)
    yield root, app
    root.destroy()


def test_botao_entrar(janela):
    root, app = janela
    botao(root, "Entrar").invoke()
    root.update()
    assert app.msg.cget("text") == "Entrou!"
