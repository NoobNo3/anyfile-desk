from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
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
    APP_TAGLINE,
    APP_VERSION,
    detect_category,
    get_resource_path,
)
from src.ui.drop_zone import FileDropZone
from src.ui.worker import ConversionWorker
from src.utils.binaries import get_engine_status


class EngineStatusDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Installed Engines")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel("Bundled & Detected Engines")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: white;")
        layout.addWidget(title)

        sub = QLabel("All engines run 100% locally on your PC — no files are ever uploaded online.")
        sub.setObjectName("HintLabel")
        layout.addWidget(sub)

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
            layout.addWidget(card)

        btn_close = QPushButton("Close")
        btn_close.setObjectName("PrimaryBtn")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setMinimumSize(520, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel(f"{APP_NAME} v{APP_VERSION}")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: white;")
        layout.addWidget(title)

        info = QLabel(f"{APP_TAGLINE}\nLicense: {APP_LICENSE} (Open Source)")
        info.setObjectName("HintLabel")
        layout.addWidget(info)

        browser = QTextBrowser()
        browser.setStyleSheet(
            "background-color: #171A27; border: 1px solid #252A40; border-radius: 8px; padding: 8px; color: #CBD5E1;"
        )
        lic_file = get_resource_path("THIRD_PARTY_LICENSES.txt")
        if lic_file.exists():
            browser.setPlainText(lic_file.read_text(encoding="utf-8", errors="replace"))
        else:
            browser.setPlainText(
                "Powered by open-source engines:\n"
                "- FFmpeg (GPL v3 / LGPL)\n"
                "- Pillow (MIT-CMU)\n"
                "- pypdf (BSD-3-Clause) & qpdf (Apache 2.0)\n"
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


class MainWindow(QMainWindow):
    CATEGORIES = ["video", "audio", "image", "pdf", "document"]

    def __init__(self, initial_files: list[str] | None = None):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}")
        self.setMinimumSize(640, 690)
        self.resize(670, 720)

        icon_path = get_resource_path("assets/AnyFileDesk.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._active_category = "video"
        self._custom_out_dir: Path | None = None
        self._last_outputs: list[Path] = []
        self._worker: ConversionWorker | None = None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # 1. Header Bar
        header = QHBoxLayout()
        png_path = get_resource_path("assets/AnyFileDesk.png")
        if png_path.exists():
            logo = QLabel()
            logo.setPixmap(QPixmap(str(png_path)).scaled(42, 42, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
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
        btn_about.clicked.connect(lambda: AboutDialog(self).exec())
        header.addWidget(btn_about)

        root.addLayout(header)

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
        self.btn_start.clicked.connect(self._start_processing)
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
        self.vid_mode.addItem("Compress to Target File Size (MB) — 2-Pass", "compress_size")
        self.vid_mode.addItem("Compress by Resolution (1080p - 144p)", "compress_res")
        self.vid_mode.addItem("Convert Video Format (MP4, MKV, MOV, WebM, AVI, GIF)", "convert")
        self.vid_mode.addItem("Extract Audio Track (MP3, M4A, WAV, FLAC, OGG)", "extract_audio")
        lay.addWidget(self.vid_mode)

        self.vid_sub = QStackedWidget()

        # Sub 0: Target Size
        p0 = QWidget()
        p0_l = QVBoxLayout(p0)
        p0_l.setContentsMargins(0, 4, 0, 0)
        p0_l.addWidget(QLabel("Maximum File Size (MB):"))
        row0 = QHBoxLayout()
        self.vid_target_mb = QDoubleSpinBox()
        self.vid_target_mb.setRange(0.5, 4096.0)
        self.vid_target_mb.setValue(10.0)
        self.vid_target_mb.setDecimals(1)
        self.vid_target_mb.setSuffix(" MB")
        self.vid_target_mb.setMinimumWidth(115)
        row0.addWidget(self.vid_target_mb)
        for mb in (8, 10, 25, 50):
            b = QPushButton(f"{mb} MB")
            b.setObjectName("PresetBtn")
            b.clicked.connect(lambda _=False, v=mb: self.vid_target_mb.setValue(float(v)))
            row0.addWidget(b)
        row0.addStretch(1)
        p0_l.addLayout(row0)
        hint0 = QLabel("Uses 2-pass H.264 encoding (~90% of cap) so a 10 MB limit lands around 8.5–9.2 MB with maximum sharpness.")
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
        self.vid_res = QComboBox()
        for r in ("1080", "720", "480", "360", "240", "144"):
            self.vid_res.addItem(f"{r}p", int(r))
        self.vid_res.setCurrentIndex(1)
        self.vid_qual = QComboBox()
        self.vid_qual.addItem("Balanced Quality (CRF 23)", "balanced")
        self.vid_qual.addItem("High Quality (CRF 20)", "high")
        self.vid_qual.addItem("Smallest File (CRF 28)", "small")
        row1.addWidget(QLabel("Target Resolution:"))
        row1.addWidget(self.vid_res, 1)
        row1.addSpacing(10)
        row1.addWidget(QLabel("Quality:"))
        row1.addWidget(self.vid_qual, 1)
        p1_l.addLayout(row1)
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
        self.aud_mode.addItem("Compress Audio to Target File Size (MB)", "compress_size")
        lay.addWidget(self.aud_mode)

        row_fmt = QHBoxLayout()
        row_fmt.addWidget(QLabel("Output Format:"))
        self.aud_fmt = QComboBox()
        for f in ("mp3", "m4a", "wav", "flac", "ogg", "aac"):
            self.aud_fmt.addItem(f.upper(), f)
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
        sr.addWidget(QLabel("Target Size (MB):"))
        self.aud_target_mb = QDoubleSpinBox()
        self.aud_target_mb.setRange(0.2, 500.0)
        self.aud_target_mb.setValue(3.0)
        self.aud_target_mb.setDecimals(1)
        self.aud_target_mb.setSuffix(" MB")
        sr.addWidget(self.aud_target_mb)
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
        self.img_mode.addItem("Compress to Exact Target Size (KB)", "compress_size")
        self.img_mode.addItem("Compress by Quality & Resize", "compress_quality")
        self.img_mode.addItem("Convert Image Format (JPG, PNG, WebP, BMP, TIFF, ICO)", "convert")
        self.img_mode.addItem("Merge All Queued Image(s) into Single PDF", "merge_to_pdf")
        lay.addWidget(self.img_mode)

        self.img_sub = QStackedWidget()

        # Sub 0: Target KB
        p0 = QWidget()
        p0_l = QVBoxLayout(p0)
        p0_l.setContentsMargins(0, 4, 0, 0)
        row0 = QHBoxLayout()
        row0.addWidget(QLabel("Max Size:"))
        self.img_target_kb = QDoubleSpinBox()
        self.img_target_kb.setRange(10.0, 50000.0)
        self.img_target_kb.setValue(200.0)
        self.img_target_kb.setDecimals(0)
        self.img_target_kb.setSuffix(" KB")
        self.img_target_kb.setMinimumWidth(115)
        row0.addWidget(self.img_target_kb)
        for kb in (50, 100, 200, 500, 1024):
            b = QPushButton(f"{kb} KB" if kb < 1024 else "1 MB")
            b.setObjectName("PresetBtn")
            b.clicked.connect(lambda _=False, v=kb: self.img_target_kb.setValue(float(v)))
            row0.addWidget(b)
        row0.addStretch(1)
        p0_l.addLayout(row0)

        row0b = QHBoxLayout()
        row0b.addWidget(QLabel("Output Format:"))
        self.img_size_fmt = QComboBox()
        self.img_size_fmt.addItem("JPG (Best for photos & forms)", "jpg")
        self.img_size_fmt.addItem("WebP (Smallest modern web format)", "webp")
        self.img_size_fmt.addItem("PNG (Lossless / transparent)", "png")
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
        for f in ("jpg", "png", "webp", "bmp", "tiff", "gif", "ico"):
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
        self.pdf_mode.addItem("Compress PDF Size (pypdf + qpdf)", "compress")
        self.pdf_mode.addItem("Convert PDF Pages -> Images (PNG / JPG / WebP)", "to_images")
        self.pdf_mode.addItem("Convert PDF -> Editable Word (.docx)", "to_docx")
        self.pdf_mode.addItem("Merge Multiple Queued PDFs into One", "merge")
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
        self.pdf_preset.addItem("Target File Size (MB)", "target_size")
        row0.addWidget(self.pdf_preset, 1)
        p0_l.addLayout(row0)

        self.pdf_target_row = QWidget()
        tr = QHBoxLayout(self.pdf_target_row)
        tr.setContentsMargins(0, 4, 0, 0)
        tr.addWidget(QLabel("Target PDF Size:"))
        self.pdf_target_mb = QDoubleSpinBox()
        self.pdf_target_mb.setRange(0.2, 500.0)
        self.pdf_target_mb.setValue(2.0)
        self.pdf_target_mb.setDecimals(1)
        self.pdf_target_mb.setSuffix(" MB")
        tr.addWidget(self.pdf_target_mb)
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

        # Sub 2: PDF -> DOCX
        p2 = QWidget()
        p2_l = QVBoxLayout(p2)
        p2_l.setContentsMargins(0, 4, 0, 0)
        h2 = QLabel("Automatically uses Microsoft Word (if installed) for full layout fidelity, then LibreOffice, then built-in offline pdfplumber + python-docx.")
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

        self.pdf_mode.currentIndexChanged.connect(self.pdf_sub.setCurrentIndex)
        lay.addWidget(self.pdf_sub, 1)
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
            "Supports DOCX, Markdown (.md), HTML, RTF, and TXT.\n"
            "DOCX -> PDF uses Microsoft Word silently when available, falling back cleanly to LibreOffice or built-in Mammoth + Edge headless PDF."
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

    def _gather_options(self) -> dict:
        cat = self._active_category
        if cat == "video":
            return {
                "mode": self.vid_mode.currentData(),
                "target_mb": self.vid_target_mb.value(),
                "resolution": self.vid_res.currentData(),
                "quality": self.vid_qual.currentData(),
                "format": self.vid_fmt.currentData(),
                "audio_format": self.vid_aud_fmt.currentData(),
            }
        if cat == "audio":
            return {
                "mode": self.aud_mode.currentData(),
                "format": self.aud_fmt.currentData(),
                "bitrate": self.aud_bitrate.currentData(),
                "target_mb": self.aud_target_mb.value(),
            }
        if cat == "image":
            mode = self.img_mode.currentData()
            return {
                "mode": mode,
                "target_kb": self.img_target_kb.value(),
                "format": self.img_size_fmt.currentData() if mode == "compress_size" else (
                    self.img_conv_fmt.currentData() if mode == "convert" else "same"
                ),
                "quality": self.img_qual.currentData(),
                "max_dim": self.img_max_dim.currentData() if mode == "compress_quality" else self.img_conv_dim.currentData(),
            }
        if cat == "pdf":
            return {
                "mode": self.pdf_mode.currentData(),
                "preset": self.pdf_preset.currentData(),
                "target_mb": self.pdf_target_mb.value(),
                "image_format": self.pdf_img_fmt.currentData(),
                "dpi": self.pdf_dpi.currentData(),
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

    def _start_processing(self):
        files = self.drop_zone.files
        if not files:
            return
        options = self._gather_options()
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
            if "Cancelled" not in message:
                QMessageBox.warning(self, APP_NAME, message)

    def _open_output_folder(self):
        if not self._last_outputs:
            return
        target = self._last_outputs[0]
        if not target.exists():
            target = target.parent
        if sys.platform == "win32":
            if target.is_file():
                subprocess.Popen(["explorer", f"/select,{str(target)}"])
            else:
                os.startfile(str(target))
        else:
            subprocess.Popen(["xdg-open", str(target.parent if target.is_file() else target)])
