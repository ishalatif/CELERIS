"""Unit tests for image, PDF, Office, archive compressors and batch engine."""

import random
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw
from pypdf import PdfReader

from shrinker.archive_compressor import ArchiveCompressor
from shrinker.engine import CompressionEngine
from shrinker.image_compressor import ImageCompressor
from shrinker.models import (
    ArchiveFormat,
    CompressionOptions,
    CompressionPreset,
    CompressionStatus,
    FileCategory,
    ImageOutputFormat,
    PdfOutputFormat,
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

    def test_image_compressor_converts_rgba_png_to_jpg_and_webp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "transparan.png"
            _create_noisy_image(400, 300, mode="RGBA").save(source, format="PNG")

            jpg_result = ImageCompressor().compress(
                source,
                CompressionOptions(image_output_format=ImageOutputFormat.JPG),
            )
            webp_result = ImageCompressor().compress(
                source,
                CompressionOptions(image_output_format=ImageOutputFormat.WEBP),
            )

            self.assertEqual(jpg_result.status, CompressionStatus.SUCCESS)
            self.assertEqual(jpg_result.output_path, Path(tmp_dir) / "transparan.jpg")
            with Image.open(jpg_result.output_path) as verified_jpg:
                self.assertEqual(verified_jpg.format, "JPEG")

            self.assertEqual(webp_result.status, CompressionStatus.SUCCESS)
            self.assertEqual(webp_result.output_path, Path(tmp_dir) / "transparan.webp")
            with Image.open(webp_result.output_path) as verified_webp:
                self.assertEqual(verified_webp.format, "WEBP")

    def test_image_compressor_converts_jpg_to_png_even_when_output_is_larger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "foto.jpg"
            _create_noisy_image(300, 200).save(source, format="JPEG", quality=60)

            result = ImageCompressor().compress(
                source,
                CompressionOptions(
                    preset=CompressionPreset.ORIGINAL,
                    image_output_format=ImageOutputFormat.PNG,
                ),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertEqual(result.output_path, Path(tmp_dir) / "foto.png")
            with Image.open(result.output_path) as verified:
                self.assertEqual(verified.format, "PNG")

    def test_image_compressor_converts_image_to_pdf_within_target_size(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / "ktp.png"
            _create_noisy_image(1000, 700).save(source, format="PNG")
            target_bytes = 120 * 1024

            result = ImageCompressor().compress(
                source,
                CompressionOptions(
                    image_output_format=ImageOutputFormat.PDF,
                    target_size_bytes=target_bytes,
                ),
            )

            self.assertEqual(result.status, CompressionStatus.SUCCESS)
            self.assertEqual(result.output_path, Path(tmp_dir) / "ktp.pdf")
            self.assertLessEqual(result.compressed_bytes, target_bytes)
            reader = PdfReader(str(result.output_path))
            self.assertEqual(len(reader.pages), 1)

    def test_image_compressor_converts_to_extra_formats_and_keeps_original_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            wide_source = Path(tmp_dir) / "banner.png"
            _create_noisy_image(2600, 120, mode="RGBA").save(wide_source, format="PNG")

            jpg_result = ImageCompressor().compress(
                wide_source,
                CompressionOptions(
                    preset=CompressionPreset.ORIGINAL,
                    image_output_format=ImageOutputFormat.JPG,
                ),
            )
            with Image.open(jpg_result.output_path) as verified_jpg:
                self.assertEqual(verified_jpg.size, (2600, 120))

            sample_source = Path(tmp_dir) / "ikon.png"
            _create_noisy_image(160, 120, mode="RGBA").save(sample_source, format="PNG")
            extra_targets = [
                (ImageOutputFormat.AVIF, "AVIF"),
                (ImageOutputFormat.BMP, "BMP"),
                (ImageOutputFormat.TIFF, "TIFF"),
                (ImageOutputFormat.GIF, "GIF"),
                (ImageOutputFormat.ICO, "ICO"),
            ]
            for target_fmt, expected_pil_format in extra_targets:
                res = ImageCompressor().compress(
                    sample_source,
                    CompressionOptions(
                        preset=CompressionPreset.ORIGINAL,
                        image_output_format=target_fmt,
                    ),
                )
                self.assertEqual(res.status, CompressionStatus.SUCCESS)
                with Image.open(res.output_path) as verified:
                    self.assertEqual(verified.format, expected_pil_format)

    def test_pdf_compressor_converts_single_and_multipage_pdf_to_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            single_pdf = root / "sertifikat.pdf"
            _create_noisy_image(400, 500).save(single_pdf, format="PDF", resolution=100.0)

            single_res = PdfCompressor().compress(
                single_pdf,
                CompressionOptions(pdf_output_format=PdfOutputFormat.PNG),
            )
            self.assertEqual(single_res.status, CompressionStatus.SUCCESS)
            self.assertEqual(single_res.output_path, root / "sertifikat.png")
            with Image.open(single_res.output_path) as verified:
                self.assertEqual(verified.format, "PNG")

            multi_pdf = root / "dokumen.pdf"
            page_one = _create_noisy_image(400, 500)
            page_two = _create_noisy_image(400, 500)
            page_one.save(
                multi_pdf,
                format="PDF",
                resolution=100.0,
                save_all=True,
                append_images=[page_two],
            )

            multi_res = PdfCompressor().compress(
                multi_pdf,
                CompressionOptions(pdf_output_format=PdfOutputFormat.JPG),
            )
            self.assertEqual(multi_res.status, CompressionStatus.SUCCESS)
            self.assertEqual(multi_res.output_path, root / "dokumen_hal1.jpg")
            self.assertTrue((root / "dokumen_hal2.jpg").is_file())
            self.assertIn("2 halaman", multi_res.detail)


class CompressionEngineTest(unittest.TestCase):
    def test_engine_classifies_all_supported_categories(self) -> None:
        engine = CompressionEngine()
        self.assertEqual(engine.classify_file(Path("a.jpg")), FileCategory.IMAGE)
        self.assertEqual(engine.classify_file(Path("anim.gif")), FileCategory.IMAGE)
        self.assertEqual(engine.classify_file(Path("logo.ico")), FileCategory.IMAGE)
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
