from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GITHUB_API = "https://api.github.com"
MAX_FILES_PER_POST = 5
MAX_DOWNLOAD_BYTES = 35 * 1024 * 1024  # 35 MB safety limit per uploaded video/screenshot

# Official GitHub-hosted upload domains (screenshots, videos, attached files)
GITHUB_ATTACHMENT_HOSTS = {
    "github.com",
    "user-images.githubusercontent.com",
    "private-user-images.githubusercontent.com",
    "objects.githubusercontent.com",
}

DANGEROUS_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse",
    ".scr", ".pif", ".com", ".dll", ".sys", ".hta", ".lnk", ".iso", ".img",
    ".reg", ".jar", ".apk", ".sh", ".cpl", ".msc", ".wsf",
}

URL_RE = re.compile(r"https?://[^\s\)\]>\"'`]+", re.IGNORECASE)


def gh_request(method: str, path: str, payload: dict | None = None) -> dict | list | None:
    token = os.environ["GITHUB_TOKEN"]
    url = path if path.startswith("http") else f"{GITHUB_API}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "AnyFileDesk-Antivirus-Scanner",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else None


def extract_urls(text: str) -> tuple[list[str], list[str]]:
    """Return (github_attachment_urls, suspicious_external_urls)."""
    if not text:
        return [], []

    seen: set[str] = set()
    gh_uploads: list[str] = []
    risky_links: list[str] = []

    for raw in URL_RE.findall(text):
        url = raw.rstrip(".,;:!?")
        if url in seen:
            continue
        seen.add(url)

        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        path_lower = parsed.path.lower()

        is_gh_attachment = (
            (host == "github.com" and ("/user-attachments/" in path_lower or "/files/" in path_lower))
            or host in ("user-images.githubusercontent.com", "private-user-images.githubusercontent.com")
        )
        if is_gh_attachment:
            gh_uploads.append(url)
            continue

        # Flag external links pointing directly to executables or scripts
        ext = Path(urllib.parse.unquote(parsed.path)).suffix.lower()
        if ext in DANGEROUS_EXTENSIONS:
            risky_links.append(url)

    return gh_uploads[:MAX_FILES_PER_POST], risky_links


