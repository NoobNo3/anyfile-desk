# Changelog

All notable changes to **AnyFile Desk** will be documented in this file.

## [1.0.0] - 2026-12-13
### Added
- **Universal Dark-Mode Windows Desktop App** built with Python & PySide6.
- **Smart Auto-Detect & Multi-File Batch Queue** with drag-and-drop support and custom output folders.
- **Video Engine (FFmpeg):** 2-pass Target File Size (MB), Resolution Scaling (1080p–144p), Format Conversion (MP4, MKV, MOV, WebM, AVI, GIF), and Audio Extraction (MP3, M4A, WAV, FLAC, OGG).
- **Audio Engine (FFmpeg):** Format conversion, bitrate control, and Target File Size (MB) compression.
- **Image Engine (Pillow + img2pdf):** Exact Target Size (KB) compression, quality/resize presets, EXIF orientation handling, format conversion (JPG, PNG, WebP, BMP, TIFF, GIF, ICO), and Merge Images to Single PDF.
- **PDF Engine (pypdf + qpdf + pypdfium2 + pdfplumber):** Multi-preset & Target-MB PDF compression, PDF to Images (100–300 DPI), PDF to Word (`.docx`) waterfall, and Merge Multiple PDFs.
- **Document Engine:** DOCX, PDF, Markdown, HTML, RTF, and TXT conversions via Word COM -> LibreOffice -> built-in Mammoth + headless Windows Edge / python-docx.
- **One-Click Windows Installer (`AnyFileDesk_Setup.exe`)** built with Inno Setup featuring modular components, shortcuts, and clean uninstallation.
- **Zero-AGPL Compliance:** Full GPL-3.0 licensing and third-party attribution viewer inside the app.
