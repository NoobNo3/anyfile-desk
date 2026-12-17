from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import types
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
from src.engines.audio_engine import build_audio_stream_args
from src.engines.doc_engine import _docx_to_styled_html, process_document, strip_rtf
from src.engines.image_engine import merge_images_to_pdf, process_image
from src.engines.pdf_engine import (
    PASSWORD_REQUIRED_PREFIX,
    _docx_preserves_editable_text,
    _is_extracted_text_corrupted,
    merge_pdfs,
    parse_page_range,
    process_pdf,
)
from src.engines.video_engine import build_video_filter, parse_ffmpeg_probe_output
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
        self.assertEqual(detect_category("voice.opus"), "audio")
        self.assertEqual(detect_category("photo.WebP"), "image")
        self.assertEqual(detect_category("iphone.HEIC"), "image")
        self.assertEqual(detect_category("banner.avif"), "image")
        self.assertEqual(detect_category("notes.pdf"), "pdf")
        self.assertEqual(detect_category("report.docx"), "document")
        self.assertEqual(detect_category("sheet.xlsx"), "document")
        self.assertEqual(detect_category("slides.pptx"), "document")
        self.assertEqual(detect_category("book.epub"), "document")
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
        self.assertEqual(allowed_size_units_for_bytes(440 * 1024), ["KB"])
        presets_kb, (def_v, def_u) = smart_size_presets_for_bytes(440 * 1024, "pdf")
        self.assertEqual(def_u, "KB")
        self.assertLess(def_v, 440.0)
        self.assertTrue(all(u == "KB" for _, u in presets_kb))

        self.assertEqual(allowed_size_units_for_bytes(50 * 1024 * 1024), ["KB", "MB"])
        self.assertEqual(allowed_size_units_for_bytes(2 * 1024 * 1024 * 1024), ["KB", "MB", "GB"])
        self.assertEqual(allowed_size_units_for_bytes(None), ["KB", "MB", "GB"])

    def test_updater_version_and_asset_selection(self):
        self.assertTrue(is_newer_version("1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("v2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("1.2.0", "1.2.0"))
        self.assertFalse(is_newer_version("1.1.9", "1.2.0"))

        assets = [
            {"name": "AnyFileDesk-Portable-v1.2.0-x64.zip", "browser_download_url": "https://example.com/portable.zip"},
            {"name": "AnyFileDesk-Installer-v1.2.0-x64.exe", "browser_download_url": "https://example.com/installer.exe"},
        ]
        inst, port = select_release_assets(assets)
        self.assertIsNotNone(inst)
        self.assertIsNotNone(port)
        self.assertEqual(inst["name"], "AnyFileDesk-Installer-v1.2.0-x64.exe")
        self.assertEqual(port["name"], "AnyFileDesk-Portable-v1.2.0-x64.zip")

        html = build_whats_new_html("1.2.0")
        self.assertIn("AnyFile Desk v1.2.0", html)
        self.assertIn("AnyFile Desk v1.2.0", html)

    def test_ffmpeg_probe_and_hdr_and_audio_stream_args(self):
        hdr_stderr = (
            "Input #0, mov,mp4, from 'iphone_hdr.mov':\n"
            "  Duration: 00:01:15.50, start: 0.000000, bitrate: 15000 kb/s\n"
            "  Stream #0:0: Video: hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67), 3840x2160, 60 fps\n"
            "  Stream #0:1: Audio: aac, 48000 Hz, stereo, fltp, 192 kb/s\n"
        )
        info = parse_ffmpeg_probe_output(hdr_stderr)
        self.assertAlmostEqual(info["duration"], 75.50, places=2)
        self.assertEqual(info["width"], 3840)
        self.assertEqual(info["height"], 2160)
        self.assertTrue(info["has_audio"])
        self.assertTrue(info["is_hdr"])
        self.assertFalse(info["has_attached_pic"])

        vf_hdr = build_video_filter("scale=trunc(iw/2)*2:trunc(ih/2)*2", is_hdr=True)
        self.assertIn("tonemap=tonemap=hable", vf_hdr)
        vf_sdr = build_video_filter("scale=trunc(iw/2)*2:trunc(ih/2)*2", is_hdr=False)
        self.assertNotIn("tonemap", vf_sdr)

        # MP3 with attached cover art
        mp3_stderr = (
            "  Duration: 00:03:20.00\n"
            "  Stream #0:0: Audio: mp3, 44100 Hz, stereo\n"
            "  Stream #0:1: Video: mjpeg, yuvj444p, 600x600 (attached pic)\n"
        )
        mp3_info = parse_ffmpeg_probe_output(mp3_stderr)
        self.assertTrue(mp3_info["has_attached_pic"])
        self.assertTrue(mp3_info["has_audio"])

        # Cover art preserved ONLY on MP3/M4A/FLAC when attached_pic exists
        self.assertIn("attached_pic", build_audio_stream_args("mp3", True))
        self.assertIn("attached_pic", build_audio_stream_args("m4a", True))
        self.assertIn("attached_pic", build_audio_stream_args("flac", True))
        self.assertEqual(build_audio_stream_args("wav", True), ["-vn", "-map_metadata", "0"])
        self.assertEqual(build_audio_stream_args("opus", True), ["-vn", "-map_metadata", "0"])
        self.assertEqual(build_audio_stream_args("mp3", False), ["-vn", "-map_metadata", "0"])

    def test_image_icc_animation_ico_and_png_edge_cases(self):
        # 1. Standard RGBA -> JPG / KB target / ICO / PDF
        img_path = self.tmp / "sample.png"
        im = Image.new("RGBA", (800, 600), (40, 120, 220, 200))
        im.save(img_path, format="PNG")

        res_jpg = process_image(img_path, self.tmp, {"mode": "convert", "format": "jpg", "quality": 85})
        self.assertTrue(res_jpg.success, res_jpg.message)

        res_kb = process_image(img_path, self.tmp, {"mode": "compress_size", "target_kb": 25, "format": "jpg"})
        self.assertTrue(res_kb.success, res_kb.message)
        self.assertLessEqual(res_kb.primary_output.stat().st_size, 25 * 1024)

        # 2. Tiny 10x10 image -> ICO (Pillow 13 safety: must not fail on sizes > 10x10)
        tiny_path = self.tmp / "tiny.png"
        Image.new("RGBA", (10, 10), (255, 0, 0, 255)).save(tiny_path, format="PNG")
        res_tiny_ico = process_image(tiny_path, self.tmp, {"mode": "convert", "format": "ico"})
        self.assertTrue(res_tiny_ico.success, res_tiny_ico.message)

        # 3. Animated GIF -> Animated WebP must preserve multiple frames!
        gif_path = self.tmp / "anim.gif"
        f1 = Image.new("RGBA", (64, 64), (255, 0, 0, 255))
        f2 = Image.new("RGBA", (64, 64), (0, 255, 0, 255))
        f3 = Image.new("RGBA", (64, 64), (0, 0, 255, 255))
        f1.save(gif_path, format="GIF", save_all=True, append_images=[f2, f3], duration=100, loop=0)

        res_anim_webp = process_image(gif_path, self.tmp, {"mode": "convert", "format": "webp", "quality": 80})
        self.assertTrue(res_anim_webp.success, res_anim_webp.message)
        with Image.open(res_anim_webp.primary_output) as out_anim:
            self.assertGreater(getattr(out_anim, "n_frames", 1), 1)

        # 4. ICC profile retention check
        icc_src = self.tmp / "with_icc.jpg"
        fake_icc = b"FAKE_DISPLAY_P3_ICC_PROFILE_BYTES"
        Image.new("RGB", (64, 64), (200, 80, 40)).save(icc_src, format="JPEG", icc_profile=fake_icc)
        res_icc = process_image(icc_src, self.tmp, {"mode": "convert", "format": "jpg", "quality": 90})
        self.assertTrue(res_icc.success, res_icc.message)
        with Image.open(res_icc.primary_output) as out_icc:
            self.assertEqual(out_icc.info.get("icc_profile"), fake_icc)

    def test_pdf_pipeline_compress_split_rotate_merge_and_pdf2docx(self):
        from docx import Document
        from pypdf import PdfReader, PdfWriter

        # Create a 3-page PDF from images
        imgs = []
        for idx, col in enumerate(((200, 60, 60), (60, 200, 60), (60, 60, 200))):
            p = self.tmp / f"p{idx}.png"
            Image.new("RGB", (400, 300), col).save(p, format="PNG")
            imgs.append(p)

        res_pdf = merge_images_to_pdf(imgs, self.tmp)
        self.assertTrue(res_pdf.success, res_pdf.message)
        pdf3 = res_pdf.primary_output

        # Compress (balanced + KB target)
        res_comp = process_pdf(pdf3, self.tmp, {"mode": "compress", "preset": "balanced"})
        self.assertTrue(res_comp.success, res_comp.message)

        res_comp_kb = process_pdf(
            pdf3,
            self.tmp,
            {"mode": "compress", "preset": "target_size", "target_size_val": 120.0, "target_size_unit": "KB"},
        )
        self.assertTrue(res_comp_kb.success, res_comp_kb.message)

        # Split / Extract page range "1, 3"
        self.assertEqual(parse_page_range("1-2, 3", 3), [0, 1, 2])
        with self.assertRaises(ValueError):
            parse_page_range("1-9", 3)

        res_split = process_pdf(pdf3, self.tmp, {"mode": "split", "page_range": "1, 3"})
        self.assertTrue(res_split.success, res_split.message)
        self.assertEqual(len(PdfReader(str(res_split.primary_output)).pages), 2)

        # Rotate pages 90 degrees
        res_rot = process_pdf(pdf3, self.tmp, {"mode": "rotate", "rotate_angle": 90, "page_range": "1"})
        self.assertTrue(res_rot.success, res_rot.message)
        rot_reader = PdfReader(str(res_rot.primary_output))
        self.assertEqual(int(rot_reader.pages[0].get("/Rotate") or 0) % 360, 90)
        self.assertEqual(int(rot_reader.pages[1].get("/Rotate") or 0) % 360, 0)

        # Render to images
        res_imgs = process_pdf(pdf3, self.tmp, {"mode": "to_images", "image_format": "png", "dpi": 100})
        self.assertTrue(res_imgs.success, res_imgs.message)
        self.assertEqual(len(res_imgs.output_paths), 3)

        # Merge PDFs
        res_merge = merge_pdfs([pdf3, res_split.primary_output], self.tmp)
        self.assertTrue(res_merge.success, res_merge.message)
        self.assertEqual(len(PdfReader(str(res_merge.primary_output)).pages), 5)

        # Scanned PDF -> Visual DOCX copy
        res_docx = process_pdf(pdf3, self.tmp, {"mode": "to_docx", "docx_engine": "auto"})
        self.assertTrue(res_docx.success, res_docx.message)
        word_doc = Document(str(res_docx.primary_output))
        self.assertEqual(len(word_doc.inline_shapes), 3)

        # Password-protected PDF detection
        locked_pdf = self.tmp / "locked.pdf"
        w = PdfWriter()
        w.add_blank_page(width=400, height=400)
        w.encrypt(user_password="secret", owner_password="owner")
        with open(locked_pdf, "wb") as f:
            w.write(f)
        res_locked = process_pdf(locked_pdf, self.tmp, {"mode": "split", "page_range": "1"})
        self.assertFalse(res_locked.success)
        self.assertIn(PASSWORD_REQUIRED_PREFIX, res_locked.message)

    def test_pdf_to_docx_routes_through_pdf2docx_without_multiprocessing(self):
        from docx import Document
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        pdf_path = self.tmp / "digital_text.pdf"
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        font_dict = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_dict})
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 14 Tf 72 720 Td (Hello AnyFile Desk pdf2docx integration test!) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        with open(pdf_path, "wb") as f:
            writer.write(f)

        # Mock pdf2docx module to verify exact call contract (multi_processing=False!)
        calls = []

        class _FakeConverter:
            def __init__(self, pdf_file):
                self.pdf_file = pdf_file

            def convert(self, docx_filename, start=0, end=None, multi_processing=True):
                calls.append({"pdf": self.pdf_file, "docx": docx_filename, "mp": multi_processing})
                d = Document()
                d.add_paragraph("Hello AnyFile Desk pdf2docx integration test!")
                d.save(docx_filename)

            def close(self):
                pass

        fake_mod = types.ModuleType("pdf2docx")
        fake_mod.Converter = _FakeConverter

        with patch.dict(sys.modules, {"pdf2docx": fake_mod}):
            res = process_pdf(pdf_path, self.tmp, {"mode": "to_docx", "docx_engine": "auto"})
            self.assertTrue(res.success, res.message)
            self.assertIn("pdf2docx", res.message)
            self.assertEqual(len(calls), 1)
            self.assertFalse(calls[0]["mp"], "pdf2docx MUST run with multi_processing=False inside PyInstaller!")

    def test_rtf_parser_and_styled_docx_html(self):
        from docx import Document
        from docx.shared import RGBColor

        # Real RTF with font table, color table, hex escape \'e9 (é), and Unicode \u8364? (€)
        sample_rtf = (
            r"{\rtf1\ansi\deff0"
            r"{\fonttbl{\f0 Calibri;}{\f1 Arial;}}"
            r"{\colortbl;\red0\green0\blue0;}"
            r"{\*\generator Msftedit 5.41;}"
            r"Caf\'e9 Price: \u8364?25\par Second line\tab tabbed}"
        )
        plain = strip_rtf(sample_rtf)
        self.assertNotIn("Calibri", plain)
        self.assertNotIn("Msftedit", plain)
        self.assertIn("Café", plain)
        self.assertIn("€25", plain)
        self.assertIn("Second line\ttabbed", plain)

        # Styled DOCX -> HTML preserves headings, bold, color, and tables
        docx_path = self.tmp / "styled.docx"
        d = Document()
        d.add_heading("Quarterly Summary", level=1)
        p = d.add_paragraph()
        r = p.add_run("Important Metric")
        r.bold = True
        r.font.color.rgb = RGBColor(0x1D, 0x4E, 0xD8)
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).text = "Item"
        t.cell(0, 1).text = "Value"
        t.cell(1, 0).text = "Revenue"
        t.cell(1, 1).text = "42"
        d.save(str(docx_path))

        styled_html = _docx_to_styled_html(docx_path)
        self.assertIn("<h1>Quarterly Summary</h1>", styled_html)
        self.assertIn("<strong>Important Metric</strong>", styled_html)
        self.assertIn("#1D4ED8", styled_html)
        self.assertIn("<table>", styled_html)
        self.assertIn("<th>Item</th>", styled_html)

        # Document tab Markdown -> HTML / DOCX / TXT with control chars
        md_path = self.tmp / "guide.md"
        md_path.write_text("# AnyFile Desk\n\nHello **world**!\x00\x07\n", encoding="utf-8")
        res_docx = process_document(md_path, self.tmp, {"format": "docx"})
        self.assertTrue(res_docx.success, res_docx.message)
        res_txt = process_document(res_docx.primary_output, self.tmp, {"format": "txt"})
        self.assertTrue(res_txt.success, res_txt.message)
        self.assertIn("AnyFile Desk", res_txt.primary_output.read_text(encoding="utf-8"))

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

    def test_theme_checkbox_tick_icon(self):
        from src.ui.theme import DARK_STYLESHEET, _CHECKMARK_URL

        self.assertTrue(_CHECKMARK_URL)
        icon_path = Path(_CHECKMARK_URL)
        self.assertTrue(icon_path.exists())
        self.assertIn("QCheckBox::indicator:checked", DARK_STYLESHEET)

    def test_release_notes_itemized_generation(self):
        spec = importlib.util.spec_from_file_location("release_notes", Path("scripts/release_notes.py"))
        rn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rn)

        assets_dir = self.tmp / "rel_assets"
        assets_dir.mkdir()
        (assets_dir / "AnyFileDesk-Installer-v1.2.0-x64.exe").write_bytes(b"exe" * 500)
        (assets_dir / "AnyFileDesk-Portable-v1.2.0-x64.zip").write_bytes(b"zip" * 500)
        out_md = self.tmp / "release_notes.md"

        rn.generate_release_notes(
            prev_tag="",
            new_tag="v1.2.0",
            assets_dir=assets_dir,
            output_path=out_md,
            whats_new_path=Path("src/whats_new.py"),
        )
        md = out_md.read_text(encoding="utf-8")
        self.assertIn("### 🐛 Bug Fixes", md)
        self.assertIn("### ⚡ Size & Performance", md)
        self.assertIn("HTTP 403", md)
        self.assertIn("opencv_videoio_ffmpeg", md)
        self.assertIn("AnyFileDesk-Installer-v1.2.0-x64.exe", md)



    def test_merge_pdfs_no_deadlock_when_pymupdf_active(self):
        """Regression test: merge_pdfs + _prepare_unlocked_pdf must NEVER deadlock with PyMuPDF active."""
        import threading
        from pypdf import PdfWriter
        from src.engines import pdf_engine

        p1 = self.tmp / "a.pdf"
        p2 = self.tmp / "b.pdf"
        for p in (p1, p2):
            w = PdfWriter()
            w.add_blank_page(width=300, height=300)
            with open(p, "wb") as fh:
                w.write(fh)

        class _FakeDoc:
            def __init__(self, path=None):
                self.path = path
                self.needs_pass = False
                self.pages = 1 if path else 0

            def insert_pdf(self, other):
                self.pages += other.pages

            def save(self, out_path, **kwargs):
                w = PdfWriter()
                for _ in range(max(1, self.pages)):
                    w.add_blank_page(width=300, height=300)
                with open(out_path, "wb") as fh:
                    w.write(fh)

            def close(self):
                pass

        fake_mupdf = types.SimpleNamespace(open=lambda path=None: _FakeDoc(path))
        result_box = []

        def _worker():
            with patch.object(pdf_engine, "_import_pymupdf", return_value=fake_mupdf), \
                 patch.object(pdf_engine, "find_qpdf", return_value=None):
                result_box.append(merge_pdfs([p1, p2], self.tmp))

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        t.join(timeout=5.0)
        self.assertFalse(t.is_alive(), "DEADLOCK detected in merge_pdfs with PyMuPDF active!")
        self.assertEqual(len(result_box), 1)
        self.assertTrue(result_box[0].success, result_box[0].message)



    def test_updater_redirect_bypasses_github_api_rate_limit(self):
        import urllib.error
        from src.utils import updater

        # Simulate GitHub /releases/latest returning a 302 redirect to /releases/tag/v1.2.5
        class _FakeHeaders(dict):
            def get(self, key, default=None):
                return super().get(key, default)

        def _fake_open(self, req, timeout=12.0):
            raise urllib.error.HTTPError(
                req.full_url,
                302,
                "Found",
                _FakeHeaders({"Location": "https://github.com/NoobNo3/anyfile-desk/releases/tag/v1.2.5"}),
                None,
            )

        with patch.object(updater.urllib.request.OpenerDirector, "open", _fake_open), \
             patch.object(updater, "_probe_remote_file_size", return_value=95_000_000), \
             patch.object(updater, "_fetch_latest_release_via_api", side_effect=AssertionError("Should NOT hit API!")):
            info = updater.fetch_latest_release()
            self.assertEqual(info.tag_name, "v1.2.5")
            self.assertEqual(info.version, "1.2.5")
            self.assertEqual(info.installer_name, "AnyFileDesk-Installer-v1.2.5-x64.exe")
            self.assertEqual(info.installer_size, 95_000_000)
            self.assertIn("/releases/download/v1.2.5/AnyFileDesk-Installer-v1.2.5-x64.exe", info.installer_url)


if __name__ == "__main__":
    unittest.main()
