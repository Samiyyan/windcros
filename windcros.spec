# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Windcros (Windows onedir, macOS .app, Linux onedir)."""
import os
import sys

from PyInstaller.utils.hooks import collect_all

# Single source of truth for the version: repo-root VERSION (also read at
# runtime by windcros.__init__ via the bundled copy in datas).
VERSION_STR = open(os.path.join(SPECPATH, "VERSION"), encoding="utf-8").read().strip()
_vparts = tuple(int(p) for p in VERSION_STR.split(".")[:3])
_vparts = _vparts + (0,) * (4 - len(_vparts))
_version_file = os.path.join(SPECPATH, "version_info.txt")
with open(_version_file, "w", encoding="utf-8") as _fh:
    _fh.write(
        "VSVersionInfo(ffi=FixedFileInfo(filevers=%s,prodvers=%s,mask=0x3f,flags=0x0,"
        "OS=0x40004,type=0x1,subtype=0x0,date=(0,0)),kids=[StringFileInfo([StringTable("
        "'040904B0',[StringStruct('FileVersion','%s'),StringStruct('ProductVersion','%s'),"
        "StringStruct('ProductName','Windcros')])]),VarFileInfo([VarStruct('Translation',0x409,1200)])])"
        % (_vparts, _vparts, VERSION_STR, VERSION_STR)
    )

datas = [("assets", "assets"), ("VERSION", ".")]
binaries = []
hiddenimports = []
for pkg in ("PyQt6.QtWebEngineWidgets", "PyQt6.QtWebEngineCore", "PyQt6.QtWebChannel", "PyQt6.QtSvg", "pypresence"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

if sys.platform == "win32":
    icon = "assets/windcros.ico"
elif sys.platform == "darwin":
    # PyInstaller BUNDLE requires a real .icns (a PNG only works if Pillow
    # happens to be installed to convert it — don't rely on that in CI).
    icon = "assets/windcros.icns"
else:
    icon = "assets/icon-256.png"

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
    version_file=_version_file if sys.platform == "win32" else None,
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
            "CFBundleShortVersionString": VERSION_STR,
            "CFBundleVersion": VERSION_STR,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
