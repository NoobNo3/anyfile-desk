from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.config import detect_category, unique_output_path
from src.engines.doc_engine import process_document
from src.engines.image_engine import merge_images_to_pdf, process_image
from src.engines.pdf_engine import merge_pdfs, process_pdf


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

    def test_image_convert_compress_and_pdf(self):
        # Create a 1000x800 RGBA PNG test image
        img_path = self.tmp / "sample.png"
        im = Image.new("RGBA", (1000, 800), (40, 120, 220, 200))
        im.save(img_path, format="PNG")

        # 1. Convert RGBA PNG -> JPG (must flatten alpha without error)
        res_jpg = process_image(img_path, self.tmp, {"mode": "convert", "format": "jpg", "quality": 85})
        self.assertTrue(res_jpg.success, res_jpg.message)
        self.assertTrue(res_jpg.primary_output.exists())

        # 2. Compress to target 25 KB
        res_kb = process_image(img_path, self.tmp, {"mode": "compress_size", "target_kb": 25, "format": "jpg"})
        self.assertTrue(res_kb.success, res_kb.message)
        self.assertLessEqual(res_kb.primary_output.stat().st_size, 25 * 1024)

        # 2b. Compress to strict 10 KB target cap
        res_10kb = process_image(img_path, self.tmp, {"mode": "compress_size", "target_size_val": 10, "target_size_unit": "KB", "format": "jpg"})
        self.assertTrue(res_10kb.success, res_10kb.message)
        self.assertLessEqual(res_10kb.primary_output.stat().st_size, 10 * 1024)

        # 3. Convert to ICO
        res_ico = process_image(img_path, self.tmp, {"mode": "convert", "format": "ico"})
        self.assertTrue(res_ico.success, res_ico.message)

        # 4. Merge images -> single PDF
        res_pdf = merge_images_to_pdf([img_path, res_jpg.primary_output], self.tmp)
        self.assertTrue(res_pdf.success, res_pdf.message)
        self.assertTrue(res_pdf.primary_output.suffix == ".pdf")

        # 5. Compress generated PDF
        res_comp = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "compress", "preset": "balanced"})
        self.assertTrue(res_comp.success, res_comp.message)
        self.assertTrue(res_comp.primary_output.exists())

        # 6. Render PDF -> PNG images
        res_imgs = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "to_images", "image_format": "png", "dpi": 100})
        self.assertTrue(res_imgs.success, res_imgs.message)
        self.assertEqual(len(res_imgs.output_paths), 2)

        # 7. Merge two PDFs
        res_merge = merge_pdfs([res_pdf.primary_output, res_comp.primary_output], self.tmp)
        self.assertTrue(res_merge.success, res_merge.message)

        # 8. Convert scanned/image PDF -> DOCX (offline built-in fallback)
        res_docx = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "to_docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        self.assertTrue(res_docx.primary_output.suffix == ".docx")
        self.assertGreater(res_docx.primary_output.stat().st_size, 0)
        from docx import Document
        word_doc = Document(str(res_docx.primary_output))
        self.assertEqual(len(word_doc.inline_shapes), 2)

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

    def test_document_conversions(self):
        md_path = self.tmp / "guide.md"
        md_path.write_text("# AnyFile Desk\n\nHello **world**!\n\n- Fast\n- Offline\n", encoding="utf-8")

        res_html = process_document(md_path, self.tmp, {"format": "html"})
        self.assertTrue(res_html.success, res_html.message)
        self.assertIn("<h1>AnyFile Desk</h1>", res_html.primary_output.read_text(encoding="utf-8"))

        res_docx = process_document(md_path, self.tmp, {"format": "docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        self.assertTrue(res_docx.primary_output.exists())

        res_txt = process_document(res_docx.primary_output, self.tmp, {"format": "txt"})
        self.assertTrue(res_txt.success, res_txt.message)
        self.assertIn("AnyFile Desk", res_txt.primary_output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
