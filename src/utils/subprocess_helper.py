from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Sequence


def no_window_kwargs() -> dict:
    """Ensure child processes never flash a Command Prompt window on Windows."""
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0  # SW_HIDE
        return {
            "creationflags": subprocess.CREATE_NO_WINDOW,
            "startupinfo": si,
        }
    return {}


def run_silent(
    cmd: Sequence[str],
    cancel_event: threading.Event | None = None,
    timeout: float | None = None,
    cwd: str | None = None,
) -> tuple[int, str, str]:
    """Run an external CLI tool silently with cooperative cancellation."""
    kwargs = no_window_kwargs()
    proc = subprocess.Popen(
        list(cmd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        **kwargs,
    )

    start = time.monotonic()
    while proc.poll() is None:
        if cancel_event and cancel_event.is_set():
            try:
                proc.kill()
            except OSError:
                pass
            proc.wait(timeout=5)
            return -1, "", "Cancelled by user."
        if timeout and (time.monotonic() - start) > timeout:
            try:
                proc.kill()
            except OSError:
                pass
            return -2, "", "Process timed out."
        time.sleep(0.1)

    stdout, stderr = proc.communicate()
    return proc.returncode, stdout, stderr


def reveal_in_folder(target: str | Path) -> bool:
    """Open the system file manager and highlight the target file when possible."""
    raw_path = Path(target)
    if sys.platform == "win32":
        norm_path = os.path.normpath(os.path.abspath(str(raw_path)))
        if os.path.isfile(norm_path):
            try:
                subprocess.Popen(f'explorer.exe /select,"{norm_path}"')
                return True
            except OSError:
                parent_dir = os.path.normpath(os.path.dirname(norm_path))
                if os.path.isdir(parent_dir):
                    os.startfile(parent_dir)
                    return True
                return False

        folder_path = norm_path if os.path.isdir(norm_path) else os.path.normpath(os.path.dirname(norm_path))
        if os.path.isdir(folder_path):
            os.startfile(folder_path)
            return True
        return False

    resolved = raw_path if raw_path.exists() else raw_path.parent
    folder = resolved.parent if resolved.is_file() else resolved
    if folder.is_dir():
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(folder)])
        return True
    return False
