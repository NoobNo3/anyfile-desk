from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from src.config import CATEGORY_LABELS, detect_category, format_bytes


class FileDropZone(QFrame):
    files_changed = Signal(list)  # list[Path]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self._files: list[Path] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        # Header row
        top = QHBoxLayout()
        info_col = QVBoxLayout()
        info_col.setSpacing(2)

        self.lbl_title = QLabel("Drop any file(s) here")
        self.lbl_title.setStyleSheet("font-size: 14.5px; font-weight: 600; color: #F8FAFC;")
        self.lbl_meta = QLabel("Video, Audio, Images, PDFs, Word, Markdown, HTML, or TXT")
        self.lbl_meta.setObjectName("HintLabel")

        info_col.addWidget(self.lbl_title)
        info_col.addWidget(self.lbl_meta)
        top.addLayout(info_col, 1)

        self.btn_browse = QPushButton("Add Files")
        self.btn_browse.setObjectName("SecondaryBtn")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.clicked.connect(self.open_file_dialog)
        top.addWidget(self.btn_browse)

        self.btn_clear = QPushButton("Clear")
        self.btn_clear.setObjectName("SecondaryBtn")
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setVisible(False)
        self.btn_clear.clicked.connect(self.clear_files)
        top.addWidget(self.btn_clear)

        layout.addLayout(top)

        # Compact file queue list (shown when 1+ files added)
        self.list_widget = QListWidget()
        self.list_widget.setMaximumHeight(92)
        self.list_widget.setVisible(False)
        self.list_widget.setToolTip("Double-click an item to remove it from the queue")
        self.list_widget.itemDoubleClicked.connect(self._remove_item)
        layout.addWidget(self.list_widget)

    @property
    def files(self) -> list[Path]:
        return list(self._files)

    def add_files(self, paths: list[str | Path]):
        added = False
        existing = {str(p.resolve()) for p in self._files}
        for raw in paths:
            p = Path(raw)
            if p.is_file():
                key = str(p.resolve())
                if key not in existing:
                    self._files.append(p)
                    existing.add(key)
                    added = True
        if added:
            self._refresh_ui()
            self.files_changed.emit(list(self._files))

    def clear_files(self):
        self._files.clear()
        self._refresh_ui()
        self.files_changed.emit([])

    def _remove_item(self, item: QListWidgetItem):
        row = self.list_widget.row(item)
        if 0 <= row < len(self._files):
            self._files.pop(row)
            self._refresh_ui()
            self.files_changed.emit(list(self._files))

    def _refresh_ui(self):
        self.list_widget.clear()
        count = len(self._files)
        self.setProperty("hasFiles", count > 0)
        self.style().unpolish(self)
        self.style().polish(self)

        if count == 0:
            self.lbl_title.setText("Drop any file(s) here")
            self.lbl_meta.setText("Video, Audio, Images, PDFs, Word, Markdown, HTML, or TXT")
            self.list_widget.setVisible(False)
            self.btn_clear.setVisible(False)
            return

        total_bytes = sum(p.stat().st_size for p in self._files if p.exists())
        if count == 1:
            p = self._files[0]
            cat = CATEGORY_LABELS.get(detect_category(p) or "", "File")
            self.lbl_title.setText(p.name)
            self.lbl_meta.setText(f"{cat}  |  {format_bytes(total_bytes)}  |  Double-click below to remove")
        else:
            self.lbl_title.setText(f"{count} files queued")
            self.lbl_meta.setText(f"Total: {format_bytes(total_bytes)}  |  Double-click any file to remove")

        for p in self._files:
            cat = CATEGORY_LABELS.get(detect_category(p) or "", "Other")
            size_str = format_bytes(p.stat().st_size) if p.exists() else "?"
            self.list_widget.addItem(f"[{cat}]  {p.name}  ({size_str})")

        self.list_widget.setVisible(True)
        self.btn_clear.setVisible(True)

    def open_file_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select file(s) to convert or compress",
            "",
            (
                "All Supported Files (*.mp4 *.mkv *.mov *.avi *.webm *.wmv *.flv *.m4v "
                "*.mp3 *.m4a *.wav *.flac *.ogg *.aac *.opus "
                "*.jpg *.jpeg *.png *.webp *.bmp *.tiff *.tif *.gif *.ico "
                "*.pdf *.docx *.txt *.md *.html *.htm *.rtf);;"
                "Videos (*.mp4 *.mkv *.mov *.avi *.webm *.wmv *.flv);;"
                "Audio (*.mp3 *.m4a *.wav *.flac *.ogg *.aac);;"
                "Images (*.jpg *.jpeg *.png *.webp *.bmp *.tiff *.gif *.ico);;"
                "PDFs (*.pdf);;"
                "Documents (*.docx *.txt *.md *.html *.htm *.rtf);;"
                "All Files (*.*)"
            ),
        )
        if paths:
            self.add_files(paths)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setProperty("dragActive", True)
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QDragLeaveEvent):
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event: QDropEvent):
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        urls = event.mimeData().urls()
        paths = [u.toLocalFile() for u in urls if u.isLocalFile()]
        if paths:
            self.add_files(paths)
            event.acceptProposedAction()
