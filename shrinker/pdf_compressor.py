"""Smart PDF compression combining structural optimization and adaptive rasterization."""

from io import BytesIO
from pathlib import Path
from typing import List, Optional, Tuple

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter

from shrinker.base import FileCompressor, keep_original_copy, write_best_bytes
from shrinker.formatters import build_output_path
from shrinker.image_compressor import encode_pil_image
from shrinker.models import (
    CompressionOptions,
    CompressionPreset,
    CompressionResult,
    CompressionStatus,
    FileCategory,
    PdfOutputFormat,
)
from shrinker.presets import get_profile

PDF_POINTS_PER_INCH = 72.0
TARGET_RASTER_TIERS: Tuple[Tuple[int, int], ...] = (
    (150, 75),
    (120, 65),
    (100, 55),
    (85, 45),
    (72, 38),
    (60, 30),
    (50, 25),
)


class PdfCompressor(FileCompressor):
    @property
    def category(self) -> FileCategory:
        return FileCategory.PDF

    def compress(self, source_path: Path, options: CompressionOptions) -> CompressionResult:
        if options.pdf_output_format != PdfOutputFormat.ORIGINAL:
            return _convert_pdf_to_images(source_path, options)

        output_path = build_output_path(
            source_path=source_path,
            output_directory=options.output_directory,
            suffix=options.suffix,
        )
        original_size = source_path.stat().st_size
        if _should_keep_original(original_size, options):
            return keep_original_copy(
                source_path=source_path,
                output_path=output_path,
                category=self.category,
                detail=_describe_skipped_pdf(options),
            )

        best_bytes, method_label = _select_best_pdf_bytes(source_path, options)
        return write_best_bytes(
            source_path=source_path,
            output_path=output_path,
            candidate_bytes=best_bytes,
            category=self.category,
            detail=method_label,
        )


def _convert_pdf_to_images(
    source_path: Path,
    options: CompressionOptions,
) -> CompressionResult:
    profile = get_profile(options.preset)
    rendered_pages = _render_pdf_pages(source_path, profile.pdf_raster_dpi)
    if not rendered_pages:
        raise ValueError("PDF tidak memiliki halaman untuk dikonversi.")

    target_extension = f".{options.pdf_output_format.value}"
    output_paths = _write_converted_pages(source_path, rendered_pages, target_extension, options)
    total_output_bytes = sum(path.stat().st_size for path in output_paths)
    format_label = options.pdf_output_format.value.upper()

    return CompressionResult(
        source_path=source_path,
        output_path=output_paths[0],
        category=FileCategory.PDF,
        original_bytes=source_path.stat().st_size,
        compressed_bytes=total_output_bytes,
        status=CompressionStatus.SUCCESS,
        detail=f"Konversi PDF → {format_label} ({len(output_paths)} halaman)",
    )


def _write_converted_pages(
    source_path: Path,
    rendered_pages: List[Image.Image],
    target_extension: str,
    options: CompressionOptions,
) -> List[Path]:
    is_single_page = len(rendered_pages) == 1
    output_paths: List[Path] = []

    for page_index, page_image in enumerate(rendered_pages, start=1):
        suffix = "" if is_single_page else f"_hal{page_index}"
        page_path = build_output_path(
            source_path=source_path,
            output_directory=options.output_directory,
            suffix=suffix,
            extension_override=target_extension,
        )
        encoded = encode_pil_image(
            image=page_image,
            extension=target_extension,
            preset=options.preset,
            target_size_bytes=options.target_size_bytes,
        )
        page_path.write_bytes(encoded)
        output_paths.append(page_path)

    return output_paths


def _render_pdf_pages(source_path: Path, dpi: int) -> List[Image.Image]:
    document = pdfium.PdfDocument(source_path.read_bytes())
    try:
        return _render_all_pages(document, dpi)
    finally:
        document.close()


