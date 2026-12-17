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

# PyMuPDF is NOT thread-safe across concurrent threads; serialize all fitz/pdf2docx access.
_MUPDF_LOCK = threading.RLock()
_CID_ARTIFACT_RE = re.compile(r"\(cid:\d+\)")

PASSWORD_REQUIRED_PREFIX = "PASSWORD_REQUIRED:"


def _import_pymupdf():
    """Import pymupdf (or legacy fitz alias) safely, returning None if unavailable."""
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        try:
            import fitz
            return fitz
        except ImportError:
            return None


def parse_page_range(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page range string like '1-3, 5, 7-9' into ordered 0-based page indices."""
    if total_pages <= 0:
        raise ValueError("PDF contains no pages.")
    raw = (spec or "").strip()
    if not raw or raw.lower() in ("all", "*"):
        return list(range(total_pages))

    indices: list[int] = []
    seen: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            bounds = token.split("-", 1)
            start_s, end_s = bounds[0].strip(), bounds[1].strip()
            if not start_s.isdigit() or not end_s.isdigit():
                raise ValueError(f"Invalid page range '{token}'. Use format like '1-3, 5'.")
            start_n, end_n = int(start_s), int(end_s)
            if start_n < 1 or end_n < 1 or start_n > end_n or end_n > total_pages:
                raise ValueError(
                    f"Page range '{token}' is out of bounds (PDF has {total_pages} page(s))."
                )
            for p in range(start_n - 1, end_n):
                if p not in seen:
                    seen.add(p)
                    indices.append(p)
        else:
            if not token.isdigit():
                raise ValueError(f"Invalid page number '{token}'. Use numbers like '1-3, 5'.")
            p = int(token) - 1
            if p < 0 or p >= total_pages:
                raise ValueError(
                    f"Page {token} is out of bounds (PDF has {total_pages} page(s))."
                )
            if p not in seen:
                seen.add(p)
                indices.append(p)

    if not indices:
        raise ValueError("No valid pages selected.")
    return indices


def _qpdf_decrypt_copy(
    src_pdf: Path,
    dst_pdf: Path,
    password: str = "",
    cancel_event: threading.Event | None = None,
) -> tuple[bool, bool]:
    """Strip PDF restrictions with bundled qpdf --decrypt.

    Returns (decrypted_ok, needs_user_password).
    """
    qpdf = find_qpdf()
    if not qpdf:
        return False, False
    cmd = [qpdf, "--decrypt"]
    if password:
        cmd.append(f"--password={password}")
    cmd.extend([str(src_pdf), str(dst_pdf)])
    rc, out, err = run_silent(cmd, cancel_event=cancel_event)
    if rc in (0, 3) and dst_pdf.exists() and dst_pdf.stat().st_size > 0:
        return True, False
    combined = f"{out}\n{err}".lower()
    if "invalid password" in combined or "password" in combined:
        return False, True
    return False, False


def _prepare_unlocked_pdf(
    input_path: Path,
    tmp_dir: Path,
    password: str = "",
    cancel_event: threading.Event | None = None,
) -> Path:
    """Return a decrypted working PDF path, or raise ValueError(PASSWORD_REQUIRED:...) if locked."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    dec_pdf = tmp_dir / "decrypted.pdf"
    ok, needs_pw = _qpdf_decrypt_copy(input_path, dec_pdf, password=password, cancel_event=cancel_event)
    if ok:
        return dec_pdf
    if needs_pw:
        raise ValueError(
            f"{PASSWORD_REQUIRED_PREFIX} This PDF is password-protected. Enter the open password to continue."
        )

    # Fallback check with PyMuPDF / pypdf if qpdf isn't installed
    mupdf = _import_pymupdf()
    if mupdf is not None:
        with _MUPDF_LOCK:
            doc = mupdf.open(str(input_path))
            try:
                if doc.needs_pass:
                    if not password or not doc.authenticate(password):
                        raise ValueError(
                            f"{PASSWORD_REQUIRED_PREFIX} This PDF is password-protected. Enter the open password to continue."
                        )
                    doc.save(str(dec_pdf))
                    return dec_pdf
            finally:
                doc.close()
        return input_path

    reader = PdfReader(str(input_path))
    if reader.is_encrypted:
        res = reader.decrypt(password or "")
        if not res:
            raise ValueError(
                f"{PASSWORD_REQUIRED_PREFIX} This PDF is password-protected. Enter the open password to continue."
            )
    return input_path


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


def extract_pdf_plain_text(
    input_path: Path,
    cancel_event: threading.Event | None = None,
    password: str = "",
) -> str:
    """Extract XML-safe plain text from a PDF using PyMuPDF (with pypdf fallback)."""
    with tempfile.TemporaryDirectory(prefix="afd_pdftxt_") as tmp:
        work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
        mupdf = _import_pymupdf()
        if mupdf is not None:
            chunks: list[str] = []
            with _MUPDF_LOCK:
                doc = mupdf.open(str(work_pdf))
                try:
                    for page in doc:
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        t = sanitize_xml_text(page.get_text("text") or "").strip()
                        if t:
                            chunks.append(t)
                finally:
                    doc.close()
            return "\n\n".join(chunks)

        reader = PdfReader(str(work_pdf))
        if reader.is_encrypted:
            try:
                reader.decrypt(password or "")
            except Exception:
                pass
        chunks = []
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


def extract_pdf_markdown(
    input_path: Path,
    cancel_event: threading.Event | None = None,
    password: str = "",
) -> str:
    """Extract clean structured Markdown from a PDF using PyMuPDF (headings & tables when present)."""
    with tempfile.TemporaryDirectory(prefix="afd_pdfmd_") as tmp:
        work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
        mupdf = _import_pymupdf()
        if mupdf is not None:
            md_pages: list[str] = []
            with _MUPDF_LOCK:
                doc = mupdf.open(str(work_pdf))
                try:
                    if hasattr(doc, "to_markdown"):
                        try:
                            md_all = doc.to_markdown()
                            if md_all and md_all.strip():
                                return sanitize_xml_text(md_all).strip()
                        except Exception:
                            pass
                    for idx, page in enumerate(doc):
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        txt = sanitize_xml_text(page.get_text("text") or "").strip()
                        if txt:
                            md_pages.append(f"<!-- Page {idx + 1} -->\n\n{txt}")
                finally:
                    doc.close()
            if md_pages:
                return "\n\n---\n\n".join(md_pages)

        return extract_pdf_plain_text(input_path, cancel_event=cancel_event, password=password)


def _measure_pdf_text(work_pdf: Path) -> tuple[int, bool, int]:
    """Return (total_non_ws_chars, has_corrupted_fonts, page_count)."""
    total_chars = 0
    corrupted = False
    page_count = 1

    mupdf = _import_pymupdf()
    if mupdf is not None:
        try:
            with _MUPDF_LOCK:
                doc = mupdf.open(str(work_pdf))
                try:
                    page_count = max(1, len(doc))
                    for page in doc:
                        txt = page.get_text("text") or ""
                        if _is_extracted_text_corrupted(txt):
                            corrupted = True
                        clean = sanitize_xml_text(txt)
                        total_chars += len("".join(clean.split()))
                finally:
                    doc.close()
            return total_chars, corrupted, page_count
        except Exception:
            pass

    try:
        reader = PdfReader(str(work_pdf))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        page_count = max(1, len(reader.pages))
        for p in reader.pages:
            txt = p.extract_text() or ""
            if _is_extracted_text_corrupted(txt):
                corrupted = True
            clean = sanitize_xml_text(txt)
            total_chars += len("".join(clean.split()))
    except Exception:
        pass
    return total_chars, corrupted, page_count


def _docx_preserves_editable_text(docx_path: Path, source_text_chars: int, expected_pages: int) -> bool:
    """Verify a converted DOCX preserved real editable text (never blank)."""
    try:
        from docx import Document
        doc = Document(str(docx_path))
        text_parts: list[str] = []
        for p in doc.paragraphs:
            if p.text:
                text_parts.append(p.text)
        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    if cell.text:
                        text_parts.append(cell.text)
        combined = " ".join(text_parts)
        editable_chars = len("".join(combined.split()))
        if _is_extracted_text_corrupted(combined):
            return False
        if source_text_chars >= 40:
            return editable_chars >= max(20, int(source_text_chars * 0.40))
        return editable_chars >= 10 or len(doc.inline_shapes) >= max(1, expected_pages)
    except Exception:
        return False


def _render_pdf_pages_pil(input_path: Path, dpi: int, cancel_event: threading.Event | None = None):
    """Yield (page_idx, total_pages, PIL.Image) using PyMuPDF (with pypdfium2 fallback)."""
    mupdf = _import_pymupdf()
    if mupdf is not None:
        with _MUPDF_LOCK:
            doc = mupdf.open(str(input_path))
            try:
                total = len(doc)
                for idx in range(total):
                    if cancel_event and cancel_event.is_set():
                        raise CancelledError()
                    page = doc[idx]
                    pix = page.get_pixmap(dpi=dpi, alpha=False)
                    pil_img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    yield idx, total, pil_img
            finally:
                doc.close()
        return

    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(input_path))
    try:
        total = len(doc)
        scale = dpi / 72.0
        for idx in range(total):
            if cancel_event and cancel_event.is_set():
                raise CancelledError()
            page = doc[idx]
            bitmap = page.render(scale=scale)
            try:
                pil_img = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
                page.close()
            yield idx, total, pil_img
    finally:
        doc.close()


