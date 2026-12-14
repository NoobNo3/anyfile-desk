<h1 align="center">AnyFile Desk</h1>

<p align="center">
  <strong>A fast, 100% offline Windows desktop utility to convert and compress Videos, Audio, Images, PDFs, and Documents — powered by FFmpeg, qpdf, and PySide6.</strong>
</p>

<p align="center">
  <a href="https://github.com/NoobNo3/anyfile-desk/releases/latest">
    <img src="https://img.shields.io/github/v/release/NoobNo3/anyfile-desk?style=for-the-badge&logo=github&label=Latest&color=2563eb" alt="Latest Release" />
  </a>
  <a href="https://github.com/NoobNo3/anyfile-desk/releases">
    <img src="https://img.shields.io/github/downloads/NoobNo3/anyfile-desk/total?style=for-the-badge&label=Downloads&color=16a34a" alt="Total Downloads" />
  </a>
  <a href="https://github.com/NoobNo3/anyfile-desk/blob/main/LICENSE">
    <img src="https://img.shields.io/github/license/NoobNo3/anyfile-desk?style=for-the-badge&color=f59e0b" alt="License" />
  </a>
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=for-the-badge&logo=windows11&logoColor=white" alt="Windows 10 and 11" />
  <img src="https://img.shields.io/badge/Open%20Source-100%25%20Offline-7c3aed?style=for-the-badge" alt="Open Source and 100% Offline" />
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12+" />
</p>

<p align="center">
  <a href="#-download"><strong>Download</strong></a> &middot;
  <a href="#-screenshots"><strong>Screenshots</strong></a> &middot;
  <a href="https://github.com/NoobNo3/anyfile-desk/releases/latest"><strong>Latest Release</strong></a> &middot;
  <a href="https://github.com/NoobNo3/anyfile-desk/issues/new"><strong>Report a Bug / Request a Feature</strong></a>
</p>

<p align="center">
  <img src="assets/social-preview.png" width="820" alt="AnyFile Desk Banner" />
</p>

> [!NOTE]
> **100% Offline & Private.** Every conversion and compression runs locally on your PC — no file uploads, no account sign-in, no subscriptions, and no background telemetry.

---

## ⬇️ Download

Open the [latest release](https://github.com/NoobNo3/anyfile-desk/releases/latest) and pick the Windows package you prefer:

| Operating system | File | Notes |
| :--- | :--- | :--- |
| 🪟 **Windows 10 / 11 (Installer)** | `AnyFileDesk-Setup-<version>-x64.exe` | Recommended installer with Start Menu & desktop shortcut |
| 📦 **Windows 10 / 11 (Portable)** | `AnyFileDesk-Portable-<version>-x64.zip` | Unzip and run — no installation needed; keeps settings next to it |

*Tip: Updates are bundled once daily at **7:00 AM IST** whenever new fixes or features ship, with versioned filenames so multiple downloads never clash.*

---

## ✨ Features

* 🎬 **Video Conversion & Compression** — Convert between MP4, MKV, MOV, WebM, AVI, and GIF using bundled FFmpeg. Compress by target file size (**KB / MB / GB**), resolution (`1080p`, `720p`, `480p`), or frame rate (`60 fps`, `30 fps`, `24 fps`) with built-in **`(i)` size estimator** guidance.
* 🎵 **Audio Conversion & Compression** — Convert and shrink MP3, WAV, FLAC, AAC, M4A, and OGG files cleanly with bitrate or target-size controls.
* 🖼️ **Image Conversion & Optimization** — Convert PNG, JPG, WebP, BMP, TIFF, and ICO, or shrink images to an exact **KB / MB** size limit while keeping crisp visual quality.
* 📄 **PDF Toolkit** — Compress PDFs with bundled `qpdf`, merge or split pages, convert images to PDF, and convert **PDF to DOCX** (with automatic fallback rendering for scanned/image PDFs).
* 📝 **Document Conversion** — Clean local document processing powered by non-AGPL open-source Python libraries (`python-docx`, `pypdf`, `pypdfium2`, `img2pdf`).
* 📂 **Smart Output Controls** — Save right next to the original file or in a custom folder, with one-click **Show in folder** reveal in Windows File Explorer.
* 🌙 **Modern Dark-Mode Desktop UI** — Built natively with **PySide6 (Qt 6)** for crisp typography, responsive progress indicators, and zero browser bloat.
* 🔒 **Built-In Quality & Security Automation** — Automated unit tests, visual UI QA checks, and SHA-256 checksums published on every release.

---

## 🖼️ Screenshots

<!-- SCREENSHOTS_START -->
| Home | Video |
| :---: | :---: |
| ![Home](assets/screenshots/01_home.png) | ![Video](assets/screenshots/02_video.png) |

| Audio & Images | PDF & Docs |
| :---: | :---: |
| ![Audio & Images](assets/screenshots/03_audio_images.png) | ![PDF & Docs](assets/screenshots/04_pdf_docs.png) |
<!-- SCREENSHOTS_END -->

---

## 🛠️ Building from source

AnyFile Desk is built with **Python 3.12**, **PySide6**, **FFmpeg**, **qpdf**, and **PyInstaller**.

```powershell
# 1. Clone the repository
git clone https://github.com/NoobNo3/anyfile-desk.git
cd anyfile-desk

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Download FFmpeg & qpdf binaries locally
./scripts/fetch_engines.ps1

# 4. Run in development mode
./RUN_DEV.bat
```

To build the standalone Windows Installer (`.exe`) and Portable archive (`.zip`), run `./BUILD_INSTALLER.bat`.

---

## 💬 Community

* 🐛 **Bug reports & feature ideas:** [Open an issue](https://github.com/NoobNo3/anyfile-desk/issues/new) — once shipped in the next daily release, a direct download link is posted right on the issue so you can test and reply with follow-up feedback.
* 🤝 **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on submitting improvements or reporting bugs.
* 🔐 **Security policy:** See [SECURITY.md](SECURITY.md) for how vulnerabilities and build verification are handled.
* 📦 **Releases & changelogs:** Browse all versioned Installer & Portable builds on the [Releases page](https://github.com/NoobNo3/anyfile-desk/releases).

---

## 📜 License

* **Code:** Released under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE) &copy; [NoobNo3](https://github.com/NoobNo3).
* **Media Engine:** Bundles official [FFmpeg](https://ffmpeg.org/) (`ffmpeg.exe` & `ffprobe.exe`) Windows builds by [GyanD/codexffmpeg](https://github.com/GyanD/codexffmpeg), licensed under the GPL-3.0.
* **PDF Engine:** Bundles [qpdf](https://github.com/qpdf/qpdf) for fast local PDF compression and optimization, licensed under the Apache-2.0 License.
* **Desktop UI:** Built with [PySide6 (Qt for Python)](https://doc.qt.io/qtforpython-6/), licensed under the LGPL-3.0.
* **Python Libraries:** Uses open-source, non-AGPL libraries including [pypdf](https://github.com/py-pdf/pypdf) (BSD-3-Clause), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Apache-2.0 / BSD-3-Clause), [python-docx](https://github.com/python-openxml/python-docx) (MIT), [img2pdf](https://gitlab.mister-muffin.de/josch/img2pdf) (LGPL-3.0), and [Pillow](https://python-pillow.org/) (MIT-CMU).
