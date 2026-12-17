from __future__ import annotations

import io
import threading
from pathlib import Path

from PIL import Image, ImageOps, ImageSequence, features

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback

# Register pillow-heif opener for iPhone .heic / .heif photos when installed
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:
    HEIF_AVAILABLE = False

try:
    import oxipng as _oxipng
    OXIPNG_AVAILABLE = True
except Exception:
    _oxipng = None
    OXIPNG_AVAILABLE = False

import warnings as _warnings
with _warnings.catch_warnings():
    _warnings.simplefilter("ignore", UserWarning)
    AVIF_AVAILABLE = bool(features.check("avif"))

FORMAT_PIL_MAP = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "avif": "AVIF",
    "bmp": "BMP",
    "tiff": "TIFF",
    "gif": "GIF",
    "ico": "ICO",
}

_ANIMATED_FORMATS = {"gif", "webp"}


def _safe_icc_profile(img: Image.Image) -> bytes | None:
    """Return non-empty ICC profile bytes (never None/empty) so Display P3 colors survive safely."""
    raw = img.info.get("icc_profile")
    if isinstance(raw, (bytes, bytearray)) and len(raw) > 0:
        return bytes(raw)
    return None


def _prepare_mode(img: Image.Image, target_fmt: str) -> Image.Image:
    pil_fmt = FORMAT_PIL_MAP.get(target_fmt.lower(), target_fmt.upper())
    if pil_fmt in ("JPEG", "BMP"):
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            return bg
        return img.convert("RGB")
    if pil_fmt == "PNG":
        # Pillow 13.0 safety: 32-bit signed integer mode 'I' cannot be saved directly as PNG
        if img.mode == "I":
            return img.convert("I;16")
        if img.mode not in ("1", "L", "LA", "P", "RGB", "RGBA", "I;16"):
            return img.convert("RGBA")
        return img
    if pil_fmt == "AVIF":
        if img.mode not in ("RGB", "RGBA"):
            return img.convert("RGBA" if "A" in img.mode else "RGB")
        return img
    if pil_fmt in ("ICO", "GIF"):
        return img.convert("RGBA")
    return img


def _optimize_png_bytes(data: bytes, level: int = 3) -> bytes:
    """Run Rust-powered pyoxipng optimization if installed, keeping smaller output."""
    if not OXIPNG_AVAILABLE or _oxipng is None:
        return data
    try:
        opt = _oxipng.optimize_from_memory(data, level=level)
        if opt and len(opt) < len(data):
            return opt
    except Exception:
        pass
    return data


def _encode_to_bytes(
    img: Image.Image,
    fmt: str,
    quality: int = 85,
    icc_profile: bytes | None = None,
    use_oxipng: bool = False,
) -> bytes:
    buf = io.BytesIO()
    pil_fmt = FORMAT_PIL_MAP[fmt]
    prepared = _prepare_mode(img, fmt)
    icc_kw = {"icc_profile": icc_profile} if icc_profile else {}

    if pil_fmt == "JPEG":
        prepared.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True, **icc_kw)
    elif pil_fmt == "WEBP":
        prepared.save(buf, format="WEBP", quality=quality, method=4, **icc_kw)
    elif pil_fmt == "AVIF":
        if not AVIF_AVAILABLE:
            raise RuntimeError("AVIF encoding requires Pillow 11.3+ with libavif support.")
        prepared.save(buf, format="AVIF", quality=quality, **icc_kw)
    elif pil_fmt == "PNG":
        prepared.save(buf, format="PNG", optimize=True, compress_level=9, **icc_kw)
        raw_png = buf.getvalue()
        return _optimize_png_bytes(raw_png, level=3) if use_oxipng else raw_png
    elif pil_fmt == "ICO":
        # Pillow 13.0 safety: never request ICO sizes larger than the source dimensions
        max_side = max(1, min(prepared.width, prepared.height))
        sizes = [(s, s) for s in (256, 128, 64, 48, 32, 16) if s <= max_side]
        if not sizes:
            sizes = [(min(256, max(1, prepared.width)), min(256, max(1, prepared.height)))]
        prepared.save(buf, format="ICO", sizes=sizes)
    elif pil_fmt == "TIFF":
        prepared.save(buf, format="TIFF", compression="tiff_deflate", **icc_kw)
    else:
        prepared.save(buf, format=pil_fmt)
    return buf.getvalue()


def _resize_if_needed(img: Image.Image, max_dim: int) -> Image.Image:
    if max_dim and max_dim > 0 and max(img.size) > max_dim:
        copy = img.copy()
        copy.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        return copy
    return img


