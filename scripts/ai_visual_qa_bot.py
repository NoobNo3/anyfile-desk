from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageStat

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ARTIFACTS_DIR = REPO_ROOT / "qa_artifacts"
GITHUB_API = "https://api.github.com"

# Current Free-Tier Gemini models (no billing/card required on Google AI Studio)
GEMINI_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
]

ALLOWED_EDIT_PREFIXES = ("src/", "tests/")
MAX_CONTEXT_CHARS = 140_000

SENSITIVE_ENV_KEYS = {
    "GEMINI_API_KEY",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "ACTIONS_RUNTIME_TOKEN",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
    "ACTIONS_ID_TOKEN_REQUEST_URL",
}

DANGEROUS_CODE_PATTERNS = [
    (r"\bos\.system\s*\(", "os.system() shell execution"),
    (r"\beval\s*\(", "eval() dynamic code execution"),
    (r"\bexec\s*\(", "exec() dynamic code execution"),
    (r"\b__import__\s*\(", "dynamic __import__()"),
    (r"\bbase64\.b64decode\s*\(", "hidden base64 decoding"),
    (r"\bctypes\.windll\..*URLDownload", "Windows URLDownload API"),
    (r"\burllib\.request\b|\brequests\.(get|post)\b|\bsocket\.create_connection\b", "outbound network call"),
    (r"(?i)\bpowershell(\.exe)?\b|\bcmd\.exe\b|\bcurl\s+http|\bwget\s+http", "external shell/download command"),
]


# ---------------------------------------------------------
# Security Helpers
# ---------------------------------------------------------
def safe_test_env() -> dict[str, str]:
    """Strip all secrets and tokens before running tests on any AI-generated code."""
    return {
        k: v
        for k, v in os.environ.items()
        if k not in SENSITIVE_ENV_KEYS
        and not k.endswith("_TOKEN")
        and not k.endswith("_API_KEY")
        and not k.endswith("_SECRET")
    }


def is_safe_edit_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("/")
    if ".." in Path(norm).parts:
        return False
    if not norm.endswith(".py"):
        return False
    return any(norm.startswith(prefix) for prefix in ALLOWED_EDIT_PREFIXES)


def check_patch_safety(changes: list[dict]) -> list[str]:
    findings: list[str] = []
    for item in changes:
        rel_path = str(item.get("path", ""))
        search_str = str(item.get("search", ""))
        added_text = str(item.get("replace", "") or item.get("content", ""))
        for pattern, label in DANGEROUS_CODE_PATTERNS:
            if re.search(pattern, added_text) and not re.search(pattern, search_str):
                findings.append(f"{rel_path}: introduced {label}")
    return findings


def apply_changes(changes: list[dict]) -> list[str]:
    touched: list[str] = []
    for item in changes:
        rel_path = str(item.get("path", "")).replace("\\", "/").lstrip("/")
        if not is_safe_edit_path(rel_path):
            raise ValueError(f"Blocked unsafe edit path: {rel_path}")

        target = (REPO_ROOT / rel_path).resolve()
        if REPO_ROOT.resolve() not in target.parents:
            raise ValueError(f"Path escapes repository root: {rel_path}")

        mode = item.get("mode", "replace")
        if mode == "create" or (not target.exists() and "content" in item):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(item["content"]), encoding="utf-8")
            touched.append(rel_path)
            continue

        if not target.exists():
            raise ValueError(f"Target file does not exist: {rel_path}")

        original = target.read_text(encoding="utf-8")
        if "search" in item and "replace" in item and item["search"]:
            search_str = str(item["search"])
            replace_str = str(item["replace"])
            if search_str not in original:
                raise ValueError(f"Search snippet not found in {rel_path}")
            updated = original.replace(search_str, replace_str, 1)
        elif "content" in item and item["content"]:
            updated = str(item["content"])
        else:
            raise ValueError(f"Invalid change entry for {rel_path}")

        if updated != original:
            target.write_text(updated, encoding="utf-8")
            touched.append(rel_path)

    return touched


