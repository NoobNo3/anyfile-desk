# Changelog

All notable changes to **AnyFile Desk** will be documented in this file.

## [1.2.0] - 2026-12-17
### Fixed
- **Overhauled PDF to Editable Word (.docx) Engine (`pdf2docx` + `PyMuPDF Lite`):** Replaced the custom `pdfplumber` layout script with ArtifexSoftware's `pdf2docx` + `pymupdf-lite` geometry reconstruction engine (under GNU AGPL-3.0) so digital PDFs keep real editable paragraphs, multi-column sections, bordered & borderless tables, colors, shading, and inline images.
- **Video Playback & HDR Fixes (`FFmpeg`):** Enforced `-pix_fmt yuv420p` on all H.264 exports (preventing black screens on 10-bit/4:4:4 clips), added automatic HDR10/HLG to SDR tone-mapping with safe retry, fixed odd-dimension crashes, and switched 2-pass Pass 1 to the standard `-f null` muxer.
- **Audio Cover Art & Low-Bitrate Speech:** Preserves embedded album artwork on MP3, M4A, and FLAC conversions (with safe `-vn` retry), wraps AAC in M4A, and switches to mono below `64 kbps` for clearer compressed voice notes.
- **Image Color Accuracy, Animation & RTF Parsing:** Preserves Display P3 ICC profiles and animated GIF/WebP frames, fixes Pillow 13 ICO/32-bit PNG edge cases, and replaces regex RTF stripping with a proper state-machine RTF parser.

### Added
- **PDF Toolkit Expansion:** Added a PDF → Word **Conversion Mode** selector (`Auto pdf2docx`, `Word/LibreOffice`, `Visual Page Copy`), **Split / Extract Page Range**, **Rotate PDF Pages**, and a clean password dialog for user-password-protected PDFs.
- **Modern Media & Image Formats:** Added iPhone **HEIC / HEIF** (`pillow-heif`), native **AVIF**, Rust-powered **OxiPNG** PNG compression (`pyoxipng`), and **OPUS** audio output.
- **1-Click Optional LibreOffice Engine & EPUB Support:** Added a 1-click **Install Free LibreOffice** button in the **Engines** dialog (via `winget`) for full offline Office (`DOCX / DOC / ODT / RTF / XLSX / PPTX`) → PDF conversion without bloating the installer, plus a styled `python-docx` → HTML/Edge fallback and native EPUB → PDF export.

### Changed
- **Relicensed to GNU AGPL-3.0:** Updated `LICENSE` and `THIRD_PARTY_LICENSES.txt` to GNU AGPL-3.0 for full legal open-source compliance with `PyMuPDF Lite`.
- **Lean Packaging & CI Hardening:** Bundled `pymupdf-lite` with `pdf2docx --no-deps` (avoiding 100+ MB ONNX runtime bloat), dropped `pypdfium2` and `pdfplumber`, preserved Windows rendering DLLs (`d3dcompiler_47.dll`, `opengl32sw.dll`), and added windowless `stdout`/`stderr` protection in `src/main.py`.

## [1.1.2] - 2026-12-17
### Fixed
- **True Editable PDF to Word (.docx):** Rebuilt the PDF to DOCX converter so digital PDFs, tables, and reports convert into real, editable Word paragraphs and formatted Word tables (with cropped inline logos/barcodes) instead of flat images. Strictly validates external Word/LibreOffice outputs so blank outputs are rejected, and reserves full-page visual fallback strictly for genuinely scanned image-only pages.
- **Much Smaller Windows Installer & Portable Build:** Removed the redundant 144 MB `ffprobe.exe` binary by probing media metadata directly through `ffmpeg.exe`, pruned unused PySide6/Qt6 DLLs and translation packs in `AnyFileDesk.spec`, and fixed `qpdf` staging into `vendor/bin/qpdf/`.

