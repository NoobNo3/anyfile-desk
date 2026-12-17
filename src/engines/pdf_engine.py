from __future__ import annotations

import io
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter

from src.config import sanitize_xml_text, unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.utils.binaries import find_libreoffice, find_qpdf, is_ms_word_available
from src.utils.subprocess_helper import run_silent

_CID_ARTIFACT_RE = re.compile(r"\(cid:\d+\)")


def _qpdf_decrypt_copy(src_pdf: Path, dst_pdf: Path, cancel_event: threading.Event | None = None) -> bool:
    """Strip PDF copy/edit restrictions using bundled qpdf --decrypt."""
    qpdf = find_qpdf()
    if not qpdf:
        return False
    rc, _, _ = run_silent(
        [qpdf, "--decrypt", str(src_pdf), str(dst_pdf)],
        cancel_event=cancel_event,
    )
    return rc in (0, 3) and dst_pdf.exists() and dst_pdf.stat().st_size > 0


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
    return rc in (0, 3) and dst_pdf.exists() and dst_pdf.stat().st_size > 0


def _is_extracted_text_corrupted(text: str) -> bool:
    """Detect broken subset-font extraction (CID placeholders, PUA glyphs, replacement chars)."""
    if not text:
        return False
    compact = "".join(text.split())
    if not compact:
        return False
    if _CID_ARTIFACT_RE.search(text):
        return True
    bad_chars = 0
    for ch in compact:
        cp = ord(ch)
        if ch == "\ufffd" or (0xE000 <= cp <= 0xF8FF):
            bad_chars += 1
    return (bad_chars / len(compact)) >= 0.04


def extract_pdf_plain_text(input_path: Path, cancel_event: threading.Event | None = None) -> str:
    """Extract XML-safe plain text from a PDF, decrypting first with qpdf when available."""
    with tempfile.TemporaryDirectory(prefix="afd_pdftxt_") as tmp:
        work_pdf = input_path
        dec_pdf = Path(tmp) / "decrypted.pdf"
        if _qpdf_decrypt_copy(input_path, dec_pdf, cancel_event):
            work_pdf = dec_pdf
        reader = PdfReader(str(work_pdf))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        chunks: list[str] = []
        for page in reader.pages:
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            try:
                t = sanitize_xml_text(page.extract_text() or "").strip()
            except Exception:
                t = ""
            if t:
                chunks.append(t)
        return "\n\n".join(chunks)


def _pdf_has_font_or_security_risk(work_pdf: Path, was_encrypted: bool) -> bool:
    """Inspect a PDF for broken font encoding or heavy embedded image/form structure."""
    try:
        reader = PdfReader(str(work_pdf))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                return True
        for page in reader.pages:
            try:
                raw_txt = page.extract_text() or ""
            except Exception:
                return True
            if _is_extracted_text_corrupted(raw_txt):
                return True
            if was_encrypted:
                try:
                    if len(list(page.images)) > 0:
                        return True
                except Exception:
                    pass
    except Exception:
        return True
    return False


def _docx_has_meaningful_content(docx_path: Path, expected_pages: int) -> bool:
    """Verify a Word COM / LibreOffice DOCX actually preserved text or images (never blank)."""
    try:
        from docx import Document
        doc = Document(str(docx_path))
        text_chars = sum(len("".join(p.text.split())) for p in doc.paragraphs)
        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    text_chars += len("".join(cell.text.split()))
        img_count = len(doc.inline_shapes)
        if img_count >= 1:
            return True
        min_chars = 10 if expected_pages <= 1 else 25
        if text_chars < min_chars:
            return False
        sample_text = " ".join(p.text for p in doc.paragraphs[:40])
        if _is_extracted_text_corrupted(sample_text):
            return False
        return True
    except Exception:
        return False


