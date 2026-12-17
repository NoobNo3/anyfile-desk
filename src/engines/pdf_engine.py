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


def _measure_pdf_text(work_pdf: Path) -> tuple[int, bool, int]:
    """Return (total_non_ws_chars, has_corrupted_fonts, page_count)."""
    total_chars = 0
    corrupted = False
    page_count = 1
    try:
        import pdfplumber
        with pdfplumber.open(str(work_pdf)) as pdf:
            page_count = max(1, len(pdf.pages))
            for p in pdf.pages:
                txt = p.extract_text() or ""
                if _is_extracted_text_corrupted(txt):
                    corrupted = True
                clean = sanitize_xml_text(txt)
                total_chars += len("".join(clean.split()))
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
    """Strictly verify a Word COM / LibreOffice DOCX kept REAL editable text (not blank / not images-only)."""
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

        # If the source PDF had real text, require Word/LibreOffice to preserve at least 45% of it as editable text!
        if source_text_chars >= 40:
            return editable_chars >= max(20, int(source_text_chars * 0.45))
        # For scanned/image-only PDFs, accept if images or text exist
        return editable_chars >= 10 or len(doc.inline_shapes) >= max(1, expected_pages)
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


def _render_pdf_page_into_docx(
    doc, pdfium_doc, page_idx: int, usable_w_in: float, usable_h_in: float, dpi: float = 180.0
) -> None:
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


def _style_editable_table(word_tbl, col_count: int) -> None:
    """Apply clean borders and subtle header shading to an editable Word table."""
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn

    try:
        word_tbl.style = "Table Grid"
    except Exception:
        pass

    tbl_pr = word_tbl._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '</w:tblBorders>'
    )
    tbl_pr.append(borders)

    # Shade & bold first row if table has multiple rows
    if len(word_tbl.rows) >= 2:
        for cell in word_tbl.rows[0].cells:
            shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="F1F5F9"/>')
            cell._tc.get_or_add_tcPr().append(shd)
            for p in cell.paragraphs:
                for run in p.runs:
                    run.bold = True

    # Add gentle cell padding so text breathes cleanly
    for row in word_tbl.rows:
        for cell in row.cells:
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_mar = OxmlElement("w:tcMar")
            for side, val in (("top", "50"), ("bottom", "50"), ("left", "90"), ("right", "90")):
                node = OxmlElement(f"w:{side}")
                node.set(qn("w:w"), val)
                node.set(qn("w:type"), "dxa")
                tc_mar.append(node)
            tc_pr.append(tc_mar)


def _point_in_any_bbox(cx: float, cy: float, bboxes: list[tuple[float, float, float, float]], pad: float = 2.0) -> bool:
    for x0, top, x1, bottom in bboxes:
        if (x0 - pad) <= cx <= (x1 + pad) and (top - pad) <= cy <= (bottom + pad):
            return True
    return False


