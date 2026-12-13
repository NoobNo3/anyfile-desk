from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from src.config import get_app_root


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
        for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", "")):
            if base:
                extras.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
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


def get_engine_status() -> list[tuple[str, bool, str]]:
    """Return human-readable readiness status for the Engine Inspector dialog."""
    status: list[tuple[str, bool, str]] = []

    ffmpeg = find_ffmpeg()
    status.append(("FFmpeg (Video & Audio)", bool(ffmpeg), ffmpeg or "Not found (run fetch_engines.ps1 or reinstall)"))

    ffprobe = find_ffprobe()
    status.append(("FFprobe (Media Analysis)", bool(ffprobe), ffprobe or "Not found"))

    try:
        import PIL
        status.append(("Pillow (Images)", True, f"Built-in v{PIL.__version__}"))
    except ImportError:
        status.append(("Pillow (Images)", False, "Missing Python package"))

    try:
        import pypdf
        status.append(("pypdf (PDF Core)", True, f"Built-in v{pypdf.__version__}"))
    except ImportError:
        status.append(("pypdf (PDF Core)", False, "Missing Python package"))

    qpdf = find_qpdf()
    status.append(("qpdf (PDF Optimizer)", bool(qpdf), qpdf or "Optional — fallback to pypdf only"))

    try:
        import pypdfium2
        status.append(("PDFium / pypdfium2 (PDF Render)", True, "Built-in (Apache 2.0)"))
    except ImportError:
        status.append(("PDFium / pypdfium2 (PDF Render)", False, "Missing Python package"))

    word_ok = is_ms_word_available()
    lo_path = find_libreoffice()
    edge_path = find_ms_edge()
    if word_ok:
        doc_detail = "Microsoft Word COM (Pixel-Perfect) + Built-in Fallback"
    elif lo_path:
        doc_detail = f"LibreOffice ({lo_path}) + Built-in Fallback"
    elif edge_path:
        doc_detail = "Mammoth + Silent Windows Edge PDF + pdfplumber"
    else:
        doc_detail = "Built-in Python text/HTML/DOCX converter"
    status.append(("Document Engine (DOCX / PDF / MD)", True, doc_detail))

    return status
