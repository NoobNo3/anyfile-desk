from __future__ import annotations

import html
import re
import shutil
import sys
import tempfile
import threading
from html.parser import HTMLParser
from pathlib import Path

from src.config import sanitize_xml_text, unique_output_path
from src.engines.base import CancelledError, ConversionResult, ProgressCallback
from src.utils.binaries import find_libreoffice, find_ms_edge, is_ms_word_available
from src.utils.subprocess_helper import run_silent

CLEAN_HTML_CSS = """
<style>
  @page { margin: 18mm; }
  body {
    font-family: "Segoe UI", Calibri, Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.5;
    color: #111827;
    max-width: 820px;
    margin: 0 auto;
  }
  h1, h2, h3, h4 { color: #0f172a; margin-top: 1.1em; margin-bottom: 0.45em; }
  p { margin: 0 0 0.55em 0; }
  pre, code {
    font-family: Consolas, "Courier New", monospace;
    background: #f3f4f6;
    border-radius: 4px;
  }
  pre { padding: 12px; overflow-x: auto; white-space: pre-wrap; }
  code { padding: 2px 4px; }
  table { border-collapse: collapse; width: 100%; margin: 12px 0; }
  th, td { border: 1px solid #cbd5e1; padding: 6px 10px; text-align: left; vertical-align: top; }
  th { background: #f1f5f9; font-weight: 600; }
  img { max-width: 100%; height: auto; }
</style>
"""

_RTF_SKIP_DESTINATIONS = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object",
    "header", "footer", "headerl", "headerr", "headerf", "footerl",
    "footerr", "footerf", "fldinst", "listtable", "listoverridetable",
    "revtbl", "rsidtbl", "generator", "xmlnstbl", "datastore", "themedata",
    "colorschememapping", "latentstyles", "mmathPr", "shppict", "nonshppict",
}

_OFFICE_PDF_EXTS = {".docx", ".doc", ".odt", ".rtf", ".xlsx", ".pptx"}
_WORD_COM_EXTS = {".docx", ".doc", ".rtf"}


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True
        elif tag in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            self._parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


