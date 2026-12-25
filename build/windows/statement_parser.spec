# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for StatementParser (Windows)."""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

datas = [
    ("../../frontend", "frontend"),
    ("../../config/bank_config.json", "config"),
]
datas += collect_data_files("pdfplumber")
datas += collect_data_files("pypdfium2")

hiddenimports = (
    collect_submodules("parsers")
    + collect_submodules("backend")
    + ["webview", "openpyxl", "cv2", "pytesseract", "fitz"]
)

a = Analysis(
    ["../../main.py"],
    pathex=["../.."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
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
    name="StatementParser",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon="../assets/icon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="StatementParser",
)
