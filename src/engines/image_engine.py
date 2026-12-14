from __future__ import annotations

import io
import threading
from pathlib import Path

from PIL import Image, ImageOps

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback

FORMAT_PIL_MAP = {
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "png": "PNG",
    "webp": "WEBP",
    "bmp": "BMP",
    "tiff": "TIFF",
    "gif": "GIF",
    "ico": "ICO",
}


def _prepare_mode(img: Image.Image, target_fmt: str) -> Image.Image:
    pil_fmt = FORMAT_PIL_MAP.get(target_fmt.lower(), target_fmt.upper())
    if pil_fmt in ("JPEG", "BMP"):
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            return bg
        return img.convert("RGB")
    if pil_fmt == "ICO":
        return img.convert("RGBA")
    if pil_fmt == "GIF":
        return img.convert("RGBA")
    return img


def _encode_to_bytes(img: Image.Image, fmt: str, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    pil_fmt = FORMAT_PIL_MAP[fmt]
    prepared = _prepare_mode(img, fmt)

    if pil_fmt == "JPEG":
        prepared.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    elif pil_fmt == "WEBP":
        prepared.save(buf, format="WEBP", quality=quality, method=4)
    elif pil_fmt == "PNG":
        prepared.save(buf, format="PNG", optimize=True, compress_level=9)
    elif pil_fmt == "ICO":
        sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
        prepared.save(buf, format="ICO", sizes=sizes)
    elif pil_fmt == "TIFF":
        prepared.save(buf, format="TIFF", compression="tiff_deflate")
    else:
        prepared.save(buf, format=pil_fmt)
    return buf.getvalue()


def _resize_if_needed(img: Image.Image, max_dim: int) -> Image.Image:
    if max_dim and max_dim > 0 and max(img.size) > max_dim:
        copy = img.copy()
        copy.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        return copy
    return img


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
            img = ImageOps.exif_transpose(raw_img)
            img.load()

        if mode == "compress_size":
            target_val = float(options.get("target_size_val", options.get("target_kb", 200.0)))
            target_unit = options.get("target_size_unit", "KB")
            if target_unit == "MB":
                target_kb = target_val * 1024.0
            elif target_unit == "GB":
                target_kb = target_val * 1024.0 * 1024.0
            else:
                target_kb = target_val

            if target_kb <= 0 or target_val <= 0:
                return ConversionResult(False, message="Target size must be greater than 0.")
            target_bytes = int(target_kb * 1024)

            fmt = options.get("format", "jpg").lower()
            if fmt not in ("jpg", "webp", "png"):
                fmt = "jpg"
            out_path = unique_output_path(output_dir, input_path.stem, f"_under{int(target_kb)}kb", f".{fmt}")

            best_bytes: bytes | None = None
            working = img.copy()

            # Iterative scale + binary search on quality
            for scale_step in range(20):
                if cancel_event and cancel_event.is_set():
                    raise CancelledError()

                if progress_cb:
                    progress_cb(min(90, 25 + scale_step * 3), "Optimizing image to fit target size...")

                if fmt in ("jpg", "webp"):
                    low, high = 1, 95
                    step_best: bytes | None = None
                    while low <= high:
                        mid = (low + high) // 2
                        data = _encode_to_bytes(working, fmt, quality=mid)
                        if len(data) <= target_bytes:
                            step_best = data
                            low = mid + 1
                        else:
                            high = mid - 1
                    if step_best is not None:
                        best_bytes = step_best
                        break
                    data_min = _encode_to_bytes(working, fmt, quality=1)
                    if best_bytes is None or len(data_min) < len(best_bytes):
                        best_bytes = data_min
                else:
                    # PNG: try palette quantization then downscaling
                    data = _encode_to_bytes(working, "png")
                    if len(data) <= target_bytes:
                        best_bytes = data
                        break
                    step_best: bytes | None = None
                    for colors in (256, 128, 64, 32, 16, 8):
                        quant = working.convert("RGBA").quantize(colors=colors, method=Image.Quantize.FASTOCTREE)
                        buf = io.BytesIO()
                        quant.save(buf, format="PNG", optimize=True)
                        qdata = buf.getvalue()
                        if len(qdata) <= target_bytes:
                            step_best = qdata
                            break
                    if step_best is not None:
                        best_bytes = step_best
                        break
                    if best_bytes is None or len(data) < len(best_bytes):
                        best_bytes = data

                # Shrink dimensions by 25% and retry
                nw = max(16, int(working.width * 0.75))
                nh = max(16, int(working.height * 0.75))
                if (nw, nh) == working.size:
                    break
                working = working.resize((nw, nh), Image.Resampling.LANCZOS)

            assert best_bytes is not None
            out_path.write_bytes(best_bytes)

        elif mode == "compress_quality":
            quality = int(options.get("quality", 75))
            max_dim = int(options.get("max_dim", 0))
            ext = input_path.suffix.lower().lstrip(".")
            fmt = options.get("format", "same").lower()
            if fmt == "same":
                fmt = "jpg" if ext in ("jpg", "jpeg", "jfif") else (ext if ext in FORMAT_PIL_MAP else "jpg")

            working = _resize_if_needed(img, max_dim)
            if progress_cb:
                progress_cb(55, "Compressing image...")
            data = _encode_to_bytes(working, fmt, quality=quality)
            out_path = unique_output_path(output_dir, input_path.stem, "_compressed", f".{fmt}")
            out_path.write_bytes(data)

        elif mode == "convert":
            fmt = options.get("format", "webp").lower()
            if fmt not in FORMAT_PIL_MAP:
                return ConversionResult(False, message=f"Unsupported image format: {fmt}")
            quality = int(options.get("quality", 88))
            max_dim = int(options.get("max_dim", 0))

            working = _resize_if_needed(img, max_dim)
            if progress_cb:
                progress_cb(60, f"Converting to {fmt.upper()}...")
            data = _encode_to_bytes(working, fmt, quality=quality)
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
                im = ImageOps.exif_transpose(raw)
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    rgba = im.convert("RGBA")
                    bg = Image.new("RGB", rgba.size, (255, 255, 255))
                    bg.paste(rgba, mask=rgba.split()[-1])
                    buf = io.BytesIO()
                    bg.save(buf, format="JPEG", quality=92)
                    prepared_streams.append(buf.getvalue())
                elif img_path.suffix.lower() in (".jpg", ".jpeg"):
                    # Preserve lossless JPEG bytes if no orientation flip needed
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=92)
                    prepared_streams.append(buf.getvalue())
                else:
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="PNG")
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
