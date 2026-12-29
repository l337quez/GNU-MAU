# -*- mode: python ; coding: utf-8 -*-

import os

block_cipher = None

base_path = os.path.abspath(SPECPATH)

a = Analysis(
    [os.path.join(base_path, 'main.py')],
    pathex=[base_path],
    binaries=[],
    datas=[
        (os.path.join(base_path, 'assets'), 'assets'),
        (os.path.join(base_path, 'themes'), 'themes'),
        (os.path.join(base_path, 'fontawesome-free-6.5.2-desktop'), 'fontawesome-free-6.5.2-desktop'),
        (os.path.join(base_path, 'version.txt'), '.'),
    ],
    hiddenimports=[
        'PySide6.QtXml',
        'PySide6.QtOpenGL',
        'PySide6.QtSvg',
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
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GNU Mau',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/app/mau.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GNU Mau',
)
