# -*- mode: python ; coding: utf-8 -*-
# Gera dist/fabrica (binário único do modo terminal, sem Qt).
# Rodar a partir da raiz: pyinstaller packaging/fabrica-cli.spec
from PyInstaller.utils.hooks import collect_submodules

# on_error: um backend de cofre que não importa nesta máquina não derruba o build
hidden = (collect_submodules("keyring.backends", on_error="warn once")
          + collect_submodules("anthropic", on_error="warn once"))

a = Analysis(
    ["../fabrica/cli/__main__.py"],
    pathex=[".."],
    hiddenimports=hidden,
    datas=[("../fabrica/legal", "fabrica/legal")],
    excludes=["tkinter", "PySide6", "shiboken6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="fabrica", console=True, upx=False)
