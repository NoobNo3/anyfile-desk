from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter

from src.config import unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.utils.binaries import find_libreoffice, find_qpdf, is_ms_word_available
from src.utils.subprocess_helper import run_silent


def _qpdf_optimize(src_pdf: Path, dst_pdf: Path, cancel_event: threading.Event | None = None) -> bool:
    qpdf = find_qpdf()
    if not qpdf:
        return False
    rc, _, _ = run_silent(
        [
            qpdf,
            "--object-streams=generate",
            "--recompress-flate",
            "--compression-level=9",
            "--linearize",
            str(src_pdf),
            str(dst_pdf),
        ],
        cancel_event=cancel_event,
    )
    # qpdf returns 0 (success) or 3 (success with minor PDF warnings)
    return rc in (0, 3) and dst_pdf.exists() and dst_pdf.stat().st_size > 0


def _recompress_pdf_in_place(
    input_path: Path,
    temp_out: Path,
    max_img_dim: int,
    jpeg_quality: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    reader = PdfReader(str(input_path))
    writer = PdfWriter()
    total_pages = len(reader.pages)

    for idx, page in enumerate(reader.pages):
        if cancel_event and cancel_event.is_set():
            raise CancelledError()
        writer.add_page(page)
        if progress_cb:
            pct = 10 + int(((idx + 1) / max(1, total_pages)) * 55)
            progress_cb(pct, f"Optimizing page {idx + 1}/{total_pages}...")

    # Recompress embedded images inside pages if lossy settings requested
    if jpeg_quality > 0:
        for page in writer.pages:
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            try:
                for img_obj in page.images:
                    try:
                        pil_img = img_obj.image
                        if pil_img is None:
                            continue
                        if max_img_dim > 0 and max(pil_img.size) > max_img_dim:
                            pil_img.thumbnail((max_img_dim, max_img_dim), Image.Resampling.LANCZOS)
                        if pil_img.mode not in ("RGB", "L"):
                            pil_img = pil_img.convert("RGB")
                        img_obj.replace(pil_img, quality=jpeg_quality)
                    except Exception:
                        continue
            except Exception:
                continue

    for page in writer.pages:
        try:
            page.compress_content_streams(level=9)
        except Exception:
            pass

    writer.add_metadata({})
    with open(temp_out, "wb") as f:
        writer.write(f)


def _rasterize_compress_pdf(
    input_path: Path,
    out_path: Path,
    dpi: int,
    jpeg_quality: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    try:
        import img2pdf
    except ImportError:
        img2pdf = None
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(input_path))
    try:
        total = len(doc)
        scale = dpi / 72.0
        jpeg_pages: list[bytes] = []
        pil_pages: list[Image.Image] = []
        for idx in range(total):
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            if progress_cb:
                pct = 15 + int(((idx + 1) / max(1, total)) * 75)
                progress_cb(pct, f"Compressing page {idx + 1}/{total} ({dpi} DPI)...")
            page = doc[idx]
            bitmap = page.render(scale=scale)
            pil_img = bitmap.to_pil().convert("RGB")
            buf = io.BytesIO()
            pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
            jpeg_pages.append(buf.getvalue())
            if img2pdf is None:
                buf.seek(0)
                pil_pages.append(Image.open(buf).copy())
            bitmap.close()
            page.close()
        if img2pdf is not None:
            out_path.write_bytes(img2pdf.convert(jpeg_pages))
        else:
            pil_pages[0].save(out_path, format="PDF", resolution=float(dpi), save_all=True, append_images=pil_pages[1:])
    finally:
        doc.close()


def _pdf_to_docx_word_com(input_path: Path, output_path: Path) -> bool:
    if sys.platform != "win32" or not is_ms_word_available():
        return False
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return False

    pythoncom.CoInitialize()
    word = None
    doc = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(
            str(input_path.resolve()),
            ConfirmConversions=False,
            ReadOnly=True,
            AddToRecentFiles=False,
        )
        # 16 = wdFormatXMLDocument (.docx)
        doc.SaveAs2(str(output_path.resolve()), FileFormat=16)
        return output_path.exists() and output_path.stat().st_size > 0
    except Exception:
        return False
    finally:
        if doc is not None:
            try:
                doc.Close(False)
            except Exception:
                pass
        if word is not None:
            try:
                word.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


def _pdf_to_docx_libreoffice(
    input_path: Path, output_path: Path, cancel_event: threading.Event | None = None
) -> bool:
    soffice = find_libreoffice()
    if not soffice:
        return False
    with tempfile.TemporaryDirectory(prefix="afd_lo_") as tmp:
        rc, _, _ = run_silent(
            [
                soffice, "--headless", "--norestore", "--nofirststartwizard",
                "--infilter=writer_pdf_import",
                "--convert-to", "docx",
                "--outdir", tmp,
                str(input_path),
            ],
            cancel_event=cancel_event,
        )
        expected = Path(tmp) / f"{input_path.stem}.docx"
        if rc == 0 and expected.exists():
            shutil.move(str(expected), str(output_path))
            return True
    return False


def _pdf_to_docx_builtin(
    input_path: Path,
    output_path: Path,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    import pypdfium2 as pdfium
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    section = doc.sections[0]
    usable_w_in = max(1.0, (section.page_width - section.left_margin - section.right_margin) / 914400.0)
    usable_h_in = max(1.0, (section.page_height - section.top_margin - section.bottom_margin) / 914400.0)

    reader = PdfReader(str(input_path))
    total = len(reader.pages)
    if total == 0:
        raise ValueError("PDF contains no pages.")

    pdfium_doc = None
    try:
        for idx, page in enumerate(reader.pages):
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            if progress_cb:
                pct = 15 + int(((idx + 1) / max(1, total)) * 80)
                progress_cb(pct, f"Converting page {idx + 1}/{total}...")

            if idx > 0:
                doc.add_page_break()

            try:
                text = page.extract_text() or ""
            except Exception:
                text = ""

            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            non_ws_len = sum(len("".join(ln.split())) for ln in lines)

            if non_ws_len >= 10:
                for ln in lines:
                    doc.add_paragraph(ln)
            else:
                if pdfium_doc is None:
                    pdfium_doc = pdfium.PdfDocument(str(input_path))
                pdf_page = pdfium_doc[idx]
                bitmap = None
                try:
                    bitmap = pdf_page.render(scale=150.0 / 72.0)
                    pil_img = bitmap.to_pil().convert("RGB")
                    buf = io.BytesIO()
                    pil_img.save(buf, format="PNG", optimize=True)
                    buf.seek(0)
                    w_px, h_px = pil_img.size
                    if w_px > 0 and h_px > 0:
                        aspect = h_px / w_px
                        target_w = usable_w_in
                        if target_w * aspect > usable_h_in:
                            target_w = usable_h_in / aspect
                        doc.add_picture(buf, width=Inches(target_w))
                    else:
                        doc.add_picture(buf, width=Inches(usable_w_in))
                finally:
                    if bitmap is not None:
                        bitmap.close()
                    pdf_page.close()
    finally:
        if pdfium_doc is not None:
            pdfium_doc.close()

    doc.save(str(output_path))
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Failed to generate non-empty DOCX output.")


def process_pdf(
    input_path: Path,
    output_dir: Path,
    options: dict,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    in_size = input_path.stat().st_size
    mode = options.get("mode", "compress")

    try:
        if mode == "compress":
            preset = options.get("preset", "balanced")
            target_mb = float(options.get("target_mb", 5.0))
            out_path = unique_output_path(output_dir, input_path.stem, f"_{preset}", ".pdf")

            with tempfile.TemporaryDirectory(prefix="afd_pdf_") as tmp:
                tmp_dir = Path(tmp)
                step1 = tmp_dir / "step1.pdf"
                step2 = tmp_dir / "step2.pdf"

                if preset == "lossless":
                    _recompress_pdf_in_place(input_path, step1, 0, 0, progress_cb, cancel_event)
                elif preset == "balanced":
                    _recompress_pdf_in_place(input_path, step1, 1600, 75, progress_cb, cancel_event)
                elif preset == "ebook":
                    _recompress_pdf_in_place(input_path, step1, 1200, 62, progress_cb, cancel_event)
                elif preset == "screen":
                    _recompress_pdf_in_place(input_path, step1, 900, 48, progress_cb, cancel_event)
                elif preset == "target_size":
                    _recompress_pdf_in_place(input_path, step1, 1200, 65, progress_cb, cancel_event)
                else:
                    _recompress_pdf_in_place(input_path, step1, 1600, 75, progress_cb, cancel_event)

                if progress_cb:
                    progress_cb(75, "Running structural PDF optimizer (qpdf)...")

                best_file = step1
                if _qpdf_optimize(step1, step2, cancel_event):
                    if step2.stat().st_size <= step1.stat().st_size:
                        best_file = step2

                # If Target MB mode and still over target, use adaptive rasterize-and-pack
                if preset == "target_size":
                    target_bytes = int(target_mb * 1024 * 1024)
                    if best_file.stat().st_size > target_bytes:
                        for dpi, qual in ((144, 72), (120, 62), (100, 52), (85, 42), (72, 35)):
                            if cancel_event and cancel_event.is_set():
                                raise CancelledError()
                            cand = tmp_dir / f"rast_{dpi}_{qual}.pdf"
                            _rasterize_compress_pdf(input_path, cand, dpi, qual, progress_cb, cancel_event)
                            if cand.stat().st_size < best_file.stat().st_size:
                                best_file = cand
                            if cand.stat().st_size <= target_bytes:
                                break

                shutil.copy2(best_file, out_path)

            if progress_cb:
                progress_cb(100, "Done!")
            return ConversionResult(True, [out_path], "PDF compressed successfully.", in_size, out_path.stat().st_size)

        elif mode == "to_images":
            import pypdfium2 as pdfium

            fmt = options.get("image_format", "png").lower()
            dpi = int(options.get("dpi", 150))
            pages_dir = output_dir / f"{input_path.stem}_pages"
            pages_dir.mkdir(parents=True, exist_ok=True)

            outputs: list[Path] = []
            doc = pdfium.PdfDocument(str(input_path))
            try:
                total = len(doc)
                scale = dpi / 72.0
                for idx in range(total):
                    if cancel_event and cancel_event.is_set():
                        raise CancelledError()
                    if progress_cb:
                        pct = int(((idx + 1) / max(1, total)) * 95)
                        progress_cb(pct, f"Rendering page {idx + 1}/{total} to {fmt.upper()}...")
                    page = doc[idx]
                    bitmap = page.render(scale=scale)
                    pil_img = bitmap.to_pil()
                    out_file = pages_dir / f"{input_path.stem}_page_{idx + 1:03d}.{fmt}"
                    if fmt in ("jpg", "jpeg"):
                        pil_img.convert("RGB").save(out_file, format="JPEG", quality=90, optimize=True)
                    elif fmt == "webp":
                        pil_img.save(out_file, format="WEBP", quality=88)
                    else:
                        pil_img.save(out_file, format="PNG", optimize=True)
                    outputs.append(out_file)
                    bitmap.close()
                    page.close()
            finally:
                doc.close()

            total_out = sum(p.stat().st_size for p in outputs)
            if progress_cb:
                progress_cb(100, f"Exported {len(outputs)} pages.")
            return ConversionResult(True, outputs, f"Exported {len(outputs)} image(s) to {pages_dir.name}/", in_size, total_out)

        elif mode == "to_docx":
            out_path = unique_output_path(output_dir, input_path.stem, "", ".docx")
            if progress_cb:
                progress_cb(15, "Converting PDF to Word (.docx)...")

            engine_used = "Built-in pypdf + PDFium"
            if _pdf_to_docx_word_com(input_path, out_path):
                engine_used = "Microsoft Word"
            elif _pdf_to_docx_libreoffice(input_path, out_path, cancel_event):
                engine_used = "LibreOffice"
            else:
                _pdf_to_docx_builtin(input_path, out_path, progress_cb, cancel_event)

            if progress_cb:
                progress_cb(100, f"Done ({engine_used})!")
            return ConversionResult(
                True, [out_path], f"Converted to DOCX using {engine_used}.", in_size, out_path.stat().st_size
            )

        else:
            return ConversionResult(False, message=f"Unknown PDF mode: {mode}")

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        return ConversionResult(False, message=f"PDF processing error: {exc}")


def merge_pdfs(
    pdf_paths: list[Path],
    output_dir: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    if not pdf_paths:
        return ConversionResult(False, message="No PDF files selected.")

    total_in = sum(p.stat().st_size for p in pdf_paths)
    out_path = unique_output_path(output_dir, f"{pdf_paths[0].stem}_merged", "", ".pdf")

    try:
        writer = PdfWriter()
        for idx, path in enumerate(pdf_paths):
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            if progress_cb:
                pct = int(((idx + 1) / max(1, len(pdf_paths))) * 90)
                progress_cb(pct, f"Merging {path.name}...")
            reader = PdfReader(str(path))
            for page in reader.pages:
                writer.add_page(page)

        with open(out_path, "wb") as f:
            writer.write(f)

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], f"Merged {len(pdf_paths)} PDFs.", total_in, out_path.stat().st_size)
    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        return ConversionResult(False, message=f"PDF merge error: {exc}")
