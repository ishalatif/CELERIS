"""Compression registry and batch orchestration engine."""

import logging
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from shrinker.archive_compressor import ArchiveCompressor
from shrinker.base import FileCompressor
from shrinker.error_messages import format_friendly_error
from shrinker.image_compressor import ImageCompressor
from shrinker.models import (
    CompressionOptions,
    CompressionResult,
    CompressionStatus,
    FileCategory,
)
from shrinker.office_compressor import OfficeCompressor
from shrinker.pdf_compressor import PdfCompressor
from shrinker.presets import IMAGE_EXTENSIONS, OFFICE_EXTENSIONS, PDF_EXTENSIONS

ProgressCallback = Callable[[int, int, CompressionResult], None]
CancelPredicate = Callable[[], bool]


class CompressorRegistry:
    """Routes any file extension to its specialized compressor (One Switch Rule)."""

    def __init__(self) -> None:
        self._fallback: FileCompressor = ArchiveCompressor()
        self._by_extension: Dict[str, FileCompressor] = {}
        self._register_extensions(IMAGE_EXTENSIONS, ImageCompressor())
        self._register_extensions(PDF_EXTENSIONS, PdfCompressor())
        self._register_extensions(OFFICE_EXTENSIONS, OfficeCompressor())

    def resolve(self, file_path: Path) -> FileCompressor:
        return self._by_extension.get(file_path.suffix.lower(), self._fallback)

    def classify(self, file_path: Path) -> FileCategory:
        return self.resolve(file_path).category

    def _register_extensions(
        self,
        extensions: Iterable[str],
        compressor: FileCompressor,
    ) -> None:
        for extension in extensions:
            self._by_extension[extension.lower()] = compressor


class CompressionEngine:
    def __init__(self, registry: Optional[CompressorRegistry] = None) -> None:
        self._registry = registry if registry is not None else CompressorRegistry()

    def classify_file(self, file_path: Path) -> FileCategory:
        return self._registry.classify(file_path)

    def compress_file(
        self,
        source_path: Path,
        options: CompressionOptions,
    ) -> CompressionResult:
        if not source_path.is_file():
            return _missing_file_result(source_path, self.classify_file(source_path))
        return _execute_with_error_boundary(self._registry.resolve(source_path), source_path, options)

    def compress_batch(
        self,
        file_paths: List[Path],
        options: CompressionOptions,
        on_progress: Optional[ProgressCallback] = None,
        is_cancelled: Optional[CancelPredicate] = None,
    ) -> List[CompressionResult]:
        results: List[CompressionResult] = []
        total = len(file_paths)

        for index, file_path in enumerate(file_paths, start=1):
            if is_cancelled is not None and is_cancelled():
                break
            result = self.compress_file(file_path, options)
            results.append(result)
            if on_progress is not None:
                on_progress(index, total, result)

        return results


LOGGER = logging.getLogger("shrinker.engine")


def _execute_with_error_boundary(
    compressor: FileCompressor,
    source_path: Path,
    options: CompressionOptions,
) -> CompressionResult:
    try:
        return compressor.compress(source_path, options)
    except Exception as error:
        LOGGER.warning("Compression failed for %s: %s", source_path, error)
        original_size = source_path.stat().st_size if source_path.exists() else 0
        return CompressionResult(
            source_path=source_path,
            output_path=None,
            category=compressor.category,
            original_bytes=original_size,
            compressed_bytes=original_size,
            status=CompressionStatus.FAILED,
            detail=format_friendly_error(error),
        )


def _missing_file_result(source_path: Path, category: FileCategory) -> CompressionResult:
    return CompressionResult(
        source_path=source_path,
        output_path=None,
        category=category,
        original_bytes=0,
        compressed_bytes=0,
        status=CompressionStatus.FAILED,
        detail="File tidak ditemukan",
    )
