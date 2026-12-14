#!/usr/bin/env python3
"""Capture crisp UI screenshots of AnyFile Desk and embed them in README.md."""

from __future__ import annotations

import hashlib
import importlib
import inspect
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOTS_DIR = REPO_ROOT / "assets" / "screenshots"
README_PATH = REPO_ROOT / "README.md"

for p in (str(REPO_ROOT), str(REPO_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)


def slugify(label: str, fallback: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9]+", "_", label).strip("_").lower()
    return clean[:32] if clean else fallback


def clean_caption(label: str, fallback: str) -> str:
    text = re.sub(r"[\r\n\t]+", " ", label or "")
    text = re.sub(r"^[^\w]+", "", text).strip()
    text = re.sub(r"\s{2,}", " ", text)
    return text[:40] if text else fallback


def find_main_window_class(qt_widgets):
    candidates = [
        "src.ui.main_window",
        "ui.main_window",
        "src.main_window",
        "src.app",
    ]
    for mod_name in candidates:
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        for _, obj in inspect.getmembers(mod, inspect.isclass):
            if issubclass(obj, qt_widgets.QMainWindow) and obj is not qt_widgets.QMainWindow:
                return obj

    src_dir = REPO_ROOT / "src"
    if src_dir.exists():
        for py_file in sorted(src_dir.rglob("*.py")):
            if py_file.name.startswith("_"):
                continue
            rel = py_file.relative_to(REPO_ROOT).with_suffix("")
            mod_name = ".".join(rel.parts)
            try:
                mod = importlib.import_module(mod_name)
            except Exception:
                continue
            for _, obj in inspect.getmembers(mod, inspect.isclass):
                if issubclass(obj, qt_widgets.QMainWindow) and obj is not qt_widgets.QMainWindow:
                    return obj
    return None


def pump_events(app, ms: int = 350) -> None:
    end = time.monotonic() + (ms / 1000.0)
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def capture_views() -> list[tuple[str, str]]:
    from PySide6 import QtCore, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    for theme_mod_name in ("src.ui.theme", "ui.theme"):
        try:
            theme_mod = importlib.import_module(theme_mod_name)
            for fn_name in ("apply_theme", "load_stylesheet", "get_stylesheet", "DARK_STYLESHEET"):
                attr = getattr(theme_mod, fn_name, None)
                if callable(attr):
                    try:
                        res = attr(app)
                        if isinstance(res, str) and res.strip():
                            app.setStyleSheet(res)
                    except TypeError:
                        res = attr()
                        if isinstance(res, str) and res.strip():
                            app.setStyleSheet(res)
                    break
                elif isinstance(attr, str) and attr.strip():
                    app.setStyleSheet(attr)
                    break
            break
        except Exception:
            continue

    win_cls = find_main_window_class(QtWidgets)
    if win_cls is None:
        print("[warn] Could not locate QMainWindow subclass under src/.")
        return []

    win = win_cls()
    win.resize(1160, 740)
    win.show()
    win.raise_()
    win.activateWindow()
    pump_events(app, 600)

    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    for old in SCREENSHOTS_DIR.glob("*.png"):
        try:
            old.unlink()
        except OSError:
            pass

    captured: list[tuple[str, str]] = []
    seen_hashes: set[str] = set()

    def snap(caption: str) -> bool:
        pump_events(app, 350)
        pixmap = win.grab()
        if pixmap.isNull():
            return False
        ba = QtCore.QByteArray()
        buf = QtCore.QBuffer(ba)
        buf.open(QtCore.QIODevice.WriteOnly)
        pixmap.save(buf, "PNG")
        raw = bytes(ba)
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen_hashes:
            return False
        seen_hashes.add(digest)

        idx = len(captured) + 1
        cap = clean_caption(caption, f"View {idx}")
        fname = f"{idx:02d}_{slugify(cap, f'view_{idx}')}.png"
        out_file = SCREENSHOTS_DIR / fname
        out_file.write_bytes(raw)
        captured.append((cap, f"assets/screenshots/{fname}"))
        print(f"[ok] Saved screenshot {idx}: {cap} -> assets/screenshots/{fname}")
        return True

    tab_widgets = [tw for tw in win.findChildren(QtWidgets.QTabWidget) if tw.count() >= 2 and tw.isVisible()]
    if tab_widgets:
        tw = max(tab_widgets, key=lambda t: t.count())
        for i in range(tw.count()):
            if len(captured) >= 4:
                break
            tw.setCurrentIndex(i)
            snap(tw.tabText(i) or f"Tab {i + 1}")

    if len(captured) < 2:
        list_widgets = [lw for lw in win.findChildren(QtWidgets.QListWidget) if lw.count() >= 2 and lw.isVisible()]
        for lw in list_widgets:
            for i in range(lw.count()):
                if len(captured) >= 4:
                    break
                lw.setCurrentRow(i)
                item = lw.item(i)
                snap(item.text() if item else f"Section {i + 1}")
            if len(captured) >= 2:
                break

    if len(captured) < 2:
        snap("Home")
        stacks = [sw for sw in win.findChildren(QtWidgets.QStackedWidget) if sw.count() >= 2]
        if stacks:
            stack = max(stacks, key=lambda s: s.count())
            buttons = [
                b for b in win.findChildren(QtWidgets.QAbstractButton)
                if b.isVisible() and b.text().strip() and isinstance(b, (QtWidgets.QPushButton, QtWidgets.QToolButton))
            ]
            for btn in buttons:
                if len(captured) >= 4:
                    break
                label = btn.text().strip()
                low = label.lower()
                if any(skip in low for skip in ("start", "convert", "compress", "clear", "remove", "cancel", "browse", "open", "add file", "show in folder")):
                    continue
                before = stack.currentIndex()
                try:
                    btn.click()
                    pump_events(app, 250)
                except Exception:
                    continue
                after = stack.currentIndex()
                if after != before:
                    snap(label)

            if len(captured) < 4:
                default_names = ["Home", "Video", "Audio & Images", "PDF & Docs"]
                for i in range(stack.count()):
                    if len(captured) >= 4:
                        break
                    stack.setCurrentIndex(i)
                    page = stack.widget(i)
                    label = (page.windowTitle() if page else "") or (default_names[i] if i < len(default_names) else f"View {i + 1}")
                    snap(label)

    if not captured:
        snap("AnyFile Desk")

    win.close()
    pump_events(app, 100)
    return captured


def update_readme(shots: list[tuple[str, str]]) -> None:
    if not README_PATH.exists() or not shots:
        return

    text = README_PATH.read_text(encoding="utf-8")
    start_marker = "<!-- SCREENSHOTS_START -->"
    end_marker = "<!-- SCREENSHOTS_END -->"

    if start_marker not in text or end_marker not in text:
        print("[warn] Screenshot markers not found in README.md; skipping README update.")
        return

    blocks: list[str] = []
    if len(shots) == 1:
        cap, rel = shots[0]
        blocks.append(f'<p align="center">\n  <img src="{rel}" width="820" alt="{cap}" />\n</p>')
    else:
        for i in range(0, len(shots), 2):
            pair = shots[i : i + 2]
            if len(pair) == 2:
                (c1, p1), (c2, p2) = pair
                blocks.append(
                    f"| {c1} | {c2} |\n"
                    f"| :---: | :---: |\n"
                    f"| ![{c1}]({p1}) | ![{c2}]({p2}) |"
                )
            else:
                (c1, p1) = pair[0]
                blocks.append(
                    f"| {c1} |\n"
                    f"| :---: |\n"
                    f"| ![{c1}]({p1}) |"
                )

    replacement = f"{start_marker}\n" + "\n\n".join(blocks) + f"\n{end_marker}"
    updated = re.sub(
        rf"{re.escape(start_marker)}.*?{re.escape(end_marker)}",
        replacement,
        text,
        flags=re.DOTALL,
    )
    README_PATH.write_text(updated, encoding="utf-8")
    print(f"[ok] Updated README.md with {len(shots)} screenshot(s).")


def main() -> int:
    try:
        shots = capture_views()
    except Exception as exc:
        print(f"[error] Failed to capture screenshots: {exc}", file=sys.stderr)
        return 1

    if shots:
        update_readme(shots)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
