"""Unit tests for PDF merge/split, preview, error messages, logging, parallel batch, and packaging."""

import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter
from pypdf.errors import FileNotDecryptedError

from installer.generate_version_info import parse_windows_version_tuple, render_version_info
from shrinker.error_messages import format_friendly_error
from shrinker.logging_config import configure_logging, shutdown_logging
from shrinker.models import CompressionOptions, CompressionPreset
from shrinker.pdf_merger import merge_files_to_pdf, split_pdf_pages
from shrinker.preview import build_preview_asset
from shrinker.ui.bridge import CelerisApi
from shrinker.ui.serializers import sanitize_output_suffix
from shrinker.version import APP_VERSION


def _create_sample_pdf(path: Path, page_count: int = 1) -> Path:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=300, height=400)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


class PdfMergeAndSplitTest(unittest.TestCase):
    def test_merge_files_to_pdf_combines_images_and_pdfs_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            first_img = root / "hal1.png"
            second_pdf = _create_sample_pdf(root / "hal2.pdf", page_count=2)
            Image.new("RGB", (240, 320), (40, 120, 200)).save(first_img, format="PNG")

            result = merge_files_to_pdf(
                [first_img, second_pdf],
                CompressionOptions(preset=CompressionPreset.BALANCED, output_directory=root),
            )

            self.assertTrue(result.output_path.is_file())
            self.assertEqual(result.source_count, 2)
            self.assertEqual(result.page_count, 3)
            self.assertEqual(len(PdfReader(str(result.output_path)).pages), 3)

    def test_merge_files_to_pdf_rejects_fewer_than_two_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            only_one = _create_sample_pdf(Path(tmp_dir) / "single.pdf")
            with self.assertRaises(ValueError):
                merge_files_to_pdf([only_one], CompressionOptions())

    def test_split_pdf_pages_creates_one_pdf_per_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            source = _create_sample_pdf(root / "dokumen.pdf", page_count=3)

            result = split_pdf_pages(source, output_directory=root)

            self.assertEqual(result.page_count, 3)
            self.assertEqual(len(result.output_paths), 3)
            for output_file in result.output_paths:
                self.assertTrue(output_file.is_file())
                self.assertEqual(len(PdfReader(str(output_file)).pages), 1)

    def test_split_pdf_pages_rejects_single_page_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = _create_sample_pdf(Path(tmp_dir) / "one.pdf", page_count=1)
            with self.assertRaises(ValueError):
                split_pdf_pages(source)


class ErrorMessagesLoggingAndPreviewTest(unittest.TestCase):
    def test_format_friendly_error_translates_common_exceptions(self) -> None:
        self.assertIn("password", format_friendly_error(FileNotDecryptedError("File has not been decrypted")).lower())
        self.assertIn("dibuka", format_friendly_error(PermissionError("access denied")).lower())
        self.assertIn("rusak", format_friendly_error(zipfile.BadZipFile("bad")).lower())
        self.assertIn("gambar", format_friendly_error(UnidentifiedImageError("bad")).lower())

    def test_configure_logging_creates_log_file_in_target_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                log_path = configure_logging(Path(tmp_dir))
                self.assertIsNotNone(log_path)
                assert log_path is not None
                self.assertTrue(log_path.is_file())
            finally:
                shutdown_logging()

    def test_build_preview_asset_supports_image_and_pdf_and_ignores_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            img_path = root / "sample.jpg"
            pdf_path = root / "sample.pdf"
            txt_path = root / "note.txt"
            Image.new("RGB", (320, 200), (10, 90, 180)).save(img_path, format="JPEG")
            Image.new("RGB", (240, 300), (255, 255, 255)).save(pdf_path, format="PDF", resolution=96.0)
            txt_path.write_text("hello", encoding="utf-8")

            img_preview = build_preview_asset(img_path)
            pdf_preview = build_preview_asset(pdf_path)
            txt_preview = build_preview_asset(txt_path)

            self.assertIsNotNone(img_preview)
            assert img_preview is not None
            self.assertTrue(img_preview.data_url.startswith("data:image/jpeg;base64,"))
            self.assertEqual((img_preview.width, img_preview.height), (320, 200))
            self.assertIsNotNone(pdf_preview)
            self.assertIsNone(txt_preview)

    def test_sanitize_output_suffix_strips_illegal_windows_chars(self) -> None:
        self.assertEqual(sanitize_output_suffix(" _cpns:2026* "), "_cpns2026")
        self.assertEqual(sanitize_output_suffix("   "), "_kecil")


