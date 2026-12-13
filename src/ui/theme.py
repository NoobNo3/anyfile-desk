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

QCheckBox::indicator:checked {
    background-color: #3B82F6;
    border-color: #3B82F6;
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
