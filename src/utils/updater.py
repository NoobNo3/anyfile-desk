from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from src.config import APP_LATEST_RELEASE_API, APP_RELEASES_URL, APP_REPO_SLUG, APP_VERSION

_TAG_FROM_URL_RE = re.compile(r"/releases/tag/([^/?#]+)")
_CONTENT_RANGE_TOTAL_RE = re.compile(r"/(\d+)$")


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


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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


def _probe_remote_file_size(url: str, timeout: float = 8.0) -> int:
    """Lightly probe an asset's byte size using a 1-byte Range GET (never downloads the file)."""
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": f"AnyFileDesk/{APP_VERSION}",
                "Range": "bytes=0-0",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cr = resp.headers.get("Content-Range") or ""
            m = _CONTENT_RANGE_TOTAL_RE.search(cr.strip())
            if m:
                return int(m.group(1))
            cl = resp.headers.get("Content-Length") or ""
            if cl.isdigit():
                return int(cl)
    except Exception:
        pass
    return 0


def _fetch_latest_release_via_redirect(timeout: float = 12.0) -> ReleaseInfo | None:
    """Resolve the latest release tag via GitHub's web /releases/latest redirect (ZERO API rate limit!)."""
    latest_web_url = f"{APP_RELEASES_URL}/latest"
    opener = urllib.request.build_opener(_NoRedirectHandler())
    req = urllib.request.Request(
        latest_web_url,
        method="HEAD",
        headers={"User-Agent": f"AnyFileDesk/{APP_VERSION}"},
    )

    location = ""
    try:
        with opener.open(req, timeout=timeout) as resp:
            location = str(resp.headers.get("Location") or resp.geturl() or "")
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            location = str(exc.headers.get("Location") or "")
        else:
            return None
    except Exception:
        return None

    m = _TAG_FROM_URL_RE.search(location)
    if not m:
        return None

    tag = m.group(1).strip()
    ver = tag.lstrip("vV")
    if not ver or not ver[0].isdigit():
        return None

    html_url = f"{APP_RELEASES_URL}/tag/{tag}"
    inst_name = f"AnyFileDesk-Installer-{tag}-x64.exe"
    inst_url = f"https://github.com/{APP_REPO_SLUG}/releases/download/{tag}/{inst_name}"
    port_name = f"AnyFileDesk-Portable-{tag}-x64.zip"
    port_url = f"https://github.com/{APP_REPO_SLUG}/releases/download/{tag}/{port_name}"

    inst_size = _probe_remote_file_size(inst_url, timeout=6.0)
    port_size = 0
    if inst_size <= 0:
        # Check legacy Setup naming fallback just in case
        legacy_name = f"AnyFileDesk-Setup-{tag}-x64.exe"
        legacy_url = f"https://github.com/{APP_REPO_SLUG}/releases/download/{tag}/{legacy_name}"
        legacy_size = _probe_remote_file_size(legacy_url, timeout=6.0)
        if legacy_size > 0:
            inst_name, inst_url, inst_size = legacy_name, legacy_url, legacy_size

    return ReleaseInfo(
        tag_name=tag,
        version=ver,
        html_url=html_url,
        notes="",
        installer_name=inst_name,
        installer_url=inst_url,
        installer_size=inst_size,
        portable_name=port_name,
        portable_url=port_url,
        portable_size=port_size,
    )


def _fetch_latest_release_via_api(timeout: float = 12.0) -> ReleaseInfo:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"AnyFileDesk/{APP_VERSION}",
    }
    token = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(APP_LATEST_RELEASE_API, headers=headers)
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


def fetch_latest_release(timeout: float = 12.0) -> ReleaseInfo:
    """Fetch latest release info without hitting GitHub's 60/hr unauthenticated API rate limit."""
    # Route 1: Web /releases/latest redirect (zero API quota, immune to HTTP 403 rate limits!)
    via_redirect = _fetch_latest_release_via_redirect(timeout=timeout)
    if via_redirect is not None:
        return via_redirect

    # Route 2: Fallback to GitHub REST API if redirect didn't resolve
    return _fetch_latest_release_via_api(timeout=timeout)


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