def _recompress_pdf_in_place(
    input_path: Path,
    temp_out: Path,
    max_img_dim: int,
    jpeg_quality: int,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    mupdf = _import_pymupdf()
    if mupdf is not None:
        with _MUPDF_LOCK:
            doc = mupdf.open(str(input_path))
            try:
                total_pages = len(doc)
                if jpeg_quality > 0:
                    seen_xrefs: set[int] = set()
                    for idx, page in enumerate(doc):
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        if progress_cb:
                            pct = 10 + int(((idx + 1) / max(1, total_pages)) * 55)
                            progress_cb(pct, f"Optimizing page {idx + 1}/{total_pages}...")
                        for img_info in page.get_images(full=True):
                            xref = img_info[0]
                            if xref in seen_xrefs:
                                continue
                            seen_xrefs.add(xref)
                            try:
                                base = doc.extract_image(xref)
                                raw_bytes = base.get("image")
                                if not raw_bytes or len(raw_bytes) < 4096:
                                    continue
                                with Image.open(io.BytesIO(raw_bytes)) as im:
                                    if im.mode in ("RGBA", "LA", "P") and "transparency" in im.info:
                                        continue
                                    work = im.convert("RGB")
                                    if max_img_dim > 0 and max(work.size) > max_img_dim:
                                        work.thumbnail((max_img_dim, max_img_dim), Image.Resampling.LANCZOS)
                                    out_buf = io.BytesIO()
                                    work.save(out_buf, format="JPEG", quality=jpeg_quality, optimize=True)
                                    new_bytes = out_buf.getvalue()
                                    if len(new_bytes) < len(raw_bytes):
                                        page.replace_image(xref, stream=new_bytes)
                            except Exception:
                                continue
                else:
                    if progress_cb:
                        progress_cb(45, "Optimizing PDF structure and streams...")

                try:
                    doc.subset_fonts()
                except Exception:
                    pass
                doc.set_metadata({})
                doc.save(str(temp_out), garbage=4, deflate=True, clean=True)
            finally:
                doc.close()
        return

    # Pure-Python pypdf fallback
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

    jpeg_pages: list[bytes] = []
    pil_pages: list[Image.Image] = []
    for idx, total, pil_img in _render_pdf_pages_pil(input_path, dpi=dpi, cancel_event=cancel_event):
        if progress_cb:
            pct = 15 + int(((idx + 1) / max(1, total)) * 75)
            progress_cb(pct, f"Compressing page {idx + 1}/{total} ({dpi} DPI)...")
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
        jpeg_pages.append(buf.getvalue())
        if img2pdf is None:
            buf.seek(0)
            pil_pages.append(Image.open(buf).copy())

    if not jpeg_pages:
        raise ValueError("PDF contains no pages.")
    if img2pdf is not None:
        out_path.write_bytes(img2pdf.convert(jpeg_pages))
    else:
        pil_pages[0].save(out_path, format="PDF", resolution=float(dpi), save_all=True, append_images=pil_pages[1:])


def _pdf_to_docx_pdf2docx(
    input_path: Path,
    output_path: Path,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> bool:
    """Convert PDF to editable DOCX using ArtifexSoftware's pdf2docx + PyMuPDF layout engine."""
    try:
        from pdf2docx import Converter
    except ImportError:
        return False

    if cancel_event and cancel_event.is_set():
        raise CancelledError()

    if progress_cb:
        progress_cb(30, "Reconstructing editable Word layout (pdf2docx + PyMuPDF)...")

    with _MUPDF_LOCK:
        cv = Converter(str(input_path))
        try:
            # Always force multi_processing=False inside PyInstaller Windows GUI apps
            cv.convert(str(output_path), start=0, end=None, multi_processing=False)
        finally:
            try:
                cv.close()
            except Exception:
                pass

    return output_path.exists() and output_path.stat().st_size > 0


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
        tmp_path = Path(tmp)
        prof_uri = (tmp_path / "profile").resolve().as_uri()
        rc, _, _ = run_silent(
            [
                soffice,
                f"-env:UserInstallation={prof_uri}",
                "--headless", "--norestore", "--nofirststartwizard",
                "--infilter=writer_pdf_import",
                "--convert-to", "docx",
                "--outdir", str(tmp_path),
                str(input_path),
            ],
            cancel_event=cancel_event,
            timeout=180,
        )
        expected = tmp_path / f"{input_path.stem}.docx"
        if rc == 0 and expected.exists():
            shutil.move(str(expected), str(output_path))
            return True
    return False


def _pdf_to_docx_visual_copy(
    input_path: Path,
    output_path: Path,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
    dpi: int = 180,
) -> None:
    """Render each PDF page as a crisp embedded page image inside DOCX (for scanned PDFs)."""
    from docx import Document
    from docx.shared import Inches

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.45)
    section.bottom_margin = Inches(0.45)
    section.left_margin = Inches(0.45)
    section.right_margin = Inches(0.45)
    usable_w_in = max(1.0, (section.page_width - section.left_margin - section.right_margin) / 914400.0)
    usable_h_in = max(1.0, (section.page_height - section.top_margin - section.bottom_margin) / 914400.0)

    count = 0
    for idx, total, pil_img in _render_pdf_pages_pil(input_path, dpi=dpi, cancel_event=cancel_event):
        if progress_cb:
            pct = 15 + int(((idx + 1) / max(1, total)) * 80)
            progress_cb(pct, f"Rendering visual page {idx + 1}/{total}...")
        if idx > 0:
            doc.add_page_break()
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
        count += 1

    if count == 0:
        raise ValueError("PDF contains no pages.")
    doc.save(str(output_path))


def _pdf_to_docx_text_fallback(
    input_path: Path,
    output_path: Path,
    progress_cb: ProgressCallback | None,
    cancel_event: threading.Event | None,
) -> None:
    """Lightweight text-layer fallback if pdf2docx, Word, and LibreOffice are all unavailable."""
    from docx import Document

    text = extract_pdf_plain_text(input_path, cancel_event=cancel_event)
    if len("".join(text.split())) < 15:
        _pdf_to_docx_visual_copy(input_path, output_path, progress_cb, cancel_event)
        return

    doc = Document()
    for line in text.splitlines():
        cleaned = sanitize_xml_text(line).strip()
        if cleaned:
            doc.add_paragraph(cleaned)
    doc.save(str(output_path))


def _resolve_target_bytes(options: dict) -> int:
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
    password = str(options.get("password", "") or "")

    try:
        if mode == "compress":
            preset = options.get("preset", "balanced")
            out_path = unique_output_path(output_dir, input_path.stem, f"_{preset}", ".pdf")

            with tempfile.TemporaryDirectory(prefix="afd_pdf_") as tmp:
                tmp_dir = Path(tmp)
                work_pdf = _prepare_unlocked_pdf(input_path, tmp_dir, password=password, cancel_event=cancel_event)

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
            fmt = options.get("image_format", "png").lower()
            dpi = int(options.get("dpi", 150))
            pages_dir = output_dir / f"{input_path.stem}_pages"
            pages_dir.mkdir(parents=True, exist_ok=True)

            outputs: list[Path] = []
            with tempfile.TemporaryDirectory(prefix="afd_pdfimg_") as tmp:
                work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
                for idx, total, pil_img in _render_pdf_pages_pil(work_pdf, dpi=dpi, cancel_event=cancel_event):
                    if progress_cb:
                        pct = int(((idx + 1) / max(1, total)) * 95)
                        progress_cb(pct, f"Rendering page {idx + 1}/{total} to {fmt.upper()}...")
                    out_file = pages_dir / f"{input_path.stem}_page_{idx + 1:03d}.{fmt}"
                    if fmt in ("jpg", "jpeg"):
                        pil_img.convert("RGB").save(out_file, format="JPEG", quality=90, optimize=True)
                    elif fmt == "webp":
                        pil_img.save(out_file, format="WEBP", quality=88)
                    else:
                        pil_img.save(out_file, format="PNG", optimize=True)
                    outputs.append(out_file)

            total_out = sum(p.stat().st_size for p in outputs)
            if progress_cb:
                progress_cb(100, f"Exported {len(outputs)} pages.")
            return ConversionResult(True, outputs, f"Exported {len(outputs)} image(s) to {pages_dir.name}/", in_size, total_out)

        elif mode == "to_docx":
            docx_engine = str(options.get("docx_engine", "auto") or "auto").lower()
            out_path = unique_output_path(output_dir, input_path.stem, "", ".docx")
            if progress_cb:
                progress_cb(10, "Unlocking & analyzing PDF for Word (.docx)...")

            with tempfile.TemporaryDirectory(prefix="afd_pdf2docx_") as tmp:
                work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
                source_text_chars, is_corrupted, expected_pages = _measure_pdf_text(work_pdf)
                is_scanned = (source_text_chars < 15) or is_corrupted

                engine_used = ""

                if docx_engine == "visual":
                    _pdf_to_docx_visual_copy(work_pdf, out_path, progress_cb, cancel_event, dpi=200)
                    engine_used = "Visual Page Copy (200 DPI)"

                elif docx_engine == "office":
                    if _pdf_to_docx_word_com(work_pdf, out_path) and _docx_preserves_editable_text(
                        out_path, source_text_chars, expected_pages
                    ):
                        engine_used = "Microsoft Word"
                    else:
                        out_path.unlink(missing_ok=True)
                        if _pdf_to_docx_libreoffice(work_pdf, out_path, cancel_event) and _docx_preserves_editable_text(
                            out_path, source_text_chars, expected_pages
                        ):
                            engine_used = "LibreOffice"
                        else:
                            out_path.unlink(missing_ok=True)
                            if not is_scanned and _pdf_to_docx_pdf2docx(work_pdf, out_path, progress_cb, cancel_event):
                                engine_used = "pdf2docx + PyMuPDF (Editable Layout)"
                            elif is_scanned:
                                _pdf_to_docx_visual_copy(work_pdf, out_path, progress_cb, cancel_event, dpi=180)
                                engine_used = "Visual Page Copy (Scanned PDF)"
                            else:
                                _pdf_to_docx_text_fallback(work_pdf, out_path, progress_cb, cancel_event)
                                engine_used = "Built-in Text Fallback"

                else:
                    # "auto" (Default): pdf2docx + PyMuPDF first for editable PDFs; visual copy for scanned PDFs
                    if is_scanned:
                        _pdf_to_docx_visual_copy(work_pdf, out_path, progress_cb, cancel_event, dpi=180)
                        engine_used = "Visual Page Copy (Scanned / No Text Layer)"
                    else:
                        try:
                            if _pdf_to_docx_pdf2docx(work_pdf, out_path, progress_cb, cancel_event) and _docx_preserves_editable_text(
                                out_path, source_text_chars, expected_pages
                            ):
                                engine_used = "pdf2docx + PyMuPDF (Editable Layout)"
                        except CancelledError:
                            raise
                        except Exception:
                            out_path.unlink(missing_ok=True)

                        if not engine_used:
                            if _pdf_to_docx_word_com(work_pdf, out_path) and _docx_preserves_editable_text(
                                out_path, source_text_chars, expected_pages
                            ):
                                engine_used = "Microsoft Word"
                            else:
                                out_path.unlink(missing_ok=True)

                        if not engine_used:
                            if _pdf_to_docx_libreoffice(work_pdf, out_path, cancel_event) and _docx_preserves_editable_text(
                                out_path, source_text_chars, expected_pages
                            ):
                                engine_used = "LibreOffice"
                            else:
                                out_path.unlink(missing_ok=True)

                        if not engine_used:
                            _pdf_to_docx_text_fallback(work_pdf, out_path, progress_cb, cancel_event)
                            engine_used = "Built-in Text Fallback"

            if progress_cb:
                progress_cb(100, f"Done ({engine_used})!")
            return ConversionResult(
                True, [out_path], f"Converted to DOCX using {engine_used}.", in_size, out_path.stat().st_size
            )

        elif mode == "split":
            page_range = str(options.get("page_range", "1") or "1").strip()
            safe_tag = re.sub(r"[^0-9A-Za-z_-]+", "_", page_range).strip("_")[:24] or "pages"
            out_path = unique_output_path(output_dir, input_path.stem, f"_p{safe_tag}", ".pdf")

            with tempfile.TemporaryDirectory(prefix="afd_split_") as tmp:
                work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
                mupdf = _import_pymupdf()
                if mupdf is not None:
                    with _MUPDF_LOCK:
                        src_doc = mupdf.open(str(work_pdf))
                        try:
                            indices = parse_page_range(page_range, len(src_doc))
                            dst_doc = mupdf.open()
                            try:
                                for idx_i, pg in enumerate(indices):
                                    if cancel_event and cancel_event.is_set():
                                        raise CancelledError()
                                    dst_doc.insert_pdf(src_doc, from_page=pg, to_page=pg)
                                    if progress_cb:
                                        progress_cb(int(((idx_i + 1) / len(indices)) * 90), f"Extracting page {pg + 1}...")
                                dst_doc.save(str(out_path), garbage=4, deflate=True)
                            finally:
                                dst_doc.close()
                        finally:
                            src_doc.close()
                else:
                    reader = PdfReader(str(work_pdf))
                    indices = parse_page_range(page_range, len(reader.pages))
                    writer = PdfWriter()
                    for idx_i, pg in enumerate(indices):
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        writer.add_page(reader.pages[pg])
                        if progress_cb:
                            progress_cb(int(((idx_i + 1) / len(indices)) * 90), f"Extracting page {pg + 1}...")
                    with open(out_path, "wb") as f:
                        writer.write(f)

            if progress_cb:
                progress_cb(100, "Done!")
            return ConversionResult(
                True, [out_path], f"Extracted {len(indices)} page(s) cleanly.", in_size, out_path.stat().st_size
            )

        elif mode == "rotate":
            angle = int(options.get("rotate_angle", 90)) % 360
            page_range = str(options.get("page_range", "") or "").strip()
            out_path = unique_output_path(output_dir, input_path.stem, f"_rot{angle}", ".pdf")

            with tempfile.TemporaryDirectory(prefix="afd_rot_") as tmp:
                work_pdf = _prepare_unlocked_pdf(input_path, Path(tmp), password=password, cancel_event=cancel_event)
                mupdf = _import_pymupdf()
                if mupdf is not None:
                    with _MUPDF_LOCK:
                        doc = mupdf.open(str(work_pdf))
                        try:
                            indices = parse_page_range(page_range, len(doc))
                            for idx_i, pg in enumerate(indices):
                                if cancel_event and cancel_event.is_set():
                                    raise CancelledError()
                                page = doc[pg]
                                page.set_rotation((page.rotation + angle) % 360)
                                if progress_cb:
                                    progress_cb(int(((idx_i + 1) / len(indices)) * 90), f"Rotating page {pg + 1}...")
                            doc.save(str(out_path), garbage=4, deflate=True)
                        finally:
                            doc.close()
                else:
                    reader = PdfReader(str(work_pdf))
                    indices = set(parse_page_range(page_range, len(reader.pages)))
                    writer = PdfWriter()
                    for pg_i, page in enumerate(reader.pages):
                        if cancel_event and cancel_event.is_set():
                            raise CancelledError()
                        if pg_i in indices:
                            page.rotate(angle)
                        writer.add_page(page)
                    with open(out_path, "wb") as f:
                        writer.write(f)

            if progress_cb:
                progress_cb(100, "Done!")
            return ConversionResult(
                True, [out_path], f"Rotated PDF by {angle} degrees.", in_size, out_path.stat().st_size
            )

        else:
            return ConversionResult(False, message=f"Unknown PDF mode: {mode}")

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        msg = str(exc)
        if msg.startswith(PASSWORD_REQUIRED_PREFIX):
            return ConversionResult(False, message=msg)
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
        mupdf = _import_pymupdf()
        with tempfile.TemporaryDirectory(prefix="afd_merge_") as tmp:
            tmp_dir = Path(tmp)
            unlocked_paths: list[tuple[Path, Path]] = []
            for idx, path in enumerate(pdf_paths):
                if cancel_event and cancel_event.is_set():
                    raise CancelledError()
                sub_dir = tmp_dir / f"p{idx}"
                sub_dir.mkdir(parents=True, exist_ok=True)
                work = _prepare_unlocked_pdf(path, sub_dir, cancel_event=cancel_event)
                unlocked_paths.append((path, work))

            if mupdf is not None:
                with _MUPDF_LOCK:
                    dst = mupdf.open()
                    try:
                        for idx, (orig_path, work) in enumerate(unlocked_paths):
                            if cancel_event and cancel_event.is_set():
                                raise CancelledError()
                            if progress_cb:
                                pct = int(((idx + 1) / max(1, len(unlocked_paths))) * 90)
                                progress_cb(pct, f"Merging {orig_path.name}...")
                            src = mupdf.open(str(work))
                            try:
                                dst.insert_pdf(src)
                            finally:
                                src.close()
                        dst.save(str(out_path), garbage=4, deflate=True)
                    finally:
                        dst.close()
            else:
                writer = PdfWriter()
                for idx, (orig_path, work) in enumerate(unlocked_paths):
                    if cancel_event and cancel_event.is_set():
                        raise CancelledError()
                    if progress_cb:
                        pct = int(((idx + 1) / max(1, len(unlocked_paths))) * 90)
                        progress_cb(pct, f"Merging {orig_path.name}...")
                    reader = PdfReader(str(work))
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