def _build_editable_page_from_plumber(
    doc,
    p_page,
    pdfium_doc,
    page_idx: int,
    usable_w_in: float,
) -> bool:
    """Build real editable paragraphs, editable Word tables, and cropped inline logos/barcodes."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    page_w = float(getattr(p_page, "width", 612.0) or 612.0)
    page_h = float(getattr(p_page, "height", 792.0) or 792.0)
    page_area = max(1.0, page_w * page_h)

    blocks: list[tuple[float, float, str, object]] = []  # (top, x0, kind, payload)
    table_bboxes: list[tuple[float, float, float, float]] = []

    # 1. Detect real tables (skip 1-row/1-col decorative boxes)
    try:
        found_tables = p_page.find_tables() or []
    except Exception:
        found_tables = []

    for tbl in found_tables:
        try:
            raw_rows = tbl.extract() or []
        except Exception:
            continue
        clean_rows: list[list[str]] = []
        for row in raw_rows:
            if not row:
                continue
            c_row = [sanitize_xml_text(str(cell or "")).replace("\n", " ").strip() for cell in row]
            if any(c_row):
                clean_rows.append(c_row)
        if not clean_rows:
            continue
        col_count = max(len(r) for r in clean_rows)
        # Keep genuine tables (at least 2 columns or 2 rows)
        if col_count < 2 and len(clean_rows) < 2:
            continue
        bbox = tuple(float(v) for v in tbl.bbox)
        table_bboxes.append(bbox)
        blocks.append((bbox[1], bbox[0], "table", (clean_rows, col_count)))

    # 2. Extract words outside table bounding boxes & group into formatted visual lines
    try:
        words = p_page.extract_words(
            extra_attrs=["fontname", "size"],
            keep_blank_chars=False,
            use_text_flow=False,
        ) or []
    except Exception:
        words = []

    outside_words = []
    for w in words:
        txt = sanitize_xml_text(str(w.get("text") or "")).strip()
        if not txt:
            continue
        cx = (float(w["x0"]) + float(w["x1"])) / 2.0
        cy = (float(w["top"]) + float(w["bottom"])) / 2.0
        if _point_in_any_bbox(cx, cy, table_bboxes):
            continue
        outside_words.append(w)

    outside_words.sort(key=lambda w: (round(float(w["top"]) / 3.5), float(w["x0"])))

    grouped_lines: list[list[dict]] = []
    for w in outside_words:
        if not grouped_lines:
            grouped_lines.append([w])
            continue
        prev_line = grouped_lines[-1]
        if abs(float(w["top"]) - float(prev_line[0]["top"])) <= 4.0:
            prev_line.append(w)
        else:
            grouped_lines.append([w])

    for line_words in grouped_lines:
        line_words.sort(key=lambda w: float(w["x0"]))
        line_top = min(float(w["top"]) for w in line_words)
        line_x0 = min(float(w["x0"]) for w in line_words)
        line_x1 = max(float(w["x1"]) for w in line_words)
        blocks.append((line_top, line_x0, "line", (line_words, line_x0, line_x1)))

    # 3. Crop ONLY genuine small/medium embedded images (logos, barcodes, photos) — NEVER full-page backgrounds
    img_regions: list[tuple[float, float, float, float]] = []
    try:
        raw_imgs = list(p_page.images or [])
    except Exception:
        raw_imgs = []

    for im in raw_imgs:
        try:
            x0 = max(0.0, float(im.get("x0", 0.0)))
            x1 = min(page_w, float(im.get("x1", 0.0)))
            top = max(0.0, float(im.get("top", 0.0)))
            bottom = min(page_h, float(im.get("bottom", 0.0)))
            w_pt = x1 - x0
            h_pt = bottom - top
            if w_pt < 24.0 or h_pt < 16.0:
                continue
            if (w_pt * h_pt) / page_area > 0.75:
                continue
            # Avoid duplicating images already sitting inside a table box
            if _point_in_any_bbox((x0 + x1) / 2.0, (top + bottom) / 2.0, table_bboxes):
                continue
            img_regions.append((x0, top, x1, bottom))
        except Exception:
            continue

    if img_regions and pdfium_doc is not None:
        # Render page once at 150 DPI to cleanly crop only the individual logo/barcode rects
        scale = 150.0 / 72.0
        pdf_page = pdfium_doc[page_idx]
        bitmap = None
        try:
            bitmap = pdf_page.render(scale=scale)
            full_pil = bitmap.to_pil().convert("RGB")
            img_w, img_h = full_pil.size
            for (x0, top, x1, bottom) in img_regions[:8]:
                px0 = max(0, int(x0 * scale))
                py0 = max(0, int(top * scale))
                px1 = min(img_w, int(x1 * scale))
                py1 = min(img_h, int(bottom * scale))
                if (px1 - px0) < 12 or (py1 - py0) < 12:
                    continue
                cropped = full_pil.crop((px0, py0, px1, py1))
                buf = io.BytesIO()
                cropped.save(buf, format="PNG", optimize=True)
                width_in = min(usable_w_in, max(0.4, (x1 - x0) / 72.0))
                blocks.append((top, x0, "image", (buf.getvalue(), width_in)))
        except Exception:
            pass
        finally:
            if bitmap is not None:
                bitmap.close()
            pdf_page.close()

    if not blocks:
        return False

    blocks.sort(key=lambda b: (b[0], b[1]))

    for _, _, kind, payload in blocks:
        if kind == "table":
            clean_rows, col_count = payload
            word_tbl = doc.add_table(rows=len(clean_rows), cols=col_count)
            for r_i, row_vals in enumerate(clean_rows):
                for c_i in range(col_count):
                    val = row_vals[c_i] if c_i < len(row_vals) else ""
                    cell = word_tbl.cell(r_i, c_i)
                    cell.text = ""
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_before = Pt(1)
                    p.paragraph_format.space_after = Pt(1)
                    run = p.add_run(val)
                    run.font.name = "Calibri"
                    run.font.size = Pt(9.5)
            _style_editable_table(word_tbl, col_count)

        elif kind == "line":
            line_words, line_x0, line_x1 = payload
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2)

            # Horizontal alignment detection
            left_gap = line_x0
            right_gap = max(0.0, page_w - line_x1)
            line_w = line_x1 - line_x0
            if line_w < (page_w * 0.65):
                if abs(left_gap - right_gap) <= 28.0 and left_gap > 60.0:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                elif right_gap < 70.0 and left_gap > (page_w * 0.45):
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT

            # Build runs preserving bold / italic / font size + tab-like spacing for wide column gaps
            prev_x1 = None
            for w in line_words:
                txt = sanitize_xml_text(str(w.get("text") or ""))
                if not txt:
                    continue
                x0 = float(w["x0"])
                x1 = float(w["x1"])
                fsize = float(w.get("size") or 10.5)
                fsize = max(7.5, min(24.0, fsize))
                fname = str(w.get("fontname") or "").lower()
                is_bold = any(tok in fname for tok in ("bold", "-bd", "_bd", "heavy", "black", "semibold", "demi"))
                is_italic = any(tok in fname for tok in ("italic", "oblique", "-it"))

                prefix = ""
                if prev_x1 is not None:
                    gap = x0 - prev_x1
                    if gap > 28.0:
                        prefix = "    "
                    elif gap > 1.2:
                        prefix = " "
                run = p.add_run(prefix + txt)
                run.font.name = "Calibri"
                run.font.size = Pt(round(fsize, 1))
                run.bold = is_bold
                run.italic = is_italic
                prev_x1 = x1

        elif kind == "image":
            png_bytes, width_in = payload
            try:
                p_img = doc.add_paragraph()
                p_img.paragraph_format.space_before = Pt(2)
                p_img.paragraph_format.space_after = Pt(2)
                p_img.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(width_in))
            except Exception:
                pass

    return True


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
    section.top_margin = Inches(0.55)
    section.bottom_margin = Inches(0.55)
    section.left_margin = Inches(0.6)
    section.right_margin = Inches(0.6)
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
                progress_cb(pct, f"Converting page {idx + 1}/{total} to editable Word...")

            if idx > 0:
                doc.add_page_break()

            raw_text = ""
            p_page = None
            if plumber_pdf is not None and idx < len(plumber_pdf.pages):
                p_page = plumber_pdf.pages[idx]
                try:
                    raw_text = p_page.extract_text() or ""
                except Exception:
                    raw_text = ""
            if not raw_text:
                try:
                    raw_text = page.extract_text() or ""
                except Exception:
                    raw_text = ""

            clean_text = sanitize_xml_text(raw_text)
            non_ws_len = len("".join(clean_text.split()))
            corrupted = _is_extracted_text_corrupted(raw_text)

            # ONLY rasterize as a full-page image if the page is genuinely scanned (no text) or unreadable glyph noise!
            if non_ws_len < 15 or corrupted:
                if pdfium_doc is None:
                    pdfium_doc = pdfium.PdfDocument(str(input_path))
                _render_pdf_page_into_docx(doc, pdfium_doc, idx, usable_w_in, usable_h_in, dpi=180.0)
            else:
                built_rich = False
                if p_page is not None:
                    has_imgs = False
                    try:
                        has_imgs = len(p_page.images or []) > 0
                    except Exception:
                        has_imgs = False
                    if has_imgs and pdfium_doc is None:
                        try:
                            pdfium_doc = pdfium.PdfDocument(str(input_path))
                        except Exception:
                            pdfium_doc = None
                    built_rich = _build_editable_page_from_plumber(
                        doc, p_page, pdfium_doc, idx, usable_w_in
                    )

                if not built_rich:
                    for ln in (line.strip() for line in clean_text.splitlines() if line.strip()):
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
                progress_cb(10, "Unlocking & analyzing PDF for editable Word (.docx)...")

            with tempfile.TemporaryDirectory(prefix="afd_pdf2docx_") as tmp:
                tmp_dir = Path(tmp)
                work_pdf = input_path

                # Step 1: Decrypt restricted PDFs with bundled qpdf
                dec_pdf = tmp_dir / "decrypted.pdf"
                if _qpdf_decrypt_copy(input_path, dec_pdf, cancel_event):
                    work_pdf = dec_pdf

                source_text_chars, is_corrupted, expected_pages = _measure_pdf_text(work_pdf)

                if progress_cb:
                    progress_cb(20, "Converting PDF to editable Word (.docx)...")

                engine_used = "Built-in Editable Layout (pdfplumber + python-docx)"
                used_external = False

                # Step 2: Try Microsoft Word / LibreOffice on decrypted PDF,
                # ONLY accepting if it genuinely preserved editable text (never blank!)
                if not is_corrupted:
                    if _pdf_to_docx_word_com(work_pdf, out_path):
                        if _docx_preserves_editable_text(out_path, source_text_chars, expected_pages):
                            engine_used = "Microsoft Word (Editable)"
                            used_external = True
                        else:
                            try:
                                out_path.unlink(missing_ok=True)
                            except OSError:
                                pass

                    if not used_external and _pdf_to_docx_libreoffice(work_pdf, out_path, cancel_event):
                        if _docx_preserves_editable_text(out_path, source_text_chars, expected_pages):
                            engine_used = "LibreOffice (Editable)"
                            used_external = True
                        else:
                            try:
                                out_path.unlink(missing_ok=True)
                            except OSError:
                                pass

                # Step 3: Built-in Editable Table + Formatted Text + Cropped Logo Builder
                if not used_external:
                    _pdf_to_docx_builtin(work_pdf, out_path, progress_cb, cancel_event)

            if progress_cb:
                progress_cb(100, f"Done ({engine_used})!")
            return ConversionResult(
                True, [out_path], f"Converted to editable DOCX using {engine_used}.", in_size, out_path.stat().st_size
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
