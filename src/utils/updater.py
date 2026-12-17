from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.config import APP_LATEST_RELEASE_API, APP_RELEASES_URL, APP_VERSION


@dataclass
class ReleaseInfo:
    tag_name: str
    version: str
    html_url: str
    notes: str
    installer_name: str
    installer_url: str
    installer_size: int
    portable_name: str
    portable_url: str
    portable_size: int


def parse_version_tuple(version_str: str) -> tuple[int, ...]:
    cleaned = (version_str or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0, 0, 0)


def is_newer_version(remote_version: str, current_version: str = APP_VERSION) -> bool:
    rem = parse_version_tuple(remote_version)
    cur = parse_version_tuple(current_version)
    max_len = max(len(rem), len(cur))
    rem_pad = rem + (0,) * (max_len - len(rem))
    cur_pad = cur + (0,) * (max_len - len(cur))
    return rem_pad > cur_pad


def select_release_assets(assets: list[dict]) -> tuple[dict | None, dict | None]:
    """Pick the best Windows installer .exe and portable .zip from GitHub release assets."""
    installer = None
    setup_fallback = None
    portable = None

    for asset in assets or []:
        name = str(asset.get("name") or "")
        low = name.lower()
        url = str(asset.get("browser_download_url") or "")
        if not url:
            continue
        if low.endswith(".exe"):
            if "installer" in low:
                installer = asset
            elif "setup" in low and setup_fallback is None:
                setup_fallback = asset
            elif installer is None and setup_fallback is None:
                setup_fallback = asset
        elif low.endswith(".zip") and "portable" in low:
            portable = asset

    return (installer or setup_fallback), portable


def fetch_latest_release(timeout: float = 12.0) -> ReleaseInfo:
    req = urllib.request.Request(
        APP_LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"AnyFileDesk/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))

    tag = str(data.get("tag_name") or "").strip()
    ver = tag.lstrip("vV") or "0.0.0"
    html_url = str(data.get("html_url") or APP_RELEASES_URL)
    notes = str(data.get("body") or "")

    installer, portable = select_release_assets(data.get("assets") or [])
    return ReleaseInfo(
        tag_name=tag or f"v{ver}",
        version=ver,
        html_url=html_url,
        notes=notes,
        installer_name=str(installer.get("name", "")) if installer else "",
        installer_url=str(installer.get("browser_download_url", "")) if installer else "",
        installer_size=int(installer.get("size", 0) or 0) if installer else 0,
        portable_name=str(portable.get("name", "")) if portable else "",
        portable_url=str(portable.get("browser_download_url", "")) if portable else "",
        portable_size=int(portable.get("size", 0) or 0) if portable else 0,
    )


def download_release_file(
    url: str,
    filename: str,
    progress_cb: Callable[[int, int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Download a release file into a dedicated temp folder with streaming progress."""
    upd_dir = Path(tempfile.gettempdir()) / "AnyFileDesk_Update"
    upd_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename) or "AnyFileDesk-Installer.exe"
    dest = upd_dir / safe_name
    tmp_dest = upd_dir / f"{safe_name}.part"

    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"AnyFileDesk/{APP_VERSION}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        downloaded = 0
        with tmp_dest.open("wb") as fh:
            while True:
                if cancel_check and cancel_check():
                    raise RuntimeError("Update download cancelled.")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                downloaded += len(chunk)
                pct = int((downloaded * 100) / total) if total > 0 else 0
                if progress_cb:
                    progress_cb(min(100, pct), downloaded, total)

    if dest.exists():
        try:
            dest.unlink()
        except OSError:
            pass
    tmp_dest.replace(dest)
    return dest


def launch_silent_installer_and_relaunch(installer_path: Path) -> bool:
    """Run the downloaded Inno Setup installer silently and relaunch AnyFile Desk when done."""
    if sys.platform != "win32" or not installer_path.is_file():
        return False

    upd_dir = installer_path.parent
    helper_bat = upd_dir / "apply_update_silent.bat"
    exe_to_relaunch = str(Path(sys.executable).resolve()) if getattr(sys, "frozen", False) else ""

    lines = [
        "@echo off",
        "timeout /t 2 /nobreak >nul",
        f'"{str(installer_path.resolve())}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /SP-',
    ]
    if exe_to_relaunch and exe_to_relaunch.lower().endswith(".exe"):
        lines.append(f'if exist "{exe_to_relaunch}" start "" "{exe_to_relaunch}"')
    lines.append('del "%~f0" >nul 2>&1')

    helper_bat.write_text("\r\n".join(lines) + "\r\n", encoding="ascii", errors="ignore")

    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0

    subprocess.Popen(
        ["cmd.exe", "/c", str(helper_bat)],
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
        startupinfo=si,
        close_fds=True,
    )
    return True