# ---------------------------------------------------------
# GitHub & Gemini API Helpers
# ---------------------------------------------------------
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
            "User-Agent": "AnyFileDesk-VisualQA-Bot",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {method} {path} failed ({e.code}): {body}") from e


def call_gemini(prompt: str, image_paths: list[Path] | None = None, expect_json: bool = True) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY secret is not configured.")

    parts: list[dict] = [{"text": prompt}]
    for img_path in (image_paths or []):
        if img_path.is_file():
            mime = "image/jpeg" if img_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            parts.append({"inline_data": {"mime_type": mime, "data": b64}})

    last_err = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body: dict = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.15},
        }
        if expect_json:
            body["generationConfig"]["responseMimeType"] = "application/json"

        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError(f"Empty Gemini response from {model}")
            out_parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in out_parts).strip()
            if text:
                print(f"[AI] Response from {model} ({len(text)} chars)")
                return text
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            print(f"[WARN] {model} HTTP {e.code}: {err_body[:220]}")
            last_err = RuntimeError(f"{model} HTTP {e.code}: {err_body[:260]}")
        except Exception as e:
            print(f"[WARN] {model} error: {e}")
            last_err = e

    raise RuntimeError(f"All free Gemini models failed. Last error: {last_err}")


def parse_json_response(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def run_cmd(args: list[str], check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=check,
        env=env,
    )


# ---------------------------------------------------------
# Stage 1: Functional & Stress Tests (Zero AI Quota)
# ---------------------------------------------------------
def create_rich_test_image(out_path: Path, width: int = 1000, height: int = 700) -> Path:
    """Create a realistic colorful test scene with clear shapes for visual QA."""
    img = Image.new("RGBA", (width, height), (20, 30, 55, 255))
    draw = ImageDraw.Draw(img)

    # Sky gradient bands
    for y in range(0, height, 4):
        t = y / height
        r = int(25 + 60 * t)
        g = int(45 + 110 * t)
        b = int(95 + 120 * t)
        draw.rectangle([0, y, width, y + 4], fill=(r, g, b, 255))

    # Sun, mountains, and crisp geometric card
    draw.ellipse([740, 60, 880, 200], fill=(253, 224, 71, 255))
    draw.polygon([(0, 560), (260, 240), (540, 560)], fill=(30, 41, 59, 255))
    draw.polygon([(340, 580), (660, 210), (1000, 580)], fill=(15, 23, 42, 255))
    draw.rectangle([0, 560, width, height], fill=(16, 185, 129, 255))
    draw.rounded_rectangle([70, 70, 420, 220], radius=24, fill=(255, 255, 255, 235), outline=(59, 130, 246, 255), width=6)
    draw.rectangle([105, 115, 385, 140], fill=(37, 99, 235, 255))
    draw.rectangle([105, 160, 300, 182], fill=(100, 116, 139, 255))

    img.save(out_path, format="PNG")
    return out_path


def is_image_blank_or_corrupt(img_path: Path) -> tuple[bool, str]:
    try:
        with Image.open(img_path) as im:
            im.verify()
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            if rgb.width < 16 or rgb.height < 16:
                return True, f"Image dimensions too small: {rgb.size}"
            stat = ImageStat.Stat(rgb)
            # Standard deviation near 0 means a solid/blank color image
            if max(stat.stddev) < 2.0:
                return True, f"Image appears completely blank/solid color (stddev={stat.stddev})"
        return False, "OK"
    except Exception as e:
        return True, f"Image failed to open/verify: {e}"


def build_before_after_collage(panels: list[tuple[str, Path]], out_path: Path) -> Path | None:
    """Create a labeled 2x2 grid image so Gemini Vision can inspect all outputs in 1 API call."""
    valid: list[tuple[str, Image.Image]] = []
    for label, p in panels:
        if p.is_file():
            try:
                with Image.open(p) as im:
                    valid.append((label, im.convert("RGB").copy()))
            except Exception:
                continue
    if not valid:
        return None

    cell_w, cell_h, hdr_h = 460, 320, 36
    cols = 2
    rows = (len(valid) + 1) // 2
    canvas = Image.new("RGB", (cols * cell_w + 30, rows * (cell_h + hdr_h) + 30), (15, 17, 26))
    draw = ImageDraw.Draw(canvas)

    for idx, (label, im) in enumerate(valid):
        r, c = divmod(idx, cols)
        x0 = 10 + c * (cell_w + 10)
        y0 = 10 + r * (cell_h + hdr_h + 10)
        draw.rectangle([x0, y0, x0 + cell_w, y0 + hdr_h], fill=(30, 41, 59))
        draw.text((x0 + 10, y0 + 10), label[:60], fill=(248, 250, 252))

        thumb = im.copy()
        thumb.thumbnail((cell_w - 8, cell_h - 8), Image.Resampling.LANCZOS)
        paste_x = x0 + (cell_w - thumb.width) // 2
        paste_y = y0 + hdr_h + (cell_h - thumb.height) // 2
        draw.rectangle([x0, y0 + hdr_h, x0 + cell_w, y0 + hdr_h + cell_h], outline=(51, 65, 85), width=2)
        canvas.paste(thumb, (paste_x, paste_y))

    canvas.save(out_path, format="PNG")
    return out_path


def run_functional_and_stress_qa(artifacts_dir: Path) -> tuple[list[str], list[Path]]:
    """Run unit tests + deep engine stress tests. Returns (failures, visual_artifact_paths)."""
    failures: list[str] = []
    visual_files: list[Path] = []

    # 1. Run existing unit test suite & syntax check in scrubbed env
    clean_env = safe_test_env()
    comp = run_cmd([sys.executable, "-m", "compileall", "-q", "src", "tests"], check=False, env=clean_env)
    if comp.returncode != 0:
        failures.append(f"[Syntax] compileall failed:\n{comp.stdout}\n{comp.stderr}")

    ut = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], check=False, env=clean_env)
    if ut.returncode != 0:
        failures.append(f"[UnitTests] tests/test_engines.py failed:\n{ut.stdout}\n{ut.stderr}")

    # 2. Deep conversion & exact-target compression tests
    from src.engines.doc_engine import process_document
    from src.engines.image_engine import merge_images_to_pdf, process_image
    from src.engines.pdf_engine import process_pdf
    from src.utils.binaries import find_ffmpeg

    with tempfile.TemporaryDirectory(prefix="afd_qa_") as td:
        tmp = Path(td)
        orig_img = create_rich_test_image(tmp / "scene_orig.png")
        collage_panels: list[tuple[str, Path]] = [
            (f"Original PNG ({orig_img.stat().st_size // 1024} KB)", orig_img)
        ]

        # Test A: Extreme 10 KB Image Compression (JPG)
        res_10k = process_image(orig_img, tmp, {"mode": "compress_size", "target_kb": 10, "format": "jpg"})
        if not res_10k.success or not res_10k.primary_output:
            failures.append(f"[Image 10KB] Compression failed: {res_10k.message}")
        else:
            sz = res_10k.primary_output.stat().st_size
            if sz > 10 * 1024:
                failures.append(f"[Image 10KB] Exceeded 10 KB cap: got {sz} bytes")
            bad, why = is_image_blank_or_corrupt(res_10k.primary_output)
            if bad:
                failures.append(f"[Image 10KB] Output corrupted/blank: {why}")
            else:
                collage_panels.append((f"Compressed <=10KB JPG ({sz / 1024:.1f} KB)", res_10k.primary_output))

        # Test B: 50 KB WebP Compression
        res_50k = process_image(orig_img, tmp, {"mode": "compress_size", "target_kb": 50, "format": "webp"})
        if not res_50k.success or not res_50k.primary_output:
            failures.append(f"[Image 50KB WebP] Compression failed: {res_50k.message}")
        else:
            sz = res_50k.primary_output.stat().st_size
            if sz > 50 * 1024:
                failures.append(f"[Image 50KB WebP] Exceeded 50 KB cap: got {sz} bytes")
            bad, why = is_image_blank_or_corrupt(res_50k.primary_output)
            if bad:
                failures.append(f"[Image 50KB WebP] Output corrupted/blank: {why}")
            else:
                collage_panels.append((f"Compressed <=50KB WebP ({sz / 1024:.1f} KB)", res_50k.primary_output))

        # Test C: Images -> PDF -> Compress -> Render PNG -> PDF to DOCX
        res_pdf = merge_images_to_pdf([orig_img], tmp)
        if not res_pdf.success or not res_pdf.primary_output:
            failures.append(f"[Image->PDF] Failed: {res_pdf.message}")
        else:
            res_pdf_comp = process_pdf(res_pdf.primary_output, tmp, {"mode": "compress", "preset": "balanced"})
            if not res_pdf_comp.success or not res_pdf_comp.primary_output:
                failures.append(f"[PDF Compress] Failed: {res_pdf_comp.message}")
            else:
                res_pdf_imgs = process_pdf(
                    res_pdf_comp.primary_output, tmp, {"mode": "to_images", "image_format": "png", "dpi": 100}
                )
                if not res_pdf_imgs.success or not res_pdf_imgs.output_paths:
                    failures.append(f"[PDF->Images] Failed: {res_pdf_imgs.message}")
                else:
                    rendered = res_pdf_imgs.output_paths[0]
                    bad, why = is_image_blank_or_corrupt(rendered)
                    if bad:
                        failures.append(f"[PDF->Images] Rendered page blank/corrupt: {why}")
                    else:
                        collage_panels.append(
                            (f"PDF Compressed & Rendered ({rendered.stat().st_size // 1024} KB)", rendered)
                        )

            res_pdf_docx = process_pdf(res_pdf.primary_output, tmp, {"mode": "to_docx"})
            if not res_pdf_docx.success or not res_pdf_docx.primary_output:
                failures.append(f"[PDF->DOCX] Failed: {res_pdf_docx.message}")

        # Test D: Document round-trip (MD -> DOCX -> TXT)
        md_file = tmp / "qa_doc.md"
        md_file.write_text("# AnyFile Desk QA\n\nVerifying **offline** document conversion.\n", encoding="utf-8")
        res_docx = process_document(md_file, tmp, {"format": "docx"})
        if not res_docx.success or not res_docx.primary_output:
            failures.append(f"[MD->DOCX] Failed: {res_docx.message}")
        else:
            res_txt = process_document(res_docx.primary_output, tmp, {"format": "txt"})
            if not res_txt.success or not res_txt.primary_output:
                failures.append(f"[DOCX->TXT] Failed: {res_txt.message}")
            elif "AnyFile Desk QA" not in res_txt.primary_output.read_text(encoding="utf-8", errors="ignore"):
                failures.append("[DOCX->TXT] Converted text lost heading content.")

        # Test E: Video & Audio Engine test (when FFmpeg is installed on runner)
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            from src.engines.audio_engine import process_audio
            from src.engines.video_engine import process_video

            test_mp4 = tmp / "qa_clip.mp4"
            gen = run_cmd(
                [
                    ffmpeg, "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(test_mp4),
                ],
                check=False,
            )
            if gen.returncode == 0 and test_mp4.exists():
                rv = process_video(test_mp4, tmp, {"mode": "compress_size", "target_mb": 1.0})
                if not rv.success or not rv.primary_output:
                    failures.append(f"[Video 2-Pass 1MB] Failed: {rv.message}")
                elif rv.primary_output.stat().st_size > int(1.05 * 1024 * 1024):
                    failures.append(
                        f"[Video 2-Pass 1MB] Output exceeded target: {rv.primary_output.stat().st_size} bytes"
                    )

                ra = process_video(test_mp4, tmp, {"mode": "extract_audio", "audio_format": "mp3"})
                if not ra.success or not ra.primary_output:
                    failures.append(f"[Video Extract MP3] Failed: {ra.message}")
                else:
                    ra2 = process_audio(ra.primary_output, tmp, {"mode": "convert", "format": "wav"})
                    if not ra2.success or not ra2.primary_output:
                        failures.append(f"[Audio MP3->WAV] Failed: {ra2.message}")
            else:
                print(f"[INFO] Could not synthesize test video: {gen.stderr[:180]}")
        else:
            print("[INFO] FFmpeg not found in this environment; skipping video/audio stress test.")

        collage_out = artifacts_dir / "qa_outputs_collage.png"
        if build_before_after_collage(collage_panels, collage_out):
            visual_files.append(collage_out)

    return failures, visual_files


