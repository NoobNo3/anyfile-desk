from __future__ import annotations

from src.config import APP_VERSION

# Categorized itemized changelog used by both the in-app What's New dialog and
# scripts/release_notes.py for GitHub Releases.
WHATS_NEW_ENTRIES: list[tuple[str, str, str]] = [
    (
        "bug",
        "Overhauled PDF to Editable Word (.docx) Engine with pdf2docx + PyMuPDF",
        "Replaced the custom pdfplumber converter with ArtifexSoftware's pdf2docx + pymupdf-lite layout reconstruction engine (licensed under GNU AGPL-3.0). Digital PDFs now preserve real sections, multi-column layouts, bordered and borderless tables, colors, shading, and inline images while remaining fully editable in Microsoft Word.",
    ),
    (
        "bug",
        "Fixed Video Black Screen & Washed-Out HDR Colors (FFmpeg)",
        "Enforced -pix_fmt yuv420p on all H.264 exports so 10-bit phone recordings and 4:4:4 captures play everywhere (Windows Media Player, WhatsApp, Discord), added automatic HDR10/HLG to SDR tone-mapping with safe fallback, fixed odd-dimension crashes, and switched 2-pass Pass 1 to the standard null muxer.",
    ),
    (
        "bug",
        "Fixed Stripped Album Art on Audio Conversions & Improved Speech Compression",
        "Embedded cover art is now safely preserved when converting MP3, M4A, and FLAC files (with automatic audio-only fallback on unsupported containers), and low-bitrate target-size audio (<64 kbps) automatically switches to mono for clearer voice recordings.",
    ),
    (
        "bug",
        "Fixed Faded Phone Photos, Frozen Animated GIF/WebP & RTF Garbage Text",
        "Image exports now preserve Display P3 ICC color profiles and full multi-frame animation for GIF and WebP, fixed Pillow 13 ICO/32-bit PNG edge cases, and replaced the regex RTF parser with a proper RTF parser that strips font/color tables cleanly.",
    ),
    (
        "feature",
        "PDF Conversion Mode Selector, Split/Extract Pages, Rotate Pages & Password Prompt",
        "Added a PDF to Word mode dropdown (Auto pdf2docx, Microsoft Word/LibreOffice, or Visual Page Copy for scanned PDFs), new Split/Extract Page Range and Rotate Pages tools, and a clean password prompt for user-password-protected PDFs.",
    ),
    (
        "feature",
        "iPhone HEIC/HEIF, Native AVIF, Rust OxiPNG & Modern OPUS Audio Support",
        "Added pillow-heif for iPhone HEIC/HEIF photos, native Pillow AVIF support, Rust-powered pyoxipng for crisp PNG target-size compression, and OPUS output for ultra-compact audio.",
    ),
    (
        "feature",
        "1-Click Optional LibreOffice Engine & Styled DOCX to PDF Fallback",
        "Added a 1-click Install Free LibreOffice button inside the Engines dialog (via winget) for full offline Word, Excel, PowerPoint, and ODT to PDF fidelity without bloating the installer, plus a styled python-docx to HTML/Edge fallback and native EPUB to PDF support.",
    ),
    (
        "perf",
        "Compact pymupdf-lite Packaging & Faster WebM Encoding",
        "Bundled pymupdf-lite instead of full PyMuPDF+ONNX (saving 100+ MB of AI bloat), removed duplicate pypdfium2 and pdfplumber libraries, added multi-threaded VP9 WebM encoding (-row-mt 1 -cpu-used 4), and fixed windowless stdout handling for frozen builds.",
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
