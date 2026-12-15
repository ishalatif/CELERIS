"""Universal archive compressor for any file type (ZIP or Zstandard)."""

import zipfile
from pathlib import Path

import zstandard as zstd

from shrinker.base import FileCompressor
from shrinker.formatters import build_output_path
from shrinker.models import (
    ArchiveFormat,
    CompressionOptions,
    CompressionResult,
    CompressionStatus,
    FileCategory,
)
from shrinker.presets import get_profile

STREAM_CHUNK_BYTES = 256 * 1024


class ArchiveCompressor(FileCompressor):
    @property
    def category(self) -> FileCategory:
        return FileCategory.GENERAL

    def compress(self, source_path: Path, options: CompressionOptions) -> CompressionResult:
        if options.archive_format == ArchiveFormat.ZSTD:
            return _compress_as_zstd(source_path, options)
        return _compress_as_zip(source_path, options)


def _compress_as_zip(source_path: Path, options: CompressionOptions) -> CompressionResult:
    profile = get_profile(options.preset)
    output_path = build_output_path(
        source_path=source_path,
        output_directory=options.output_directory,
        suffix="",
        extension_override=f"{source_path.suffix}.zip",
    )

    with zipfile.ZipFile(
        output_path,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=profile.zip_level,
    ) as archive:
        archive.write(source_path, arcname=source_path.name)

    return _build_archive_result(source_path, output_path, "Arsip ZIP universal")


def _compress_as_zstd(source_path: Path, options: CompressionOptions) -> CompressionResult:
    profile = get_profile(options.preset)
    output_path = build_output_path(
        source_path=source_path,
        output_directory=options.output_directory,
        suffix="",
        extension_override=f"{source_path.suffix}.zst",
    )

    compressor = zstd.ZstdCompressor(level=profile.zstd_level)
    with source_path.open("rb") as source_stream, output_path.open("wb") as target_stream:
        compressor.copy_stream(source_stream, target_stream, read_size=STREAM_CHUNK_BYTES)

    return _build_archive_result(source_path, output_path, f"Zstandard (level {profile.zstd_level})")


def _build_archive_result(
    source_path: Path,
    output_path: Path,
    label: str,
) -> CompressionResult:
    original_size = source_path.stat().st_size
    compressed_size = output_path.stat().st_size
    status = (
        CompressionStatus.SUCCESS
        if compressed_size < original_size
        else CompressionStatus.ALREADY_OPTIMAL
    )
    detail = label if status == CompressionStatus.SUCCESS else f"{label} (file sudah terkompresi)"

    return CompressionResult(
        source_path=source_path,
        output_path=output_path,
        category=FileCategory.GENERAL,
        original_bytes=original_size,
        compressed_bytes=compressed_size,
        status=status,
        detail=detail,
    )
