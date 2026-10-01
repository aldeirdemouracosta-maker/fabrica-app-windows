# -*- mode: python ; coding: utf-8 -*-
# Gera dist/FabricaApp/FabricaApp.exe  (rodar a partir da raiz: pyinstaller packaging/fabrica.spec)
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("keyring.backends") + collect_submodules("anthropic")

a = Analysis(
    ["../run.py"],
    pathex=[".."],
    hiddenimports=hidden,
    datas=[("../fabrica/assets", "fabrica/assets"), ("../fabrica/legal", "fabrica/legal")],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtMultimedia"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FabricaApp",
          console=False, upx=False, icon="app.ico")
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="FabricaApp")
