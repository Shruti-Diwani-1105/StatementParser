# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for StatementParser (macOS .app)."""

import os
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

target_arch = os.environ.get("PYINSTALLER_TARGET_ARCH", None)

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
    upx=False,
    console=False,
    target_arch=target_arch,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="StatementParser",
)

app = BUNDLE(
    coll,
    name="StatementParser.app",
    icon="../assets/icon.icns",
    bundle_identifier="com.statementparser.desktop",
    info_plist={
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1.0.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
        "NSDesktopFolderUsageDescription": "Access bank statement PDFs and save exported Excel files on your Desktop.",
        "NSDocumentsFolderUsageDescription": "Access bank statement PDFs and save exported Excel files in Documents.",
        "NSDownloadsFolderUsageDescription": "Access downloaded bank statement PDFs.",
    },
)