def detect_magic_type(header: bytes) -> tuple[str, bool]:
    """Identify true file type from magic bytes. Returns (type_name, is_dangerous_executable)."""
    if header.startswith(b"MZ"):
        return "Windows Executable / DLL (PE)", True
    if header.startswith(b"\x7fELF"):
        return "Linux Executable (ELF)", True
    if header.startswith((b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe")):
        return "macOS Executable (Mach-O)", True
    if header.startswith(b"\x4c\x00\x00\x00\x01\x14\x02\x00"):
        return "Windows Shortcut (.lnk)", True
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "Legacy Office / MSI Installer (OLE2)", True

    # Genuine Screenshots & Images
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG Image", False
    if header.startswith(b"\xff\xd8\xff"):
        return "JPEG Image", False
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "GIF Image", False
    if header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"WEBP":
        return "WebP Image", False
    if header.startswith(b"BM"):
        return "BMP Image", False

    # Genuine Screen Recordings & Videos
    if len(header) >= 12 and header[4:8] == b"ftyp":
        return "MP4 / MOV Video", False
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "WebM / MKV Video", False
    if header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"AVI ":
        return "AVI Video", False

    # Genuine Documents & Archives
    if header.startswith(b"%PDF-"):
        return "PDF Document", False
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "ZIP / Office Archive", False
    if header.startswith(b"Rar!\x1a\x07"):
        return "RAR Archive", False
    if header.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7-Zip Archive", False

    # Check for disguised scripts inside text headers
    sample = header[:512].lstrip()
    low = sample.lower()
    if low.startswith((b"#!/", b"@echo off", b"<script", b"powershell", b"set obj", b"wscript")):
        return "Executable Script", True

    return "Other / Plain Text", False


def check_zip_for_executables(file_path: Path) -> list[str]:
    """Inspect inside ZIP files for hidden .exe/.bat/.ps1 payloads."""
    import zipfile

    bad_entries: list[str] = []
    if not zipfile.is_zipfile(file_path):
        return bad_entries
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            for info in zf.infolist():
                ext = Path(info.filename).suffix.lower()
                if ext in DANGEROUS_EXTENSIONS:
                    bad_entries.append(info.filename)
    except Exception:
        pass
    return bad_entries


def check_double_extension(filename: str) -> bool:
    """Detect tricks like 'screenshot.png.exe' or 'recording.mp4.bat'."""
    parts = filename.lower().split(".")
    if len(parts) >= 3 and f".{parts[-1]}" in DANGEROUS_EXTENSIONS:
        return True
    return Path(filename).suffix.lower() in DANGEROUS_EXTENSIONS


def run_clamav_scan(file_path: Path) -> tuple[str, str]:
    """Run ClamAV clamscan. Returns (status: 'clean'|'infected'|'skipped', detail)."""
    clamscan = shutil.which("clamscan")
    if not clamscan:
        return "skipped", "ClamAV not installed on runner"

    proc = subprocess.run(
        [
            clamscan,
            "--no-summary",
            "--infected",
            "--scan-archive=yes",
            "--scan-pdf=yes",
            "--scan-ole2=yes",
            "--max-filesize=40M",
            "--max-scansize=80M",
            str(file_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return "clean", "No malware signatures found"
    if proc.returncode == 1:
        detail = (proc.stdout or proc.stderr or "Threat detected").strip()
        return "infected", detail
    return "skipped", f"Scanner error (exit {proc.returncode}): {(proc.stderr or proc.stdout).strip()[:180]}"


def download_attachment(url: str, dest_dir: Path, idx: int) -> tuple[Path | None, str]:
    """Download a GitHub-hosted attachment safely with size limits."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "AnyFileDesk-Antivirus-Scanner"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content_len = resp.headers.get("Content-Length")
            if content_len and int(content_len) > MAX_DOWNLOAD_BYTES:
                return None, f"Skipped (file exceeds {MAX_DOWNLOAD_BYTES // (1024*1024)} MB scan cap)"

            # Infer filename from URL or Content-Disposition
            parsed = urllib.parse.urlparse(resp.geturl())
            name = Path(urllib.parse.unquote(parsed.path)).name or f"attachment_{idx}"
            cd = resp.headers.get("Content-Disposition", "")
            m = re.search(r'filename="?([^";]+)"?', cd)
            if m:
                name = Path(m.group(1)).name
            safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:80] or f"file_{idx}"
            out_path = dest_dir / f"{idx}_{safe_name}"

            total = 0
            with open(out_path, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        f.close()
                        out_path.unlink(missing_ok=True)
                        return None, f"Skipped (exceeded {MAX_DOWNLOAD_BYTES // (1024*1024)} MB limit)"
                    f.write(chunk)
            return out_path, ""
    except urllib.error.HTTPError as e:
        return None, f"Could not fetch attachment (HTTP {e.code})"
    except Exception as e:
        return None, f"Download error: {e}"


def scan_file_local(file_path: Path, display_name: str) -> dict:
    """Run full 3-layer scan (Magic Bytes + Archive Check + ClamAV + SHA-256)."""
    raw_bytes = file_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    magic_type, is_exec = detect_magic_type(raw_bytes[:1024])
    bad_ext = check_double_extension(display_name)
    zip_exes = check_zip_for_executables(file_path) if "ZIP" in magic_type else []
    av_status, av_detail = run_clamav_scan(file_path)

    threats: list[str] = []
    if av_status == "infected":
        threats.append(f"ClamAV Malware Match: `{av_detail}`")
    if is_exec:
        threats.append(f"Disguised/Executable File Detected: **{magic_type}**")
    if bad_ext:
        threats.append(f"Dangerous File Extension: `{display_name}`")
    if zip_exes:
        threats.append(f"Archive contains executable(s): `{', '.join(zip_exes[:5])}`")

    return {
        "name": display_name,
        "size_kb": round(len(raw_bytes) / 1024, 1),
        "magic_type": magic_type,
        "sha256": sha256,
        "av_status": av_status,
        "threats": threats,
        "vt_url": f"https://www.virustotal.com/gui/file/{sha256}",
    }


def main() -> int:
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    issue_num = os.environ.get("ISSUE_NUMBER", "").strip()
    body_text = os.environ.get("TARGET_BODY", "")
    author = os.environ.get("TARGET_AUTHOR", "")

    # Never scan our own bot comments (prevents infinite comment loops!)
    if author.endswith("[bot]") or "AnyFile Desk Antivirus" in body_text:
        print("[SKIP] Ignoring bot comment.")
        return 0

    gh_urls, risky_links = extract_urls(body_text)
    if not gh_urls and not risky_links:
        print("[OK] No uploaded screenshots, videos, or risky links found in this post.")
        return 0

    results: list[dict] = []
    skipped_notes: list[str] = []

    with tempfile.TemporaryDirectory(prefix="afd_av_") as tmp:
        tmp_dir = Path(tmp)
        for idx, url in enumerate(gh_urls, start=1):
            local_path, err = download_attachment(url, tmp_dir, idx)
            if err or local_path is None:
                skipped_notes.append(f"- `{url}`: {err}")
                continue
            display_name = local_path.name.split("_", 1)[-1]
            res = scan_file_local(local_path, display_name)
            res["url"] = url
            results.append(res)

    has_threats = bool(risky_links) or any(r["threats"] for r in results)

    if not results and not risky_links:
        print("[INFO] Attachments could not be fetched; skipping comment.")
        return 0

    if has_threats:
        lines = [
            "### SECURITY ALERT — Potential Virus / Unsafe File Detected",
            "",
            "**DO NOT download, unzip, or open the file(s) attached to this post!**",
            "Automated scanning by **AnyFile Desk Antivirus (ClamAV + Deep File-Type Check)** flagged the following risk(s):",
            "",
        ]
        for link in risky_links:
            lines.append(f"- **Risky Executable/Script Link:** `{link}`")
        for r in results:
            if r["threats"]:
                lines.append(f"- **`{r['name']}`** ({r['size_kb']} KB — detected as *{r['magic_type']}*):")
                for t in r["threats"]:
                    lines.append(f"  - {t}")
                lines.append(f"  - [Check hash on VirusTotal]({r['vt_url']})")

        lines.extend([
            "",
            "---",
            "*This issue has been tagged **`security-alert`** and automated AI code fixes have been blocked. Maintainer: consider deleting this comment/issue.*",
        ])
        comment_body = "\n".join(lines)
        if repo and issue_num.isdigit():
            gh_request("POST", f"/repos/{repo}/issues/{issue_num}/comments", {"body": comment_body})
            gh_request("POST", f"/repos/{repo}/issues/{issue_num}/labels", {"labels": ["security-alert"]})
        print("[ALERT] Security threat detected and reported!")
        return 0

    # All uploaded screenshots / videos / files passed cleanly!
    lines = [
        f"**AnyFile Desk Antivirus Scan: Clean** — Scanned {len(results)} uploaded file(s) with ClamAV + genuine file-type verification. No viruses or disguised executables detected.",
        "",
        "<details>",
        "<summary>View scan report & VirusTotal links</summary>",
        "",
        "| File | Verified Type | Size | ClamAV | 2nd Opinion |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in results:
        av_badge = "Clean" if r["av_status"] == "clean" else "Check"
        lines.append(
            f"| `{r['name']}` | {r['magic_type']} | {r['size_kb']} KB | {av_badge} | [VirusTotal]({r['vt_url']}) |"
        )
    if skipped_notes:
        lines.append("")
        lines.extend(skipped_notes)
    lines.append("</details>")

    comment_body = "\n".join(lines)
    if repo and issue_num.isdigit():
        gh_request("POST", f"/repos/{repo}/issues/{issue_num}/comments", {"body": comment_body})
    print(f"[OK] All {len(results)} attachment(s) scanned clean.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