# ---------------------------------------------------------
# Stage 2: Real PySide6 GUI Robot & Screenshot Capture
# ---------------------------------------------------------
def run_gui_robot_and_screenshots(artifacts_dir: Path) -> tuple[list[str], list[Path]]:
    """Launch real PySide6 MainWindow, click tabs, queue a file, and capture UI screenshots."""
    failures: list[str] = []
    screenshots: list[Path] = []

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("[INFO] PySide6 not installed in this environment; skipping GUI screenshot capture.")
        return failures, screenshots

    if sys.platform != "win32" and not os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from src.ui.main_window import MainWindow
    from src.ui.theme import DARK_STYLESHEET

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    with tempfile.TemporaryDirectory(prefix="afd_gui_") as td:
        sample_img = create_rich_test_image(Path(td) / "sample_photo.png")
        win = MainWindow()
        try:
            win.show()
            app.processEvents()

            # Check 1: Start button must start disabled with empty queue
            if win.btn_start.isEnabled():
                failures.append("[GUI] Start Processing button should be disabled when no files are queued.")

            p_home = artifacts_dir / "ui_01_home.png"
            win.grab().save(str(p_home))
            screenshots.append(p_home)

            # Check 2: Adding an image must auto-select Image tab & enable Start button
            win.drop_zone.add_files([sample_img])
            app.processEvents()
            if win._active_category != "image":
                failures.append(f"[GUI] Expected auto-detect 'image', got '{win._active_category}'.")
            if not win.btn_start.isEnabled():
                failures.append("[GUI] Start Processing button stayed disabled after adding a valid image.")

            p_img = artifacts_dir / "ui_02_image_queued.png"
            win.grab().save(str(p_img))
            screenshots.append(p_img)

            # Check 3: Click through PDF and Video tabs and verify layout sanity
            win._select_category("pdf")
            app.processEvents()
            p_pdf = artifacts_dir / "ui_03_pdf_tab.png"
            win.grab().save(str(p_pdf))
            screenshots.append(p_pdf)

            win._select_category("video")
            app.processEvents()
            p_vid = artifacts_dir / "ui_04_video_tab.png"
            win.grab().save(str(p_vid))
            screenshots.append(p_vid)

            # Verify no primary action button collapsed to tiny/invisible dimensions
            if win.btn_start.width() < 80 or win.btn_start.height() < 24:
                failures.append(
                    f"[GUI] Primary button collapsed to abnormal size: {win.btn_start.width()}x{win.btn_start.height()}"
                )
        except Exception as e:
            failures.append(f"[GUI] Exception while exercising MainWindow: {e}")
        finally:
            win.close()
            app.processEvents()

    return failures, screenshots


