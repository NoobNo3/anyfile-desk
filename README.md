<div align="center">

<img src="assets/social-preview.png" alt="AnyFile Desk — Convert & compress any file offline on Windows" width="100%" />

# AnyFile Desk

**Convert & compress any file — video, audio, images, PDFs, and documents — 100% offline on Windows.**

[![Latest Release](https://img.shields.io/github/v/release/NoobNo3/anyfile-desk?style=for-the-badge&color=3B82F6&label=Download)](https://github.com/NoobNo3/anyfile-desk/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/NoobNo3/anyfile-desk/total?style=for-the-badge&color=0EA5E9)](https://github.com/NoobNo3/anyfile-desk/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/NoobNo3/anyfile-desk/ci.yml?style=for-the-badge&label=Tests)](https://github.com/NoobNo3/anyfile-desk/actions)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-22C55E?style=for-the-badge)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20(64--bit)-1E293B?style=for-the-badge&logo=windows)](#installation)

[Download Installer (`AnyFileDesk_Setup.exe`)](https://github.com/NoobNo3/anyfile-desk/releases/latest) • [Features](#-features) • [Why AnyFile Desk?](#-why-anyfile-desk) • [Build from Source](#-build-from-source) • [License](#-open-source--clean-licensing)

</div>

---

## Why AnyFile Desk?

Tired of uploading private documents, videos, and IDs to shady "free online converter" websites with 100 MB upload caps, pop-up ads, and waiting queues?

**AnyFile Desk** puts every everyday file conversion and compression tool into one clean, dark-mode Windows desktop app:

- **100% Offline & Private** — Your files never leave your computer. Zero cloud uploads, zero telemetry, zero ads.
- **Install Once, Everything Works** — Ships as a standard Windows setup wizard (`AnyFileDesk_Setup.exe`) just like VLC. All engines install together silently—no hunting for plugins or typing terminal commands.
- **Exact Target-Size Compression** — Need a video strictly under **10 MB** (Discord/GitHub/email) or an image strictly under **200 KB** (application forms)? Enter the cap and let 2-pass / binary-search compression hit it automatically.
- **Smart Auto-Detect & Batch Queue** — Drop one file or dozens. AnyFile Desk detects the file type and opens the right toolkit instantly.
- **Lightweight & Legally Clean** — Built exclusively on permissive, LGPL, and standard GPL CLI engines with **zero AGPL dependencies**.

---

## Features

| Category | Formats Supported | Compression & Conversion Tools |
| :--- | :--- | :--- |
| **Video** | `MP4`, `MKV`, `MOV`, `WebM`, `AVI`, `WMV`, `FLV`, `GIF` | 2-pass **Target File Size (MB)** cap, resolution scaling (`1080p` → `144p`), format conversion, and audio extraction (`MP3`, `M4A`, `WAV`, `FLAC`, `OGG`) |
| **Audio** | `MP3`, `M4A`, `WAV`, `FLAC`, `OGG`, `AAC`, `OPUS` | Format conversion, bitrate selection (`320k` → `64k`), and **Target File Size (MB)** compression |
| **Images** | `JPG`, `PNG`, `WebP`, `BMP`, `TIFF`, `GIF`, `ICO` | Exact **Target Size (KB)** compression, quality & max-edge resizing, EXIF auto-rotation, alpha flattening, and **Merge Images → Single PDF** |
| **PDFs** | `PDF` | Compress PDFs (`Balanced`, `eBook`, `Screen`, `Lossless`, or `Target MB`), **PDF → Images** (`PNG`/`JPG`/`WebP` at 100–300 DPI), **PDF → Word (`.docx`)**, and **Merge Multiple PDFs** |
| **Documents** | `DOCX`, `PDF`, `MD`, `HTML`, `RTF`, `TXT` | Smart waterfall: uses installed **Microsoft Word** silently for pixel-perfect DOCX ↔ PDF, falling back cleanly to **LibreOffice** or built-in offline **Mammoth + headless Windows Edge** / `python-docx` |

---

## Installation

1. Go to the **[Latest Release](https://github.com/NoobNo3/anyfile-desk/releases/latest)** page.
2. Download **`AnyFileDesk_Setup.exe`**.
3. Run the installer (**Next → Install → Finish**) and launch **AnyFile Desk** from your Start Menu or Desktop.

> **Note about Windows SmartScreen:** Because AnyFile Desk is a free community open-source project without a paid commercial code-signing certificate, Windows Defender SmartScreen may display *"Windows protected your PC"* on the first launch. Click **More info → Run anyway**, verify the SHA-256 checksum on the Release page, or build the `.exe` directly from this repository's source code below.

---

## Under the Hood (Lightweight & Zero-AGPL Engine Stack)

Every engine is unmodified, open source, and properly attributed in [`THIRD_PARTY_LICENSES.txt`](THIRD_PARTY_LICENSES.txt):

| Capability | Engine | License |
| :--- | :--- | :--- |
| **Desktop UI** | PySide6 (Qt for Python) | LGPL-3.0 |
| **Video & Audio** | FFmpeg & FFprobe (external CLI in `bin/`) | GPL-3.0 |
| **Images** | Pillow + img2pdf | MIT-CMU / LGPL-3.0 |
| **PDF Core & Optimization** | pypdf + qpdf (external CLI in `bin/qpdf/`) | BSD-3-Clause / Apache-2.0 |
| **PDF Rendering** | pypdfium2 (Chrome PDFium) | Apache-2.0 / BSD-3-Clause |
| **Documents (DOCX / MD / HTML / PDF)** | Word COM / LibreOffice fallback + pdfplumber + python-docx + mammoth + markdown | MIT / BSD-2-Clause / BSD-3-Clause |

---

## Build from Source

Requires Windows 10/11 (64-bit). All dependencies, virtual environments, engines, and installers are automated:

```bat
git clone https://github.com/NoobNo3/anyfile-desk.git
cd anyfile-desk
```

- **Run directly in dev mode:** Double-click **`RUN_APP.bat`**
- **Build `AnyFileDesk.exe` & `AnyFileDesk_Setup.exe`:** Double-click **`BUILD_INSTALLER.bat`**
  - Automatically checks/installs Python 3.12 & Inno Setup, creates `.venv`, fetches official FFmpeg & qpdf binaries, runs unit tests, compiles via PyInstaller, and packages `Output\AnyFileDesk_Setup.exe`.

### Run Automated Tests
```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Contributing

Bug reports, UI ideas, format requests, and pull requests are welcome! Read [`CONTRIBUTING.md`](CONTRIBUTING.md) to get started, or open an issue using the templates in this repo.

If **AnyFile Desk** saved you time, consider giving the repo a **Star** so more people can discover an offline, ad-free alternative to web converters.

---

## Open Source & Clean Licensing

**AnyFile Desk** is licensed under the **[GNU General Public License v3.0](LICENSE)**.  
Third-party binary attributions and upstream source links are documented in [`THIRD_PARTY_LICENSES.txt`](THIRD_PARTY_LICENSES.txt).
