# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

pypdfium2_datas, pypdfium2_bins, pypdfium2_hidden = collect_all("pypdfium2")
pypdfium2_raw_datas, pypdfium2_raw_bins, pypdfium2_raw_hidden = collect_all("pypdfium2_raw")

block_cipher = None

a = Analysis(
    ["src/main.py"],
    pathex=["."],
    binaries=pypdfium2_bins + pypdfium2_raw_bins,
    datas=[
        ("assets/AnyFileDesk.ico", "assets"),
        ("assets/AnyFileDesk.png", "assets"),
        ("THIRD_PARTY_LICENSES.txt", "."),
        ("LICENSE", "."),
    ] + pypdfium2_datas + pypdfium2_raw_datas,
    hiddenimports=[
        "PIL._tkinter_finder",
        "win32com.client",
        "pythoncom",
        "pywintypes",
        "docx",
        "mammoth",
        "markdown",
        "pdfplumber",
        "img2pdf",
        "pypdf",
        "src.whats_new",
        "src.utils.updater",
    ] + pypdfium2_hidden + pypdfium2_raw_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "numpy.tests"],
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
    name="AnyFileDesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon="assets/AnyFileDesk.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AnyFileDesk",
)
