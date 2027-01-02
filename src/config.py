from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

APP_NAME = "AnyFile Desk"
APP_VERSION = "1.1.20"
APP_TAGLINE = "Convert & compress any file — video, audio, images, PDFs & documents"
APP_ID = "AnyFileDesk"
APP_LICENSE = "GNU AGPL v3.0"
APP_REPO_SLUG = "NoobNo3/anyfile-desk"
APP_REPO_URL = f"https://github.com/{APP_REPO_SLUG}"
APP_RELEASES_URL = f"{APP_REPO_URL}/releases"
APP_LATEST_RELEASE_API = f"https://api.github.com/repos/{APP_REPO_SLUG}/releases/latest"

CATEGORY_EXTENSIONS: dict[str, set[str]] = {
    "video": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v", ".ts", ".3gp"},
    "audio": {".mp3", ".m4a", ".wav", ".flac", ".ogg", ".aac", ".wma", ".opus", ".aiff"},
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tif", ".gif", ".ico", ".jfif", ".heic", ".heif", ".avif"},
    "pdf": {".pdf"},
    "document": {".docx", ".doc", ".odt", ".rtf", ".txt", ".md", ".markdown", ".html", ".htm", ".xlsx", ".pptx", ".epub"},
}

CATEGORY_LABELS: dict[str, str] = {
    "video": "Video",
    "audio": "Audio",
    "image": "Image",
    "pdf": "PDF",
    "document": "Document",
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "auto_check_updates": True,
    "last_seen_version": "",
}

_XML_INVALID_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x84\x86-\x9F\uFFFE\uFFFF]")


def sanitize_xml_text(text: str) -> str:
    """Remove NULL bytes, XML-illegal control chars, and invalid surrogates for python-docx."""
    if not text:
        return ""
    cleaned = text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore")
    return _XML_INVALID_RE.sub("", cleaned)


def allowed_size_units_for_bytes(num_bytes: int | None) -> list[str]:
    """Return sensible target-size units based on the queued file size.

    < 1 MB      -> ["KB"]
    1 MB..<1 GB -> ["KB", "MB"]
    >= 1 GB     -> ["KB", "MB", "GB"]
    None / <= 0 -> ["KB", "MB", "GB"]
    """
    if num_bytes is None or num_bytes <= 0:
        return ["KB", "MB", "GB"]
    mb = 1024 * 1024
    gb = 1024 * 1024 * 1024
    if num_bytes < mb:
        return ["KB"]
    if num_bytes < gb:
        return ["KB", "MB"]
    return ["KB", "MB", "GB"]


def smart_size_presets_for_bytes(num_bytes: int | None, category: str) -> tuple[list[tuple[float, str]], tuple[float, str]]:
    """Return smart (presets_list, default_value_and_unit) scaled to the queued file size."""
    if num_bytes is None or num_bytes <= 0:
        if category == "image":
            return [(100.0, "KB"), (200.0, "KB"), (500.0, "KB"), (1.0, "MB")], (200.0, "KB")
        if category == "pdf":
            return [(500.0, "KB"), (1.0, "MB"), (2.0, "MB"), (5.0, "MB")], (2.0, "MB")
        if category == "audio":
            return [(1.0, "MB"), (3.0, "MB"), (5.0, "MB"), (10.0, "MB")], (3.0, "MB")
        return [(5.0, "MB"), (10.0, "MB"), (25.0, "MB"), (100.0, "MB")], (10.0, "MB")

    kb = num_bytes / 1024.0
    mb = num_bytes / (1024.0 * 1024.0)
    gb = num_bytes / (1024.0 * 1024.0 * 1024.0)

    if num_bytes < 1024 * 1024:
        # Sub-1 MB file -> KB only
        def _round_kb(val: float) -> float:
            if val < 10:
                return max(1.0, round(val))
            if val < 100:
                return float(max(5, int(round(val / 5.0) * 5)))
            return float(max(10, int(round(val / 10.0) * 10)))

        raw = [_round_kb(kb * frac) for frac in (0.25, 0.50, 0.70, 0.85)]
        dedup: list[tuple[float, str]] = []
        for v in raw:
            v = min(v, max(1.0, round(kb * 0.95)))
            if v >= 1.0 and (v, "KB") not in dedup:
                dedup.append((v, "KB"))
        if not dedup:
            dedup = [(max(1.0, round(kb * 0.5)), "KB")]
        default_val = _round_kb(kb * 0.65)
        return dedup, (max(1.0, min(default_val, max(1.0, round(kb * 0.95)))), "KB")

    if num_bytes < 1024 * 1024 * 1024:
        # 1 MB .. <1 GB -> KB & MB
        if mb < 3.0:
            presets = [(250.0, "KB"), (500.0, "KB"), (1.0, "MB"), (round(mb * 0.8, 1), "MB")]
            default_pair = (round(max(0.2, mb * 0.6), 1), "MB")
        else:
            candidates = [round(mb * frac, 1) for frac in (0.25, 0.50, 0.70, 0.85)]
            presets = []
            for c in candidates:
                c_clean = float(int(round(c))) if c >= 10 else max(0.5, c)
                if (c_clean, "MB") not in presets:
                    presets.append((c_clean, "MB"))
            default_mb = round(mb * 0.6, 1)
            default_pair = (float(int(round(default_mb))) if default_mb >= 10 else max(0.5, default_mb), "MB")
        # Filter duplicates while preserving order
        seen: set[tuple[float, str]] = set()
        uniq: list[tuple[float, str]] = []
        for p in presets:
            if p not in seen and p[0] > 0:
                seen.add(p)
                uniq.append(p)
        return uniq, default_pair

    # >= 1 GB -> KB, MB, GB
    presets = [
        (250.0, "MB"),
        (500.0, "MB"),
        (round(max(0.5, gb * 0.5), 2), "GB"),
        (round(max(0.8, gb * 0.8), 2), "GB"),
    ]
    return presets, (round(max(0.5, gb * 0.6), 2), "GB")


def get_app_root() -> Path:
    """Return the installed executable folder (frozen) or project root (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def is_portable_mode() -> bool:
    """Return True when running from a portable archive containing portable.flag."""
    return (get_app_root() / "portable.flag").is_file()


def get_user_data_dir() -> Path:
    """Return persistent settings directory (portable folder or %LOCALAPPDATA%\\AnyFileDesk)."""
    if is_portable_mode():
        data_dir = get_app_root() / "data"
    else:
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            data_dir = Path(local_app) / APP_ID
        else:
            data_dir = Path.home() / f".{APP_ID.lower()}"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return data_dir


def get_settings_path() -> Path:
    return get_user_data_dir() / "settings.json"


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    path = get_settings_path()
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception:
            pass
    return data


def save_settings(settings: dict[str, Any]) -> None:
    path = get_settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    except OSError:
        pass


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


















