from __future__ import annotations

from src.config import APP_VERSION

# Structured highlights shown in the "What's New" dialog on first launch after an update
# and anytime via About -> What's new.
WHATS_NEW_HIGHLIGHTS: list[tuple[str, str]] = [
    (
        "Smaller Offline Windows Installer",
        "Upgraded installer compression to solid LZMA2 Ultra64 and locked all core engines "
        "(FFmpeg & qpdf) with a dedicated Included Open-Source Engines info screen.",
    ),
    (
        "Bulletproof PDF to Word (.docx) Conversion",
        "Fixed the XML control-character crash in the Document tab and unified PDF to DOCX "
        "conversion across both tabs. Secured PDFs are now automatically decrypted with qpdf, "
        "and complex tables, barcodes, or missing subset fonts fall back to sharp 200 DPI "
        "rendering so pages are never blank.",
    ),
    (
        "Smart Compression Size Units",
        "Target-size unit dropdowns and quick presets across Video, Audio, Image, and PDF now "
        "adapt automatically to your loaded file size (KB only for files under 1 MB, KB & MB "
        "under 1 GB, and KB / MB / GB for larger files).",
    ),
    (
        "Vela-Style About Window & 1-Click Auto-Updater",
        "Displays live app and bundled engine versions (Python, PySide6/Qt, FFmpeg, qpdf), adds "
        "an automatic update check toggle, and supports silent 1-click download and installation "
        "right inside AnyFile Desk.",
    ),
    (
        "In-App What's New Changelog",
        "Automatically highlights fixes and improvements on the first launch after every update, "
        "and stays accessible anytime from About -> What's new.",
    ),
]


def build_whats_new_html(version: str | None = None) -> str:
    ver = (version or APP_VERSION).lstrip("v")
    items_html = []
    for title, desc in WHATS_NEW_HIGHLIGHTS:
        items_html.append(
            f"<li style='margin-bottom: 10px;'>"
            f"<b style='color:#F8FAFC;'>{title}</b><br>"
            f"<span style='color:#CBD5E1;'>{desc}</span>"
            f"</li>"
        )
    return (
        f"<div style='font-family: \"Segoe UI\", Arial, sans-serif; font-size: 13px; line-height: 1.5;'>"
        f"<p style='color:#94A3B8; margin-top: 0;'>"
        f"Here is what changed in <b style='color:#60A5FA;'>AnyFile Desk v{ver}</b>:</p>"
        f"<ul style='padding-left: 18px; margin-top: 8px;'>{''.join(items_html)}</ul>"
        f"</div>"
    )