def _select_best_pdf_bytes(
    source_path: Path,
    options: CompressionOptions,
) -> Tuple[bytes, str]:
    profile = get_profile(options.preset)
    structural_bytes = _compress_structural_pdf(source_path, profile.pdf_image_quality)

    if options.target_size_bytes is not None:
        return _fit_pdf_to_target(source_path, structural_bytes, options.target_size_bytes)

    if options.preset == CompressionPreset.LIGHT:
        return structural_bytes, "Optimasi struktur PDF"

    raster_bytes = _rasterize_pdf(
        source_path=source_path,
        dpi=profile.pdf_raster_dpi,
        jpeg_quality=profile.pdf_raster_quality,
    )
    if len(raster_bytes) < len(structural_bytes):
        return raster_bytes, f"Kompresi halaman ({profile.pdf_raster_dpi} DPI)"
    return structural_bytes, "Optimasi struktur PDF"


def _fit_pdf_to_target(
    source_path: Path,
    structural_bytes: bytes,
    target_bytes: int,
) -> Tuple[bytes, str]:
    if len(structural_bytes) <= target_bytes:
        return structural_bytes, "Optimasi PDF (mencapai target)"

    best_bytes = structural_bytes
    for dpi, quality in TARGET_RASTER_TIERS:
        candidate = _rasterize_pdf(source_path, dpi=dpi, jpeg_quality=quality)
        if len(candidate) < len(best_bytes):
            best_bytes = candidate
        if len(candidate) <= target_bytes:
            return candidate, f"Mencapai target ({dpi} DPI)"

    return best_bytes, "Ukuran terkecil yang memungkinkan"


def _compress_structural_pdf(source_path: Path, image_quality: int) -> bytes:
    reader = PdfReader(str(source_path))
    writer = PdfWriter()

    for page in reader.pages:
        writer.add_page(page)

    _optimize_writer_pages(writer, image_quality)
    writer.compress_identical_objects()

    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _optimize_writer_pages(writer: PdfWriter, image_quality: int) -> None:
    for page in writer.pages:
        _recompress_page_images(page, image_quality)
        _compress_page_streams(page)


def _recompress_page_images(page, image_quality: int) -> None:
    for embedded_image in page.images:
        _try_replace_embedded_image(embedded_image, image_quality)


def _try_replace_embedded_image(embedded_image, image_quality: int) -> None:
    try:
        pil_image = embedded_image.image
        if pil_image is None:
            return
        embedded_image.replace(pil_image, quality=image_quality)
    except Exception:
        return


def _compress_page_streams(page) -> None:
    try:
        page.compress_content_streams()
    except Exception:
        return


def _rasterize_pdf(source_path: Path, dpi: int, jpeg_quality: int) -> bytes:
    rendered_pages = _render_pdf_pages(source_path, dpi)
    if not rendered_pages:
        return source_path.read_bytes()
    return _assemble_pdf_from_images(rendered_pages, dpi, jpeg_quality)


def _render_all_pages(document: pdfium.PdfDocument, dpi: int) -> List[Image.Image]:
    scale = dpi / PDF_POINTS_PER_INCH
    pages: List[Image.Image] = []

    for index in range(len(document)):
        page = document[index]
        bitmap = page.render(scale=scale)
        pages.append(bitmap.to_pil().convert("RGB"))
        page.close()

    return pages


def _assemble_pdf_from_images(
    images: List[Image.Image],
    dpi: int,
    jpeg_quality: int,
) -> bytes:
    buffer = BytesIO()
    first_page, remaining_pages = images[0], images[1:]
    first_page.save(
        buffer,
        format="PDF",
        resolution=float(dpi),
        quality=jpeg_quality,
        optimize=True,
        save_all=True,
        append_images=remaining_pages,
    )
    return buffer.getvalue()


def _should_keep_original(original_size: int, options: CompressionOptions) -> bool:
    if options.target_size_bytes is not None:
        return original_size <= options.target_size_bytes
    return options.preset == CompressionPreset.ORIGINAL


def _describe_skipped_pdf(options: CompressionOptions) -> str:
    if options.target_size_bytes is not None:
        return "Sudah di bawah target ukuran"
    return "Format tetap PDF (tanpa kompresi)"
