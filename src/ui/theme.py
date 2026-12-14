from __future__ import annotations

import struct
import tempfile
import zlib
from pathlib import Path


def _point_to_segment_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return ((px - proj_x) ** 2 + (py - proj_y) ** 2) ** 0.5


def _build_checkmark_png_bytes() -> bytes:
    width, height = 16, 16
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            d1 = _point_to_segment_dist(x + 0.5, y + 0.5, 3.6, 8.2, 6.4, 11.2)
            d2 = _point_to_segment_dist(x + 0.5, y + 0.5, 6.4, 11.2, 12.6, 4.6)
            dist = min(d1, d2)
            if dist <= 0.85:
                alpha = 255
            elif dist >= 1.65:
                alpha = 0
            else:
                alpha = int(round(255 * (1.65 - dist) / 0.80))
            rows.extend((255, 255, 255, alpha))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _ensure_checkmark_icon_url() -> str:
    try:
        icon_path = Path(tempfile.gettempdir()) / "anyfile_desk_checkbox_tick.png"
        png_bytes = _build_checkmark_png_bytes()
        if not icon_path.exists() or icon_path.read_bytes() != png_bytes:
            icon_path.write_bytes(png_bytes)
        return icon_path.resolve().as_posix()
    except OSError:
        return ""


_CHECKMARK_URL = _ensure_checkmark_icon_url()
_CHECKED_INDICATOR_IMAGE = f'    image: url("{_CHECKMARK_URL}");\n' if _CHECKMARK_URL else ""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0F111A;
    color: #F3F4F6;
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 13px;
}

QWidget {
    color: #F3F4F6;
    font-family: "Segoe UI", Arial, sans-serif;
}

QFrame#Card {
    background-color: #171A27;
    border: 1px solid #252A40;
    border-radius: 12px;
}

QFrame#DropZone {
    background-color: #171A27;
    border: 1.5px dashed #334155;
    border-radius: 12px;
}

QFrame#DropZone[dragActive="true"] {
    background-color: #1A243B;
    border: 1.5px dashed #60A5FA;
}

QFrame#DropZone[hasFiles="true"] {
    border: 1.5px solid #3B82F6;
}

QLabel#TitleLabel {
    font-size: 21px;
    font-weight: 700;
    color: #FFFFFF;
}

QLabel#SubtitleLabel {
    font-size: 12px;
    color: #94A3B8;
}

QLabel#SectionHeader {
    font-size: 11px;
    font-weight: 700;
    color: #64748B;
    letter-spacing: 0.6px;
}

QLabel#HintLabel {
    font-size: 12px;
    color: #94A3B8;
}

QPushButton#PrimaryBtn {
    background-color: #3B82F6;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 600;
    border: none;
    border-radius: 8px;
    padding: 10px 20px;
    min-height: 22px;
}

QPushButton#PrimaryBtn:hover {
    background-color: #2563EB;
}

QPushButton#PrimaryBtn:disabled {
    background-color: #1E293B;
    color: #64748B;
}

QPushButton#SecondaryBtn {
    background-color: #1E2235;
    color: #E2E8F0;
    font-size: 12.5px;
    font-weight: 500;
    border: 1px solid #2E344E;
    border-radius: 8px;
    padding: 6px 14px;
}

QPushButton#SecondaryBtn:hover {
    background-color: #282E47;
    color: #FFFFFF;
}

QPushButton#SecondaryBtn:disabled {
    color: #475569;
}

QPushButton#DangerBtn {
    background-color: #7F1D1D;
    color: #FECACA;
    font-size: 13px;
    font-weight: 600;
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
}

QPushButton#DangerBtn:hover {
    background-color: #991B1B;
}

QPushButton#PresetBtn {
    background-color: #161926;
    color: #94A3B8;
    font-size: 12px;
    border: 1px solid #2A3047;
    border-radius: 6px;
    padding: 4px 10px;
}

QPushButton#PresetBtn:hover {
    background-color: #232942;
    color: #FFFFFF;
    border-color: #3B82F6;
}

QPushButton#InfoBtn {
    background-color: #1E2235;
    color: #60A5FA;
    font-size: 12px;
    font-weight: 700;
    border: 1px solid #334155;
    border-radius: 11px;
    padding: 0px;
}

QPushButton#InfoBtn:hover {
    background-color: #3B82F6;
    color: #FFFFFF;
    border-color: #3B82F6;
}

QPushButton#CategoryTab {
    background-color: transparent;
    color: #94A3B8;
    font-size: 13px;
    font-weight: 600;
    border: none;
    border-radius: 7px;
    padding: 8px 12px;
}

QPushButton#CategoryTab:hover {
    background-color: #23283D;
    color: #E2E8F0;
}

QPushButton#CategoryTab:checked {
    background-color: #3B82F6;
    color: #FFFFFF;
}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background-color: #0F111A;
    color: #F8FAFC;
    border: 1px solid #334155;
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 20px;
}

QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
    border-color: #3B82F6;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #171A27;
    color: #F8FAFC;
    border: 1px solid #334155;
    selection-background-color: #2563EB;
}

QListWidget {
    background-color: #0F111A;
    border: 1px solid #252A40;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    padding: 5px 8px;
    border-radius: 6px;
    color: #E2E8F0;
}

QListWidget::item:selected {
    background-color: #1E3A8A;
    color: #FFFFFF;
}

QProgressBar {
    background-color: #1E2235;
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #3B82F6;
    border-radius: 4px;
}

QCheckBox {
    spacing: 8px;
    color: #CBD5E1;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0F111A;
}

QCheckBox::indicator:hover {
    border-color: #60A5FA;
}

QCheckBox::indicator:checked {
    background-color: #3B82F6;
    border-color: #3B82F6;
""" + _CHECKED_INDICATOR_IMAGE + """}

QCheckBox::indicator:checked:hover {
    background-color: #2563EB;
    border-color: #2563EB;
}

QScrollBar:vertical {
    background: #0F111A;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #334155;
    border-radius: 4px;
    min-height: 20px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""
