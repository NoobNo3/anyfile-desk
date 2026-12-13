from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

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

        # 8. Convert PDF -> DOCX (offline built-in fallback)
        res_docx = process_pdf(res_pdf.primary_output, self.tmp, {"mode": "to_docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        self.assertTrue(res_docx.primary_output.suffix == ".docx")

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
