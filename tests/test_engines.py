from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.config import (
    allowed_size_units_for_bytes,
    detect_category,
    sanitize_xml_text,
    smart_size_presets_for_bytes,
    unique_output_path,
)
from src.engines.doc_engine import process_document
from src.engines.image_engine import merge_images_to_pdf, process_image
from src.engines.pdf_engine import _is_extracted_text_corrupted, merge_pdfs, process_pdf
from src.utils.updater import is_newer_version, select_release_assets
from src.whats_new import build_whats_new_html


class TestAnyFileDeskEngines(unittest.TestCase):
    def setUp(self):
        self.tmp_obj = tempfile.TemporaryDirectory(prefix="afd_test_")
        self.tmp = Path(self.tmp_obj.name)

    def tearDown(self):
        self.tmp_obj.cleanup()

    def test_category_detection(self):
        self.assertEqual(detect_category("clip.mp4"), "video")
        self.assertEqual(detect_category("song.FLAC"), "audio")
        self.assertEqual(detect_category("photo.WebP"), "image")
        self.assertEqual(detect_category("notes.pdf"), "pdf")
        self.assertEqual(detect_category("report.docx"), "document")
        self.assertIsNone(detect_category("unknown.xyz"))

    def test_unique_output_path(self):
        first = unique_output_path(self.tmp, "sample", "_out", ".txt")
        first.write_text("hello", encoding="utf-8")
        second = unique_output_path(self.tmp, "sample", "_out", ".txt")
        self.assertNotEqual(first, second)
        self.assertTrue(second.name.endswith("_out_1.txt"))

    def test_sanitize_xml_text(self):
        dirty = "Hello\x00World\x07\x08\x1F\t\nLine2"
        clean = sanitize_xml_text(dirty)
        self.assertNotIn("\x00", clean)
        self.assertNotIn("\x07", clean)
        self.assertIn("HelloWorld", clean)
        self.assertIn("\t\nLine2", clean)

    def test_corrupted_subset_font_detection(self):
        self.assertTrue(_is_extracted_text_corrupted("Hello (cid:12) world"))
        self.assertTrue(_is_extracted_text_corrupted("abc\ufffd\ufffddef"))
        self.assertFalse(_is_extracted_text_corrupted("Normal clean English text 12345."))

    def test_dynamic_size_units_and_presets(self):
        # 440 KB -> KB only
        self.assertEqual(allowed_size_units_for_bytes(440 * 1024), ["KB"])
        presets_kb, (def_v, def_u) = smart_size_presets_for_bytes(440 * 1024, "pdf")
        self.assertEqual(def_u, "KB")
        self.assertLess(def_v, 440.0)
        self.assertTrue(all(u == "KB" for _, u in presets_kb))

        # 50 MB -> KB & MB
        self.assertEqual(allowed_size_units_for_bytes(50 * 1024 * 1024), ["KB", "MB"])

        # 2 GB -> KB, MB, GB
        self.assertEqual(allowed_size_units_for_bytes(2 * 1024 * 1024 * 1024), ["KB", "MB", "GB"])

        # No file -> all 3
        self.assertEqual(allowed_size_units_for_bytes(None), ["KB", "MB", "GB"])

    def test_updater_version_and_asset_selection(self):
        self.assertTrue(is_newer_version("1.1.1", "1.1.0"))
        self.assertTrue(is_newer_version("v2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("1.1.0", "1.1.0"))
        self.assertFalse(is_newer_version("1.0.9", "1.1.0"))

        assets = [
            {"name": "AnyFileDesk-Portable-v1.1.0-x64.zip", "browser_download_url": "https://example.com/portable.zip"},
            {"name": "AnyFileDesk-Installer-v1.1.0-x64.exe", "browser_download_url": "https://example.com/installer.exe"},
        ]
        inst, port = select_release_assets(assets)
        self.assertIsNotNone(inst)
        self.assertIsNotNone(port)
        self.assertEqual(inst["name"], "AnyFileDesk-Installer-v1.1.0-x64.exe")
        self.assertEqual(port["name"], "AnyFileDesk-Portable-v1.1.0-x64.zip")

        html = build_whats_new_html("1.1.0")
        self.assertIn("AnyFile Desk v1.1.0", html)

    def test_image_convert_compress_and_pdf(self):
        img_path = self.tmp / "sample.png"
        im = Image.new("RGBA", (1000, 800), (40, 120, 220, 200))
        im.save(img_path, format="PNG")

        res_jpg = process_image(img_path, self.tmp, {"mode": "convert", "format": "jpg", "quality": 85})
        self.assertTrue(res_jpg.success, res_jpg.message)
        self.assertTrue(res_jpg.primary_output.exists())

        res_kb = process_image(img_path, self.tmp, {"mode": "compress_size", "target_kb": 25, "format": "jpg"})
        self.assertTrue(res_kb.success, res_kb.message)
        self.assertLessEqual(res_kb.primary_output.stat().st_size, 25 * 1024)

        res_ico = process_image(img_path, self.tmp, {"mode": "convert", "format": "ico"})
        self.assertTrue(res_ico.success, res_ico.message)

        res_pdf = merge_images_to_pdf([img_path, res_jpg.primary_output], self.tmp)
        self.assertTrue(res_pdf.success, res_pdf.message)
        self.assertTrue(res_pdf.primary_output.suffix == ".pdf")

        res_comp = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "compress", "preset": "balanced"})
        self.assertTrue(res_comp.success, res_comp.message)
        self.assertTrue(res_comp.primary_output.exists())

        res_comp_kb = process_pdf(
            res_pdf.primary_output,
            self.tmp,
            {"mode": "compress", "preset": "target_size", "target_size_val": 100.0, "target_size_unit": "KB"},
        )
        self.assertTrue(res_comp_kb.success, res_comp_kb.message)
        self.assertTrue(res_comp_kb.primary_output.exists())

        res_imgs = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "to_images", "image_format": "png", "dpi": 100})
        self.assertTrue(res_imgs.success, res_imgs.message)
        self.assertEqual(len(res_imgs.output_paths), 2)

        res_merge = merge_pdfs([res_pdf.primary_output, res_comp.primary_output], self.tmp)
        self.assertTrue(res_merge.success, res_merge.message)

        # PDF tab -> DOCX (scanned/image PDF)
        res_docx = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "to_docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        self.assertTrue(res_docx.primary_output.suffix == ".docx")
        self.assertGreater(res_docx.primary_output.stat().st_size, 0)
        from docx import Document
        word_doc = Document(str(res_docx.primary_output))
        self.assertEqual(len(word_doc.inline_shapes), 2)

        # Document tab -> DOCX with a PDF input (must NOT crash with NULL byte XML error!)
        res_doc_tab_pdf = process_document(res_pdf.primary_output, self.tmp, {"format": "docx"})
        self.assertTrue(res_doc_tab_pdf.success, res_doc_tab_pdf.message)
        self.assertTrue(res_doc_tab_pdf.primary_output.exists())
        word_doc2 = Document(str(res_doc_tab_pdf.primary_output))
        self.assertEqual(len(word_doc2.inline_shapes), 2)

    def test_pdf_to_docx_with_selectable_text(self):
        from docx import Document
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        pdf_path = self.tmp / "text_sample.pdf"
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font_dict = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_dict})}
        )
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 14 Tf 72 720 Td (Hello AnyFile Desk PDF to DOCX test!) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        with open(pdf_path, "wb") as f:
            writer.write(f)

        res = process_pdf(pdf_path, self.tmp, {"mode": "to_docx"})
        self.assertTrue(res.success, res.message)
        self.assertTrue(res.primary_output.exists())
        self.assertGreater(res.primary_output.stat().st_size, 0)
        doc = Document(str(res.primary_output))
        combined = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Hello AnyFile Desk PDF to DOCX test!", combined)

    def test_reveal_in_folder_windows_spaces_and_fallback(self):
        from src.utils import subprocess_helper

        spaced_dir = self.tmp / "My Videos Output"
        spaced_dir.mkdir(parents=True, exist_ok=True)
        vid_file = spaced_dir / "my clip_under10mb.mp4"
        vid_file.write_bytes(b"fake_mp4")

        with patch.object(subprocess_helper.sys, "platform", "win32"), \
             patch.object(subprocess_helper.subprocess, "Popen") as mock_popen:
            ok = subprocess_helper.reveal_in_folder(vid_file)
            self.assertTrue(ok)
            mock_popen.assert_called_once()
            cmd_arg = mock_popen.call_args[0][0]
            self.assertIn("explorer.exe /select,", cmd_arg)
            self.assertIn(str(vid_file), cmd_arg)

        with patch.object(subprocess_helper.sys, "platform", "win32"), \
             patch.object(subprocess_helper.subprocess, "Popen", side_effect=OSError("boom")), \
             patch.object(subprocess_helper.os, "startfile", create=True) as mock_startfile:
            ok = subprocess_helper.reveal_in_folder(vid_file)
            self.assertTrue(ok)
            mock_startfile.assert_called_once()

    def test_theme_checkbox_tick_icon(self):
        from src.ui.theme import DARK_STYLESHEET, _CHECKMARK_URL

        self.assertTrue(_CHECKMARK_URL)
        icon_path = Path(_CHECKMARK_URL)
        self.assertTrue(icon_path.exists())
        with Image.open(icon_path) as tick_img:
            self.assertEqual(tick_img.size, (16, 16))
            self.assertEqual(tick_img.mode, "RGBA")
        self.assertIn("QCheckBox::indicator:checked", DARK_STYLESHEET)
        self.assertIn(_CHECKMARK_URL, DARK_STYLESHEET)

    def test_document_conversions_with_control_chars(self):
        md_path = self.tmp / "guide.md"
        md_path.write_text("# AnyFile Desk\n\nHello **world**!\x00\x07\n\n- Fast\n- Offline\n", encoding="utf-8")

        res_html = process_document(md_path, self.tmp, {"format": "html"})
        self.assertTrue(res_html.success, res_html.message)
        self.assertIn("<h1>AnyFile Desk</h1>", res_html.primary_output.read_text(encoding="utf-8"))

        res_docx = process_document(md_path, self.tmp, {"format": "docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        self.assertTrue(res_docx.primary_output.exists())

        res_txt = process_document(res_docx.primary_output, self.tmp, {"format": "txt"})
        self.assertTrue(res_txt.success, res_txt.message)
        self.assertIn("AnyFile Desk", res_txt.primary_output.read_text(encoding="utf-8"))



    def test_ffmpeg_probe_output_parsing(self):
        from src.engines.video_engine import parse_ffmpeg_probe_output

        sample_stderr = (
            "Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':\n"
            "  Duration: 00:03:50.27, start: 0.000000, bitrate: 361 kb/s\n"
            "  Stream #0:0[0x1](und): Video: h264 (High), yuv420p(progressive), 1920x1080 [SAR 1:1 DAR 16:9], 30 fps\n"
            "  Stream #0:1[0x2](und): Audio: aac, 48000 Hz, stereo, fltp, 128 kb/s\n"
        )
        info = parse_ffmpeg_probe_output(sample_stderr)
        self.assertAlmostEqual(info["duration"], 230.27, places=2)
        self.assertEqual(info["width"], 1920)
        self.assertEqual(info["height"], 1080)

    def test_docx_preserves_editable_text_validator(self):
        from docx import Document
        from src.engines.pdf_engine import _docx_preserves_editable_text

        blank_docx = self.tmp / "blank.docx"
        Document().save(str(blank_docx))
        self.assertFalse(_docx_preserves_editable_text(blank_docx, source_text_chars=200, expected_pages=1))

        good_docx = self.tmp / "good.docx"
        d = Document()
        d.add_paragraph("Test Report: AST (SGOT) 20.1 U/L and ALT (SGPT) 28.1 U/L within reference interval.")
        d.save(str(good_docx))
        self.assertTrue(_docx_preserves_editable_text(good_docx, source_text_chars=80, expected_pages=1))

    def test_pdf_to_editable_docx_with_table_text_and_logo(self):
        """Ensure digital PDFs with tables + logos convert to REAL editable Word tables & text, NOT flat images."""
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import letter
            from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
            from reportlab.lib.styles import getSampleStyleSheet
        except ImportError:
            self.skipTest("reportlab not installed in test environment")

        from docx import Document

        logo_path = self.tmp / "logo.png"
        Image.new("RGB", (120, 40), (30, 90, 180)).save(logo_path, format="PNG")

        pdf_path = self.tmp / "lab_report.pdf"
        styles = getSampleStyleSheet()
        story = [
            RLImage(str(logo_path), width=90, height=30),
            Spacer(1, 8),
            Paragraph("<b>Test Report</b>", styles["Title"]),
            Paragraph("Patient Summary: Routine Biochemistry Panel", styles["Normal"]),
            Spacer(1, 8),
            Table(
                [
                    ["Test Name", "Results", "Units", "Bio. Ref. Interval"],
                    ["AST (SGOT)", "20.1", "U/L", "<35"],
                    ["ALT (SGPT)", "28.1", "U/L", "<35"],
                    ["Bilirubin Total", "0.69", "mg/dL", "0.30 - 1.20"],
                ],
                style=TableStyle([
                    ("GRID", (0, 0), (-1, -1), 0.75, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ]),
            ),
            Spacer(1, 12),
            Paragraph("If test results are alarming, please consult your doctor immediately.", styles["Normal"]),
        ]
        SimpleDocTemplate(str(pdf_path), pagesize=letter).build(story)

        # Test via PDF tab AND via Document tab
        for label, res in (
            ("pdf_tab", process_pdf(pdf_path, self.tmp, {"mode": "to_docx"})),
            ("doc_tab", process_document(pdf_path, self.tmp, {"format": "docx"})),
        ):
            self.assertTrue(res.success, f"{label}: {res.message}")
            doc = Document(str(res.primary_output))

            # Must contain REAL editable tables & REAL editable paragraph text!
            self.assertGreaterEqual(len(doc.tables), 1, f"{label}: expected editable Word table")
            table_text = " ".join(
                cell.text for tbl in doc.tables for row in tbl.rows for cell in row.cells
            )
            para_text = "\n".join(p.text for p in doc.paragraphs)

            self.assertIn("AST (SGOT)", table_text)
            self.assertIn("20.1", table_text)
            self.assertIn("Bilirubin Total", table_text)
            self.assertIn("Test Report", para_text)
            self.assertIn("alarming", para_text)
            # Table values should NOT be duplicated in plain paragraphs
            self.assertNotIn("Bilirubin Total", para_text)



    def test_release_notes_itemized_generation(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("release_notes", Path("scripts/release_notes.py"))
        rn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rn)

        # 1. Curated src/whats_new.py entries produce grouped, individual bullets (never a lumped summary)
        assets_dir = self.tmp / "rel_assets"
        assets_dir.mkdir()
        (assets_dir / "AnyFileDesk-Installer-v1.1.2-x64.exe").write_bytes(b"exe" * 500)
        (assets_dir / "AnyFileDesk-Portable-v1.1.2-x64.zip").write_bytes(b"zip" * 500)
        out_md = self.tmp / "release_notes.md"

        rn.generate_release_notes(
            prev_tag="",
            new_tag="v1.1.2",
            assets_dir=assets_dir,
            output_path=out_md,
            whats_new_path=Path("src/whats_new.py"),
        )
        md = out_md.read_text(encoding="utf-8")
        self.assertIn("### 🐛 Bug Fixes", md)
        self.assertIn("### 🎨 UI & UX Improvements", md)
        self.assertIn("### ⚡ Size & Performance", md)
        self.assertIn("True Editable PDF to Word (.docx) Conversion", md)
        self.assertIn("Moved What's New Beside Check for Updates in About", md)
        self.assertIn("Removed Redundant Select Components Screen From Installer", md)
        self.assertNotIn("Bug Hunter upgrade", md)

        # 2. Multi-bullet commit body expansion works when whats_new.py wasn't touched
        bullets = rn.parse_commit_body_bullets(
            "- [bug] Fixed crash on empty PDF: Now returns a clear message.\n"
            "- [ui] Added keyboard shortcut — Press Ctrl+O to add files quickly.\n"
        )
        self.assertEqual(len(bullets), 2)
        self.assertEqual(bullets[0][0], "bug")
        self.assertEqual(bullets[1][0], "ui")


if __name__ == "__main__":
    unittest.main()
