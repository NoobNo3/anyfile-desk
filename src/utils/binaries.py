from __future__ import annotations

import os
import platform
import re
import shutil
import sys
from pathlib import Path

from src.config import get_app_root
from src.utils.subprocess_helper import run_silent


def _candidate_bin_dirs() -> list[Path]:
    root = get_app_root()
    dirs = [
        root / "bin",
        root / "bin" / "qpdf",
        root / "vendor" / "bin",
        root / "vendor" / "bin" / "qpdf",
    ]
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        dirs.append(Path(local_app) / "AnyFileDesk" / "bin")
        dirs.append(Path(local_app) / "AnyFileDesk" / "bin" / "qpdf")
        dirs.append(Path(local_app) / "ConverterStudio" / "bin")
    return dirs


def find_executable(name: str, extra_paths: list[Path] | None = None) -> str | None:
    exe_name = f"{name}.exe" if sys.platform == "win32" and not name.lower().endswith(".exe") else name
    for d in _candidate_bin_dirs():
        candidate = d / exe_name
        if candidate.is_file():
            return str(candidate)
    if extra_paths:
        for p in extra_paths:
            if p.is_file():
                return str(p)
    found = shutil.which(name) or shutil.which(exe_name)
    return found


def find_ffmpeg() -> str | None:
    return find_executable("ffmpeg")


def find_ffprobe() -> str | None:
    return find_executable("ffprobe")


def find_qpdf() -> str | None:
    return find_executable("qpdf")


