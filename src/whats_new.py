from __future__ import annotations

from src.config import APP_VERSION

WHATS_NEW_ENTRIES: list[tuple[str, str, str]] = [
    (
        "bug",
        "Fixed In-App Updater HTTP 403 Rate Limit Error",
        "Switched the built-in update checker from GitHub's 60-request/hour unauthenticated REST API to GitHub's unthrottled /releases/latest web redirect (with automatic API fallback), so clicking Check for updates works reliably on any IP without hitting HTTP 403 rate limits.",
    ),
    (
        "perf",
        "Shrank Windows Installer & Portable Build by ~30 MB",
        "Stripped OpenCV's redundant 29 MB duplicate FFmpeg DLL (opencv_videoio_ffmpeg*.dll) and unused 21 MB software OpenGL DLL (opengl32sw.dll) in PyInstaller, pinned the leaner OpenCV 4.x headless wheel instead of OpenCV 5.1, and increased the solid LZMA2 dictionary to 128 MB — keeping pdf2docx, PyMuPDF Lite, HEIC, AVIF, and OxiPNG intact.",
    ),
    (
        "bug",
        "Resolved PyMuPDF Re-Entrant Lock Deadlock During PDF Merging",
        "Upgraded internal PyMuPDF synchronization to a re-entrant lock and decoupled pre-merge decryption so multi-PDF merges never hang.",
    ),
]

WHATS_NEW_HIGHLIGHTS: list[tuple[str, str]] = [
    (title, desc) for _, title, desc in WHATS_NEW_ENTRIES
]

_SECTION_META: list[tuple[str, str, str]] = [
    ("bug", "Bug Fixes", "#F87171"),
    ("feature", "New Features", "#4ADE80"),
    ("ui", "UI & UX Improvements", "#60A5FA"),
    ("perf", "Size & Performance", "#FBBF24"),
]


def build_whats_new_html(version: str | None = None) -> str:
    ver = (version or APP_VERSION).lstrip("v")
    sections_html: list[str] = []
    for cat_key, heading, accent in _SECTION_META:
        entries = [(t, d) for c, t, d in WHATS_NEW_ENTRIES if c == cat_key]
        if not entries:
            continue
        items = "".join(
            f"<li style='margin-bottom: 9px;'>"
            f"<b style='color:#F8FAFC;'>{title}</b><br>"
            f"<span style='color:#CBD5E1;'>{desc}</span>"
            f"</li>"
            for title, desc in entries
        )
        sections_html.append(
            f"<p style='color:{accent}; font-weight:700; margin: 12px 0 4px 0; font-size: 12.5px; "
            f"letter-spacing: 0.4px; text-transform: uppercase;'>{heading}</p>"
            f"<ul style='padding-left: 18px; margin-top: 4px; margin-bottom: 6px;'>{items}</ul>"
        )
    return (
        f"<div style='font-family: \"Segoe UI\", Arial, sans-serif; font-size: 13px; line-height: 1.5;'>"
        f"<p style='color:#94A3B8; margin-top: 0;'>"
        f"Here is every fix and upgrade in <b style='color:#60A5FA;'>AnyFile Desk v{ver}</b>:</p>"
        f"{''.join(sections_html)}"
        f"</div>"
    )
