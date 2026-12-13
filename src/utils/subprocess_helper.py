from __future__ import annotations

import subprocess
import sys
import threading
import time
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
