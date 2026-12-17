#!/usr/bin/env python3
"""Generate Vela Player-style GitHub release notes, update README download links, and notify issues."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


REPO = os.environ.get("GITHUB_REPOSITORY", "NoobNo3/anyfile-desk")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API_BASE = f"https://api.github.com/repos/{REPO}"


def run_git(args: list[str]) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return proc.stdout.strip()
    except OSError:
        return ""


def gh_request(method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    url = path if path.startswith("http") else f"{API_BASE}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "AnyFileDesk-ReleaseBot",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if data is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"[warn] GitHub API {method} {url} -> {exc.code}: {body[:200]}", file=sys.stderr)
        return None
    except Exception as exc:
        print(f"[warn] GitHub API {method} {url} failed: {exc}", file=sys.stderr)
        return None


def get_commits(prev_tag: str) -> list[dict[str, str]]:
    rev_range = f"{prev_tag}..HEAD" if prev_tag else "HEAD"
    sep = "\x1f"
    rec = "\x1e"
    fmt = f"%H{sep}%s{sep}%b{rec}"
    raw = run_git(["log", rev_range, "--no-merges", f"--pretty=format:{fmt}"])
    commits: list[dict[str, str]] = []
    for chunk in raw.split(rec):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(sep)
        if len(parts) < 2:
            continue
        sha = parts[0].strip()
        subject = parts[1].strip()
        body = parts[2].strip() if len(parts) > 2 else ""
        low = subject.lower()
        if low.startswith("chore: upgrade releases") or low.startswith("chore: update readme download links"):
            continue
        commits.append({"sha": sha, "subject": subject, "body": body})
    return commits


def extract_issue_numbers(commits: list[dict[str, str]]) -> list[int]:
    found: set[int] = set()
    ref_re = re.compile(r"(?:refs?|fixes|closes|resolves|issue)?\s*#(\d+)", re.IGNORECASE)
    for c in commits:
        text = f"{c['subject']}\n{c['body']}"
        for m in ref_re.finditer(text):
            num = int(m.group(1))
            if num > 0:
                found.add(num)
    return sorted(found)


def fetch_issue_or_pr(num: int) -> dict[str, Any] | None:
    return gh_request("GET", f"/issues/{num}")


def pick_category(title: str, labels: list[str]) -> tuple[str, str]:
    low = title.lower()
    lbls = {l.lower() for l in labels}

    if "dependencies" in lbls or "github-actions" in lbls or low.startswith(("deps:", "bump ", "chore(deps)")):
        return ("deps", "📦")
    if any(k in low for k in ("startup", "faster", "speed", "performance", "memory", "optimiz", "shrink", "size")) or "performance" in lbls or low.startswith("perf"):
        return ("perf", "⚡")
    if any(k in low for k in ("ui", "ux", "icon", "theme", "dark mode", "checkbox", "tick", "layout", "tooltip", "info button", "about", "what's new")) and "bug" not in lbls:
        return ("ui", "🎨")
    if "enhancement" in lbls or "feature" in lbls or low.startswith(("feat", "add ", "support ")):
        return ("feature", "✨")
    if "bug" in lbls or low.startswith(("fix", "bug")):
        return ("bug", "🐛")
    return ("other", "🔧")


def clean_title(text: str) -> str:
    text = re.sub(r"^\[(?:Bug|Feature|Enhancement|Fix)\]\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"^(?:feat|fix|chore|perf|docs|refactor|deps|ci)(?:\([^)]+\))?:\s*", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*\(#\d+\)\s*$", "", text).strip()
    if text:
        text = text[0].upper() + text[1:]
    return text


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def human_size(num_bytes: int) -> str:
    mb = num_bytes / (1024 * 1024)
    return f"{mb:.1f} MB"


def find_staged_assets(assets_dir: Path) -> tuple[Path | None, Path | None, list[Path]]:
    installer_file: Path | None = None
    portable_file: Path | None = None
    all_assets: list[Path] = []
    if assets_dir.exists():
        for p in sorted(assets_dir.iterdir(), key=lambda x: x.name.lower()):
            if p.is_file():
                all_assets.append(p)
                low = p.name.lower()
                if ("installer" in low or "setup" in low) and low.endswith(".exe"):
                    installer_file = p
                elif "portable" in low and low.endswith(".zip"):
                    portable_file = p
    return installer_file, portable_file, all_assets


def build_changelog_items(commits: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    issue_nums = extract_issue_numbers(commits)
    issues_map: dict[int, dict[str, Any]] = {}
    pr_to_issues: dict[int, list[int]] = {}

    for num in issue_nums:
        data = fetch_issue_or_pr(num)
        if not data:
            continue
        if "pull_request" in data:
            body = data.get("body") or ""
            linked = [int(x) for x in re.findall(r"#(\d+)", body) if int(x) != num]
            pr_to_issues[num] = linked
            for lnum in linked:
                if lnum not in issues_map:
                    ldata = fetch_issue_or_pr(lnum)
                    if ldata and "pull_request" not in ldata:
                        issues_map[lnum] = ldata
        else:
            issues_map[num] = data

    items: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    for num, issue in sorted(issues_map.items()):
        labels = [l["name"] for l in issue.get("labels", []) if isinstance(l, dict)]
        raw_title = issue.get("title", f"Issue #{num}")
        cat, emoji = pick_category(raw_title, labels)
        title = clean_title(raw_title)
        seen_titles.add(title.lower())
        items.append({
            "cat": cat,
            "emoji": emoji,
            "title": title,
            "issue_num": num,
            "ref_md": f"([#{num}](https://github.com/{REPO}/issues/{num}))",
            "details": [],
        })

    deps_updates: list[str] = []
    for c in commits:
        subj = c["subject"]
        refs = [int(x) for x in re.findall(r"#(\d+)", f"{subj}\n{c['body']}")]
        if any(r in issues_map for r in refs):
            continue
        if any(any(li in issues_map for li in pr_to_issues.get(r, [])) for r in refs):
            continue

        cat, emoji = pick_category(subj, [])
        title = clean_title(subj)
        if not title or title.lower() in seen_titles:
            continue

        if cat == "deps":
            deps_updates.append(title)
            continue

        seen_titles.add(title.lower())
        pr_ref = ""
        for r in refs:
            pr_ref = f"([#{r}](https://github.com/{REPO}/pull/{r}))"
            break
        items.append({
            "cat": cat,
            "emoji": emoji,
            "title": title,
            "issue_num": None,
            "ref_md": pr_ref,
            "details": [],
        })

    if deps_updates:
        items.append({
            "cat": "deps",
            "emoji": "📦",
            "title": "Updated core libraries & build engines",
            "issue_num": None,
            "ref_md": "",
            "details": deps_updates[:10],
        })

    order = {"feature": 0, "perf": 1, "ui": 2, "bug": 3, "other": 4, "deps": 5}
    items.sort(key=lambda x: (order.get(x["cat"], 9), x["title"].lower()))
    return items, list(issues_map.values())


def generate_release_notes(prev_tag: str, new_tag: str, assets_dir: Path, output_path: Path) -> None:
    commits = get_commits(prev_tag)
    items, _ = build_changelog_items(commits)

    ver_clean = new_tag.lstrip("v")
    lines: list[str] = []
    lines.append(f"## ✨ What's new in {ver_clean}")
    lines.append("")

    if items:
        for item in items:
            ref_part = f" {item['ref_md']}" if item["ref_md"] else ""
            lines.append(f"* {item['emoji']} **{item['title']}**{ref_part}")
            for sub in item.get("details", []):
                lines.append(f"  * {sub}")
    else:
        lines.append("* 🔧 **Maintenance & stability improvements** — Routine updates and internal refinements.")

    lines.append("")
    lines.append("## ⬇️ Download for Windows")
    lines.append("")

    installer_file, portable_file, all_assets = find_staged_assets(assets_dir)

    lines.append("| Operating system | Download | Notes |")
    lines.append("| :--- | :--- | :--- |")
    if installer_file:
        dl_url = f"https://github.com/{REPO}/releases/download/{new_tag}/{installer_file.name}"
        lines.append(
            f"| 🪟 **Windows 10 / 11 (Installer)** | [`{installer_file.name}`]({dl_url}) ({human_size(installer_file.stat().st_size)}) "
            f"| Recommended solid-compressed offline installer with all engines & shortcuts |"
        )
    if portable_file:
        dl_url = f"https://github.com/{REPO}/releases/download/{new_tag}/{portable_file.name}"
        lines.append(
            f"| 📦 **Windows 10 / 11 (Portable)** | [`{portable_file.name}`]({dl_url}) ({human_size(portable_file.stat().st_size)}) "
            f"| Unzip and run — no installation needed; keeps settings next to it |"
        )

    if all_assets:
        lines.append("")
        lines.append("<details>")
        lines.append("<summary>🔐 Verification (SHA-256 Checksums)</summary>")
        lines.append("")
        lines.append("```text")
        for asset in all_assets:
            lines.append(f"{sha256_file(asset)}  {asset.name}")
        lines.append("```")
        lines.append("</details>")

    lines.append("")
    lines.append(
        "> **Windows SmartScreen Note:** Unsigned open-source builds may prompt *"
        "Windows protected your PC*. Click **More info → Run anyway** after verifying the SHA-256 checksum above "
        f"([Code Signing Policy](https://github.com/{REPO}/blob/main/CODE_SIGNING.md))."
    )

    lines.append("")
    lines.append("---")
    if prev_tag:
        lines.append(
            f"**Full Changelog:** [`{prev_tag}...{new_tag}`](https://github.com/{REPO}/compare/{prev_tag}...{new_tag}) · "
            f"Built with Python, PySide6, FFmpeg & qpdf (100% offline)."
        )
    else:
        lines.append("Built with Python, PySide6, FFmpeg & qpdf (100% offline).")

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[ok] Wrote Vela-style release notes to {output_path}")


def update_readme_downloads(readme_path: Path, new_tag: str, assets_dir: Path) -> bool:
    """Rewrite the README Download table with live clickable direct-download URLs."""
    if not readme_path.is_file():
        print(f"[warn] README not found at {readme_path}")
        return False

    installer_file, portable_file, _ = find_staged_assets(assets_dir)
    inst_name = installer_file.name if installer_file else f"AnyFileDesk-Installer-{new_tag}-x64.exe"
    port_name = portable_file.name if portable_file else f"AnyFileDesk-Portable-{new_tag}-x64.zip"

    inst_url = f"https://github.com/{REPO}/releases/download/{new_tag}/{inst_name}"
    port_url = f"https://github.com/{REPO}/releases/download/{new_tag}/{port_name}"

    inst_sz = f" ({human_size(installer_file.stat().st_size)})" if installer_file else ""
    port_sz = f" ({human_size(portable_file.stat().st_size)})" if portable_file else ""

    table_block = (
        "<!-- DOWNLOAD_TABLE_START -->\n"
        "| Operating system | File | Notes |\n"
        "| :--- | :--- | :--- |\n"
        f"| 🪟 **Windows 10 / 11 (Installer)** | [`{inst_name}`]({inst_url}){inst_sz} | Recommended solid-compressed offline installer with all engines, Start Menu & desktop shortcut |\n"
        f"| 📦 **Windows 10 / 11 (Portable)** | [`{port_name}`]({port_url}){port_sz} | Unzip and run — no installation needed; keeps settings next to it |\n"
        "<!-- DOWNLOAD_TABLE_END -->"
    )

    raw = readme_path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(r"<!-- DOWNLOAD_TABLE_START -->.*?<!-- DOWNLOAD_TABLE_END -->", re.DOTALL)
    if not pattern.search(raw):
        print("[warn] DOWNLOAD_TABLE_START/END markers not found in README.md")
        return False

    updated = pattern.sub(table_block, raw, count=1)
    if updated != raw:
        readme_path.write_text(updated, encoding="utf-8")
        print(f"[ok] Updated clickable download links in {readme_path} for {new_tag}")
        return True
    print("[info] README download links already up to date.")
    return False


def notify_issues(prev_tag: str, new_tag: str) -> None:
    if not TOKEN:
        print("[warn] GITHUB_TOKEN not set; skipping issue notifications.")
        return

    commits = get_commits(prev_tag)
    _, issues = build_changelog_items(commits)
    if not issues:
        print("[info] No linked issues found in this release range.")
        return

    release_url = f"https://github.com/{REPO}/releases/tag/{new_tag}"
    ver_clean = new_tag.lstrip("v")

    for issue in issues:
        num = issue["number"]
        title = clean_title(issue.get("title", f"Issue #{num}"))
        labels = [l["name"] for l in issue.get("labels", []) if isinstance(l, dict)]
        _, emoji = pick_category(title, labels)

        existing_comments = gh_request("GET", f"/issues/{num}/comments") or []
        if any(release_url in (c.get("body") or "") for c in existing_comments if isinstance(c, dict)):
            print(f"[skip] Issue #{num} already notified for {new_tag}")
            continue

        related_notes: list[str] = []
        for c in commits:
            if re.search(rf"#{num}\b", f"{c['subject']}\n{c['body']}"):
                cleaned = clean_title(c["subject"])
                if cleaned and cleaned not in related_notes:
                    related_notes.append(cleaned)

        bullet_lines = "\n".join(f"* {note}" for note in related_notes[:5]) if related_notes else f"* {title}"

        comment_body = (
            f"{emoji} **Included in AnyFile Desk {new_tag}**\n\n"
            f"This update is now live in version **{ver_clean}**:\n\n"
            f"{bullet_lines}\n\n"
            f"You can grab the updated **Installer (`.exe`)** or **Portable (`.zip`)** build here:\n"
            f"{release_url}\n\n"
            f"Leaving this issue open so you can test the update — feel free to reply here if anything needs tweaking or if you have follow-up ideas!"
        )

        res = gh_request("POST", f"/issues/{num}/comments", {"body": comment_body})
        if res:
            print(f"[ok] Posted Vela-style release reply on issue #{num}")

        if issue.get("state") == "closed":
            gh_request("PATCH", f"/issues/{num}", {"state": "open"})

        new_labels = [l for l in labels if l.lower() != "queued-for-release"]
        if "released" not in {l.lower() for l in new_labels}:
            new_labels.append("released")
        gh_request("PATCH", f"/issues/{num}", {"labels": new_labels})


def main() -> int:
    parser = argparse.ArgumentParser(description="AnyFile Desk Vela-style release helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--prev-tag", default="")
    p_gen.add_argument("--new-tag", required=True)
    p_gen.add_argument("--assets-dir", required=True)
    p_gen.add_argument("--output", required=True)

    p_readme = sub.add_parser("update-readme")
    p_readme.add_argument("--readme", default="README.md")
    p_readme.add_argument("--new-tag", required=True)
    p_readme.add_argument("--assets-dir", required=True)

    p_not = sub.add_parser("notify-issues")
    p_not.add_argument("--prev-tag", default="")
    p_not.add_argument("--new-tag", required=True)

    args = parser.parse_args()
    if args.cmd == "generate":
        generate_release_notes(args.prev_tag, args.new_tag, Path(args.assets_dir), Path(args.output))
    elif args.cmd == "update-readme":
        update_readme_downloads(Path(args.readme), args.new_tag, Path(args.assets_dir))
    elif args.cmd == "notify-issues":
        notify_issues(args.prev_tag, args.new_tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
