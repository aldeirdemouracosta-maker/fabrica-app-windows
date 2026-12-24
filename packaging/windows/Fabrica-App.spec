# -*- mode: python ; coding: utf-8 -*-
import os
ROOT = os.path.abspath(os.path.join(SPECPATH, '..', '..'))
a = Analysis([os.path.join(ROOT, 'run.py')], pathex=[ROOT], binaries=[], datas=[(os.path.join(ROOT, 'knowledge'), 'knowledge')], hiddenimports=['keyring.backends.Windows'], hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Fabrica-App', debug=False, bootloader_ignore_signals=False, strip=False, upx=True, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name='Fabrica-App')