def find_libreoffice() -> str | None:
    extras: list[Path] = []
    if sys.platform == "win32":
        for base in (
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if base:
                extras.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
                extras.append(Path(base) / "Programs" / "LibreOffice" / "program" / "soffice.exe")
    return find_executable("soffice", extras)


def find_ms_edge() -> str | None:
    extras: list[Path] = []
    if sys.platform == "win32":
        for base in (
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ):
            if base:
                extras.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    return find_executable("msedge", extras)


def is_ms_word_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"):
            return True
    except OSError:
        return False


def is_winget_available() -> bool:
    if sys.platform != "win32":
        return False
    return bool(shutil.which("winget") or shutil.which("winget.exe"))


def install_libreoffice_via_winget() -> tuple[bool, str]:
    """Install official free LibreOffice via Windows winget for high-fidelity offline Office -> PDF."""
    if sys.platform != "win32":
        return False, "Automatic LibreOffice installation via winget is supported on Windows 10/11 only."
    winget = shutil.which("winget") or shutil.which("winget.exe")
    if not winget:
        return False, "Windows winget was not found on this PC. Download LibreOffice from libreoffice.org."

    rc, out, err = run_silent(
        [
            winget,
            "install",
            "-e",
            "--id",
            "TheDocumentFoundation.LibreOffice",
            "--accept-package-agreements",
            "--accept-source-agreements",
            "--silent",
        ],
        timeout=600,
    )
    if find_libreoffice():
        return True, "LibreOffice installed and detected! Offline Office -> PDF is now active."
    if rc == 0:
        return True, "LibreOffice installed successfully! Restart AnyFile Desk if it does not appear immediately."
    detail = (err or out or f"Exit code {rc}").strip()
    return False, f"LibreOffice install did not complete ({detail[:220]})."


def detect_ffmpeg_version() -> str:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return "Not detected"
    try:
        rc, out, err = run_silent([ffmpeg, "-version"], timeout=5)
        text = out or err
        if rc == 0 and text:
            first_line = text.splitlines()[0].strip()
            m = re.search(r"ffmpeg version\s+([^\s]+)", first_line, re.IGNORECASE)
            if m:
                ver = m.group(1)
                ver = re.sub(r"-essentials_build.*$", "", ver, flags=re.IGNORECASE)
                ver = re.sub(r"-full_build.*$", "", ver, flags=re.IGNORECASE)
                return ver
            return first_line[:36]
    except Exception:
        pass
    return "Bundled"


def detect_qpdf_version() -> str:
    qpdf = find_qpdf()
    if not qpdf:
        return "Not detected"
    try:
        rc, out, err = run_silent([qpdf, "--version"], timeout=5)
        text = out or err
        if rc == 0 and text:
            first_line = text.splitlines()[0].strip()
            m = re.search(r"version\s+([0-9][^\s]*)", first_line, re.IGNORECASE)
            if m:
                return m.group(1)
            return first_line[:36]
    except Exception:
        pass
    return "Bundled"


def detect_pymupdf_version() -> str:
    try:
        import pymupdf
        return str(getattr(pymupdf, "__version__", "Installed"))
    except Exception:
        try:
            import fitz
            return str(getattr(fitz, "__version__", "Installed"))
        except Exception:
            return "Not detected"


def detect_pdf2docx_version() -> str:
    try:
        import pdf2docx
        return str(getattr(pdf2docx, "__version__", "Installed"))
    except Exception:
        return "Not detected"


def get_detailed_engine_versions() -> list[tuple[str, str]]:
    """Return compact (label, version) pairs for the Vela-style About dialog."""
    rows: list[tuple[str, str]] = [
        ("Python", platform.python_version()),
    ]
    try:
        import PySide6
        from PySide6.QtCore import qVersion
        rows.append(("PySide6 / Qt", f"{PySide6.__version__} (Qt {qVersion()})"))
    except Exception:
        rows.append(("PySide6 / Qt", "Installed"))

    rows.append(("FFmpeg", detect_ffmpeg_version()))
    rows.append(("qpdf", detect_qpdf_version()))
    rows.append(("PyMuPDF", detect_pymupdf_version()))
    rows.append(("pdf2docx", detect_pdf2docx_version()))

    try:
        import PIL
        rows.append(("Pillow", PIL.__version__))
    except Exception:
        rows.append(("Pillow", "Not detected"))

    try:
        import pillow_heif
        rows.append(("pillow-heif", str(getattr(pillow_heif, "__version__", "Installed"))))
    except Exception:
        rows.append(("pillow-heif", "Optional"))

    return rows


def get_engine_status() -> list[tuple[str, bool, str]]:
    """Return human-readable readiness status for the Engine Inspector dialog."""
    status: list[tuple[str, bool, str]] = []

    ffmpeg = find_ffmpeg()
    ff_ver = detect_ffmpeg_version() if ffmpeg else ""
    status.append((
        "FFmpeg (Video, Audio, HDR & Media Probing)",
        bool(ffmpeg),
        f"v{ff_ver} — {ffmpeg}" if ffmpeg else "Not found (run fetch_engines.ps1 or reinstall)",
    ))

    try:
        import PIL
        from PIL import features
        extras = []
        try:
            import pillow_heif
            extras.append(f"HEIC v{getattr(pillow_heif, '__version__', '?')}")
        except ImportError:
            pass
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            if features.check("avif"):
                extras.append("AVIF")
        try:
            import oxipng  # noqa: F401
            extras.append("OxiPNG")
        except ImportError:
            pass
        extra_str = f" + {', '.join(extras)}" if extras else ""
        status.append(("Image Engine (Pillow + HEIC/AVIF/OxiPNG)", True, f"Built-in v{PIL.__version__}{extra_str}"))
    except ImportError:
        status.append(("Image Engine (Pillow)", False, "Missing Python package"))

    mupdf_ver = detect_pymupdf_version()
    pdf2docx_ver = detect_pdf2docx_version()
    has_pdf_core = mupdf_ver != "Not detected"
    if has_pdf_core:
        p2d_note = f" + pdf2docx v{pdf2docx_ver}" if pdf2docx_ver != "Not detected" else " (pdf2docx missing)"
        status.append(("PDF & Layout Engine (PyMuPDF + pdf2docx)", True, f"PyMuPDF v{mupdf_ver}{p2d_note}"))
    else:
        try:
            import pypdf
            status.append(("PDF Engine (pypdf fallback)", True, f"pypdf v{pypdf.__version__} (install pymupdf-lite + pdf2docx for full PDF->DOCX)"))
        except ImportError:
            status.append(("PDF Engine", False, "Missing PDF engine packages"))

    qpdf = find_qpdf()
    qpdf_ver = detect_qpdf_version() if qpdf else ""
    status.append((
        "qpdf (PDF Optimizer & Unlocker)",
        bool(qpdf),
        f"v{qpdf_ver} — {qpdf}" if qpdf else "Optional — fallback to PyMuPDF only",
    ))

    word_ok = is_ms_word_available()
    lo_path = find_libreoffice()
    edge_path = find_ms_edge()
    if word_ok and lo_path:
        doc_detail = f"Microsoft Word COM + LibreOffice ({lo_path}) + Styled Built-in Fallback"
    elif word_ok:
        doc_detail = "Microsoft Word COM (Native Fidelity) + Styled Built-in Fallback"
    elif lo_path:
        doc_detail = f"LibreOffice Headless ({lo_path}) + Styled Built-in Fallback"
    elif edge_path:
        doc_detail = "Styled DOCX -> HTML + Silent Windows Edge PDF (Install LibreOffice below for full Office fidelity)"
    else:
        doc_detail = "Built-in Python DOCX / RTF / MD / HTML converter"
    status.append(("Office & Document Engine (DOCX / RTF / ODT / XLSX / PPTX)", True, doc_detail))

    return status
