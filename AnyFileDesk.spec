# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all


def _safe_collect(pkg_name):
    try:
        return collect_all(pkg_name)
    except Exception:
        return [], [], []


mupdf_datas, mupdf_bins, mupdf_hidden = _safe_collect("pymupdf")
p2d_datas, p2d_bins, p2d_hidden = _safe_collect("pdf2docx")
heif_datas, heif_bins, heif_hidden = _safe_collect("pillow_heif")
oxi_datas, oxi_bins, oxi_hidden = _safe_collect("oxipng")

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

EXCLUDED_HEAVY_ML = [
    "onnxruntime",
    "pymupdf_layout",
    "pymupdf4llm",
    "torch",
    "tensorflow",
    "scipy",
    "matplotlib",
    "tkinter",
    "numpy.tests",
    "numpy.testing",
    "numpy.f2py",
    "pytest",
    "unittest",
]

a = Analysis(
    ["src/main.py"],
    pathex=["."],
    binaries=mupdf_bins + p2d_bins + heif_bins + oxi_bins,
    datas=[
        ("assets/AnyFileDesk.ico", "assets"),
        ("assets/AnyFileDesk.png", "assets"),
        ("THIRD_PARTY_LICENSES.txt", "."),
        ("LICENSE", "."),
    ] + mupdf_datas + p2d_datas + heif_datas + oxi_datas,
    hiddenimports=[
        "PIL._tkinter_finder",
        "win32com.client",
        "pythoncom",
        "pywintypes",
        "pymupdf",
        "fitz",
        "pdf2docx",
        "cv2",
        "numpy",
        "fontTools",
        "fontTools.ttLib",
        "docx",
        "mammoth",
        "markdown",
        "img2pdf",
        "pypdf",
        "pillow_heif",
        "oxipng",
        "src.whats_new",
        "src.utils.updater",
    ] + mupdf_hidden + p2d_hidden + heif_hidden + oxi_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDED_HEAVY_ML + EXCLUDED_QT_MODULES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Prune heavy redundant DLLs:
# - opencv_videoio_ffmpeg*.dll (~29 MB duplicate FFmpeg inside OpenCV; pdf2docx never uses video I/O)
# - opengl32sw.dll (~21 MB software OpenGL; pure QWidgets app uses standard Windows raster/GDI)
# - unused Qt6 modules & onnxruntime
_DROP_BIN_SUBSTRINGS = (
    "opencv_videoio_ffmpeg",
    "opengl32sw.dll",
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
    "onnxruntime",
)

def _keep_binary(entry):
    name = entry[0].replace("\\", "/").lower()
    return not any(tok in name for tok in _DROP_BIN_SUBSTRINGS)

def _keep_data(entry):
    name = entry[0].replace("\\", "/").lower()
    if any(tok in name for tok in ("/translations/", "/qml/", "/haarcascades/", "/lbpcascades/", "opencv_videoio_ffmpeg")):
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