def strip_rtf(rtf_text: str) -> str:
    """Properly parse RTF text, skipping font/color/style tables and decoding hex & Unicode escapes."""
    if not rtf_text:
        return ""
    out: list[str] = []
    stack: list[tuple[int, bool]] = []  # (uc_skip, ignorable)
    uc_skip = 1
    ignorable = False
    i = 0
    n = len(rtf_text)

    while i < n:
        ch = rtf_text[i]
        if ch == "{":
            stack.append((uc_skip, ignorable))
            i += 1
            continue
        if ch == "}":
            if stack:
                uc_skip, ignorable = stack.pop()
            i += 1
            continue
        if ch in ("\r", "\n"):
            i += 1
            continue
        if ch == "\\":
            i += 1
            if i >= n:
                break
            nxt = rtf_text[i]
            if nxt in ("\\", "{", "}"):
                if not ignorable:
                    out.append(nxt)
                i += 1
                continue
            if nxt == "*":
                ignorable = True
                i += 1
                continue
            if nxt == "~":
                if not ignorable:
                    out.append(" ")
                i += 1
                continue
            if nxt == "-":
                i += 1
                continue
            if nxt == "_":
                if not ignorable:
                    out.append("-")
                i += 1
                continue
            if nxt == "\n" or nxt == "\r":
                if not ignorable:
                    out.append("\n")
                i += 1
                continue
            if nxt == "'" and i + 2 < n:
                hex_str = rtf_text[i + 1 : i + 3]
                if re.fullmatch(r"[0-9a-fA-F]{2}", hex_str):
                    if not ignorable:
                        try:
                            out.append(bytes([int(hex_str, 16)]).decode("cp1252", errors="replace"))
                        except Exception:
                            pass
                    i += 3
                    continue
            if nxt.isalpha():
                word_start = i
                while i < n and rtf_text[i].isalpha():
                    i += 1
                word = rtf_text[word_start:i]
                num_start = i
                if i < n and rtf_text[i] == "-":
                    i += 1
                while i < n and rtf_text[i].isdigit():
                    i += 1
                param_str = rtf_text[num_start:i]
                if i < n and rtf_text[i] == " ":
                    i += 1

                if word in _RTF_SKIP_DESTINATIONS:
                    ignorable = True
                elif word == "uc" and param_str and param_str.lstrip("-").isdigit():
                    uc_skip = max(0, int(param_str))
                elif word == "u" and param_str and param_str.lstrip("-").isdigit():
                    codepoint = int(param_str)
                    if codepoint < 0:
                        codepoint += 65536
                    if not ignorable:
                        try:
                            out.append(chr(codepoint))
                        except ValueError:
                            pass
                    # Skip replacement fallback characters after \uN
                    skipped = 0
                    while skipped < uc_skip and i < n and rtf_text[i] not in ("{", "}"):
                        if rtf_text[i] == "\\" and i + 3 < n and rtf_text[i + 1] == "'":
                            i += 4
                        else:
                            i += 1
                        skipped += 1
                elif not ignorable:
                    if word in ("par", "line", "row"):
                        out.append("\n")
                    elif word in ("tab", "cell"):
                        out.append("\t")
                    elif word == "emdash":
                        out.append("—")
                    elif word == "endash":
                        out.append("–")
                    elif word in ("lquote", "rquote"):
                        out.append("'")
                    elif word in ("ldblquote", "rdblquote"):
                        out.append('"')
                    elif word == "bullet":
                        out.append("• ")
                continue
            i += 1
            continue

        if not ignorable:
            out.append(ch)
        i += 1

    text = "".join(out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# Preserve legacy private name for any internal imports
_strip_rtf = strip_rtf


def _docx_to_styled_html(input_path: Path) -> str:
    """Convert DOCX to styled HTML preserving headings, colors, alignment, bold/italic, and tables."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(input_path))
    parts: list[str] = []

    align_map = {
        WD_ALIGN_PARAGRAPH.CENTER: "center",
        WD_ALIGN_PARAGRAPH.RIGHT: "right",
        WD_ALIGN_PARAGRAPH.JUSTIFY: "justify",
    }

    def _render_paragraph(p: Paragraph) -> str:
        style_name = (p.style.name or "").lower() if p.style else ""
        tag = "p"
        if style_name.startswith("heading 1") or style_name == "title":
            tag = "h1"
        elif style_name.startswith("heading 2"):
            tag = "h2"
        elif style_name.startswith("heading 3"):
            tag = "h3"
        elif style_name.startswith("heading 4"):
            tag = "h4"

        css_bits: list[str] = []
        if p.alignment in align_map:
            css_bits.append(f"text-align:{align_map[p.alignment]}")

        run_html: list[str] = []
        for run in p.runs:
            txt = html.escape(sanitize_xml_text(run.text or ""))
            if not txt:
                continue
            r_styles: list[str] = []
            if run.font and run.font.color and run.font.color.rgb:
                r_styles.append(f"color:#{run.font.color.rgb}")
            if run.font and run.font.size and run.font.size.pt:
                r_styles.append(f"font-size:{run.font.size.pt:.1f}pt")
            if run.bold:
                txt = f"<strong>{txt}</strong>"
            if run.italic:
                txt = f"<em>{txt}</em>"
            if run.underline:
                txt = f"<u>{txt}</u>"
            if r_styles:
                txt = f"<span style='{';'.join(r_styles)}'>{txt}</span>"
            run_html.append(txt)

        inner = "".join(run_html) or html.escape(sanitize_xml_text(p.text or "")) or "&nbsp;"
        style_attr = f" style='{';'.join(css_bits)}'" if css_bits else ""
        return f"<{tag}{style_attr}>{inner}</{tag}>"

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            parts.append(_render_paragraph(Paragraph(child, doc)))
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, doc)
            rows_html: list[str] = []
            for r_idx, row in enumerate(tbl.rows):
                cell_tag = "th" if r_idx == 0 and len(tbl.rows) > 1 else "td"
                cells = []
                for cell in row.cells:
                    c_inner = "<br>".join(
                        html.escape(sanitize_xml_text(p.text or "")) for p in cell.paragraphs if (p.text or "").strip()
                    ) or "&nbsp;"
                    cells.append(f"<{cell_tag}>{c_inner}</{cell_tag}>")
                rows_html.append(f"<tr>{''.join(cells)}</tr>")
            parts.append(f"<table>{''.join(rows_html)}</table>")

    return "\n".join(parts)


def _word_com_convert(input_path: Path, output_path: Path, file_format_code: int) -> bool:
    """Convert via installed Microsoft Word COM silently (17=PDF, 16=DOCX, 8=HTML, 2=TXT)."""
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
        doc.SaveAs2(str(output_path.resolve()), FileFormat=file_format_code)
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


def _libreoffice_convert(
    input_path: Path, target_ext: str, output_path: Path, cancel_event: threading.Event | None = None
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
                "--convert-to", target_ext,
                "--outdir", str(tmp_path),
                str(input_path),
            ],
            cancel_event=cancel_event,
            timeout=180,
        )
        expected = tmp_path / f"{input_path.stem}.{target_ext}"
        if rc == 0 and expected.exists():
            shutil.move(str(expected), str(output_path))
            return True
    return False


def _html_to_pdf_edge(html_path: Path, output_pdf: Path, cancel_event: threading.Event | None = None) -> bool:
    edge = find_ms_edge()
    if not edge:
        return False
    file_uri = html_path.resolve().as_uri()
    with tempfile.TemporaryDirectory(prefix="afd_edge_profile_") as prof:
        rc, _, _ = run_silent(
            [
                edge,
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                f"--user-data-dir={prof}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={str(output_pdf.resolve())}",
                file_uri,
            ],
            cancel_event=cancel_event,
            timeout=60,
        )
        return rc == 0 and output_pdf.exists() and output_pdf.stat().st_size > 0


def _epub_to_pdf_pymupdf(input_path: Path, output_pdf: Path) -> bool:
    """Convert EPUB directly to PDF using bundled PyMuPDF."""
    from src.engines.pdf_engine import _MUPDF_LOCK, _import_pymupdf

    mupdf = _import_pymupdf()
    if mupdf is None:
        return False
    try:
        with _MUPDF_LOCK:
            doc = mupdf.open(str(input_path))
            try:
                pdf_bytes = doc.convert_to_pdf()
                output_pdf.write_bytes(pdf_bytes)
                return output_pdf.exists() and output_pdf.stat().st_size > 0
            finally:
                doc.close()
    except Exception:
        return False


def _epub_to_plain_text(input_path: Path) -> str:
    from src.engines.pdf_engine import _MUPDF_LOCK, _import_pymupdf

    mupdf = _import_pymupdf()
    if mupdf is None:
        raise RuntimeError("EPUB extraction requires PyMuPDF.")
    chunks: list[str] = []
    with _MUPDF_LOCK:
        doc = mupdf.open(str(input_path))
        try:
            for page in doc:
                t = sanitize_xml_text(page.get_text("text") or "").strip()
                if t:
                    chunks.append(t)
        finally:
            doc.close()
    return "\n\n".join(chunks)


def _source_to_html_body(input_path: Path, cancel_event: threading.Event | None = None) -> str:
    ext = input_path.suffix.lower()
    if ext == ".pdf":
        from src.engines.pdf_engine import extract_pdf_plain_text
        plain = sanitize_xml_text(extract_pdf_plain_text(input_path, cancel_event))
        return f"<pre>{html.escape(plain)}</pre>"
    if ext == ".epub":
        plain = sanitize_xml_text(_epub_to_plain_text(input_path))
        return f"<pre>{html.escape(plain)}</pre>"
    if ext == ".docx":
        try:
            styled = _docx_to_styled_html(input_path)
            if styled.strip():
                return styled
        except Exception:
            pass
        import mammoth
        with open(input_path, "rb") as f:
            res = mammoth.convert_to_html(f)
        return res.value
    elif ext in (".md", ".markdown"):
        import markdown
        raw = input_path.read_text(encoding="utf-8", errors="replace")
        return markdown.markdown(raw, extensions=["tables", "fenced_code", "nl2br"])
    elif ext in (".html", ".htm"):
        return input_path.read_text(encoding="utf-8", errors="replace")
    elif ext == ".rtf":
        plain = strip_rtf(input_path.read_text(encoding="utf-8", errors="replace"))
        return f"<pre>{html.escape(plain)}</pre>"
    else:
        plain = input_path.read_text(encoding="utf-8", errors="replace")
        return f"<pre>{html.escape(plain)}</pre>"


def _source_to_plain_text(input_path: Path, cancel_event: threading.Event | None = None) -> str:
    ext = input_path.suffix.lower()
    if ext == ".pdf":
        from src.engines.pdf_engine import extract_pdf_plain_text
        return sanitize_xml_text(extract_pdf_plain_text(input_path, cancel_event))
    if ext == ".epub":
        return sanitize_xml_text(_epub_to_plain_text(input_path))
    if ext == ".docx":
        from docx import Document
        doc = Document(str(input_path))
        lines = [p.text for p in doc.paragraphs]
        for tbl in doc.tables:
            for row in tbl.rows:
                lines.append("\t".join(cell.text.strip() for cell in row.cells))
        return sanitize_xml_text("\n".join(lines).strip())
    elif ext in (".html", ".htm"):
        parser = _HTMLTextExtractor()
        parser.feed(input_path.read_text(encoding="utf-8", errors="replace"))
        return sanitize_xml_text(parser.get_text())
    elif ext == ".rtf":
        return sanitize_xml_text(strip_rtf(input_path.read_text(encoding="utf-8", errors="replace")))
    else:
        return sanitize_xml_text(input_path.read_text(encoding="utf-8", errors="replace"))


def process_document(
    input_path: Path,
    output_dir: Path,
    options: dict,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> ConversionResult:
    in_size = input_path.stat().st_size
    src_ext = input_path.suffix.lower()
    target_fmt = options.get("format", "pdf").lower()

    try:
        if cancel_event and cancel_event.is_set():
            raise CancelledError()

        if src_ext == ".pdf" and target_fmt == "docx":
            from src.engines.pdf_engine import process_pdf
            return process_pdf(input_path, output_dir, {"mode": "to_docx", "docx_engine": "auto"}, progress_cb, cancel_event)

        out_path = unique_output_path(output_dir, input_path.stem, "", f".{target_fmt}")

        if target_fmt == "pdf":
            if src_ext == ".pdf":
                shutil.copy2(input_path, out_path)
                if progress_cb:
                    progress_cb(100, "Done!")
                return ConversionResult(True, [out_path], "Saved PDF copy.", in_size, out_path.stat().st_size)

            if progress_cb:
                progress_cb(20, "Converting document to PDF...")

            engine_used = "Styled HTML + Edge PDF"
            if src_ext == ".epub" and _epub_to_pdf_pymupdf(input_path, out_path):
                engine_used = "PyMuPDF (EPUB)"
            elif src_ext in _WORD_COM_EXTS and _word_com_convert(input_path, out_path, 17):
                engine_used = "Microsoft Word"
            elif src_ext in _OFFICE_PDF_EXTS and _libreoffice_convert(input_path, "pdf", out_path, cancel_event):
                engine_used = "LibreOffice Headless"
            elif src_ext in (".doc", ".odt", ".xlsx", ".pptx"):
                return ConversionResult(
                    False,
                    message=f"Converting {src_ext.upper()} to PDF requires LibreOffice (click 'Engines -> Install Free LibreOffice' in the top bar).",
                )
            else:
                body = _source_to_html_body(input_path, cancel_event)
                if src_ext in (".html", ".htm") and "<html" in body.lower():
                    full_html = body
                else:
                    full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'>{CLEAN_HTML_CSS}</head><body>{body}</body></html>"

                with tempfile.TemporaryDirectory(prefix="afd_html_") as tmp:
                    html_file = Path(tmp) / "doc.html"
                    html_file.write_text(full_html, encoding="utf-8")
                    if progress_cb:
                        progress_cb(55, "Rendering clean PDF...")
                    if not _html_to_pdf_edge(html_file, out_path, cancel_event):
                        if not _libreoffice_convert(html_file, "pdf", out_path, cancel_event):
                            return ConversionResult(
                                False,
                                message="PDF export requires Microsoft Word, LibreOffice, or Microsoft Edge on this PC.",
                            )

            if progress_cb:
                progress_cb(100, f"Done ({engine_used})!")
            return ConversionResult(True, [out_path], f"Saved PDF via {engine_used}.", in_size, out_path.stat().st_size)

        elif target_fmt == "docx":
            if progress_cb:
                progress_cb(25, "Building Word document (.docx)...")
            if src_ext in (".doc", ".odt", ".rtf", ".html", ".htm") and _word_com_convert(input_path, out_path, 16):
                pass
            elif src_ext in (".doc", ".odt", ".rtf") and _libreoffice_convert(input_path, "docx", out_path, cancel_event):
                pass
            elif src_ext in (".doc", ".odt", ".xlsx", ".pptx"):
                return ConversionResult(
                    False,
                    message=f"Converting {src_ext.upper()} to DOCX requires LibreOffice (click 'Engines -> Install Free LibreOffice').",
                )
            else:
                from docx import Document
                plain = sanitize_xml_text(_source_to_plain_text(input_path, cancel_event))
                doc = Document()
                for raw_line in plain.splitlines():
                    line = sanitize_xml_text(raw_line)
                    if src_ext in (".md", ".markdown"):
                        if line.startswith("### "):
                            doc.add_heading(line[4:].strip(), level=3)
                            continue
                        elif line.startswith("## "):
                            doc.add_heading(line[3:].strip(), level=2)
                            continue
                        elif line.startswith("# "):
                            doc.add_heading(line[2:].strip(), level=1)
                            continue
                    doc.add_paragraph(line)
                doc.save(str(out_path))

        elif target_fmt == "html":
            if progress_cb:
                progress_cb(45, "Converting to HTML...")
            body = _source_to_html_body(input_path, cancel_event)
            full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'>{CLEAN_HTML_CSS}</head><body>{body}</body></html>"
            out_path.write_text(full_html, encoding="utf-8")

        elif target_fmt == "md":
            if progress_cb:
                progress_cb(45, "Converting to Markdown...")
            if src_ext == ".pdf":
                from src.engines.pdf_engine import extract_pdf_markdown
                out_path.write_text(extract_pdf_markdown(input_path, cancel_event), encoding="utf-8")
            elif src_ext == ".docx":
                import mammoth
                with open(input_path, "rb") as f:
                    res = mammoth.convert_to_markdown(f)
                out_path.write_text(sanitize_xml_text(res.value), encoding="utf-8")
            else:
                out_path.write_text(_source_to_plain_text(input_path, cancel_event), encoding="utf-8")

        elif target_fmt == "txt":
            if progress_cb:
                progress_cb(45, "Extracting plain text...")
            out_path.write_text(_source_to_plain_text(input_path, cancel_event), encoding="utf-8")

        else:
            return ConversionResult(False, message=f"Unsupported document target format: {target_fmt}")

        if progress_cb:
            progress_cb(100, "Done!")
        return ConversionResult(True, [out_path], "Document converted successfully.", in_size, out_path.stat().st_size)

    except CancelledError:
        return ConversionResult(False, message="Cancelled by user.")
    except Exception as exc:
        return ConversionResult(False, message=f"Document conversion error: {exc}")
