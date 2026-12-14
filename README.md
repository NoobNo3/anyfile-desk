<h1 align="center">AnyFile Desk</h1>

<p align="center">
  <strong>A fast, 100% offline Windows desktop utility to convert and compress Videos, Audio, Images, PDFs, and Documents — powered by FFmpeg, qpdf, and PySide6.</strong>
</p>

<p align="center">
  <a href="#-download"><strong>Download</strong></a> &middot;
  <a href="https://github.com/NoobNo3/anyfile-desk/releases/latest"><strong>Latest Release</strong></a> &middot;
  <a href="https://github.com/NoobNo3/anyfile-desk/issues/new"><strong>Report a Bug / Request a Feature</strong></a>
</p>

<p align="center">
  <img src="assets/social-preview.png" width="820" alt="AnyFile Desk Preview" />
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

## 💬 Community & Feedback

* 🐛 **Found a bug?** [Open an issue](https://github.com/NoobNo3/anyfile-desk/issues/new) with steps to reproduce.
* 💡 **Have a feature idea?** Share it in [Issues](https://github.com/NoobNo3/anyfile-desk/issues) — once shipped in the next daily release, you'll get a direct reply with the download link so you can test it and share follow-up feedback.
* 📜 **License:** Released under the repository's open-source [LICENSE](LICENSE).

