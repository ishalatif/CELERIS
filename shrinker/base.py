"""Base contract and shared result builders for file compressors."""

import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from shrinker.models import (
    CompressionOptions,
    CompressionResult,
    CompressionStatus,
    FileCategory,
)


class FileCompressor(ABC):
    @property
    @abstractmethod
    def category(self) -> FileCategory:
        """Return the domain category handled by this compressor."""

    @abstractmethod
    def compress(self, source_path: Path, options: CompressionOptions) -> CompressionResult:
        """Compress source_path according to options and return a structured result."""


def keep_original_copy(
    source_path: Path,
    output_path: Path,
    category: FileCategory,
    detail: str,
) -> CompressionResult:
    shutil.copy2(source_path, output_path)
    original_size = source_path.stat().st_size
    return CompressionResult(
        source_path=source_path,
        output_path=output_path,
        category=category,
        original_bytes=original_size,
        compressed_bytes=original_size,
        status=CompressionStatus.ALREADY_OPTIMAL,
        detail=detail,
    )


def write_best_bytes(
    source_path: Path,
    output_path: Path,
    candidate_bytes: bytes,
    category: FileCategory,
    detail: str = "",
) -> CompressionResult:
    original_size = source_path.stat().st_size
    if len(candidate_bytes) >= original_size:
        return keep_original_copy(
            source_path=source_path,
            output_path=output_path,
            category=category,
            detail="Ukuran file sudah optimal",
        )
    output_path.write_bytes(candidate_bytes)
    return CompressionResult(
        source_path=source_path,
        output_path=output_path,
        category=category,
        original_bytes=original_size,
        compressed_bytes=len(candidate_bytes),
        status=CompressionStatus.SUCCESS,
        detail=detail,
    )


def write_converted_bytes(
    source_path: Path,
    output_path: Path,
    converted_bytes: bytes,
    category: FileCategory,
    detail: str,
) -> CompressionResult:
    original_size = source_path.stat().st_size
    output_path.write_bytes(converted_bytes)
    return CompressionResult(
        source_path=source_path,
        output_path=output_path,
        category=category,
        original_bytes=original_size,
        compressed_bytes=len(converted_bytes),
        status=CompressionStatus.SUCCESS,
        detail=detail,
    )