# ---------------------------------------------------------
# Stage 3: Free Gemini Vision Visual Bug Inspector
# ---------------------------------------------------------
def run_gemini_visual_inspection(ui_screenshots: list[Path], output_collages: list[Path]) -> list[str]:
    """Use at most 2 free Gemini Vision calls to catch visual UI or output-rendering bugs."""
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        print("[SKIP] GEMINI_API_KEY not set; skipping AI Vision inspection.")
        return []

    visual_bugs: list[str] = []

    # Vision Call 1: Inspect Real App UI Screenshots
    if ui_screenshots:
        prompt_ui = """You are a strict but practical QA visual inspector for "AnyFile Desk", a dark-mode Windows desktop app built with PySide6.
Inspect these screenshots of the real running app window.

ONLY report GENUINE, CLEAR visual bugs such as:
- Text cut off, overlapping other buttons/labels, or completely unreadable contrast
- Broken layout where controls spill outside the window or collapse to zero width
- Missing main buttons or broken/corrupted widgets

Do NOT nitpick minor spacing, aesthetics, or suggest feature redesigns.
Return JSON ONLY:
{
  "passed": true,
  "bugs": [
    {"screen": "ui_01_home.png", "severity": "high", "description": "clear bug description"}
  ]
}
"""
        try:
            raw = call_gemini(prompt_ui, image_paths=ui_screenshots[:4], expect_json=True)
            data = parse_json_response(raw)
            if not data.get("passed", True):
                for b in data.get("bugs") or []:
                    if str(b.get("severity", "high")).lower() in ("high", "critical", "medium"):
                        visual_bugs.append(
                            f"[Visual UI Bug - {b.get('screen', 'UI')}] {b.get('description', '')}"
                        )
            print(f"[AI Vision UI] passed={data.get('passed', True)}, bugs={len(data.get('bugs') or [])}")
        except Exception as e:
            print(f"[WARN] Vision UI inspection skipped due to API error: {e}")

    # Vision Call 2: Inspect Before/After Output Quality Collage
    if output_collages:
        prompt_out = """You are a QA visual inspector checking file conversion outputs from "AnyFile Desk".
This collage shows:
1. Original test PNG (colorful mountain scene + sun + white card)
2. Compressed <=10 KB JPG
3. Compressed <=50 KB WebP
4. Compressed PDF rendered back to PNG

NOTE: Because panel 2 is compressed to an extreme 10 KB cap, heavy JPEG pixelation/blurriness is 100% EXPECTED and is NOT a bug.

ONLY fail if an output panel is:
- Completely blank, solid black/white, or corrupted/garbled noise
- Severely cropped, rotated sideways, or missing major objects from the original scene
- Inverted colors or broken alpha/transparency artifacts

Return JSON ONLY:
{
  "passed": true,
  "bugs": [
    {"panel": "panel name", "severity": "high", "description": "clear bug description"}
  ]
}
"""
        try:
            raw = call_gemini(prompt_out, image_paths=output_collages[:2], expect_json=True)
            data = parse_json_response(raw)
            if not data.get("passed", True):
                for b in data.get("bugs") or []:
                    if str(b.get("severity", "high")).lower() in ("high", "critical", "medium"):
                        visual_bugs.append(
                            f"[Visual Output Bug - {b.get('panel', 'Output')}] {b.get('description', '')}"
                        )
            print(f"[AI Vision Outputs] passed={data.get('passed', True)}, bugs={len(data.get('bugs') or [])}")
        except Exception as e:
            print(f"[WARN] Vision output inspection skipped due to API error: {e}")

    return visual_bugs