def _recompress_pdf_in_place(
    input_path: Path,
    temp_out: Path,
    max_img_dim: int,
    jpeg_quality: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    reader = PdfReader(str(input_path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            pass
    writer = PdfWriter()
    total_pages = len(reader.pages)

    for idx, page in enumerate(reader.pages):
        if cancel_event and cancel_event.is_set():
            raise CancelledError()
        writer.add_page(page)
        if progress_cb:
            pct = 10 + int(((idx + 1) / max(1, total_pages)) * 55)
            progress_cb(pct, f"Optimizing page {idx + 1}/{total_pages}...")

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


def _render_pdf_page_into_docx(doc, pdfium_doc, page_idx: int, usable_w_in: float, usable_h_in: float, dpi: float = 200.0) -> None:
    from docx.shared import Inches

    pdf_page = pdfium_doc[page_idx]
    bitmap = None
    try:
        bitmap = pdf_page.render(scale=dpi / 72.0)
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
            doc.add_picture(buf, width=Inches(max(0.5, target_w)))
        else:
            doc.add_picture(buf, width=Inches(usable_w_in))
    finally:
        if bitmap is not None:
            bitmap.close()
        pdf_page.close()


def _pdf_to_docx_builtin(
    input_path: Path,
    output_path: Path,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
    prefer_visual_on_complex: bool = True,
) -> None:
    import pypdfium2 as pdfium
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.5)
    section.bottom_margin = Inches(0.5)
    section.left_margin = Inches(0.5)
    section.right_margin = Inches(0.5)
    usable_w_in = max(1.0, (section.page_width - section.left_margin - section.right_margin) / 914400.0)
    usable_h_in = max(1.0, (section.page_height - section.top_margin - section.bottom_margin) / 914400.0)

    reader = PdfReader(str(input_path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            pass

    total = len(reader.pages)
    if total == 0:
        raise ValueError("PDF contains no pages.")

    plumber_pdf = None
    try:
        import pdfplumber
        plumber_pdf = pdfplumber.open(str(input_path))
    except Exception:
        plumber_pdf = None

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
                raw_text = page.extract_text() or ""
            except Exception:
                raw_text = ""

            clean_text = sanitize_xml_text(raw_text)
            lines = [ln.strip() for ln in clean_text.splitlines() if ln.strip()]
            non_ws_len = sum(len("".join(ln.split())) for ln in lines)

            corrupted = _is_extracted_text_corrupted(raw_text)
            has_images = False
            try:
                has_images = len(list(page.images)) > 0
            except Exception:
                has_images = False

            extracted_tables: list[list[list[str | None]]] = []
            has_complex_graphics = False
            if plumber_pdf is not None and idx < len(plumber_pdf.pages):
                try:
                    p_page = plumber_pdf.pages[idx]
                    extracted_tables = p_page.extract_tables() or []
                    if len(p_page.images or []) > 0:
                        has_images = True
                    if len(p_page.rects or []) >= 25 or len(p_page.lines or []) >= 35:
                        has_complex_graphics = True
                except Exception:
                    pass

            use_visual = (
                non_ws_len < 10
                or corrupted
                or (prefer_visual_on_complex and (has_images or has_complex_graphics))
            )

            if use_visual:
                if pdfium_doc is None:
                    pdfium_doc = pdfium.PdfDocument(str(input_path))
                _render_pdf_page_into_docx(doc, pdfium_doc, idx, usable_w_in, usable_h_in, dpi=200.0)
            else:
                if extracted_tables:
                    for ln in lines:
                        doc.add_paragraph(sanitize_xml_text(ln))
                    for tbl_data in extracted_tables:
                        clean_rows = [
                            [sanitize_xml_text(str(cell or "")).strip() for cell in row]
                            for row in tbl_data
                            if row
                        ]
                        if not clean_rows:
                            continue
                        col_count = max(len(r) for r in clean_rows)
                        if col_count == 0:
                            continue
                        word_tbl = doc.add_table(rows=len(clean_rows), cols=col_count)
                        for r_i, row_vals in enumerate(clean_rows):
                            for c_i, val in enumerate(row_vals):
                                word_tbl.cell(r_i, c_i).text = val
                else:
                    for ln in lines:
                        doc.add_paragraph(sanitize_xml_text(ln))
    finally:
        if plumber_pdf is not None:
            try:
                plumber_pdf.close()
            except Exception:
                pass
        if pdfium_doc is not None:
            pdfium_doc.close()

    doc.save(str(output_path))
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Failed to generate non-empty DOCX output.")


def _resolve_target_bytes(options: dict) -> int:
    """Resolve target PDF size in bytes from target_size_val/unit or legacy target_mb."""
    if "target_size_val" in options:
        val = float(options.get("target_size_val", 2.0))
        unit = str(options.get("target_size_unit", "MB")).upper()
        if unit == "KB":
            return max(1024, int(val * 1024))
        if unit == "GB":
            return max(1024, int(val * 1024 * 1024 * 1024))
        return max(1024, int(val * 1024 * 1024))
    target_mb = float(options.get("target_mb", 5.0))
    return max(1024, int(target_mb * 1024 * 1024))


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
            out_path = unique_output_path(output_dir, input_path.stem, f"_{preset}", ".pdf")

            with tempfile.TemporaryDirectory(prefix="afd_pdf_") as tmp:
                tmp_dir = Path(tmp)
                work_pdf = input_path
                dec_pdf = tmp_dir / "decrypted.pdf"
                if _qpdf_decrypt_copy(input_path, dec_pdf, cancel_event):
                    work_pdf = dec_pdf

                step1 = tmp_dir / "step1.pdf"
                step2 = tmp_dir / "step2.pdf"

                if preset == "lossless":
                    _recompress_pdf_in_place(work_pdf, step1, 0, 0, progress_cb, cancel_event)
                elif preset == "balanced":
                    _recompress_pdf_in_place(work_pdf, step1, 1600, 75, progress_cb, cancel_event)
                elif preset == "ebook":
                    _recompress_pdf_in_place(work_pdf, step1, 1200, 62, progress_cb, cancel_event)
                elif preset == "screen":
                    _recompress_pdf_in_place(work_pdf, step1, 900, 48, progress_cb, cancel_event)
                elif preset == "target_size":
                    _recompress_pdf_in_place(work_pdf, step1, 1200, 65, progress_cb, cancel_event)
                else:
                    _recompress_pdf_in_place(work_pdf, step1, 1600, 75, progress_cb, cancel_event)

                if progress_cb:
                    progress_cb(75, "Running structural PDF optimizer (qpdf)...")

                best_file = step1
                if _qpdf_optimize(step1, step2, cancel_event):
                    if step2.stat().st_size <= step1.stat().st_size:
                        best_file = step2

                if preset == "target_size":
                    target_bytes = _resolve_target_bytes(options)
                    if best_file.stat().st_size > target_bytes:
                        for dpi, qual in ((144, 72), (120, 62), (100, 52), (85, 42), (72, 35), (60, 28)):
                            if cancel_event and cancel_event.is_set():
                                raise CancelledError()
                            cand = tmp_dir / f"rast_{dpi}_{qual}.pdf"
                            _rasterize_compress_pdf(work_pdf, cand, dpi, qual, progress_cb, cancel_event)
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
                progress_cb(10, "Preparing PDF for Word (.docx) conversion...")

            with tempfile.TemporaryDirectory(prefix="afd_pdf2docx_") as tmp:
                tmp_dir = Path(tmp)
                work_pdf = input_path

                was_encrypted = False
                try:
                    src_reader = PdfReader(str(input_path))
                    was_encrypted = bool(src_reader.is_encrypted)
                    expected_pages = len(src_reader.pages)
                except Exception:
                    was_encrypted = True
                    expected_pages = 1

                dec_pdf = tmp_dir / "decrypted.pdf"
                if _qpdf_decrypt_copy(input_path, dec_pdf, cancel_event):
                    work_pdf = dec_pdf
                    try:
                        expected_pages = len(PdfReader(str(work_pdf)).pages)
                    except Exception:
                        pass

                has_font_risk = _pdf_has_font_or_security_risk(work_pdf, was_encrypted)

                if progress_cb:
                    progress_cb(20, "Converting PDF to Word (.docx)...")

                engine_used = "Built-in pypdf + High-DPI PDFium"
                used_external = False

                if not has_font_risk:
                    if _pdf_to_docx_word_com(work_pdf, out_path):
                        if _docx_has_meaningful_content(out_path, expected_pages):
                            engine_used = "Microsoft Word"
                            used_external = True
                        else:
                            try:
                                out_path.unlink(missing_ok=True)
                            except OSError:
                                pass

                    if not used_external and _pdf_to_docx_libreoffice(work_pdf, out_path, cancel_event):
                        if _docx_has_meaningful_content(out_path, expected_pages):
                            engine_used = "LibreOffice"
                            used_external = True
                        else:
                            try:
                                out_path.unlink(missing_ok=True)
                            except OSError:
                                pass

                if not used_external:
                    _pdf_to_docx_builtin(work_pdf, out_path, progress_cb, cancel_event)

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
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    pass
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
