from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "AnyFile Desk"
APP_VERSION = "1.0.0"
APP_TAGLINE = "Convert & compress any file — video, audio, images, PDFs & documents"
APP_ID = "AnyFileDesk"
APP_LICENSE = "GNU GPL v3.0"
APP_REPO_URL = "https://github.com/NoobNo3/anyfile-desk"

CATEGORY_EXTENSIONS: dict[str, set[str]] = {
    "video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v", ".ts", ".3gp"},
    "audio": {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac", ".wma", ".opus", ".aiff"},
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".ico", ".jfif"},
    "pdf": {".pdf"},
    "document": {".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".rtf"},
}

CATEGORY_LABELS: dict[str, str] = {
    "video": "Video",
    "audio": "Audio",
    "image": "Image",
    "pdf": "PDF",
    "document": "Document",
}


def get_app_root() -> Path:
    """Return the installed executable folder (frozen) or project root (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(relative: str) -> Path:
    """Resolve bundled static assets in both PyInstaller and dev modes."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_path = Path(sys._MEIPASS) / relative
        if meipass_path.exists():
            return meipass_path
    return get_app_root() / relative


def detect_category(file_path: str | Path) -> str | None:
    ext = Path(file_path).suffix.lower()
    for category, exts in CATEGORY_EXTENSIONS.items():
        if ext in exts:
            return category
    return None


def unique_output_path(directory: Path, stem: str, suffix: str, ext: str) -> Path:
    """Build a non-colliding output path so source files are never overwritten."""
    ext_clean = ext if ext.startswith(".") else f".{ext}"
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{suffix}{ext_clean}"
    if not candidate.exists():
        return candidate
    idx = 1
    while True:
        candidate = directory / f"{stem}{suffix}_{idx}{ext_clean}"
        if not candidate.exists():
            return candidate
        idx += 1


def format_bytes(num_bytes: int | float) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{size:.2f} {unit}" if unit in ("MB", "GB") else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.2f} GB"