class BridgeExtendedFeaturesTest(unittest.TestCase):
    def test_subfolder_scan_mode_controls_recursive_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            nested = root / "sub"
            nested.mkdir()
            (root / "a.txt").write_text("a", encoding="utf-8")
            (nested / "b.txt").write_text("b", encoding="utf-8")

            api_top = CelerisApi()
            api_top.set_folder_scan_mode("top_level")
            top_result = api_top.add_paths([str(root)])
            self.assertEqual(len(top_result["added"]), 1)

            api_rec = CelerisApi()
            api_rec.set_folder_scan_mode("recursive")
            rec_result = api_rec.add_paths([str(root)])
            self.assertEqual(len(rec_result["added"]), 2)

    def test_move_file_up_and_down_reorders_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            first = root / "1.txt"
            second = root / "2.txt"
            first.write_text("1", encoding="utf-8")
            second.write_text("2", encoding="utf-8")

            api = CelerisApi(initial_files=[first, second])
            moved = api.move_file_up(str(second))
            self.assertTrue(moved["moved"])
            self.assertEqual(Path(moved["order"][0]).name, "2.txt")

            moved_back = api.move_file_down(str(second))
            self.assertTrue(moved_back["moved"])
            self.assertEqual(Path(moved_back["order"][0]).name, "1.txt")

    def test_parallel_batch_merge_split_and_preview_via_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            img_a = root / "a.png"
            img_b = root / "b.png"
            Image.new("RGB", (200, 160), (20, 80, 160)).save(img_a, format="PNG")
            Image.new("RGB", (200, 160), (180, 60, 40)).save(img_b, format="PNG")

            events: Dict[str, Dict[str, Any]] = {}
            batch_done = threading.Event()
            merge_done = threading.Event()
            split_done = threading.Event()

            def capture(name: str, payload: Dict[str, Any]) -> None:
                events[name] = payload
                if name == "batch_done":
                    batch_done.set()
                elif name == "merge_done":
                    merge_done.set()
                elif name == "split_done":
                    split_done.set()

            api = CelerisApi(initial_files=[img_a, img_b])
            api.bind_window_hooks(
                emit=capture,
                pick_files=lambda: [],
                pick_folder=lambda: None,
                pick_output=lambda: None,
            )

            self.assertTrue(api.start_compression({"preset": "balanced", "suffix": "_ok"})["started"])
            self.assertTrue(batch_done.wait(timeout=10))
            self.assertEqual(events["batch_done"]["processedCount"], 2)

            preview = api.get_file_preview(str(img_a), str(root / "a_ok.png"))
            self.assertTrue(preview["ok"])
            self.assertIsNotNone(preview["original"])
            self.assertIsNotNone(preview["compressed"])

            self.assertTrue(api.merge_to_pdf({"preset": "balanced"})["started"])
            self.assertTrue(merge_done.wait(timeout=10))
            self.assertTrue(events["merge_done"]["ok"])
            merged_pdf = events["merge_done"]["outputPath"]

            self.assertTrue(api.split_pdf(merged_pdf, {})["started"])
            self.assertTrue(split_done.wait(timeout=10))
            self.assertTrue(events["split_done"]["ok"])
            self.assertEqual(events["split_done"]["pageCount"], 2)


class PackagingAndOfficeSafetyTest(unittest.TestCase):
    def test_version_info_generator_embeds_current_app_version(self) -> None:
        self.assertEqual(parse_windows_version_tuple("2.4.0"), (2, 4, 0, 0))
        rendered = render_version_info(APP_VERSION)
        self.assertIn(f"'{APP_VERSION}'", rendered)
        self.assertIn("OriginalFilename", rendered)

    def test_installer_and_build_scripts_enable_context_menu_and_disable_upx(self) -> None:
        root = Path(__file__).resolve().parent.parent
        iss_text = (root / "installer" / "celeris.iss").read_text(encoding="utf-8")
        ps1_text = (root / "build_installer.ps1").read_text(encoding="utf-8")
        yml_text = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

        self.assertIn(r"Software\Classes\*\shell\{#AppName}", iss_text)
        self.assertIn(r"Software\Classes\Directory\shell\{#AppName}", iss_text)
        self.assertIn("--noupx", ps1_text)
        self.assertIn("--version-file", ps1_text)
        self.assertIn("--noupx", yml_text)
        self.assertIn("--version-file", yml_text)


if __name__ == "__main__":
    unittest.main()
