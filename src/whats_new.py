from __future__ import annotations

from src.config import APP_VERSION

# Categorized itemized changelog used by both the in-app What's New dialog and
# scripts/release_notes.py for GitHub Releases.
# Categories: "bug" (Bug Fixes), "ui" (UI & UX Improvements), "perf" (Size & Performance), "feature" (New Features)
WHATS_NEW_ENTRIES: list[tuple[str, str, str]] = [
    (
        "bug",
        "True Editable PDF to Word (.docx) Conversion",
        "Previously, PDF pages containing logos, barcodes, or bordered tables were flattened into non-editable PNG images inside Word. Digital PDFs now convert into real, editable Word paragraphs (preserving font size, bold/italic, and alignment) and real editable Word tables with clean borders and header shading, cropping only small logos or barcodes while reserving full-page image fallback strictly for genuinely scanned pages.",
    ),
    (
        "bug",
        "Blank or Missing-Text Protection on Copy-Restricted PDFs",
        "External Microsoft Word and LibreOffice outputs are now strictly checked against the source PDF's text count after unlocking with qpdf, automatically rejecting blank documents and falling back to the built-in editable layout builder.",
    ),
    (
        "perf",
        "Dramatically Smaller Windows Installer & Portable Build",
        "Eliminated the redundant 144 MB ffprobe.exe binary by reading media duration and resolution natively through ffmpeg.exe, trimmed unused PySide6/Qt6 DLLs and translation packs in PyInstaller, and combined solid LZMA2 Ultra64 compression to shrink downloads significantly.",
    ),
    (
        "ui",
        "Moved What's New Beside Check for Updates in About",
        "Placed the What's new button directly next to Check for updates inside the Software Updates card so checking updates, installing updates, and reviewing release highlights stay grouped together.",
    ),
    (
        "ui",
        "Removed Redundant Select Components Screen From Installer",
        "Removed the locked Select Components wizard step so all required offline engines (AnyFile Desk Core, FFmpeg, and qpdf) install automatically with fewer clicks.",
    ),
    (
        "ui",
        "Polished Included Open-Source Engines Installer Screen",
        "Removed repetitive '100%' wording from the pre-install engine overview while keeping clear explanations of each bundled open-source engine.",
    ),
    (
        "ui",
        "Detailed Itemized Release Notes on GitHub Releases",
        "Replaced single-line batch summaries on GitHub Releases with clear, itemized bullet points grouped by Bug Fixes, UI & UX Improvements, and Performance & Size Optimizations.",
    ),
]

# Backward-compatible 2-tuple view
WHATS_NEW_HIGHLIGHTS: list[tuple[str, str]] = [
    (title, desc) for _, title, desc in WHATS_NEW_ENTRIES
]

_SECTION_META: list[tuple[str, str, str]] = [
    ("bug", "Bug Fixes", "#F87171"),
    ("ui", "UI & UX Improvements", "#60A5FA"),
    ("perf", "Size & Performance", "#FBBF24"),
    ("feature", "New Features", "#4ADE80"),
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
        f"Here is every fix and improvement in <b style='color:#60A5FA;'>AnyFile Desk v{ver}</b>:</p>"
        f"{''.join(sections_html)}"
        f"</div>"
    )
