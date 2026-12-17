from __future__ import annotations

import threading
from pathlib import Path

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.engines.video_engine import _run_ffmpeg_with_progress, probe_media
from src.utils.binaries import find_ffmpeg

_COVER_ART_FORMATS = {"mp3", "m4a", "flac"}


def build_audio_stream_args(fmt: str, has_attached_pic: bool) -> list[str]:
    """Safely preserve embedded cover art ONLY on formats & inputs that actually support attached_pic."""
    if fmt in _COVER_ART_FORMATS and has_attached_pic:
        extra = ["-id3v2_version", "3"] if fmt == "mp3" else []
        return [
            "-map", "0:a:0",
            "-map", "0:v:0",
            "-c:v", "copy",
            "-disposition:v:0", "attached_pic",
            "-map_metadata", "0",
            *extra,
        ]
    return ["-vn", "-map_metadata", "0"]


def _run_audio_ffmpeg(
    ffmpeg: str,
    input_path: Path,
    out_path: Path,
    fmt: str,
    codec_args: list[str],
    has_attached_pic: bool,
    duration: float,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
    label: str,
) -> tuple[int, str]:
    stream_args = build_audio_stream_args(fmt, has_attached_pic)
    extra_mux = ["-movflags", "+faststart"] if fmt == "m4a" else []
    args = ["-i", str(input_path), *stream_args, *codec_args, *extra_mux, str(out_path)]
    rc, err = _run_ffmpeg_with_progress(ffmpeg, args, duration, progress_cb, cancel_event, 0, 100, label)

    # Automatic clean retry without cover art if embedded picture stream is incompatible with target muxer
    if (rc != 0 or not out_path.exists()) and has_attached_pic and fmt in _COVER_ART_FORMATS:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
        fallback_args = ["-i", str(input_path), "-vn", "-map_metadata", "0", *codec_args, *extra_mux, str(out_path)]
        rc, err = _run_ffmpeg_with_progress(ffmpeg, fallback_args, duration, progress_cb, cancel_event, 0, 100, label)

    return rc, err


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
    info = probe_media(input_path)
    duration = info["duration"]
    has_attached_pic = bool(info["has_attached_pic"])
    mode = options.get("mode", "convert")

    try:
        if mode == "compress_size":
            if "target_size_val" in options:
                target_val = float(options.get("target_size_val", 3.0))
                target_unit = str(options.get("target_size_unit", "MB")).upper()
                if target_unit == "KB":
                    target_mb = target_val / 1024.0
                elif target_unit == "GB":
                    target_mb = target_val * 1024.0
                else:
                    target_mb = target_val
            else:
                target_mb = float(options.get("target_mb", 3.0))
                target_val = target_mb
                target_unit = "MB"

            if target_mb <= 0 or target_val <= 0:
                return ConversionResult(False, message="Target size must be greater than 0.")
            if duration <= 0:
                return ConversionResult(False, message="Could not read audio duration.")

            kbps = int(max(24, min(320, ((target_mb * 0.90) * 8192.0) / duration)))
            fmt = options.get("format", "mp3").lower()
            if fmt == "aac":
                fmt = "m4a"
            if fmt not in ("mp3", "m4a", "opus", "ogg"):
                fmt = "mp3"

            tag = f"{target_val:g}{target_unit.lower()}"
            out_path = unique_output_path(output_dir, input_path.stem, f"_under{tag}", f".{fmt}")

            # Switch to mono automatically below 64 kbps for dramatically clearer speech/podcasts
            channel_args = ["-ac", "1"] if kbps < 64 else []

            if fmt == "mp3":
                codec_args = ["-c:a", "libmp3lame", "-b:a", f"{kbps}k", *channel_args]
            elif fmt == "m4a":
                codec_args = ["-c:a", "aac", "-b:a", f"{kbps}k", *channel_args]
            elif fmt == "opus":
                codec_args = ["-c:a", "libopus", "-b:a", f"{kbps}k", *channel_args]
            else:
                codec_args = ["-c:a", "libvorbis", "-b:a", f"{kbps}k", *channel_args]

            rc, err = _run_audio_ffmpeg(
                ffmpeg, input_path, out_path, fmt, codec_args,
                has_attached_pic, duration, progress_cb, cancel_event,
                f"Compressing ({kbps} kbps)",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"Audio compression failed: {err or rc}")

        else:
            fmt = options.get("format", "mp3").lower()
            bitrate = options.get("bitrate", "192k")
            # Wrap AAC inside standard M4A container so Windows players can seek and display metadata
            out_ext = "m4a" if fmt == "aac" else fmt
            out_path = unique_output_path(output_dir, input_path.stem, "_converted", f".{out_ext}")

            if fmt == "mp3":
                codec_args = ["-c:a", "libmp3lame", "-b:a", bitrate]
            elif fmt in ("m4a", "aac"):
                codec_args = ["-c:a", "aac", "-b:a", bitrate]
            elif fmt == "opus":
                codec_args = ["-c:a", "libopus", "-b:a", bitrate]
            elif fmt == "ogg":
                codec_args = ["-c:a", "libvorbis", "-b:a", bitrate]
            elif fmt == "flac":
                codec_args = ["-c:a", "flac"]
            elif fmt == "wav":
                codec_args = ["-c:a", "pcm_s16le"]
            else:
                return ConversionResult(False, message=f"Unsupported audio format: {fmt}")

            rc, err = _run_audio_ffmpeg(
                ffmpeg, input_path, out_path, out_ext, codec_args,
                has_attached_pic, duration, progress_cb, cancel_event,
                f"Converting to {out_ext.upper()}",
            )
            if rc != 0 or not out_path.exists():
                return ConversionResult(False, message=f"Audio conversion failed: {err or rc}")

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], "Completed successfully.", in_size, out_path.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
