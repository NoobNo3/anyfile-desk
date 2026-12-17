# Changelog

All notable changes to **AnyFile Desk** will be documented in this file.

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
