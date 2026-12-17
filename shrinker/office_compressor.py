"""Smart compression for OOXML Office documents (.docx, .xlsx, .pptx)."""

import zipfile
from io import BytesIO
from pathlib import Path
from typing import Optional

from shrinker.base import FileCompressor, keep_original_copy, write_best_bytes
from shrinker.formatters import build_output_path
from shrinker.image_compressor import compress_image_bytes
from shrinker.models import (
    CompressionOptions,
    CompressionPreset,
    CompressionResult,
    FileCategory,
)
from shrinker.presets import IMAGE_EXTENSIONS, get_profile

MEDIA_PATH_PREFIXES = ("word/media/", "xl/media/", "ppt/media/")
MIN_MEDIA_SIZE_BYTES = 8 * 1024


class OfficeCompressor(FileCompressor):
    @property
    def category(self) -> FileCategory:
        return FileCategory.OFFICE

    def compress(self, source_path: Path, options: CompressionOptions) -> CompressionResult:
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
                detail=_describe_skipped_office(options),
            )

        candidate_bytes = _repack_office_archive(source_path, options)
        return write_best_bytes(
            source_path=source_path,
            output_path=output_path,
            candidate_bytes=candidate_bytes,
            category=self.category,
            detail="Optimasi media & struktur Office",
        )


def _repack_office_archive(source_path: Path, options: CompressionOptions) -> bytes:
    first_pass = _build_repacked_bytes(source_path, options.preset)
    if options.target_size_bytes is None or len(first_pass) <= options.target_size_bytes:
        return first_pass
    if options.preset == CompressionPreset.MAXIMUM:
        return first_pass

    aggressive_pass = _build_repacked_bytes(source_path, CompressionPreset.MAXIMUM)
    return aggressive_pass if len(aggressive_pass) < len(first_pass) else first_pass


def _build_repacked_bytes(source_path: Path, preset: CompressionPreset) -> bytes:
    profile = get_profile(preset)
    output_buffer = BytesIO()

    with zipfile.ZipFile(source_path, mode="r") as reader:
        with zipfile.ZipFile(
            output_buffer,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=profile.zip_level,
        ) as writer:
            for entry in reader.infolist():
                payload = _process_archive_entry(reader, entry, preset)
                writer.writestr(entry.filename, payload)

    return output_buffer.getvalue()


def _process_archive_entry(
    reader: zipfile.ZipFile,
    entry: zipfile.ZipInfo,
    preset: CompressionPreset,
) -> bytes:
    raw_bytes = reader.read(entry.filename)
    if not _is_compressible_media(entry.filename, len(raw_bytes)):
        return raw_bytes
    return _try_compress_media(raw_bytes, Path(entry.filename).suffix.lower(), preset)


def _is_compressible_media(entry_name: str, byte_size: int) -> bool:
    if byte_size < MIN_MEDIA_SIZE_BYTES:
        return False
    normalized = entry_name.lower()
    is_media_path = normalized.startswith(MEDIA_PATH_PREFIXES)
    return is_media_path and Path(normalized).suffix in IMAGE_EXTENSIONS


def _try_compress_media(
    raw_bytes: bytes,
    extension: str,
    preset: CompressionPreset,
) -> bytes:
    try:
        compressed = compress_image_bytes(raw_bytes, extension, preset)
        return compressed if len(compressed) < len(raw_bytes) else raw_bytes
    except Exception:
        return raw_bytes


def _should_keep_original(original_size: int, options: CompressionOptions) -> bool:
    if options.target_size_bytes is not None:
        return original_size <= options.target_size_bytes
    return options.preset == CompressionPreset.ORIGINAL


def _describe_skipped_office(options: CompressionOptions) -> str:
    if options.target_size_bytes is not None:
        return "Sudah di bawah target ukuran"
    return "Format tetap asli (tanpa kompresi)"
