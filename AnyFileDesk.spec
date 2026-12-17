# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

pypdfium2_datas, pypdfium2_bins, pypdfium2_hidden = collect_all("pypdfium2")
pypdfium2_raw_datas, pypdfium2_raw_bins, pypdfium2_raw_hidden = collect_all("pypdfium2_raw")

block_cipher = None

EXCLUDED_QT_MODULES = [
    "PySide6.QtNetwork",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtSql",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.QtCharts",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtDBus",
    "PySide6.QtStateMachine",
]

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
    excludes=["tkinter", "matplotlib", "scipy", "numpy.tests", "pytest", "unittest"] + EXCLUDED_QT_MODULES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Prune heavy unused Qt6 binaries & translation packs that PyInstaller hooks pull in automatically
_DROP_BIN_SUBSTRINGS = (
    "opengl32sw.dll",
    "d3dcompiler_47.dll",
    "qt6qml",
    "qt6quick",
    "qt6pdf",
    "qt6network",
    "qt6sql",
    "qt6multimedia",
    "qt6webengine",
    "qt63d",
    "qt6charts",
    "qt6designer",
    "qt6help",
    "qt6opengl",
    "qt6printsupport",
    "qt6positioning",
    "qt6sensors",
    "qt6serialport",
    "qt6test",
    "qt6virtualkeyboard",
    "qt6webchannel",
    "qt6websockets",
    "qt6xml",
    "qt6dbus",
    "qt6statemachine",
    "qt6svg",
)

def _keep_binary(entry):
    name = entry[0].replace("\\", "/").lower()
    if any(tok in name for tok in _DROP_BIN_SUBSTRINGS):
        return False
    return True

def _keep_data(entry):
    name = entry[0].replace("\\", "/").lower()
    if "/translations/" in name or "/qml/" in name:
        return False
    return True

a.binaries = [b for b in a.binaries if _keep_binary(b)]
a.datas = [d for d in a.datas if _keep_data(d)]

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
