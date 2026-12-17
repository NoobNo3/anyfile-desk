from __future__ import annotations

import os
import sys
from pathlib import Path


def _ensure_std_streams() -> None:
    """Prevent crashes in libraries (such as pdf2docx) when frozen with console=False."""
    if sys.stdout is None:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass
    if sys.stderr is None:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass


_ensure_std_streams()

from PySide6.QtWidgets import QApplication

from src.config import APP_ID, APP_NAME, APP_VERSION
from src.ui.main_window import MainWindow
from src.ui.theme import DARK_STYLESHEET


def main() -> int:
    _ensure_std_streams()

    # Ensure Windows taskbar groups the window under AnyFile Desk's own icon
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{APP_ID}.{APP_VERSION}")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(DARK_STYLESHEET)

    initial_files = [arg for arg in sys.argv[1:] if Path(arg).is_file()]
    win = MainWindow(initial_files=initial_files)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