def _encode_animated_bytes(
    raw_img: Image.Image,
    fmt: str,
    quality: int = 80,
    max_dim: int = 0,
    icc_profile: bytes | None = None,
) -> bytes:
    """Preserve all animation frames, durations, and loop count for GIF and animated WebP."""
    frames: list[Image.Image] = []
    durations: list[int] = []
    loop = int(raw_img.info.get("loop", 0) or 0)

    for frame in ImageSequence.Iterator(raw_img):
        fr = frame.convert("RGBA")
        fr = _resize_if_needed(fr, max_dim)
        frames.append(fr)
        durations.append(int(frame.info.get("duration", raw_img.info.get("duration", 100)) or 100))

    if not frames:
        raise RuntimeError("Animated image contains no frames.")

    buf = io.BytesIO()
    if fmt == "webp":
        icc_kw = {"icc_profile": icc_profile} if icc_profile else {}
        frames[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=loop,
            quality=quality,
            method=4,
            **icc_kw,
        )
    else:
        pal_frames = [f.quantize(colors=256, method=Image.Quantize.FASTOCTREE) for f in frames]
        pal_frames[0].save(
            buf,
            format="GIF",
            save_all=True,
            append_images=pal_frames[1:],
            duration=durations,
            loop=loop,
            optimize=True,
            disposal=2,
        )
    return buf.getvalue()


def process_image(
    input_path: Path,
    output_dir: Path,
    options: dict,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    in_size = input_path.stat().st_size
    mode = options.get("mode", "compress_size")

    try:
        if cancel_event and cancel_event.is_set():
            raise CancelledError()

        if progress_cb:
            progress_cb(15, f"Loading {input_path.name}...")

        with Image.open(input_path) as raw_img:
            is_animated = bool(getattr(raw_img, "is_animated", False)) and int(getattr(raw_img, "n_frames", 1)) > 1
            icc_profile = _safe_icc_profile(raw_img)

            if mode == "compress_size":
                target_val = float(options.get("target_size_val", 200.0))
                target_unit = options.get("target_size_unit", "KB")
                if "target_kb" in options and "target_size_val" not in options:
                    target_kb = float(options["target_kb"])
                elif target_unit == "MB":
                    target_kb = target_val * 1024.0
                elif target_unit == "GB":
                    target_kb = target_val * 1024.0 * 1024.0
                else:
                    target_kb = target_val

                if target_kb <= 0:
                    return ConversionResult(False, message="Target size must be greater than 0.")
                target_bytes = int(target_kb * 1024)

                fmt = options.get("format", "jpg").lower()
                if fmt not in ("jpg", "webp", "png", "avif"):
                    fmt = "jpg"
                if fmt == "avif" and not AVIF_AVAILABLE:
                    fmt = "webp"
                out_path = unique_output_path(output_dir, input_path.stem, f"_under{int(target_kb)}kb", f".{fmt}")

                if is_animated and fmt == "webp":
                    best_bytes = None
                    for max_d in (0, 720, 480, 320):
                        for q in (75, 55, 35, 20):
                            if cancel_event and cancel_event.is_set():
                                raise CancelledError()
                            data = _encode_animated_bytes(raw_img, "webp", quality=q, max_dim=max_d, icc_profile=icc_profile)
                            best_bytes = data
                            if len(data) <= target_bytes:
                                break
                        if best_bytes and len(best_bytes) <= target_bytes:
                            break
                    assert best_bytes is not None
                    out_path.write_bytes(best_bytes)
                else:
                    img = ImageOps.exif_transpose(raw_img)
                    img.load()
                    best_bytes = None
                    working = img.copy()

                    for scale_step in range(8):
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        if progress_cb:
                            progress_cb(min(90, 25 + scale_step * 9), "Optimizing image to fit target size...")

                        if fmt in ("jpg", "webp", "avif"):
                            low, high = 15, 95
                            step_best: bytes | None = None
                            while low <= high:
                                mid = (low + high) // 2
                                data = _encode_to_bytes(working, fmt, quality=mid, icc_profile=icc_profile)
                                if len(data) <= target_bytes:
                                    step_best = data
                                    low = mid + 1
                                else:
                                    high = mid - 1
                            if step_best is not None:
                                best_bytes = step_best
                                break
                            best_bytes = _encode_to_bytes(working, fmt, quality=15, icc_profile=icc_profile)
                        else:
                            # PNG: lossless OxiPNG first, then palette quantization + OxiPNG
                            data = _encode_to_bytes(working, "png", icc_profile=icc_profile, use_oxipng=True)
                            if len(data) <= target_bytes:
                                best_bytes = data
                                break
                            quant = working.convert("RGBA").quantize(colors=256, method=Image.Quantize.FASTOCTREE)
                            qbuf = io.BytesIO()
                            quant.save(qbuf, format="PNG", optimize=True)
                            qdata = _optimize_png_bytes(qbuf.getvalue(), level=3)
                            best_bytes = qdata if len(qdata) < len(data) else data
                            if len(best_bytes) <= target_bytes:
                                break

                        nw = max(64, int(working.width * 0.80))
                        nh = max(64, int(working.height * 0.80))
                        if (nw, nh) == working.size:
                            break
                        working = img.resize((nw, nh), Image.Resampling.LANCZOS)

                    assert best_bytes is not None
                    out_path.write_bytes(best_bytes)

            elif mode == "compress_quality":
                quality = int(options.get("quality", 75))
                max_dim = int(options.get("max_dim", 0))
                ext = input_path.suffix.lower().lstrip(".")
                fmt = options.get("format", "same").lower()
                if fmt == "same":
                    if ext in ("jpg", "jpeg", "jfif", "heic", "heif"):
                        fmt = "jpg"
                    elif ext in FORMAT_PIL_MAP:
                        fmt = ext
                    else:
                        fmt = "jpg"

                if progress_cb:
                    progress_cb(55, "Compressing image...")
                if is_animated and fmt in _ANIMATED_FORMATS:
                    data = _encode_animated_bytes(raw_img, fmt, quality=quality, max_dim=max_dim, icc_profile=icc_profile)
                else:
                    img = ImageOps.exif_transpose(raw_img)
                    img.load()
                    working = _resize_if_needed(img, max_dim)
                    data = _encode_to_bytes(
                        working, fmt, quality=quality, icc_profile=icc_profile, use_oxipng=(fmt == "png")
                    )
                out_path = unique_output_path(output_dir, input_path.stem, "_compressed", f".{fmt}")
                out_path.write_bytes(data)

            elif mode == "convert":
                fmt = options.get("format", "webp").lower()
                if fmt not in FORMAT_PIL_MAP:
                    return ConversionResult(False, message=f"Unsupported image format: {fmt}")
                quality = int(options.get("quality", 88))
                max_dim = int(options.get("max_dim", 0))

                if progress_cb:
                    progress_cb(60, f"Converting to {fmt.upper()}...")
                if is_animated and fmt in _ANIMATED_FORMATS:
                    data = _encode_animated_bytes(raw_img, fmt, quality=quality, max_dim=max_dim, icc_profile=icc_profile)
                else:
                    img = ImageOps.exif_transpose(raw_img)
                    img.load()
                    working = _resize_if_needed(img, max_dim)
                    data = _encode_to_bytes(
                        working, fmt, quality=quality, icc_profile=icc_profile, use_oxipng=(fmt == "png")
                    )
                out_path = unique_output_path(output_dir, input_path.stem, "_converted", f".{fmt}")
                out_path.write_bytes(data)

            elif mode == "to_pdf":
                return merge_images_to_pdf([input_path], output_dir, progress_cb, cancel_event)

            else:
                return ConversionResult(False, message=f"Unknown image mode: {mode}")

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], "Completed successfully.", in_size, out_path.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        return ConversionResult(False, message=f"Image processing error: {exc}")