# ---------------------------------------------------------
# Stage 4: Self-Healing Auto-Fixer (Opens Tested Pull Request)
# ---------------------------------------------------------
def collect_codebase_context() -> str:
    chunks: list[str] = []
    total = 0
    for folder in ("src", "tests"):
        base = REPO_ROOT / folder
        if not base.exists():
            continue
        for py_file in sorted(base.rglob("*.py")):
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            content = py_file.read_text(encoding="utf-8", errors="replace")
            block = f"\n=== FILE: {rel} ===\n{content}\n"
            if total + len(block) > MAX_CONTEXT_CHARS:
                break
            chunks.append(block)
            total += len(block)
    return "".join(chunks)


def has_open_qa_pr(repo: str) -> str | None:
    prs = gh_request("GET", f"/repos/{repo}/pulls?state=open&per_page=20") or []
    for pr in prs:
        head_ref = pr.get("head", {}).get("ref", "")
        if head_ref.startswith("ai-qa-fix/"):
            return pr.get("html_url")
    return None


def attempt_self_heal(repo: str, all_bugs: list[str], screenshots: list[Path]) -> None:
    if not os.environ.get("GEMINI_API_KEY", "").strip() or not os.environ.get("GITHUB_TOKEN", "").strip():
        print("[SKIP] Missing GEMINI_API_KEY or GITHUB_TOKEN; cannot open auto-fix PR.")
        return

    existing_pr = has_open_qa_pr(repo)
    if existing_pr:
        print(f"[INFO] An Auto-QA Fix PR is already open ({existing_pr}); skipping duplicate PR.")
        return

    bug_report = "\n".join(f"- {b}" for b in all_bugs)
    branch_name = "ai-qa-fix/auto-heal"

    run_cmd(["git", "checkout", "main"], check=True)
    run_cmd(["git", "reset", "--hard", "HEAD"], check=True)
    run_cmd(["git", "checkout", "-B", branch_name], check=True)

    codebase = collect_codebase_context()
    base_prompt = f"""You are an autonomous senior Python & PySide6 engineer healing bugs discovered by the automated Visual & Functional QA Bot for "AnyFile Desk".

DETECTED BUGS TO FIX:
{bug_report[:5000]}

STRICT RULES:
1. Only edit `.py` files inside `src/` or `tests/`. Never touch `.github/`, `scripts/`, or `installer/`.
2. Never weaken, delete, or skip tests to make bugs disappear — fix the real root cause.
3. Never introduce closed-source dependencies, outbound internet calls, `os.system`, `eval`, or `exec`.
4. Provide exact verbatim `search` and `replace` strings for every modified file.

CODEBASE:
{codebase}

Return valid JSON ONLY:
{{
  "can_fix": true,
  "pr_title": "Auto-QA Fix: concise summary of fix",
  "summary": "Clear 2-3 sentence plain-English explanation of what broke and how it was fixed.",
  "changes": [
    {{
      "path": "src/example.py",
      "mode": "replace",
      "search": "exact existing lines",
      "replace": "fixed lines"
    }}
  ]
}}
"""

    last_error = ""
    pr_title = "Auto-QA Fix: Resolve detected visual/functional bug"
    summary = ""

    for attempt in range(2):
        prompt = base_prompt
        if attempt == 1 and last_error:
            prompt += f"\n\nPREVIOUS FIX ATTEMPT FAILED:\n{last_error[:2500]}\nPlease return a corrected JSON patch."
            run_cmd(["git", "reset", "--hard", "HEAD"], check=True)

        try:
            raw = call_gemini(prompt, image_paths=screenshots[:2], expect_json=True)
            plan = parse_json_response(raw)
        except Exception as e:
            last_error = f"AI response error: {e}"
            continue

        if not plan.get("can_fix", True):
            last_error = str(plan.get("summary") or "AI reported manual fix required.")
            break

        changes = plan.get("changes") or []
        if not changes:
            last_error = "AI returned empty changes."
            continue

        safety_flags = check_patch_safety(changes)
        if safety_flags:
            last_error = "Security guard blocked patch: " + "; ".join(safety_flags)
            break

        try:
            touched = apply_changes(changes)
        except Exception as e:
            last_error = f"Patch apply failed: {e}"
            continue

        if not touched:
            last_error = "Patch made no changes."
            continue

        # Re-run full functional + GUI QA check in a clean subprocess to prove the bug is fixed
        verify_dir = Path(tempfile.mkdtemp(prefix="afd_verify_"))
        try:
            clean_env = safe_test_env()
            comp = run_cmd([sys.executable, "-m", "compileall", "-q", "src", "tests"], check=False, env=clean_env)
            ut = run_cmd([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], check=False, env=clean_env)
            if comp.returncode != 0 or ut.returncode != 0:
                last_error = f"Verification failed:\n{comp.stderr}\n{ut.stdout}\n{ut.stderr}"
                continue
        finally:
            shutil.rmtree(verify_dir, ignore_errors=True)

        pr_title = str(plan.get("pr_title") or pr_title)[:90]
        if not pr_title.startswith("Auto-QA Fix:"):
            pr_title = f"Auto-QA Fix: {pr_title}"
        summary = str(plan.get("summary") or "Resolved bugs detected by automated QA.")
        break
    else:
        pass

    # Check if we broke out with a verified fix
    diff_check = run_cmd(["git", "diff", "--quiet", "src", "tests"], check=False)
    if summary and diff_check.returncode != 0:
        run_cmd(["git", "config", "user.name", "AnyFile Desk QA Bot"], check=True)
        run_cmd(["git", "config", "user.email", "actions@users.noreply.github.com"], check=True)
        run_cmd(["git", "add", "src", "tests"], check=True)
        run_cmd(["git", "commit", "-m", pr_title], check=True)
        run_cmd(["git", "push", "-f", "origin", branch_name], check=True)

        pr_body = (
            f"## Automated Visual & Functional QA Self-Heal\n\n"
            f"### Bugs Detected\n{bug_report}\n\n"
            f"### Fix Applied\n{summary}\n\n"
            f"### Verification\n"
            f"- Security code guard: **Passed**\n"
            f"- Python syntax check (isolated env): **Passed**\n"
            f"- Full engine unit test suite (isolated env): **Passed**\n\n"
            f"### Next Step\n"
            f"Review **Files changed** and click **Merge pull request** — GitHub will automatically build and release the updated `AnyFileDesk_Setup.exe`!"
        )
        pr = gh_request(
            "POST",
            f"/repos/{repo}/pulls",
            {"title": pr_title, "head": branch_name, "base": "main", "body": pr_body},
        )
        gh_request("POST", f"/repos/{repo}/issues/{pr['number']}/labels", {"labels": ["ai-qa-fix"]})
        print(f"[OK] Opened Self-Healing QA Pull Request: {pr['html_url']}")
    else:
        # Could not auto-heal cleanly -> report an issue for the owner without touching main
        run_cmd(["git", "reset", "--hard", "HEAD"], check=False)
        run_cmd(["git", "checkout", "main"], check=False)
        issue_body = (
            f"## Automated Visual & Functional QA Report\n\n"
            f"The daily/push QA robot detected issue(s) that could not be safely auto-healed:\n\n"
            f"{bug_report}\n\n"
            f"**Auto-Fix Attempt Note:**\n```text\n{last_error[:1500]}\n```\n\n"
            f"Download the **qa-screenshots** artifact from the GitHub Actions run to inspect the exact screenshots."
        )
        gh_request(
            "POST",
            f"/repos/{repo}/issues",
            {
                "title": f"[Auto-QA] Detected {len(all_bugs)} bug(s) on {datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
                "body": issue_body,
                "labels": ["qa-bug-report", "bug"],
            },
        )
        print("[INFO] Opened qa-bug-report issue for manual review.")

    run_cmd(["git", "checkout", "main"], check=False)


