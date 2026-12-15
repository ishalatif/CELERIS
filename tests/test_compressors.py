"""Unit tests for image, PDF, Office, archive compressors and batch engine."""

import random
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from shrinker.archive_compressor import ArchiveCompressor
from shrinker.engine import CompressionEngine
from shrinker.image_compressor import ImageCompressor
from shrinker.models import (
    ArchiveFormat,
    CompressionOptions,
    CompressionPreset,
    CompressionStatus,
    FileCategory,
)
from shrinker.office_compressor import OfficeCompressor
from shrinker.pdf_compressor import PdfCompressor


def _create_noisy_image(width: int, height: int, mode: str = "RGB") -> Image.Image:
    rng = random.Random(42)
    channels = 4 if mode == "RGBA" else 3
    pixel_bytes = bytes(rng.getrandbits(8) for _ in range(width * height * channels))
    image = Image.frombytes(mode, (width, height), pixel_bytes)
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, width - 20, height - 20], outline=(255, 255, 255), width=4)
    return image


class CompressorsTest(unittest.TestCase):
    def test_image_compressor_reduces_jpeg_below_target_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "foto.jpg"
            _create_noisy_image(1200, 900).save(source, format="JPEG", quality=98)
            target_bytes = 80 * 1024

            result = ImageCompressor().compress(
                source,
                CompressionOptions(target_size_bytes=target_bytes),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertIsNotNone(result.output_path)
            self.assertLessEqual(result.compressed_bytes, target_bytes)

    def test_image_compressor_preserves_png_and_shrinks_with_balanced_preset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "scan.png"
            _create_noisy_image(700, 500, mode="RGBA").save(source, format="PNG")

            result = ImageCompressor().compress(
                source,
                CompressionOptions(preset=CompressionPreset.BALANCED),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertLess(result.compressed_bytes, result.original_bytes)
            with Image.open(result.output_path) as verified:
                self.assertEqual(verified.format, "PNG")

    def test_pdf_compressor_shrinks_pdf_below_target_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "berkas.pdf"
            page_one = _create_noisy_image(1000, 1400)
            page_two = _create_noisy_image(1000, 1400)
            page_one.save(
                source,
                format="PDF",
                resolution=150.0,
                quality=95,
                save_all=True,
                append_images=[page_two],
            )
            target_bytes = 250 * 1024

            result = PdfCompressor().compress(
                source,
                CompressionOptions(target_size_bytes=target_bytes),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertLessEqual(result.compressed_bytes, target_bytes)

    def test_office_compressor_shrinks_embedded_media_in_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "laporan.docx"
            image_buffer = BytesIO()
            _create_noisy_image(1200, 800).save(image_buffer, format="PNG")

            with zipfile.ZipFile(source, mode="w", compression=zipfile.ZIP_STORED) as docx:
                docx.writestr("[Content_Types].xml", "<Types/>")
                docx.writestr("word/document.xml", "<w:document/>")
                docx.writestr("word/media/image1.png", image_buffer.getvalue())

            result = OfficeCompressor().compress(
                source,
                CompressionOptions(preset=CompressionPreset.BALANCED),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertLess(result.compressed_bytes, result.original_bytes)
            with zipfile.ZipFile(result.output_path, mode="r") as verified:
                self.assertIn("word/media/image1.png", verified.namelist())

    def test_archive_compressor_supports_zip_and_zstd_for_general_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "catatan.txt"
            source.write_text("Berkas penting untuk arsip.\n" * 4000, encoding="utf-8")

            zip_result = ArchiveCompressor().compress(
                source,
                CompressionOptions(archive_format=ArchiveFormat.ZIP),
            )
            zstd_result = ArchiveCompressor().compress(
                source,
                CompressionOptions(archive_format=ArchiveFormat.ZSTD),
            )

            self.assertEqual(zip_result.status, CompressionStatus.SUCCESS)
            self.assertTrue(str(zip_result.output_path).endswith(".txt.zip"))
            self.assertLess(zip_result.compressed_bytes, zip_result.original_bytes)

            self.assertEqual(zstd_result.status, CompressionStatus.SUCCESS)
            self.assertTrue(str(zstd_result.output_path).endswith(".txt.zst"))
            self.assertLess(zstd_result.compressed_bytes, zstd_result.original_bytes)


class CompressionEngineTest(unittest.TestCase):
    def test_engine_classifies_all_supported_categories(self) -> None:
        engine = CompressionEngine()
        self.assertEqual(engine.classify_file(Path("a.jpg")), FileCategory.IMAGE)
        self.assertEqual(engine.classify_file(Path("b.pdf")), FileCategory.PDF)
        self.assertEqual(engine.classify_file(Path("c.docx")), FileCategory.OFFICE)
        self.assertEqual(engine.classify_file(Path("d.csv")), FileCategory.GENERAL)

    def test_engine_handles_missing_file_without_raising(self) -> None:
        engine = CompressionEngine()
        result = engine.compress_file(Path("tidak_ada_sama_sekali.pdf"), CompressionOptions())
        self.assertEqual(result.status, CompressionStatus.FAILED)
        self.assertIn("tidak ditemukan", result.detail.lower())

    def test_engine_batch_respects_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            files = [Path(tmp_dir) / f"f{i}.txt" for i in range(3)]
            for path in files:
                path.write_text("hello " * 1000, encoding="utf-8")

            processed = 0

            def on_progress(_idx: int, _total: int, _res) -> None:
                nonlocal processed
                processed += 1

            engine = CompressionEngine()
            results = engine.compress_batch(
                files,
                CompressionOptions(),
                on_progress=on_progress,
                is_cancelled=lambda: processed >= 1,
            )

            self.assertEqual(len(results), 1)


if __name__ == "__main__":
    unittest.main()