def merge_images_to_pdf(
    image_paths: list[Path],
    output_dir: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    if not image_paths:
        return ConversionResult(False, message="No images selected.")

    total_in = sum(p.stat().st_size for p in image_paths)
    base_stem = image_paths[0].stem if len(image_paths) == 1 else f"{image_paths[0].stem}_merged"
    out_path = unique_output_path(output_dir, base_stem, "", ".pdf")

    try:
        try:
            import img2pdf
        except ImportError:
            img2pdf = None

        if img2pdf is None:
            pil_pages: list[Image.Image] = []
            for idx, img_path in enumerate(image_paths):
                if cancel_event and cancel_event.is_set():
                    raise CancelledError()
                if progress_cb:
                    pct = int((idx / max(1, len(image_paths))) * 80) + 10
                    progress_cb(pct, f"Packing image {idx + 1}/{len(image_paths)}...")
                with Image.open(img_path) as raw:
                    im = _prepare_mode(ImageOps.exif_transpose(raw), "jpg")
                    pil_pages.append(im.copy())
            pil_pages[0].save(
                out_path,
                format="PDF",
                resolution=150.0,
                save_all=True,
                append_images=pil_pages[1:],
            )
            if progress_cb:
                progress_cb(100, "Done!")
            return ConversionResult(True, [out_path], "PDF created successfully.", total_in, out_path.stat().st_size)

        prepared_streams: list[bytes] = []
        for idx, img_path in enumerate(image_paths):
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            if progress_cb:
                pct = int((idx / max(1, len(image_paths))) * 80) + 10
                progress_cb(pct, f"Packing image {idx + 1}/{len(image_paths)}...")

            with Image.open(img_path) as raw:
                icc = _safe_icc_profile(raw)
                icc_kw = {"icc_profile": icc} if icc else {}
                im = ImageOps.exif_transpose(raw)
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGB", rgba.size, (255, 255, 255))
                    bg.paste(rgba, mask=rgba.split()[-1])
                    buf = io.BytesIO()
                    bg.save(buf, format="JPEG", quality=92, **icc_kw)
                    prepared_streams.append(buf.getvalue())
                elif img_path.suffix.lower() in (".jpg", ".jpeg", ".heic", ".heif", ".avif"):
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=92, **icc_kw)
                    prepared_streams.append(buf.getvalue())
                else:
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="PNG", **icc_kw)
                    prepared_streams.append(buf.getvalue())

        if progress_cb:
            progress_cb(92, "Writing PDF...")
        pdf_bytes = img2pdf.convert(prepared_streams)
        out_path.write_bytes(pdf_bytes)

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], "PDF created successfully.", total_in, out_path.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        return ConversionResult(False, message=f"Images to PDF failed: {exc}")
