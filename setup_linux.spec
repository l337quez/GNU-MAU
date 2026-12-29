# -*- mode: python ; coding: utf-8 -*-
import os

base_path = os.path.abspath(SPECPATH)

datas = [
    (os.path.join(base_path, 'assets'), 'assets'),
    (os.path.join(base_path, 'themes'), 'themes'),
    (os.path.join(base_path, 'fontawesome-free-6.5.2-desktop'), 'fontawesome-free-6.5.2-desktop'),
    (os.path.join(base_path, 'version.txt'), '.'),
]

hiddenimports = [
    'PySide6.QtXml',
    'PySide6.QtOpenGL',
    'PySide6.QtSvg',
    'PySide6.QtDBus',
    'mongita',
    'pymongo',
    'bson',
    'markdown2',
    'dotenv',
    'qtpynodeeditor',
    'i18n',
    'kanban_view',
    'notes_cards_view',
    'mindmap_builder',
    'project_reminder_tab',
    'project_vault_tab',
    'data_transfer',
]

a = Analysis(
    ['main.py'],
    pathex=[base_path],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='gnu-mau',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app/mau.png',
)
