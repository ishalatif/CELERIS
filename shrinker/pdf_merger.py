"""PDF merge (images + PDFs into one PDF) and page split operations."""

import logging
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import List, Optional, Sequence

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from shrinker.error_messages import format_friendly_error
from shrinker.formatters import build_output_path
from shrinker.models import CompressionOptions, CompressionPreset, PdfOutputFormat
from shrinker.pdf_compressor import PdfCompressor
from shrinker.presets import IMAGE_EXTENSIONS, PDF_EXTENSIONS

LOGGER = logging.getLogger("shrinker.pdf_merger")

MERGEABLE_EXTENSIONS = frozenset(IMAGE_EXTENSIONS | PDF_EXTENSIONS)
DEFAULT_MERGED_FILENAME = "Celeris_Gabungan.pdf"
PDF_RENDER_RESOLUTION = 150.0


@dataclass(frozen=True)
class MergePdfResult:
    output_path: Path
    source_count: int
    page_count: int
    total_input_bytes: int
    output_bytes: int
    detail: str


@dataclass(frozen=True)
class SplitPdfResult:
    source_path: Path
    output_paths: List[Path]
    page_count: int
    detail: str


def is_mergeable_to_pdf(file_path: Path) -> bool:
    return file_path.suffix.lower() in MERGEABLE_EXTENSIONS


def merge_files_to_pdf(
    file_paths: Sequence[Path],
    options: CompressionOptions,
    output_name: str = DEFAULT_MERGED_FILENAME,
) -> MergePdfResult:
    """Combines images and PDFs in order into a single PDF, applying compression options."""
    valid_paths = [path for path in file_paths if path.is_file() and is_mergeable_to_pdf(path)]
    if len(valid_paths) < 2:
        raise ValueError("Tambahkan minimal 2 file Gambar atau PDF untuk digabungkan.")

    total_input_bytes = sum(path.stat().st_size for path in valid_paths)
    target_dir = options.output_directory if options.output_directory is not None else valid_paths[0].parent
    target_dir.mkdir(parents=True, exist_ok=True)
    raw_output_path = _resolve_unique_pdf_path(target_dir, output_name)

    try:
        page_count = _write_combined_pdf(valid_paths, raw_output_path)
        final_path, detail = _apply_optional_pdf_compression(raw_output_path, options, page_count)
        return MergePdfResult(
            output_path=final_path,
            source_count=len(valid_paths),
            page_count=page_count,
            total_input_bytes=total_input_bytes,
            output_bytes=final_path.stat().st_size,
            detail=detail,
        )
    except Exception as error:
        LOGGER.warning("PDF merge failed: %s", error)
        _remove_if_exists(raw_output_path)
        raise ValueError(format_friendly_error(error)) from error


def split_pdf_pages(
    source_path: Path,
    output_directory: Optional[Path] = None,
) -> SplitPdfResult:
    """Splits a multi-page PDF into individual single-page PDF files."""
    if not source_path.is_file() or source_path.suffix.lower() not in PDF_EXTENSIONS:
        raise ValueError("Pilih file PDF yang valid untuk dipisahkan.")

    try:
        reader = PdfReader(str(source_path))
        if reader.is_encrypted:
            raise ValueError("PDF terkunci password. Buka kunci password terlebih dahulu sebelum diproses.")
        page_count = len(reader.pages)
        if page_count < 2:
            raise ValueError("PDF ini hanya memiliki 1 halaman sehingga tidak perlu dipisahkan.")

        output_paths: List[Path] = []
        for page_index, page in enumerate(reader.pages, start=1):
            writer = PdfWriter()
            writer.add_page(page)
            page_path = build_output_path(
                source_path=source_path,
                output_directory=output_directory,
                suffix=f"_hal{page_index}",
                extension_override=".pdf",
            )
            with page_path.open("wb") as handle:
                writer.write(handle)
            output_paths.append(page_path)

        return SplitPdfResult(
            source_path=source_path,
            output_paths=output_paths,
            page_count=page_count,
            detail=f"Berhasil memisahkan {page_count} halaman PDF",
        )
    except ValueError:
        raise
    except Exception as error:
        LOGGER.warning("PDF split failed for %s: %s", source_path, error)
        raise ValueError(format_friendly_error(error)) from error


def _write_combined_pdf(file_paths: Sequence[Path], destination: Path) -> int:
    writer = PdfWriter()
    for path in file_paths:
        if path.suffix.lower() in PDF_EXTENSIONS:
            _append_pdf_pages(writer, path)
        else:
            _append_image_page(writer, path)

    with destination.open("wb") as handle:
        writer.write(handle)
    return len(writer.pages)


def _append_pdf_pages(writer: PdfWriter, pdf_path: Path) -> None:
    reader = PdfReader(str(pdf_path))
    if reader.is_encrypted:
        raise ValueError(f"PDF '{pdf_path.name}' terkunci password.")
    for page in reader.pages:
        writer.add_page(page)


def _append_image_page(writer: PdfWriter, image_path: Path) -> None:
    with Image.open(image_path) as opened:
        normalized = ImageOps.exif_transpose(opened)
        rgb_image = _flatten_to_rgb(normalized)
        buffer = BytesIO()
        rgb_image.save(buffer, format="PDF", resolution=PDF_RENDER_RESOLUTION)
        buffer.seek(0)
        image_reader = PdfReader(buffer)
        for page in image_reader.pages:
            writer.add_page(page)


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return image.convert("RGB")


def _apply_optional_pdf_compression(
    raw_pdf_path: Path,
    options: CompressionOptions,
    page_count: int,
) -> tuple[Path, str]:
    needs_compression = options.preset != CompressionPreset.ORIGINAL or options.target_size_bytes is not None
    if not needs_compression:
        return raw_pdf_path, f"Gabungan {page_count} halaman PDF"

    with tempfile.TemporaryDirectory() as tmp_dir:
        compress_options = CompressionOptions(
            preset=options.preset,
            target_size_bytes=options.target_size_bytes,
            output_directory=Path(tmp_dir),
            pdf_output_format=PdfOutputFormat.ORIGINAL,
            suffix="",
        )
        result = PdfCompressor().compress(raw_pdf_path, compress_options)
        if result.output_path is not None and result.output_path.is_file():
            compressed_bytes = result.output_path.read_bytes()
            if len(compressed_bytes) < raw_pdf_path.stat().st_size:
                raw_pdf_path.write_bytes(compressed_bytes)
                return raw_pdf_path, f"Gabungan {page_count} halaman PDF · {result.detail}"

    return raw_pdf_path, f"Gabungan {page_count} halaman PDF"


def _resolve_unique_pdf_path(target_dir: Path, raw_filename: str) -> Path:
    stem = Path(raw_filename).stem or "Celeris_Gabungan"
    candidate = target_dir / f"{stem}.pdf"
    if not candidate.exists():
        return candidate
    counter = 2
    while True:
        numbered = target_dir / f"{stem}_{counter}.pdf"
        if not numbered.exists():
            return numbered
        counter += 1


def _remove_if_exists(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        return
