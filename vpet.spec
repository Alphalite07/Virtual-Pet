# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VPet: one-file, windowed, custom icon.

Build with:  python scripts/build_exe.py   (regenerates the icon first)
"""
from pathlib import Path

root = Path(SPECPATH)

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "asset" / "packs"), "asset/packs")],
    hiddenimports=["PyQt6.QtMultimedia"],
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
    name="VPet",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(root / "asset" / "vpet.ico"),
)
