# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for macOS (.app bundle, tray-only / no Dock icon)

import sys
sys.path.insert(0, SPECPATH)
from version import __version__

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        "watchdog.observers",
        "watchdog.observers.fsevents",
        "watchdog.tricks",
        "PIL",
        "PIL.Image",
        "platformdirs",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Klipshare",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Klipshare",
)

app = BUNDLE(
    coll,
    name="Klipshare.app",
    bundle_identifier="com.klipshare.Klipshare",
    info_plist={
        # Hide from Dock; show only in the system tray / menu bar
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": "1",
        "NSHumanReadableCopyright": "",
    },
)