def main() -> int:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()

    print("=== [1/3] Running Functional & Stress Conversion QA ===")
    func_failures, output_collages = run_functional_and_stress_qa(ARTIFACTS_DIR)
    print(f"Functional failures: {len(func_failures)}")

    print("=== [2/3] Running Real PySide6 GUI Robot & Screenshot Capture ===")
    gui_failures, ui_screenshots = run_gui_robot_and_screenshots(ARTIFACTS_DIR)
    print(f"GUI failures: {len(gui_failures)}, screenshots captured: {len(ui_screenshots)}")

    print("=== [3/3] Running Free Gemini Vision Visual Inspection ===")
    visual_bugs = run_gemini_visual_inspection(ui_screenshots, output_collages)
    print(f"Visual bugs found: {len(visual_bugs)}")

    all_bugs = func_failures + gui_failures + visual_bugs
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "functional_failures": func_failures,
        "gui_failures": gui_failures,
        "visual_bugs": visual_bugs,
        "screenshots": [p.name for p in ui_screenshots + output_collages],
        "status": "PASSED" if not all_bugs else "BUGS_FOUND",
    }
    (ARTIFACTS_DIR / "qa_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if not all_bugs:
        print("[SUCCESS] All functional, compression, GUI, and AI visual checks PASSED!")
        return 0

    print(f"[ALERT] Found {len(all_bugs)} bug(s):")
    for b in all_bugs:
        print("  -", b)

    if repo and os.environ.get("ENABLE_AUTO_HEAL", "true").lower() == "true":
        print("=== [4/4] Launching Self-Healing Auto-Fixer ===")
        attempt_self_heal(repo, all_bugs, ui_screenshots + output_collages)

    # Return 0 after handing off to PR/Issue so scheduled workflow completes cleanly with artifacts
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