### Improved
- **About Window Layout:** Moved the **What's new** button right beside **Check for updates** inside the Software Updates card.
- **Cleaner Windows Installer Wizard:** Completely removed the redundant **Select Components** wizard page (all offline engines install automatically) and removed unnecessary `100%` phrasing from `INCLUDED_ENGINES.txt`.

## [1.1.0] - 2026-12-17
### Added
- **Vela-Style About Window & 1-Click Auto-Updater:** Displays live app and bundled engine versions (Python, PySide6/Qt, FFmpeg, qpdf, pypdf, Pillow), adds an automatic startup update check toggle, and supports silent 1-click update downloads and installation.
- **In-App What's New Welcome Screen:** Shows release highlights automatically on the first launch after upgrading and anytime via **About → What's new**.
- **Included Open-Source Engines Installer Screen:** Added a dedicated wizard page explaining AnyFile Desk Core, FFmpeg, and qpdf, and locked required engine components so nothing can be accidentally unchecked.
- **Community & Signing Policies:** Added `CODE_OF_CONDUCT.md`, `ACCESSIBILITY.md`, and `CODE_SIGNING.md`.

### Improved
- **Smaller Offline Windows Installer:** Upgraded Inno Setup packaging to `Compression=lzma2/ultra64` with `SolidCompression=yes` for a significantly smaller `.exe` download.
- **Smart Compression Size Units:** Dynamically filters target-size units (`KB` only under 1 MB, `KB / MB` under 1 GB, `KB / MB / GB` at 1 GB+) and scales quick presets across Video, Audio, Image, and PDF compression.
- **GitHub Releases & README Downloads:** Renamed the installer asset to `AnyFileDesk-Installer-<version>-x64.exe` so it sorts above the Portable `.zip`, added clickable direct-download links to `README.md`, and auto-updated those links on every release.

### Fixed
- **Document Tab PDF → DOCX XML Crash:** Stripped NULL bytes and XML-incompatible control characters and unified PDF → DOCX conversion across both the Document and PDF tabs.
- **Blank / Missing-Font PDF → DOCX Output:** Automatically decrypts restricted PDFs with bundled `qpdf`, validates external Word/LibreOffice output, and falls back to crisp 200 DPI page rendering whenever embedded subset fonts, tables, or barcodes cannot reflow cleanly.
- **Removed Broken Auto-Screenshots:** Cleaned up the broken font-box screenshot assets and capture workflow.

## [1.0.0] - 2026-12-13
### Added
- **Universal Dark-Mode Windows Desktop App** built with Python & PySide6.
- **Smart Auto-Detect & Multi-File Batch Queue** with drag-and-drop support and custom output folders.
- **Video Engine (FFmpeg):** 2-pass Target File Size (MB), Resolution Scaling (1080p–144p), Format Conversion (MP4, MKV, MOV, WebM, AVI, GIF), and Audio Extraction (MP3, M4A, WAV, FLAC, OGG).
- **Audio Engine (FFmpeg):** Format conversion, bitrate control, and Target File Size (MB) compression.
- **Image Engine (Pillow + img2pdf):** Exact Target Size (KB) compression, quality/resize presets, EXIF orientation handling, format conversion (JPG, PNG, WebP, BMP, TIFF, GIF, ICO), and Merge Images to Single PDF.
- **PDF Engine (pypdf + qpdf + pypdfium2 + pdfplumber):** Multi-preset & Target-MB PDF compression, PDF to Images (100–300 DPI), PDF to Word (`.docx`) waterfall, and Merge Multiple PDFs.
- **Document Engine:** DOCX, PDF, Markdown, HTML, RTF, and TXT conversions via Word COM -> LibreOffice -> built-in Mammoth + headless Windows Edge / python-docx.
- **One-Click Windows Installer (`AnyFileDesk_Setup.exe`)** built with Inno Setup featuring shortcuts and clean uninstallation.
- **Zero-AGPL Compliance:** Full GPL-3.0 licensing and third-party attribution viewer inside the app.
