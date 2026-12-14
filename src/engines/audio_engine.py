from __future__ import annotations

import threading
from pathlib import Path

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.engines.video_engine import _run_ffmpeg_with_progress, probe_media
from src.utils.binaries import find_ffmpeg


def process_audio(
    input_path: Path,
    output_dir: Path,
    options: dict,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return ConversionResult(False, message="FFmpeg not found. Reinstall AnyFile Desk or fetch engines.")

    in_size = input_path.stat().st_size
    duration = probe_media(input_path)["duration"]
    mode = options.get("mode", "convert")

    try:
        if mode == "compress_size":
            target_val = float(options.get("target_size_val", 3.0))
            target_unit = options.get("target_size_unit", "MB")
            if target_unit == "KB":
                target_mb = target_val / 1024.0
            elif target_unit == "GB":
                target_mb = target_val * 1024.0
            else:
                target_mb = target_val

            if target_mb <= 0 or target_val <= 0:
                return ConversionResult(False, message="Target size must be greater than 0.")
            if duration <= 0:
                return ConversionResult(False, message="Could not read audio duration.")

            kbps = int(max(32, min(320, ((target_mb * 0.92) * 8192.0) / duration)))
            fmt = options.get("format", "mp3").lower()
            if fmt not in ("mp3", "m4a", "ogg"):
                fmt = "mp3"
            out_path = unique_output_path(output_dir, input_path.stem, f"_under{target_mb:g}mb", f".{fmt}")

            if fmt == "mp3":
                codec_args = ["-c:a", "libmp3lame", "-b:a", f"{kbps}k"]
            elif fmt == "m4a":
                codec_args = ["-c:a", "aac", "-b:a", f"{kbps}k"]
            else:
                codec_args = ["-c:a", "libvorbis", "-b:a", f"{kbps}k"]

            rc, err = _run_ffmpeg_with_progress(
                ffmpeg,
                ["-i", str(input_path), "-vn", *codec_args, str(out_path)],
                duration, progress_cb, cancel_event, 0, 100, f"Compressing ({kbps} kbps)",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"Audio compression failed: {err or rc}")

        else:
            fmt = options.get("format", "mp3").lower()
            bitrate = options.get("bitrate", "192k")
            out_path = unique_output_path(output_dir, input_path.stem, "_converted", f".{fmt}")

            if fmt == "mp3":
                codec_args = ["-c:a", "libmp3lame", "-b:a", bitrate]
            elif fmt == "m4a":
                codec_args = ["-c:a", "aac", "-b:a", bitrate]
            elif fmt == "aac":
                codec_args = ["-c:a", "aac", "-b:a", bitrate]
            elif fmt == "ogg":
                codec_args = ["-c:a", "libvorbis", "-b:a", bitrate]
            elif fmt == "flac":
                codec_args = ["-c:a", "flac"]
            elif fmt == "wav":
                codec_args = ["-c:a", "pcm_s16le"]
            else:
                return ConversionResult(False, message=f"Unsupported audio format: {fmt}")

            rc, err = _run_ffmpeg_with_progress(
                ffmpeg,
                ["-i", str(input_path), "-vn", *codec_args, str(out_path)],
                duration, progress_cb, cancel_event, 0, 100, f"Converting to {fmt.upper()}",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"Audio conversion failed: {err or rc}")

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], "Completed successfully.", in_size, out_path.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
