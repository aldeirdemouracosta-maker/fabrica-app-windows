# -*- mode: python ; coding: utf-8 -*-
a = Analysis(['run.py'], pathex=[], binaries=[], datas=[('config','config'), ('app/ui/assets','app/ui/assets'), ('docs/USER-GUIDE.md','docs'), ('docs/GUIA-DESKTOP.md','docs'), ('docs/AUDITORIA-CONTROLES.md','docs'), ('knowledge','knowledge')], hiddenimports=['keyring.backends.Windows'], hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Fabrica-App', debug=False, bootloader_ignore_signals=False, strip=False, upx=True, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name='Fabrica-App')
