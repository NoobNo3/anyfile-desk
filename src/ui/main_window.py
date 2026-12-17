from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.config import (
    APP_LICENSE,
    APP_NAME,
    APP_RELEASES_URL,
    APP_REPO_URL,
    APP_TAGLINE,
    APP_VERSION,
    allowed_size_units_for_bytes,
    detect_category,
    format_bytes,
    get_resource_path,
    is_portable_mode,
    load_settings,
    save_settings,
    smart_size_presets_for_bytes,
)
from src.ui.drop_zone import FileDropZone
from src.ui.worker import ConversionWorker
from src.engines.image_engine import AVIF_AVAILABLE
from src.engines.pdf_engine import PASSWORD_REQUIRED_PREFIX
from src.utils.binaries import (
    find_libreoffice,
    get_detailed_engine_versions,
    get_engine_status,
    install_libreoffice_via_winget,
    is_winget_available,
)
from src.utils.subprocess_helper import reveal_in_folder
from src.utils.updater import (
    ReleaseInfo,
    download_release_file,
    fetch_latest_release,
    is_newer_version,
    launch_silent_installer_and_relaunch,
)
from src.whats_new import build_whats_new_html


class UpdateCheckThread(QThread):
    checked = Signal(object, str)  # ReleaseInfo | None, error_message

    def run(self):
        try:
            info = fetch_latest_release()
            self.checked.emit(info, "")
        except Exception as exc:
            self.checked.emit(None, str(exc))


class UpdateDownloadThread(QThread):
    progress = Signal(int, int, int)  # pct, downloaded_bytes, total_bytes
    finished_download = Signal(bool, str, str)  # ok, local_path, error_message

    def __init__(self, url: str, filename: str, parent=None):
        super().__init__(parent)
        self.url = url
        self.filename = filename
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            local = download_release_file(
                self.url,
                self.filename,
                progress_cb=lambda pct, dl, tot: self.progress.emit(pct, dl, tot),
                cancel_check=lambda: self._cancelled,
            )
            self.finished_download.emit(True, str(local), "")
        except Exception as exc:
            self.finished_download.emit(False, "", str(exc))


class LibreOfficeInstallThread(QThread):
    finished_install = Signal(bool, str)

    def run(self):
        ok, msg = install_libreoffice_via_winget()
        self.finished_install.emit(ok, msg)


class EngineStatusDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Installed Engines")
        self.setMinimumWidth(560)
        self._lo_thread: LibreOfficeInstallThread | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Bundled & Detected Engines")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: white;")
        layout.addWidget(title)

        sub = QLabel("All engines run locally on your PC — no files are ever uploaded online.")
        sub.setObjectName("HintLabel")
        layout.addWidget(sub)

        self._cards_container = QVBoxLayout()
        self._cards_container.setSpacing(8)
        layout.addLayout(self._cards_container)
        self._populate_engine_cards()

        # Optional 1-click LibreOffice install card (only when LibreOffice isn't already installed)
        self.lo_card = QFrame()
        self.lo_card.setObjectName("Card")
        lo_lay = QVBoxLayout(self.lo_card)
        lo_lay.setContentsMargins(12, 10, 12, 10)
        lo_lay.setSpacing(6)

        lo_hdr = QLabel("<b>Optional: Free LibreOffice Engine (for Word / Excel / PowerPoint -> PDF)</b>")
        lo_desc = QLabel(
            "Keep the AnyFile Desk installer compact while unlocking full offline Office -> PDF fidelity "
            "for PCs without Microsoft Word."
        )
        lo_desc.setObjectName("HintLabel")
        lo_desc.setWordWrap(True)
        lo_lay.addWidget(lo_hdr)
        lo_lay.addWidget(lo_desc)

        self.lbl_lo_status = QLabel("")
        self.lbl_lo_status.setObjectName("HintLabel")
        self.lbl_lo_status.setWordWrap(True)
        self.lbl_lo_status.setVisible(False)
        lo_lay.addWidget(self.lbl_lo_status)

        lo_row = QHBoxLayout()
        self.btn_install_lo = QPushButton("Install Free LibreOffice (1-Click via winget)")
        self.btn_install_lo.setObjectName("SecondaryBtn")
        self.btn_install_lo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install_lo.setEnabled(is_winget_available())
        if not is_winget_available():
            self.btn_install_lo.setToolTip("Requires Windows winget (Windows 10/11 App Installer).")
        self.btn_install_lo.clicked.connect(self._install_libreoffice)
        lo_row.addWidget(self.btn_install_lo)
        lo_row.addStretch(1)
        lo_lay.addLayout(lo_row)

        self.lo_card.setVisible(find_libreoffice() is None)
        layout.addWidget(self.lo_card)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

    def _populate_engine_cards(self):
        while self._cards_container.count():
            item = self._cards_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for name, ok, detail in get_engine_status():
            card = QFrame()
            card.setObjectName("Card")
            row = QVBoxLayout(card)
            row.setContentsMargins(12, 8, 12, 8)
            row.setSpacing(2)

            badge = "READY" if ok else "MISSING"
            color = "#4ADE80" if ok else "#F87171"
            hdr = QLabel(f"<b style='color:{color};'>[{badge}]</b> &nbsp; <b>{name}</b>")
            det = QLabel(detail)
            det.setObjectName("HintLabel")
            det.setWordWrap(True)
            row.addWidget(hdr)
            row.addWidget(det)
            self._cards_container.addWidget(card)

    def _install_libreoffice(self):
        if self._lo_thread and self._lo_thread.isRunning():
            return
        self.btn_install_lo.setEnabled(False)
        self.lbl_lo_status.setVisible(True)
        self.lbl_lo_status.setStyleSheet("color: #60A5FA;")
        self.lbl_lo_status.setText("Installing official LibreOffice silently via winget (may take 1-3 minutes)...")
        self._lo_thread = LibreOfficeInstallThread(self)
        self._lo_thread.finished_install.connect(self._on_lo_installed)
        self._lo_thread.start()

    def _on_lo_installed(self, ok: bool, msg: str):
        self.lbl_lo_status.setVisible(True)
        self.lbl_lo_status.setStyleSheet("color: #4ADE80;" if ok else "color: #FBBF24;")
        self.lbl_lo_status.setText(msg)
        if ok:
            self._populate_engine_cards()
            if find_libreoffice():
                self.lo_card.setVisible(False)
        else:
            self.btn_install_lo.setEnabled(is_winget_available())


class WhatsNewDialog(QDialog):
    def __init__(self, version: str | None = None, parent=None):
        super().__init__(parent)
        ver = (version or APP_VERSION).lstrip("v")
        self.setWindowTitle(f"What's New in {APP_NAME} v{ver}")
        self.setMinimumSize(540, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        top_row = QHBoxLayout()
        png_path = get_resource_path("assets/AnyFileDesk.png")
        if png_path.exists():
            icon_lbl = QLabel()
            icon_lbl.setPixmap(
                QPixmap(str(png_path)).scaled(
                    40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            top_row.addWidget(icon_lbl)
            top_row.addSpacing(8)

        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        title = QLabel(f"What's New in {APP_NAME} v{ver}")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #FFFFFF;")
        sub = QLabel("Thank you for updating! Every tool remains 100% offline, free, and open source.")
        sub.setObjectName("HintLabel")
        hdr_col.addWidget(title)
        hdr_col.addWidget(sub)
        top_row.addLayout(hdr_col, 1)
        layout.addLayout(top_row)

        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setStyleSheet(
            "background-color: #171A27; border: 1px solid #252A40; border-radius: 10px; padding: 12px; color: #E2E8F0;"
        )
        browser.setHtml(build_whats_new_html(ver))
        layout.addWidget(browser, 1)

        btn_row = QHBoxLayout()
        btn_releases = QPushButton("Full Release Notes on GitHub")
        btn_releases.setObjectName("SecondaryBtn")
        btn_releases.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_releases.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(APP_RELEASES_URL)))
        btn_row.addWidget(btn_releases)
        btn_row.addStretch(1)

        btn_ok = QPushButton("Got it")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)


class LicensesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Third-Party Licenses")
        self.setMinimumSize(540, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Open-Source & Third-Party Licenses")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: white;")
        layout.addWidget(title)

        browser = QTextBrowser()
        browser.setStyleSheet(
            "background-color: #171A27; border: 1px solid #252A40; border-radius: 8px; padding: 10px; color: #CBD5E1;"
        )
        lic_file = get_resource_path("THIRD_PARTY_LICENSES.txt")
        if lic_file.exists():
            browser.setPlainText(lic_file.read_text(encoding="utf-8", errors="replace"))
        else:
            browser.setPlainText(
                "Powered by open-source engines:\n"
                "- FFmpeg (GPL v3 / LGPL)\n"
                "- qpdf (Apache 2.0)\n"
                "- Pillow (MIT-CMU)\n"
                "- pypdf (BSD-3-Clause)\n"
                "- pypdfium2 / PDFium (Apache 2.0 / BSD-3-Clause)\n"
                "- img2pdf (LGPL v3)\n"
                "- pdfplumber, python-docx (MIT), mammoth (BSD-2-Clause)\n"
                "- PySide6 / Qt for Python (LGPL v3)\n"
            )
        layout.addWidget(browser, 1)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)


class AboutDialog(QDialog):
    def __init__(self, parent=None, latest_release: ReleaseInfo | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setMinimumSize(540, 520)

        self._settings = load_settings()
        self._latest_release: ReleaseInfo | None = latest_release
        self._check_thread: UpdateCheckThread | None = None
        self._dl_thread: UpdateDownloadThread | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        # Top Vela-style branding header
        hero = QHBoxLayout()
        png_path = get_resource_path("assets/AnyFileDesk.png")
        if png_path.exists():
            logo = QLabel()
            logo.setPixmap(
                QPixmap(str(png_path)).scaled(
                    54, 54, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            hero.addWidget(logo)
            hero.addSpacing(10)

        hero_col = QVBoxLayout()
        hero_col.setSpacing(2)
        mode_tag = "Portable" if is_portable_mode() else "Installed"
        title = QLabel(f"{APP_NAME}")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #FFFFFF;")
        ver_lbl = QLabel(f"Version v{APP_VERSION}  ({mode_tag})  •  {APP_LICENSE}")
        ver_lbl.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #60A5FA;")
        tag_lbl = QLabel(APP_TAGLINE)
        tag_lbl.setObjectName("HintLabel")
        tag_lbl.setWordWrap(True)
        hero_col.addWidget(title)
        hero_col.addWidget(ver_lbl)
        hero_col.addWidget(tag_lbl)
        hero.addLayout(hero_col, 1)
        layout.addLayout(hero)

        # Engine Versions Card (Vela-inspired)
        eng_card = QFrame()
        eng_card.setObjectName("Card")
        eng_lay = QVBoxLayout(eng_card)
        eng_lay.setContentsMargins(14, 12, 14, 12)
        eng_lay.setSpacing(8)

        eng_hdr = QLabel("BUNDLED ENGINE & RUNTIME VERSIONS")
        eng_hdr.setObjectName("SectionHeader")
        eng_lay.addWidget(eng_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        versions = get_detailed_engine_versions()
        for idx, (k, v) in enumerate(versions):
            row = idx // 2
            col = (idx % 2) * 2
            lbl_k = QLabel(f"{k}:")
            lbl_k.setStyleSheet("color: #94A3B8; font-weight: 600; font-size: 12px;")
            lbl_v = QLabel(v)
            lbl_v.setStyleSheet("color: #F8FAFC; font-size: 12px;")
            grid.addWidget(lbl_k, row, col)
            grid.addWidget(lbl_v, row, col + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        eng_lay.addLayout(grid)
        layout.addWidget(eng_card)

        # Software Updates Card (Vela-style auto-update toggle + 1-click silent install)
        upd_card = QFrame()
        upd_card.setObjectName("Card")
        upd_lay = QVBoxLayout(upd_card)
        upd_lay.setContentsMargins(14, 12, 14, 12)
        upd_lay.setSpacing(8)

        upd_hdr = QLabel("SOFTWARE UPDATES")
        upd_hdr.setObjectName("SectionHeader")
        upd_lay.addWidget(upd_hdr)

        self.chk_auto_upd = QCheckBox("Check for updates automatically on startup")
        self.chk_auto_upd.setChecked(bool(self._settings.get("auto_check_updates", True)))
        self.chk_auto_upd.toggled.connect(self._on_auto_update_toggled)
        upd_lay.addWidget(self.chk_auto_upd)

        self.lbl_upd_status = QLabel("Click 'Check for updates' to see if a newer release is available.")
        self.lbl_upd_status.setObjectName("HintLabel")
        self.lbl_upd_status.setWordWrap(True)
        upd_lay.addWidget(self.lbl_upd_status)

        self.upd_progress = QProgressBar()
        self.upd_progress.setRange(0, 100)
        self.upd_progress.setValue(0)
        self.upd_progress.setVisible(False)
        upd_lay.addWidget(self.upd_progress)

        upd_btn_row = QHBoxLayout()
        upd_btn_row.setSpacing(8)
        self.btn_check_upd = QPushButton("Check for updates")
        self.btn_check_upd.setObjectName("SecondaryBtn")
        self.btn_check_upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_upd.clicked.connect(self._check_updates)
        upd_btn_row.addWidget(self.btn_check_upd)

        btn_whats_new = QPushButton("What's new")
        btn_whats_new.setObjectName("SecondaryBtn")
        btn_whats_new.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_whats_new.clicked.connect(lambda: WhatsNewDialog(APP_VERSION, self).exec())
        upd_btn_row.addWidget(btn_whats_new)

        self.btn_install_upd = QPushButton("Download & Install Update")
        self.btn_install_upd.setObjectName("PrimaryBtn")
        self.btn_install_upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install_upd.setVisible(False)
        self.btn_install_upd.clicked.connect(self._download_and_install)
        upd_btn_row.addWidget(self.btn_install_upd)
        upd_btn_row.addStretch(1)
        upd_lay.addLayout(upd_btn_row)
        layout.addWidget(upd_card)

        # Quick action links row (Licenses, GitHub)
        links_row = QHBoxLayout()
        btn_licenses = QPushButton("Third-Party Licenses")
        btn_licenses.setObjectName("SecondaryBtn")
        btn_licenses.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_licenses.clicked.connect(lambda: LicensesDialog(self).exec())
        links_row.addWidget(btn_licenses)

        btn_github = QPushButton("GitHub Page")
        btn_github.setObjectName("SecondaryBtn")
        btn_github.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(APP_REPO_URL)))
        links_row.addWidget(btn_github)
        links_row.addStretch(1)
        layout.addLayout(links_row)

        layout.addStretch(1)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

        if self._latest_release and is_newer_version(self._latest_release.version, APP_VERSION):
            self._show_available_update(self._latest_release)

    def _on_auto_update_toggled(self, checked: bool):
        self._settings["auto_check_updates"] = bool(checked)
        save_settings(self._settings)

    def _check_updates(self):
        if self._check_thread and self._check_thread.isRunning():
            return
        self.btn_check_upd.setEnabled(False)
        self.btn_install_upd.setVisible(False)
        self.lbl_upd_status.setStyleSheet("color: #94A3B8;")
        self.lbl_upd_status.setText("Checking GitHub Releases for updates...")

        self._check_thread = UpdateCheckThread(self)
        self._check_thread.checked.connect(self._on_check_finished)
        self._check_thread.start()

    def _on_check_finished(self, info: ReleaseInfo | None, err: str):
        self.btn_check_upd.setEnabled(True)
        if err or info is None:
            self.lbl_upd_status.setStyleSheet("color: #FBBF24;")
            self.lbl_upd_status.setText(f"Could not check for updates (offline or rate-limited): {err or 'No response'}")
            return

        self._latest_release = info
        if is_newer_version(info.version, APP_VERSION):
            self._show_available_update(info)
        else:
            self.lbl_upd_status.setStyleSheet("color: #4ADE80;")
            self.lbl_upd_status.setText(f"You are up to date! AnyFile Desk v{APP_VERSION} is the latest release.")

    def _show_available_update(self, info: ReleaseInfo):
        self.lbl_upd_status.setStyleSheet("color: #60A5FA; font-weight: 600;")
        if is_portable_mode() and info.portable_url:
            sz = f" ({format_bytes(info.portable_size)})" if info.portable_size else ""
            self.lbl_upd_status.setText(f"Update available: v{info.version}{sz}. Click below to download the portable ZIP.")
            self.btn_install_upd.setText("Download Portable Update")
            self.btn_install_upd.setVisible(True)
        elif info.installer_url:
            sz = f" ({format_bytes(info.installer_size)})" if info.installer_size else ""
            self.lbl_upd_status.setText(
                f"Update available: v{info.version}{sz}. One click downloads and installs silently with auto-relaunch."
            )
            self.btn_install_upd.setText("Download & Install Update")
            self.btn_install_upd.setVisible(True)
        else:
            self.lbl_upd_status.setText(f"Update available: v{info.version}. Open GitHub Releases to download.")
            self.btn_install_upd.setText("Open Release Page")
            self.btn_install_upd.setVisible(True)

    def _download_and_install(self):
        info = self._latest_release
        if not info:
            return
        if is_portable_mode() and info.portable_url:
            url, fname = info.portable_url, info.portable_name
        elif info.installer_url:
            url, fname = info.installer_url, info.installer_name
        else:
            QDesktopServices.openUrl(QUrl(info.html_url))
            return

        if self._dl_thread and self._dl_thread.isRunning():
            return

        self.btn_install_upd.setEnabled(False)
        self.btn_check_upd.setEnabled(False)
        self.upd_progress.setValue(0)
        self.upd_progress.setVisible(True)
        self.lbl_upd_status.setStyleSheet("color: #94A3B8;")
        self.lbl_upd_status.setText(f"Downloading {fname}...")

        self._dl_thread = UpdateDownloadThread(url, fname, self)
        self._dl_thread.progress.connect(self._on_dl_progress)
        self._dl_thread.finished_download.connect(self._on_dl_finished)
        self._dl_thread.start()

    def _on_dl_progress(self, pct: int, downloaded: int, total: int):
        self.upd_progress.setValue(pct)
        if total > 0:
            self.lbl_upd_status.setText(f"Downloading update... {pct}% ({format_bytes(downloaded)} / {format_bytes(total)})")
        else:
            self.lbl_upd_status.setText(f"Downloading update... {format_bytes(downloaded)}")

    def _on_dl_finished(self, ok: bool, local_path: str, err: str):
        self.btn_check_upd.setEnabled(True)
        self.btn_install_upd.setEnabled(True)
        if not ok or not local_path:
            self.upd_progress.setVisible(False)
            self.lbl_upd_status.setStyleSheet("color: #F87171;")
            self.lbl_upd_status.setText(f"Update download failed: {err}")
            return

        pkg = Path(local_path)
        if pkg.suffix.lower() == ".exe" and not is_portable_mode():
            self.lbl_upd_status.setStyleSheet("color: #4ADE80; font-weight: 600;")
            self.lbl_upd_status.setText("Installing update silently — AnyFile Desk will restart automatically...")
            if launch_silent_installer_and_relaunch(pkg):
                QTimer.singleShot(500, QApplication.quit)
                return

        self.lbl_upd_status.setStyleSheet("color: #4ADE80;")
        self.lbl_upd_status.setText(f"Downloaded {pkg.name}. Opening folder...")
        reveal_in_folder(pkg)


class MainWindow(QMainWindow):
    CATEGORIES = ["video", "audio", "image", "pdf", "document"]

    def __init__(self, initial_files: list[str] | None = None):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}")
        self.setMinimumSize(650, 710)
        self.resize(685, 740)

        icon_path = get_resource_path("assets/AnyFileDesk.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._active_category = "video"
        self._custom_out_dir: Path | None = None
        self._last_outputs: list[Path] = []
        self._worker: ConversionWorker | None = None
        self._latest_release: ReleaseInfo | None = None
        self._bg_update_thread: UpdateCheckThread | None = None
        self._banner_dl_thread: UpdateDownloadThread | None = None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(13)

        # 1. Header Bar
        header = QHBoxLayout()
        png_path = get_resource_path("assets/AnyFileDesk.png")
        if png_path.exists():
            logo = QLabel()
            logo.setPixmap(
                QPixmap(str(png_path)).scaled(
                    42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            header.addWidget(logo)
            header.addSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        lbl_title = QLabel(APP_NAME)
        lbl_title.setObjectName("TitleLabel")
        lbl_sub = QLabel(APP_TAGLINE)
        lbl_sub.setObjectName("SubtitleLabel")
        title_col.addWidget(lbl_title)
        title_col.addWidget(lbl_sub)
        header.addLayout(title_col, 1)

        btn_engines = QPushButton("Engines")
        btn_engines.setObjectName("SecondaryBtn")
        btn_engines.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_engines.clicked.connect(lambda: EngineStatusDialog(self).exec())
        header.addWidget(btn_engines)

        btn_about = QPushButton("About")
        btn_about.setObjectName("SecondaryBtn")
        btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_about.clicked.connect(self._open_about_dialog)
        header.addWidget(btn_about)

        root.addLayout(header)

        # Optional non-intrusive Update Banner (hidden unless a newer release is detected)
        self.update_banner = QFrame()
        self.update_banner.setObjectName("Card")
        self.update_banner.setStyleSheet(
            "QFrame#Card { background-color: #16233B; border: 1px solid #3B82F6; border-radius: 10px; }"
        )
        ub_row = QHBoxLayout(self.update_banner)
        ub_row.setContentsMargins(12, 8, 12, 8)
        ub_row.setSpacing(10)
        self.lbl_update_banner = QLabel("")
        self.lbl_update_banner.setStyleSheet("color: #E2E8F0; font-size: 12.5px; font-weight: 500;")
        ub_row.addWidget(self.lbl_update_banner, 1)

        self.btn_banner_install = QPushButton("Install Update")
        self.btn_banner_install.setObjectName("PrimaryBtn")
        self.btn_banner_install.setStyleSheet("padding: 5px 12px; font-size: 12px; min-height: 16px;")
        self.btn_banner_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_banner_install.clicked.connect(self._open_about_dialog)
        ub_row.addWidget(self.btn_banner_install)

        btn_banner_dismiss = QPushButton("Later")
        btn_banner_dismiss.setObjectName("SecondaryBtn")
        btn_banner_dismiss.setStyleSheet("padding: 4px 10px; font-size: 12px;")
        btn_banner_dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_banner_dismiss.clicked.connect(lambda: self.update_banner.setVisible(False))
        ub_row.addWidget(btn_banner_dismiss)

        self.update_banner.setVisible(False)
        root.addWidget(self.update_banner)

        # 2. Drag & Drop Zone
        self.drop_zone = FileDropZone()
        self.drop_zone.files_changed.connect(self._on_files_changed)
        root.addWidget(self.drop_zone)

        # 3. Category Tabs
        tabs_card = QFrame()
        tabs_card.setObjectName("Card")
        tabs_row = QHBoxLayout(tabs_card)
        tabs_row.setContentsMargins(5, 5, 5, 5)
        tabs_row.setSpacing(4)

        self.cat_group = QButtonGroup(self)
        self.cat_group.setExclusive(True)
        self.cat_buttons: dict[str, QPushButton] = {}
        labels = [("video", "Video"), ("audio", "Audio"), ("image", "Image"), ("pdf", "PDF"), ("document", "Document")]
        for idx, (key, text) in enumerate(labels):
            btn = QPushButton(text)
            btn.setObjectName("CategoryTab")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.cat_group.addButton(btn, idx)
            self.cat_buttons[key] = btn
            tabs_row.addWidget(btn, 1)
        self.cat_buttons["video"].setChecked(True)
        self.cat_group.idClicked.connect(self._on_tab_clicked)
        root.addWidget(tabs_card)

        # 4. Dynamic Tool Options Card
        options_card = QFrame()
        options_card.setObjectName("Card")
        opt_layout = QVBoxLayout(options_card)
        opt_layout.setContentsMargins(16, 14, 16, 14)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_video_panel())
        self.stack.addWidget(self._build_audio_panel())
        self.stack.addWidget(self._build_image_panel())
        self.stack.addWidget(self._build_pdf_panel())
        self.stack.addWidget(self._build_doc_panel())
        opt_layout.addWidget(self.stack)
        root.addWidget(options_card, 1)

        # 5. Output Destination Row
        dest_row = QHBoxLayout()
        self.chk_same_folder = QCheckBox("Save output next to original file")
        self.chk_same_folder.setChecked(True)
        self.chk_same_folder.toggled.connect(self._on_same_folder_toggled)
        dest_row.addWidget(self.chk_same_folder)
        dest_row.addStretch(1)

        self.lbl_out_dir = QLabel("")
        self.lbl_out_dir.setObjectName("HintLabel")
        dest_row.addWidget(self.lbl_out_dir)

        self.btn_pick_out = QPushButton("Choose Folder...")
        self.btn_pick_out.setObjectName("SecondaryBtn")
        self.btn_pick_out.setVisible(False)
        self.btn_pick_out.clicked.connect(self._pick_output_folder)
        dest_row.addWidget(self.btn_pick_out)
        root.addLayout(dest_row)

        # 6. Action & Progress Footer
        act_row = QHBoxLayout()
        self.btn_start = QPushButton("Start Processing")
        self.btn_start.setObjectName("PrimaryBtn")
        self.btn_start.setEnabled(False)
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(lambda _=False: self._start_processing())
        act_row.addWidget(self.btn_start, 1)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("DangerBtn")
        self.btn_cancel.setVisible(False)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._cancel_processing)
        act_row.addWidget(self.btn_cancel)
        root.addLayout(act_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        root.addWidget(self.progress_bar)

        status_row = QHBoxLayout()
        self.lbl_status = QLabel("Ready. Drop any file above to begin.")
        self.lbl_status.setObjectName("HintLabel")
        status_row.addWidget(self.lbl_status, 1)

        self.btn_open_folder = QPushButton("Show in Folder")
        self.btn_open_folder.setObjectName("SecondaryBtn")
        self.btn_open_folder.setVisible(False)
        self.btn_open_folder.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_folder.clicked.connect(self._open_output_folder)
        status_row.addWidget(self.btn_open_folder)
        root.addLayout(status_row)

        if initial_files:
            self.drop_zone.add_files(initial_files)

        # Schedule post-startup hooks: "What's New" on fresh version + silent auto-update check
        QTimer.singleShot(450, self._run_startup_hooks)

    # -----------------------------------------------------
    # Startup Hooks (What's New + Background Update Check)
    # -----------------------------------------------------
    def _run_startup_hooks(self):
        if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
            return
        settings = load_settings()
        last_seen = str(settings.get("last_seen_version") or "").strip()
        if last_seen != APP_VERSION:
            settings["last_seen_version"] = APP_VERSION
            save_settings(settings)
            WhatsNewDialog(APP_VERSION, self).exec()

        if bool(settings.get("auto_check_updates", True)):
            self._start_background_update_check()

    def _start_background_update_check(self):
        if self._bg_update_thread and self._bg_update_thread.isRunning():
            return
        self._bg_update_thread = UpdateCheckThread(self)
        self._bg_update_thread.checked.connect(self._on_bg_update_checked)
        self._bg_update_thread.start()

    def _on_bg_update_checked(self, info: ReleaseInfo | None, err: str):
        if err or info is None:
            return
        self._latest_release = info
        if is_newer_version(info.version, APP_VERSION):
            self.lbl_update_banner.setText(
                f"AnyFile Desk v{info.version} is available! Click Install Update for a silent 1-click upgrade."
            )
            self.update_banner.setVisible(True)

    def _open_about_dialog(self):
        AboutDialog(self, latest_release=self._latest_release).exec()

    # -----------------------------------------------------
    # Dynamic Size Units & Smart Presets Helper
    # -----------------------------------------------------
    @staticmethod
    def _clear_layout_widgets(layout: QHBoxLayout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _refresh_size_controls_for_files(self, files: list[Path]):
        max_bytes: int | None = None
        if files:
            sizes = [p.stat().st_size for p in files if p.exists()]
            if sizes:
                max_bytes = max(sizes)

        allowed_units = allowed_size_units_for_bytes(max_bytes)

        targets = [
            ("video", self.vid_target_val, self.vid_target_unit, self.vid_presets_layout),
            ("audio", self.aud_target_val, self.aud_target_unit, None),
            ("image", self.img_target_val, self.img_target_unit, self.img_presets_layout),
            ("pdf", self.pdf_target_val, self.pdf_target_unit, self.pdf_presets_layout),
        ]

        for cat, spin, unit_combo, presets_lay in targets:
            prev_unit = unit_combo.currentData()
            unit_combo.blockSignals(True)
            unit_combo.clear()
            for u in allowed_units:
                unit_combo.addItem(u, u)

            presets, (default_val, default_unit) = smart_size_presets_for_bytes(max_bytes, cat)

            # Pick default unit if current unit is no longer allowed or files were just loaded
            chosen_unit = default_unit if (max_bytes is not None or prev_unit not in allowed_units) else prev_unit
            idx = unit_combo.findData(chosen_unit)
            unit_combo.setCurrentIndex(idx if idx >= 0 else 0)
            unit_combo.blockSignals(False)

            if max_bytes is not None:
                spin.setValue(default_val)

            if presets_lay is not None:
                self._clear_layout_widgets(presets_lay)
                for sz, unit in presets:
                    label_val = f"{int(sz)}" if float(sz).is_integer() else f"{sz:g}"
                    b = QPushButton(f"{label_val} {unit}")
                    b.setObjectName("PresetBtn")
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(
                        lambda _=False, sp=spin, uc=unit_combo, v=float(sz), un=unit: self._set_target_size(sp, uc, v, un)
                    )
                    presets_lay.addWidget(b)

    # -----------------------------------------------------
    # Category Option Panels
    # -----------------------------------------------------
    def _build_video_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QLabel("VIDEO ACTION")
        hdr.setObjectName("SectionHeader")
        lay.addWidget(hdr)

        self.vid_mode = QComboBox()
        self.vid_mode.addItem("Compress to Target File Size — 2-Pass", "compress_size")
        self.vid_mode.addItem("Compress by Resolution (1080p - 144p)", "compress_res")
        self.vid_mode.addItem("Convert Video Format (MP4, MKV, MOV, WebM, AVI, GIF)", "convert")
        self.vid_mode.addItem("Extract Audio Track (MP3, M4A, WAV, FLAC, OGG)", "extract_audio")
        lay.addWidget(self.vid_mode)

        self.vid_sub = QStackedWidget()

        # Sub 0: Target Size
        p0 = QWidget()
        p0_l = QVBoxLayout(p0)
        p0_l.setContentsMargins(0, 4, 0, 0)
        row0_lbl = QHBoxLayout()
        row0_lbl.addWidget(QLabel("Maximum File Size:"))
        row0_lbl.addStretch(1)
        p0_l.addLayout(row0_lbl)

        row0 = QHBoxLayout()
        self.vid_target_val = QDoubleSpinBox()
        self.vid_target_val.setRange(0.1, 100000.0)
        self.vid_target_val.setValue(10.0)
        self.vid_target_val.setDecimals(1)
        self.vid_target_val.setMinimumWidth(110)
        row0.addWidget(self.vid_target_val)

        self.vid_target_unit = QComboBox()
        for u in ("KB", "MB", "GB"):
            self.vid_target_unit.addItem(u, u)
        self.vid_target_unit.setCurrentIndex(1)
        self.vid_target_unit.setMinimumWidth(75)
        row0.addWidget(self.vid_target_unit)

        self.vid_presets_layout = QHBoxLayout()
        self.vid_presets_layout.setSpacing(6)
        row0.addLayout(self.vid_presets_layout)
        row0.addStretch(1)
        p0_l.addLayout(row0)

        hint0 = QLabel("Uses 2-pass H.264 encoding (~90% of cap) so target limits land accurately with maximum sharpness.")
        hint0.setObjectName("HintLabel")
        hint0.setWordWrap(True)
        p0_l.addWidget(hint0)
        p0_l.addStretch(1)
        self.vid_sub.addWidget(p0)

        # Sub 1: Resolution
        p1 = QWidget()
        p1_l = QVBoxLayout(p1)
        p1_l.setContentsMargins(0, 4, 0, 0)
        row1 = QHBoxLayout()

        lbl_res_wrap = QHBoxLayout()
        lbl_res_wrap.addWidget(QLabel("Target Resolution:"))
        btn_res_i = QPushButton("i")
        btn_res_i.setObjectName("InfoBtn")
        btn_res_i.setFixedSize(22, 22)
        btn_res_i.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_res_i.setToolTip("Explanation & Size Estimator for Resolution")
        btn_res_i.clicked.connect(lambda: self._show_info_dialog("resolution"))
        lbl_res_wrap.addWidget(btn_res_i)
        lbl_res_wrap.addSpacing(6)

        self.vid_res = QComboBox()
        for r in ("1080", "720", "480", "360", "240", "144"):
            self.vid_res.addItem(f"{r}p", int(r))
        self.vid_res.setCurrentIndex(1)

        self.vid_qual = QComboBox()
        self.vid_qual.addItem("Balanced Quality (CRF 23)", "balanced")
        self.vid_qual.addItem("High Quality (CRF 20)", "high")
        self.vid_qual.addItem("Smallest File (CRF 28)", "small")

        row1.addLayout(lbl_res_wrap)
        row1.addWidget(self.vid_res, 1)
        row1.addSpacing(10)

        lbl_fps_wrap = QHBoxLayout()
        lbl_fps_wrap.addWidget(QLabel("Frame Rate:"))
        btn_fps_i = QPushButton("i")
        btn_fps_i.setObjectName("InfoBtn")
        btn_fps_i.setFixedSize(22, 22)
        btn_fps_i.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fps_i.setToolTip("Explanation & Size Estimator for Frame Rate")
        btn_fps_i.clicked.connect(lambda: self._show_info_dialog("fps"))
        lbl_fps_wrap.addWidget(btn_fps_i)
        lbl_fps_wrap.addSpacing(6)

        self.vid_fps = QComboBox()
        for fps_val, fps_label in ((0, "Original FPS"), (60, "60 FPS (Smooth)"), (30, "30 FPS (Standard)"), (24, "24 FPS (Cinematic)")):
            self.vid_fps.addItem(fps_label, fps_val)

        row1.addLayout(lbl_fps_wrap)
        row1.addWidget(self.vid_fps, 1)

        row1_qual = QHBoxLayout()
        row1_qual.addWidget(QLabel("Quality:"))
        row1_qual.addWidget(self.vid_qual, 1)

        p1_l.addLayout(row1)
        p1_l.addLayout(row1_qual)
        p1_l.addStretch(1)
        self.vid_sub.addWidget(p1)

        # Sub 2: Convert Format
        p2 = QWidget()
        p2_l = QVBoxLayout(p2)
        p2_l.setContentsMargins(0, 4, 0, 0)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Output Video Format:"))
        self.vid_fmt = QComboBox()
        for f in ("mp4", "mkv", "mov", "webm", "avi", "gif"):
            self.vid_fmt.addItem(f.upper(), f)
        row2.addWidget(self.vid_fmt, 1)
        p2_l.addLayout(row2)
        h2 = QLabel("MP4 / MKV / MOV use H.264 + AAC; WebM uses VP9 + Opus; GIF generates an optimized 2-pass color palette.")
        h2.setObjectName("HintLabel")
        h2.setWordWrap(True)
        p2_l.addWidget(h2)
        p2_l.addStretch(1)
        self.vid_sub.addWidget(p2)

        # Sub 3: Extract Audio
        p3 = QWidget()
        p3_l = QVBoxLayout(p3)
        p3_l.setContentsMargins(0, 4, 0, 0)
        row3 = QHBoxLayout()
        row3.addWidget(QLabel("Audio Format:"))
        self.vid_aud_fmt = QComboBox()
        self.vid_aud_fmt.addItem("MP3 — High Quality (Universal)", "mp3")
        self.vid_aud_fmt.addItem("M4A — Instant Lossless Copy", "m4a")
        self.vid_aud_fmt.addItem("WAV — Uncompressed Studio PCM", "wav")
        self.vid_aud_fmt.addItem("OPUS — Ultra-Compact Modern Audio", "opus")
        self.vid_aud_fmt.addItem("FLAC — Lossless Compressed", "flac")
        self.vid_aud_fmt.addItem("OGG — Compact Vorbis", "ogg")
        row3.addWidget(self.vid_aud_fmt, 1)
        p3_l.addLayout(row3)
        p3_l.addStretch(1)
        self.vid_sub.addWidget(p3)

        self.vid_mode.currentIndexChanged.connect(self.vid_sub.setCurrentIndex)
        lay.addWidget(self.vid_sub, 1)
        return w

    def _build_audio_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QLabel("AUDIO ACTION")
        hdr.setObjectName("SectionHeader")
        lay.addWidget(hdr)

        self.aud_mode = QComboBox()
        self.aud_mode.addItem("Convert Audio Format & Bitrate", "convert")
        self.aud_mode.addItem("Compress Audio to Target File Size", "compress_size")
        lay.addWidget(self.aud_mode)

        row_fmt = QHBoxLayout()
        row_fmt.addWidget(QLabel("Output Format:"))
        self.aud_fmt = QComboBox()
        for f, lbl in (
            ("mp3", "MP3"),
            ("m4a", "M4A (AAC)"),
            ("opus", "OPUS (Compact)"),
            ("wav", "WAV"),
            ("flac", "FLAC"),
            ("ogg", "OGG"),
        ):
            self.aud_fmt.addItem(lbl, f)
        row_fmt.addWidget(self.aud_fmt, 1)

        row_fmt.addSpacing(12)
        self.lbl_aud_bitrate = QLabel("Bitrate:")
        row_fmt.addWidget(self.lbl_aud_bitrate)
        self.aud_bitrate = QComboBox()
        for br in ("320k", "192k", "128k", "96k", "64k"):
            self.aud_bitrate.addItem(br, br)
        self.aud_bitrate.setCurrentIndex(1)
        row_fmt.addWidget(self.aud_bitrate, 1)
        lay.addLayout(row_fmt)

        self.aud_size_row = QWidget()
        sr = QHBoxLayout(self.aud_size_row)
        sr.setContentsMargins(0, 0, 0, 0)
        sr.addWidget(QLabel("Target Size:"))
        self.aud_target_val = QDoubleSpinBox()
        self.aud_target_val.setRange(0.1, 10000.0)
        self.aud_target_val.setValue(3.0)
        self.aud_target_val.setDecimals(1)
        self.aud_target_val.setMinimumWidth(100)
        sr.addWidget(self.aud_target_val)

        self.aud_target_unit = QComboBox()
        for u in ("KB", "MB", "GB"):
            self.aud_target_unit.addItem(u, u)
        self.aud_target_unit.setCurrentIndex(1)
        self.aud_target_unit.setMinimumWidth(75)
        sr.addWidget(self.aud_target_unit)
        sr.addStretch(1)
        self.aud_size_row.setVisible(False)
        lay.addWidget(self.aud_size_row)

        def _toggle_aud(idx: int):
            is_size = idx == 1
            self.aud_size_row.setVisible(is_size)
            self.aud_bitrate.setVisible(not is_size)
            self.lbl_aud_bitrate.setVisible(not is_size)

        self.aud_mode.currentIndexChanged.connect(_toggle_aud)
        lay.addStretch(1)
        return w

    def _build_image_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QLabel("IMAGE ACTION")
        hdr.setObjectName("SectionHeader")
        lay.addWidget(hdr)

        self.img_mode = QComboBox()
        self.img_mode.addItem("Compress to Exact Target Size", "compress_size")
        self.img_mode.addItem("Compress by Quality & Resize", "compress_quality")
        self.img_mode.addItem("Convert Image Format (JPG, PNG, WebP, BMP, TIFF, ICO)", "convert")
        self.img_mode.addItem("Merge All Queued Image(s) into Single PDF", "merge_to_pdf")
        lay.addWidget(self.img_mode)

        self.img_sub = QStackedWidget()

        # Sub 0: Target Size
        p0 = QWidget()
        p0_l = QVBoxLayout(p0)
        p0_l.setContentsMargins(0, 4, 0, 0)
        row0 = QHBoxLayout()
        row0.addWidget(QLabel("Max Size:"))
        self.img_target_val = QDoubleSpinBox()
        self.img_target_val.setRange(1.0, 100000.0)
        self.img_target_val.setValue(200.0)
        self.img_target_val.setDecimals(1)
        self.img_target_val.setMinimumWidth(100)
        row0.addWidget(self.img_target_val)

        self.img_target_unit = QComboBox()
        for u in ("KB", "MB", "GB"):
            self.img_target_unit.addItem(u, u)
        self.img_target_unit.setCurrentIndex(0)
        self.img_target_unit.setMinimumWidth(75)
        row0.addWidget(self.img_target_unit)

        self.img_presets_layout = QHBoxLayout()
        self.img_presets_layout.setSpacing(6)
        row0.addLayout(self.img_presets_layout)
        row0.addStretch(1)
        p0_l.addLayout(row0)

        row0b = QHBoxLayout()
        row0b.addWidget(QLabel("Output Format:"))
        self.img_size_fmt = QComboBox()
        self.img_size_fmt.addItem("JPG (Best for photos & forms)", "jpg")
        self.img_size_fmt.addItem("WebP (Smallest modern web format)", "webp")
        if AVIF_AVAILABLE:
            self.img_size_fmt.addItem("AVIF (Next-gen ultra-compact)", "avif")
        self.img_size_fmt.addItem("PNG (Lossless / OxiPNG optimized)", "png")
        row0b.addWidget(self.img_size_fmt, 1)
        p0_l.addLayout(row0b)
        p0_l.addStretch(1)
        self.img_sub.addWidget(p0)

        # Sub 1: Quality + Resize
        p1 = QWidget()
        p1_l = QVBoxLayout(p1)
        p1_l.setContentsMargins(0, 4, 0, 0)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Quality:"))
        self.img_qual = QComboBox()
        self.img_qual.addItem("High (88%)", 88)
        self.img_qual.addItem("Balanced (75%)", 75)
        self.img_qual.addItem("Small (55%)", 55)
        self.img_qual.setCurrentIndex(1)
        row1.addWidget(self.img_qual, 1)
        row1.addSpacing(10)
        row1.addWidget(QLabel("Max Edge:"))
        self.img_max_dim = QComboBox()
        self.img_max_dim.addItem("Keep Original Size", 0)
        self.img_max_dim.addItem("1920 px (Full HD)", 1920)
        self.img_max_dim.addItem("1280 px (HD)", 1280)
        self.img_max_dim.addItem("800 px (Web)", 800)
        row1.addWidget(self.img_max_dim, 1)
        p1_l.addLayout(row1)
        p1_l.addStretch(1)
        self.img_sub.addWidget(p1)

        # Sub 2: Convert Format
        p2 = QWidget()
        p2_l = QVBoxLayout(p2)
        p2_l.setContentsMargins(0, 4, 0, 0)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Target Format:"))
        self.img_conv_fmt = QComboBox()
        img_fmts = ["jpg", "png", "webp"] + (["avif"] if AVIF_AVAILABLE else []) + ["bmp", "tiff", "gif", "ico"]
        for f in img_fmts:
            self.img_conv_fmt.addItem(f.upper(), f)
        self.img_conv_fmt.setCurrentIndex(2)
        row2.addWidget(self.img_conv_fmt, 1)
        row2.addSpacing(10)
        row2.addWidget(QLabel("Resize:"))
        self.img_conv_dim = QComboBox()
        self.img_conv_dim.addItem("Keep Original", 0)
        self.img_conv_dim.addItem("Max 1920 px", 1920)
        self.img_conv_dim.addItem("Max 1280 px", 1280)
        self.img_conv_dim.addItem("Max 800 px", 800)
        row2.addWidget(self.img_conv_dim, 1)
        p2_l.addLayout(row2)
        p2_l.addStretch(1)
        self.img_sub.addWidget(p2)

        # Sub 3: Merge to PDF
        p3 = QWidget()
        p3_l = QVBoxLayout(p3)
        p3_l.setContentsMargins(0, 4, 0, 0)
        h3 = QLabel("Combines all dropped images in order into one clean, compact PDF document using lossless img2pdf packing.")
        h3.setObjectName("HintLabel")
        h3.setWordWrap(True)
        p3_l.addWidget(h3)
        p3_l.addStretch(1)
        self.img_sub.addWidget(p3)

        self.img_mode.currentIndexChanged.connect(self.img_sub.setCurrentIndex)
        lay.addWidget(self.img_sub, 1)
        return w

    def _build_pdf_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QLabel("PDF ACTION")
        hdr.setObjectName("SectionHeader")
        lay.addWidget(hdr)

        self.pdf_mode = QComboBox()
        self.pdf_mode.addItem("Compress PDF Size (PyMuPDF + qpdf)", "compress")
        self.pdf_mode.addItem("Convert PDF Pages -> Images (PNG / JPG / WebP)", "to_images")
        self.pdf_mode.addItem("Convert PDF -> Editable Word (.docx)", "to_docx")
        self.pdf_mode.addItem("Merge Multiple Queued PDFs into One", "merge")
        self.pdf_mode.addItem("Split / Extract Page Range (e.g. 1-3, 5)", "split")
        self.pdf_mode.addItem("Rotate PDF Pages (90° / 180° / 270°)", "rotate")
        lay.addWidget(self.pdf_mode)

        self.pdf_sub = QStackedWidget()

        # Sub 0: Compress PDF
        p0 = QWidget()
        p0_l = QVBoxLayout(p0)
        p0_l.setContentsMargins(0, 4, 0, 0)
        row0 = QHBoxLayout()
        row0.addWidget(QLabel("Compression Level:"))
        self.pdf_preset = QComboBox()
        self.pdf_preset.addItem("Balanced (Sharp text + optimized images)", "balanced")
        self.pdf_preset.addItem("eBook (Medium compression, great for sharing)", "ebook")
        self.pdf_preset.addItem("Screen (Maximum compression, smallest file)", "screen")
        self.pdf_preset.addItem("Lossless Optimize (Structure & streams only)", "lossless")
        self.pdf_preset.addItem("Target File Size", "target_size")
        row0.addWidget(self.pdf_preset, 1)
        p0_l.addLayout(row0)

        self.pdf_target_row = QWidget()
        tr = QHBoxLayout(self.pdf_target_row)
        tr.setContentsMargins(0, 4, 0, 0)
        tr.addWidget(QLabel("Target PDF Size:"))
        self.pdf_target_val = QDoubleSpinBox()
        self.pdf_target_val.setRange(1.0, 100000.0)
        self.pdf_target_val.setValue(2.0)
        self.pdf_target_val.setDecimals(1)
        self.pdf_target_val.setMinimumWidth(100)
        tr.addWidget(self.pdf_target_val)

        self.pdf_target_unit = QComboBox()
        for u in ("KB", "MB", "GB"):
            self.pdf_target_unit.addItem(u, u)
        self.pdf_target_unit.setCurrentIndex(1)
        self.pdf_target_unit.setMinimumWidth(75)
        tr.addWidget(self.pdf_target_unit)

        self.pdf_presets_layout = QHBoxLayout()
        self.pdf_presets_layout.setSpacing(6)
        tr.addLayout(self.pdf_presets_layout)
        tr.addStretch(1)
        self.pdf_target_row.setVisible(False)
        p0_l.addWidget(self.pdf_target_row)

        self.pdf_preset.currentIndexChanged.connect(
            lambda _=0: self.pdf_target_row.setVisible(self.pdf_preset.currentData() == "target_size")
        )
        p0_l.addStretch(1)
        self.pdf_sub.addWidget(p0)

        # Sub 1: PDF -> Images
        p1 = QWidget()
        p1_l = QVBoxLayout(p1)
        p1_l.setContentsMargins(0, 4, 0, 0)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Image Format:"))
        self.pdf_img_fmt = QComboBox()
        for f in ("png", "jpg", "webp"):
            self.pdf_img_fmt.addItem(f.upper(), f)
        row1.addWidget(self.pdf_img_fmt, 1)
        row1.addSpacing(10)
        row1.addWidget(QLabel("DPI:"))
        self.pdf_dpi = QComboBox()
        for d in (100, 150, 200, 300):
            self.pdf_dpi.addItem(f"{d} DPI", d)
        self.pdf_dpi.setCurrentIndex(1)
        row1.addWidget(self.pdf_dpi, 1)
        p1_l.addLayout(row1)
        p1_l.addStretch(1)
        self.pdf_sub.addWidget(p1)

        # Sub 2: PDF -> DOCX (with Conversion Engine selector)
        p2 = QWidget()
        p2_l = QVBoxLayout(p2)
        p2_l.setContentsMargins(0, 4, 0, 0)
        p2_l.setSpacing(8)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Conversion Mode:"))
        self.pdf_docx_engine = QComboBox()
        self.pdf_docx_engine.addItem("Auto — Editable Layout (pdf2docx + PyMuPDF)", "auto")
        self.pdf_docx_engine.addItem("Microsoft Word / LibreOffice (Installed Suite)", "office")
        self.pdf_docx_engine.addItem("Visual Page Copy (For Scanned Image PDFs)", "visual")
        row2.addWidget(self.pdf_docx_engine, 1)
        p2_l.addLayout(row2)
        h2 = QLabel(
            "Automatically unlocks copy-restricted PDFs with qpdf, then reconstructs editable paragraphs, "
            "tables, colors, and inline images using pdf2docx + PyMuPDF."
        )
        h2.setObjectName("HintLabel")
        h2.setWordWrap(True)
        p2_l.addWidget(h2)
        p2_l.addStretch(1)
        self.pdf_sub.addWidget(p2)

        # Sub 3: Merge PDFs
        p3 = QWidget()
        p3_l = QVBoxLayout(p3)
        p3_l.setContentsMargins(0, 4, 0, 0)
        h3 = QLabel("Combines all queued PDF files in order into a single merged PDF.")
        h3.setObjectName("HintLabel")
        h3.setWordWrap(True)
        p3_l.addWidget(h3)
        p3_l.addStretch(1)
        self.pdf_sub.addWidget(p3)

        # Sub 4: Split / Extract Pages
        p4 = QWidget()
        p4_l = QVBoxLayout(p4)
        p4_l.setContentsMargins(0, 4, 0, 0)
        p4_l.setSpacing(8)
        row4 = QHBoxLayout()
        row4.addWidget(QLabel("Pages to Extract:"))
        self.pdf_split_range = QLineEdit()
        self.pdf_split_range.setPlaceholderText("e.g. 1-3, 5, 7-9")
        self.pdf_split_range.setText("1")
        row4.addWidget(self.pdf_split_range, 1)
        p4_l.addLayout(row4)
        h4 = QLabel("Enter 1-based page numbers or ranges separated by commas (e.g. 1-3, 5).")
        h4.setObjectName("HintLabel")
        h4.setWordWrap(True)
        p4_l.addWidget(h4)
        p4_l.addStretch(1)
        self.pdf_sub.addWidget(p4)

        # Sub 5: Rotate Pages
        p5 = QWidget()
        p5_l = QVBoxLayout(p5)
        p5_l.setContentsMargins(0, 4, 0, 0)
        p5_l.setSpacing(8)
        row5 = QHBoxLayout()
        row5.addWidget(QLabel("Rotate Clockwise:"))
        self.pdf_rotate_angle = QComboBox()
        self.pdf_rotate_angle.addItem("90° Right", 90)
        self.pdf_rotate_angle.addItem("180° Upside Down", 180)
        self.pdf_rotate_angle.addItem("270° (90° Left)", 270)
        row5.addWidget(self.pdf_rotate_angle, 1)
        row5.addSpacing(10)
        row5.addWidget(QLabel("Pages:"))
        self.pdf_rotate_range = QLineEdit()
        self.pdf_rotate_range.setPlaceholderText("All (or e.g. 1, 3-4)")
        row5.addWidget(self.pdf_rotate_range, 1)
        p5_l.addLayout(row5)
        h5 = QLabel("Leave Pages blank to rotate every page in the PDF.")
        h5.setObjectName("HintLabel")
        h5.setWordWrap(True)
        p5_l.addWidget(h5)
        p5_l.addStretch(1)
        self.pdf_sub.addWidget(p5)

        self.pdf_mode.currentIndexChanged.connect(self.pdf_sub.setCurrentIndex)
        lay.addWidget(self.pdf_sub, 1)

        # Populate default presets now that all target-size panels are constructed
        self._refresh_size_controls_for_files([])
        return w

    def _build_doc_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QLabel("DOCUMENT CONVERSION")
        hdr.setObjectName("SectionHeader")
        lay.addWidget(hdr)

        row = QHBoxLayout()
        row.addWidget(QLabel("Convert To:"))
        self.doc_fmt = QComboBox()
        self.doc_fmt.addItem("PDF Document (.pdf)", "pdf")
        self.doc_fmt.addItem("Microsoft Word (.docx)", "docx")
        self.doc_fmt.addItem("Web Page (.html)", "html")
        self.doc_fmt.addItem("Markdown (.md)", "md")
        self.doc_fmt.addItem("Plain Text (.txt)", "txt")
        row.addWidget(self.doc_fmt, 1)
        lay.addLayout(row)

        hint = QLabel(
            "Supports PDF, DOCX, DOC, ODT, RTF, XLSX, PPTX, EPUB, Markdown (.md), HTML, and TXT.\n"
            "PDF -> DOCX uses pdf2docx + PyMuPDF; Office -> PDF uses Microsoft Word, LibreOffice (1-click in Engines), or Styled Edge PDF."
        )
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addStretch(1)
        return w

    # -----------------------------------------------------
    # UI Events & Execution
    # -----------------------------------------------------
    def _on_tab_clicked(self, idx: int):
        self._active_category = self.CATEGORIES[idx]
        self.stack.setCurrentIndex(idx)

    def _select_category(self, category: str):
        if category in self.CATEGORIES:
            idx = self.CATEGORIES.index(category)
            self._active_category = category
            self.cat_buttons[category].setChecked(True)
            self.stack.setCurrentIndex(idx)

    def _on_files_changed(self, files: list[Path]):
        self.btn_start.setEnabled(len(files) > 0)
        self.btn_open_folder.setVisible(False)
        self.progress_bar.setValue(0)
        self._refresh_size_controls_for_files(files)

        if not files:
            self.lbl_status.setStyleSheet("color: #94A3B8;")
            self.lbl_status.setText("Ready. Drop any file above to begin.")
            return

        detected = detect_category(files[0])
        if detected:
            self._select_category(detected)
            self.lbl_status.setStyleSheet("color: #94A3B8;")
            self.lbl_status.setText(f"Auto-detected {detected.upper()} — ready to process.")
        else:
            self.lbl_status.setStyleSheet("color: #FBBF24;")
            self.lbl_status.setText("File added. Choose the matching category tab above.")

    def _on_same_folder_toggled(self, checked: bool):
        self.btn_pick_out.setVisible(not checked)
        if checked:
            self._custom_out_dir = None
            self.lbl_out_dir.setText("")
        elif not self._custom_out_dir:
            self._pick_output_folder()

    def _pick_output_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose Output Folder")
        if folder:
            self._custom_out_dir = Path(folder)
            self.lbl_out_dir.setText(str(self._custom_out_dir))
        elif not self._custom_out_dir:
            self.chk_same_folder.setChecked(True)

    def _set_target_size(self, val_spin, unit_combo, val: float, unit: str):
        val_spin.setValue(val)
        idx = unit_combo.findData(unit)
        if idx >= 0:
            unit_combo.setCurrentIndex(idx)

    def _show_info_dialog(self, topic: str):
        dialog = QDialog(self)
        dialog.setWindowTitle(f"AnyFile Desk — {topic.title()} Info & Estimator")
        dialog.setMinimumSize(480, 360)
        dialog.setModal(True)

        lay = QVBoxLayout(dialog)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        title = QLabel(f"About Video {topic.title()}")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: white;")
        lay.addWidget(title)

        browser = QTextBrowser()
        browser.setStyleSheet(
            "background-color: #171A27; border: 1px solid #252A40; border-radius: 8px; padding: 10px; color: #CBD5E1;"
        )

        files = self.drop_zone.files
        duration_sec = 0.0
        source_desc = ""
        if files and detect_category(files[0]) == "video":
            try:
                from src.engines.video_engine import probe_media
                info = probe_media(files[0])
                duration_sec = info.get("duration", 0.0)
                source_desc = f"Calculated from queued video ({files[0].name}, duration {duration_sec:.1f}s)."
            except Exception:
                pass

        selected_res = self.vid_res.currentData() if hasattr(self, "vid_res") else 720
        selected_fps_val = self.vid_fps.currentData() if hasattr(self, "vid_fps") else 30
        if selected_fps_val <= 0:
            selected_fps_val = 30

        res_map_bps = {1080: 5_000_000, 720: 2_500_000, 480: 1_200_000, 360: 800_000, 240: 500_000, 144: 250_000}
        base_bps = res_map_bps.get(selected_res, 2_500_000)

        fps_scale = selected_fps_val / 30.0
        effective_bps = base_bps * fps_scale

        if duration_sec > 0:
            est_bytes = (effective_bps * duration_sec) / 8.0
            est_str = f"{est_bytes / (1024*1024):.2f} MB" if est_bytes < 1024*1024*1024 else f"{est_bytes / (1024*1024*1024):.2f} GB"
            estimate_text = f"<b>Estimated Output Size:</b> {est_str} ({source_desc})"
        else:
            min_bytes = (effective_bps * 60) / 8.0
            est_str = f"{min_bytes / (1024*1024):.2f} MB/min"
            estimate_text = f"<b>Estimated Output Size:</b> ~{est_str} (Based on standard H.264 bitrate for {selected_res}p at {selected_fps_val} fps when no video is queued; load a video for exact duration-based calculation)."

        if topic == "resolution":
            html_content = (
                "<h3>Why Resolution Matters</h3>"
                "<p><b>Resolution</b> refers to the pixel dimensions of your video (e.g., 1080p is 1920x1080, 720p is 1280x720).</p>"
                "<ul>"
                "<li><b>1080p (Full HD):</b> Maximum sharpness for large screens and modern displays, but results in larger file sizes.</li>"
                "<li><b>720p (HD):</b> Excellent balance of visual clarity and compact file size for web sharing and mobile viewing.</li>"
                "<li><b>480p / 360p / Lower:</b> Great for archival or heavily restricted file size limits, with noticeable softness.</li>"
                "</ul>"
                f"<hr style='border: 1px solid #252A40; margin: 12px 0;'><p>{estimate_text}</p>"
            )
        else:
            html_content = (
                "<h3>Why Frame Rate (FPS) Matters</h3>"
                "<p><b>Frame Rate (FPS - Frames Per Second)</b> determines how many individual images are shown per second in your video.</p>"
                "<ul>"
                "<li><b>60 FPS:</b> Extremely smooth motion, ideal for gaming, sports, and fast action. Produces noticeably larger files (+ ~50% vs 30 fps).</li>"
                "<li><b>30 FPS:</b> The worldwide standard for TV, YouTube, and general home video. Excellent motion-to-size balance.</li>"
                "<li><b>24 FPS:</b> The cinematic film look with natural motion blur. Reduces file size and gives a classic movie feel.</li>"
                "</ul>"
                f"<hr style='border: 1px solid #252A40; margin: 12px 0;'><p>{estimate_text}</p>"
            )

        browser.setHtml(html_content)
        lay.addWidget(browser, 1)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(dialog.accept)
        lay.addWidget(btn_close)

        dialog.setModal(True)
        dialog.open()

    def _gather_options(self) -> dict:
        cat = self._active_category
        if cat == "video":
            return {
                "mode": self.vid_mode.currentData(),
                "target_size_val": self.vid_target_val.value(),
                "target_size_unit": self.vid_target_unit.currentData(),
                "resolution": self.vid_res.currentData(),
                "fps": self.vid_fps.currentData(),
                "quality": self.vid_qual.currentData(),
                "format": self.vid_fmt.currentData(),
                "audio_format": self.vid_aud_fmt.currentData(),
            }
        if cat == "audio":
            return {
                "mode": self.aud_mode.currentData(),
                "format": self.aud_fmt.currentData(),
                "bitrate": self.aud_bitrate.currentData(),
                "target_size_val": self.aud_target_val.value(),
                "target_size_unit": self.aud_target_unit.currentData(),
            }
        if cat == "image":
            mode = self.img_mode.currentData()
            return {
                "mode": mode,
                "target_size_val": self.img_target_val.value(),
                "target_size_unit": self.img_target_unit.currentData(),
                "format": self.img_size_fmt.currentData() if mode == "compress_size" else (
                    self.img_conv_fmt.currentData() if mode == "convert" else "same"
                ),
                "quality": self.img_qual.currentData(),
                "max_dim": self.img_max_dim.currentData() if mode == "compress_quality" else self.img_conv_dim.currentData(),
            }
        if cat == "pdf":
            val = self.pdf_target_val.value()
            unit = self.pdf_target_unit.currentData() or "MB"
            target_mb = val / 1024.0 if unit == "KB" else (val * 1024.0 if unit == "GB" else val)
            pdf_mode = self.pdf_mode.currentData()
            return {
                "mode": pdf_mode,
                "preset": self.pdf_preset.currentData(),
                "target_size_val": val,
                "target_size_unit": unit,
                "target_mb": target_mb,
                "image_format": self.pdf_img_fmt.currentData(),
                "dpi": self.pdf_dpi.currentData(),
                "docx_engine": self.pdf_docx_engine.currentData(),
                "page_range": self.pdf_split_range.text().strip() if pdf_mode == "split" else self.pdf_rotate_range.text().strip(),
                "rotate_angle": self.pdf_rotate_angle.currentData(),
            }
        return {"format": self.doc_fmt.currentData()}

    def _set_running(self, running: bool):
        self.btn_start.setEnabled((not running) and len(self.drop_zone.files) > 0)
        self.btn_cancel.setVisible(running)
        self.drop_zone.setEnabled(not running)
        for b in self.cat_buttons.values():
            b.setEnabled(not running)
        if running:
            self.btn_open_folder.setVisible(False)

    def _start_processing(self, extra_options: dict | None = None):
        files = self.drop_zone.files
        if not files:
            return
        options = self._gather_options()
        if extra_options:
            options.update(extra_options)
        out_dir = None if self.chk_same_folder.isChecked() else self._custom_out_dir

        self._last_outputs = []
        self.progress_bar.setValue(0)
        self.lbl_status.setStyleSheet("color: #94A3B8;")
        self.lbl_status.setText("Starting...")
        self._set_running(True)

        self._worker = ConversionWorker(files, self._active_category, options, out_dir, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_all.connect(self._on_finished)
        self._worker.start()

    def _cancel_processing(self):
        if self._worker and self._worker.isRunning():
            self.lbl_status.setText("Cancelling...")
            self._worker.cancel()

    def _on_progress(self, pct: int, msg: str):
        self.progress_bar.setValue(pct)
        self.lbl_status.setText(msg)

    def _on_finished(self, success: bool, outputs: list, message: str):
        self._set_running(False)
        self._last_outputs = outputs
        if success:
            self.progress_bar.setValue(100)
            self.lbl_status.setStyleSheet("color: #4ADE80; font-weight: 500;")
            self.lbl_status.setText(message)
            if outputs:
                self.btn_open_folder.setVisible(True)
        else:
            self.progress_bar.setValue(0)
            self.lbl_status.setStyleSheet("color: #F87171;")
            self.lbl_status.setText(message)
            if PASSWORD_REQUIRED_PREFIX in message:
                pw, ok = QInputDialog.getText(
                    self,
                    f"{APP_NAME} — Password-Protected PDF",
                    "This PDF requires an open password to process:",
                    QLineEdit.EchoMode.Password,
                )
                if ok and pw:
                    self._start_processing({"password": pw})
                return
            if "Cancelled" not in message:
                QMessageBox.warning(self, APP_NAME, message)

    def _open_output_folder(self):
        if not self._last_outputs:
            return
        reveal_in_folder(self._last_outputs[0])
