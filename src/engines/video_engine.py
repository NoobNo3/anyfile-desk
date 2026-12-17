from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.utils.binaries import find_ffmpeg, find_ffprobe
from src.utils.subprocess_helper import no_window_kwargs, run_silent

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO_RES_RE = re.compile(r",\s*(\d{2,5})x(\d{2,5})(?:[\s,\[])")
_HDR_MARKERS = ("smpte2084", "arib-std-b67", "bt2020nc", "bt2020ncl", "bt2020c", "10le", "p010")
_HDR_TONEMAP_CHAIN = (
    "zscale=t=linear:npl=100,format=gbrpf32le,"
    "zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)


def parse_ffmpeg_probe_output(text: str) -> dict:
    """Parse duration, resolution, audio presence, HDR tags, and attached cover art from `ffmpeg -i`."""
    info = {
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "has_audio": False,
        "is_hdr": False,
        "has_attached_pic": False,
    }
    if not text:
        return info

    m_dur = _DURATION_RE.search(text)
    if m_dur:
        try:
            hrs = int(m_dur.group(1))
            mins = int(m_dur.group(2))
            secs = float(m_dur.group(3))
            info["duration"] = hrs * 3600.0 + mins * 60.0 + secs
        except ValueError:
            pass

    for line in text.splitlines():
        low = line.lower()
        if "audio:" in low:
            info["has_audio"] = True
        if "video:" in low:
            if "attached pic" in low:
                info["has_attached_pic"] = True
                continue
            if info["width"] == 0:
                m_res = _VIDEO_RES_RE.search(line)
                if m_res:
                    info["width"] = int(m_res.group(1))
                    info["height"] = int(m_res.group(2))
            if any(tok in low for tok in _HDR_MARKERS):
                info["is_hdr"] = True

    return info


def probe_media(file_path: Path) -> dict:
    """Read media metadata using bundled ffmpeg.exe (no ffprobe.exe required)."""
    info = {
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "has_audio": False,
        "is_hdr": False,
        "has_attached_pic": False,
    }

    ffmpeg = find_ffmpeg()
    if ffmpeg:
        _, out, err = run_silent([ffmpeg, "-hide_banner", "-i", str(file_path)], timeout=15)
        parsed = parse_ffmpeg_probe_output(f"{out}\n{err}")
        if parsed["duration"] > 0 or parsed["width"] > 0 or parsed["has_audio"] or parsed["has_attached_pic"]:
            return parsed

    ffprobe = find_ffprobe()
    if not ffprobe:
        return info

    rc, out, _ = run_silent([
        ffprobe, "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ])
    if rc == 0 and out.strip():
        try:
            info["duration"] = float(out.strip())
        except ValueError:
            pass

    rc2, out2, _ = run_silent([
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=s=x:p=0",
        str(file_path),
    ])
    if rc2 == 0 and "x" in out2.strip():
        parts = out2.strip().splitlines()[0].split("x")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            info["width"] = int(parts[0])
            info["height"] = int(parts[1])

    return info


def build_video_filter(base_vf: str, is_hdr: bool) -> str:
    """Chain safe HDR->SDR tone-mapping after base scaling/FPS filters when HDR is detected."""
    parts = [p for p in (base_vf.strip(),) if p]
    if is_hdr:
        parts.append(_HDR_TONEMAP_CHAIN)
    return ",".join(parts)


def _run_ffmpeg_with_progress(
    ffmpeg: str,
    args: list[str],
    duration_sec: float,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
    pct_start: int = 0,
    pct_span: int = 100,
    label: str = "Processing...",
) -> tuple[int, str]:
    prog_file = Path(tempfile.gettempdir()) / f"afd_prog_{uuid.uuid4().hex}.txt"
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-progress", str(prog_file), *args]
    kwargs = no_window_kwargs()

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **kwargs,
    )

    try:
        while proc.poll() is None:
            if cancel_event and cancel_event.is_set():
                try:
                    proc.kill()
                except OSError:
                    pass
                proc.wait(timeout=5)
                raise CancelledError("Cancelled by user.")

            if duration_sec > 0 and prog_file.exists():
                try:
                    txt = prog_file.read_text(encoding="utf-8", errors="ignore")
                    matches = re.findall(r"out_time_us=(\d+)", txt)
                    if matches:
                        us = float(matches[-1])
                        ratio = min(0.99, max(0.0, (us / 1_000_000.0) / duration_sec))
                        pct = min(99, pct_start + int(ratio * pct_span))
                        if progress_cb:
                            progress_cb(pct, f"{label} ({pct}%)")
                except OSError:
                    pass
            time.sleep(0.2)

        _, stderr = proc.communicate()
        return proc.returncode, stderr.strip()
    finally:
        try:
            if prog_file.exists():
                prog_file.unlink()
        except OSError:
            pass


def _run_with_hdr_fallback(
    ffmpeg: str,
    build_args_fn,
    is_hdr: bool,
    duration: float,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
    pct_start: int,
    pct_span: int,
    label: str,
) -> tuple[int, str]:
    """Run FFmpeg with HDR tone-mapping if HDR, automatically retrying cleanly without zscale on bad metadata."""
    rc, err = _run_ffmpeg_with_progress(
        ffmpeg, build_args_fn(is_hdr), duration, progress_cb, cancel_event, pct_start, pct_span, label
    )
    if rc != 0 and is_hdr:
        rc, err = _run_ffmpeg_with_progress(
            ffmpeg, build_args_fn(False), duration, progress_cb, cancel_event, pct_start, pct_span, label
        )
    return rc, err


def process_video(
    input_path: Path,
    output_dir: Path,
    options: dict,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return ConversionResult(
            False,
            message="FFmpeg not found. Run scripts/fetch_engines.ps1 or reinstall AnyFile Desk.",
        )

    in_size = input_path.stat().st_size
    info = probe_media(input_path)
    duration = info["duration"]
    has_audio = bool(info["has_audio"])
    is_hdr = bool(info["is_hdr"])
    mode = options.get("mode", "compress_size")

    try:
        if mode == "compress_size":
            if "target_size_val" in options:
                target_val = float(options.get("target_size_val", 10.0))
                target_unit = str(options.get("target_size_unit", "MB")).upper()
                if target_unit == "KB":
                    target_mb = target_val / 1024.0
                elif target_unit == "GB":
                    target_mb = target_val * 1024.0
                else:
                    target_mb = target_val
            else:
                target_mb = float(options.get("target_mb", 10.0))
                target_val = target_mb
                target_unit = "MB"

            if target_mb <= 0 or target_val <= 0:
                return ConversionResult(False, message="Target size must be greater than 0.")
            if duration <= 0:
                return ConversionResult(False, message="Could not read video duration for 2-pass target sizing.")

            # Reserve ~12% headroom for MP4 muxer overhead & bitrate variance
            safe_mb = target_mb * 0.88
            total_kbps = (safe_mb * 8192.0) / duration

            if has_audio:
                ab = 48 if total_kbps < 260 else (64 if total_kbps < 500 else 96)
                vb = max(40, int(total_kbps - ab))
            else:
                ab = 0
                vb = max(40, int(total_kbps))

            if vb >= 800:
                base_vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
            elif vb >= 300:
                base_vf = "scale=-2:'min(720,ih)',scale=trunc(iw/2)*2:trunc(ih/2)*2"
            else:
                base_vf = "scale=-2:'min(480,ih)',scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=20"

            tag = f"{target_val:g}{target_unit.lower()}"
            out_path = unique_output_path(output_dir, input_path.stem, f"_under{tag}", ".mp4")
            pass_log = str(Path(tempfile.gettempdir()) / f"afd_2pass_{uuid.uuid4().hex}")
            null_sink = "NUL" if os.name == "nt" else "/dev/null"

            try:
                if progress_cb:
                    progress_cb(2, "Pass 1 of 2 — Analyzing video...")

                def _p1_args(use_hdr: bool) -> list[str]:
                    return [
                        "-i", str(input_path),
                        "-vf", build_video_filter(base_vf, use_hdr),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", f"{vb}k",
                        "-pass", "1", "-passlogfile", pass_log,
                        "-an", "-f", "null", null_sink,
                    ]

                used_hdr_in_p1 = is_hdr
                rc1, err1 = _run_ffmpeg_with_progress(
                    ffmpeg, _p1_args(is_hdr), duration, progress_cb, cancel_event, 0, 50, "Pass 1 of 2"
                )
                if rc1 != 0 and is_hdr:
                    used_hdr_in_p1 = False
                    rc1, err1 = _run_ffmpeg_with_progress(
                        ffmpeg, _p1_args(False), duration, progress_cb, cancel_event, 0, 50, "Pass 1 of 2"
                    )
                if rc1 != 0:
                    return ConversionResult(False, message=f"FFmpeg Pass 1 failed: {err1 or rc1}")

                if progress_cb:
                    progress_cb(50, "Pass 2 of 2 — Encoding...")

                audio_args = ["-c:a", "aac", "-b:a", f"{ab}k"] if has_audio else ["-an"]
                p2_args = [
                    "-i", str(input_path),
                    "-vf", build_video_filter(base_vf, used_hdr_in_p1),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-b:v", f"{vb}k",
                    "-pass", "2", "-passlogfile", pass_log,
                    *audio_args,
                    "-movflags", "+faststart",
                    str(out_path),
                ]
                rc2, err2 = _run_ffmpeg_with_progress(
                    ffmpeg, p2_args, duration, progress_cb, cancel_event, 50, 50, "Pass 2 of 2"
                )
                if rc2 != 0 or not out_path.exists():
                    return ConversionResult(False, message=f"FFmpeg Pass 2 failed: {err2 or rc2}")
            finally:
                for leftover in Path(tempfile.gettempdir()).glob(f"{Path(pass_log).name}*"):
                    try:
                        leftover.unlink()
                    except OSError:
                        pass

        elif mode == "compress_res":
            res = int(options.get("resolution", 720))
            fps = int(options.get("fps", 0) or 0)
            crf_map = {"high": "20", "balanced": "23", "small": "28"}
            crf = crf_map.get(options.get("quality", "balanced"), "23")
            # Always force even width AND even height so libx264 never crashes on odd captures
            base_vf = f"scale=-2:'min({res},ih)',scale=trunc(iw/2)*2:trunc(ih/2)*2"
            if fps > 0:
                base_vf = f"{base_vf},fps={fps}"
            suffix = f"_{res}p_{fps}fps" if fps > 0 else f"_{res}p"
            out_path = unique_output_path(output_dir, input_path.stem, suffix, ".mp4")
            audio_args = ["-c:a", "aac", "-b:a", "128k"] if has_audio else ["-an"]

            rc, err = _run_with_hdr_fallback(
                ffmpeg,
                lambda use_hdr: [
                    "-i", str(input_path),
                    "-vf", build_video_filter(base_vf, use_hdr),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", crf, "-preset", "medium",
                    *audio_args,
                    "-movflags", "+faststart",
                    str(out_path),
                ],
                is_hdr, duration, progress_cb, cancel_event, 0, 100, f"Compressing to {res}p",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"FFmpeg compression failed: {err or rc}")

        elif mode == "convert":
            fmt = options.get("format", "mp4").lower()
            out_path = unique_output_path(output_dir, input_path.stem, "_converted", f".{fmt}")
            audio_aac = ["-c:a", "aac", "-b:a", "160k"] if has_audio else ["-an"]

            if fmt == "gif":
                vf = "fps=12,scale='min(640,iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
                rc, err = _run_ffmpeg_with_progress(
                    ffmpeg, ["-i", str(input_path), "-vf", vf, "-loop", "0", str(out_path)],
                    duration, progress_cb, cancel_event, 0, 100, "Converting to GIF",
                )
            elif fmt == "webm":
                audio_opus = ["-c:a", "libopus", "-b:a", "128k"] if has_audio else ["-an"]
                rc, err = _run_with_hdr_fallback(
                    ffmpeg,
                    lambda use_hdr: [
                        "-i", str(input_path),
                        "-vf", build_video_filter("scale=trunc(iw/2)*2:trunc(ih/2)*2", use_hdr),
                        "-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", "-crf", "32", "-b:v", "0",
                        "-row-mt", "1", "-deadline", "good", "-cpu-used", "4",
                        *audio_opus,
                        str(out_path),
                    ],
                    is_hdr, duration, progress_cb, cancel_event, 0, 100, "Converting to WEBM",
                )
            elif fmt == "avi":
                audio_mp3 = ["-c:a", "libmp3lame", "-q:a", "2"] if has_audio else ["-an"]
                rc, err = _run_with_hdr_fallback(
                    ffmpeg,
                    lambda use_hdr: [
                        "-i", str(input_path),
                        "-vf", build_video_filter("scale=trunc(iw/2)*2:trunc(ih/2)*2", use_hdr),
                        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-q:v", "4",
                        *audio_mp3,
                        str(out_path),
                    ],
                    is_hdr, duration, progress_cb, cancel_event, 0, 100, "Converting to AVI",
                )
            else:
                # mp4, mkv, mov
                extra_flags = ["-movflags", "+faststart"] if fmt in ("mp4", "mov") else []
                rc, err = _run_with_hdr_fallback(
                    ffmpeg,
                    lambda use_hdr: [
                        "-i", str(input_path),
                        "-vf", build_video_filter("scale=trunc(iw/2)*2:trunc(ih/2)*2", use_hdr),
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22",
                        *audio_aac,
                        *extra_flags,
                        str(out_path),
                    ],
                    is_hdr, duration, progress_cb, cancel_event, 0, 100, f"Converting to {fmt.upper()}",
                )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"FFmpeg conversion failed: {err or rc}")

        elif mode == "extract_audio":
            fmt = options.get("audio_format", "mp3").lower()
            out_path = unique_output_path(output_dir, input_path.stem, "", f".{fmt}")
            if fmt == "mp3":
                args = ["-i", str(input_path), "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(out_path)]
            elif fmt == "m4a":
                rc_copy, _ = _run_ffmpeg_with_progress(
                    ffmpeg,
                    ["-i", str(input_path), "-vn", "-c:a", "copy", "-movflags", "+faststart", str(out_path)],
                    duration, progress_cb, cancel_event, 0, 100, "Extracting M4A",
                )
                if rc_copy == 0 and out_path.exists() and out_path.stat().st_size > 0:
                    final_out = out_path.resolve()
                    if progress_cb:
                        progress_cb(100, "Done!")
                    return ConversionResult(
                        True, [final_out], "Audio extracted cleanly.", in_size, final_out.stat().st_size
                    )
                args = ["-i", str(input_path), "-vn", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
            elif fmt == "opus":
                args = ["-i", str(input_path), "-vn", "-c:a", "libopus", "-b:a", "128k", str(out_path)]
            elif fmt == "wav":
                args = ["-i", str(input_path), "-vn", "-c:a", "pcm_s16le", str(out_path)]
            elif fmt == "flac":
                args = ["-i", str(input_path), "-vn", "-c:a", "flac", str(out_path)]
            else:
                args = ["-i", str(input_path), "-vn", "-c:a", "libvorbis", "-q:a", "5", str(out_path)]

            rc, err = _run_ffmpeg_with_progress(
                ffmpeg, args, duration, progress_cb, cancel_event, 0, 100, f"Extracting {fmt.upper()}",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"Audio extraction failed: {err or rc}")

        else:
            return ConversionResult(False, message=f"Unknown video mode: {mode}")

        final_out = out_path.resolve()
        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [final_out], "Completed successfully.", in_size, final_out.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
