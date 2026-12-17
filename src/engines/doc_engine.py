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
    font-family: "Segoe UI", Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.55;
    color: #111827;
    max-width: 820px;
    margin: 0 auto;
  }
  h1, h2, h3, h4 { color: #0f172a; margin-top: 1.2em; }
  pre, code {
    font-family: Consolas, "Courier New", monospace;
    background: #f3f4f6;
    border-radius: 4px;
  }
  pre { padding: 12px; overflow-x: auto; white-space: pre-wrap; }
  code { padding: 2px 4px; }
  table { border-collapse: collapse; width: 100%; margin: 12px 0; }
  th, td { border: 1px solid #d1d5db; padding: 6px 10px; text-align: left; }
  th { background: #f9fafb; }
  img { max-width: 100%; height: auto; }
</style>
"""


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


def _strip_rtf(rtf_text: str) -> str:
    text = re.sub(r"\{\\[^{}]*\}", "", rtf_text)
    text = re.sub(r"\\par[d]?", "\n", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("{", "").replace("}", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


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
        rc, _, _ = run_silent(
            [
                soffice, "--headless", "--norestore", "--nofirststartwizard",
                "--convert-to", target_ext,
                "--outdir", tmp,
                str(input_path),
            ],
            cancel_event=cancel_event,
        )
        expected = Path(tmp) / f"{input_path.stem}.{target_ext}"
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


def _source_to_html_body(input_path: Path, cancel_event: threading.Event | None = None) -> str:
    ext = input_path.suffix.lower()
    if ext == ".pdf":
        from src.engines.pdf_engine import extract_pdf_plain_text
        plain = sanitize_xml_text(extract_pdf_plain_text(input_path, cancel_event))
        return f"<pre>{html.escape(plain)}</pre>"
    if ext == ".docx":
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
        plain = _strip_rtf(input_path.read_text(encoding="utf-8", errors="replace"))
        return f"<pre>{html.escape(plain)}</pre>"
    else:
        plain = input_path.read_text(encoding="utf-8", errors="replace")
        return f"<pre>{html.escape(plain)}</pre>"


def _source_to_plain_text(input_path: Path, cancel_event: threading.Event | None = None) -> str:
    ext = input_path.suffix.lower()
    if ext == ".pdf":
        from src.engines.pdf_engine import extract_pdf_plain_text
        return sanitize_xml_text(extract_pdf_plain_text(input_path, cancel_event))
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
        return sanitize_xml_text(_strip_rtf(input_path.read_text(encoding="utf-8", errors="replace")))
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

        # Unify PDF -> DOCX across both Document tab and PDF tab (fixes XML null-byte crash)
        if src_ext == ".pdf" and target_fmt == "docx":
            from src.engines.pdf_engine import process_pdf
            return process_pdf(input_path, output_dir, {"mode": "to_docx"}, progress_cb, cancel_event)

        out_path = unique_output_path(output_dir, input_path.stem, "", f".{target_fmt}")

        if target_fmt == "pdf":
            if src_ext == ".pdf":
                shutil.copy2(input_path, out_path)
                if progress_cb:
                    progress_cb(100, "Done!")
                return ConversionResult(True, [out_path], "Saved PDF copy.", in_size, out_path.stat().st_size)

            if progress_cb:
                progress_cb(20, "Converting document to PDF...")

            engine_used = "Built-in HTML + Edge"
            if src_ext in (".docx", ".rtf") and _word_com_convert(input_path, out_path, 17):
                engine_used = "Microsoft Word"
            elif src_ext in (".docx", ".rtf") and _libreoffice_convert(input_path, "pdf", out_path, cancel_event):
                engine_used = "LibreOffice"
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
                                message="PDF export requires Microsoft Word, Microsoft Edge, or LibreOffice on this PC.",
                            )

            if progress_cb:
                progress_cb(100, f"Done ({engine_used})!")
            return ConversionResult(True, [out_path], f"Saved PDF via {engine_used}.", in_size, out_path.stat().st_size)

        elif target_fmt == "docx":
            if progress_cb:
                progress_cb(25, "Building Word document (.docx)...")
            if src_ext in (".rtf", ".html", ".htm") and _word_com_convert(input_path, out_path, 16):
                pass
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
            if src_ext == ".docx":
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
