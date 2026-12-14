# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Windcros (Windows onedir, macOS .app, Linux onedir)."""
import os
import sys

from PyInstaller.utils.hooks import collect_all

datas = [("assets", "assets")]
binaries = []
hiddenimports = []
for pkg in ("PyQt6.QtWebEngineWidgets", "PyQt6.QtWebEngineCore", "PyQt6.QtWebChannel", "PyQt6.QtSvg"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

icon = "assets/windcros.ico" if sys.platform == "win32" else "assets/icon-256.png"

a = Analysis(
    ["src/main.py"],
    pathex=["src"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["windcros.app", "windcros.main_window", "windcros.pages"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="Windcros",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Windcros",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Windcros.app",
        icon=icon,
        bundle_identifier="org.windcros.browser",
        info_plist={
            "CFBundleName": "Windcros",
            "CFBundleDisplayName": "Windcros",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
