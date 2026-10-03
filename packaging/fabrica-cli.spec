# -*- mode: python ; coding: utf-8 -*-
# Gera dist/fabrica/ (pasta com o executável "fabrica" e a subpasta _internal), sem Qt.
# Formato pasta, não arquivo único: não descompacta nada em /tmp a cada execução (mais rápido e
# sem o erro "Failed to extract libpython" quando /tmp está cheio ou com restos antigos).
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
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="fabrica", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="fabrica")
