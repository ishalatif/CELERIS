"""Domain models for file compression requests and outcomes."""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class CompressionPreset(Enum):
    ORIGINAL = "original"
    LIGHT = "light"
    BALANCED = "balanced"
    MAXIMUM = "maximum"


class ImageOutputFormat(Enum):
    ORIGINAL = "original"
    JPG = "jpg"
    PNG = "png"
    WEBP = "webp"
    AVIF = "avif"
    BMP = "bmp"
    TIFF = "tiff"
    GIF = "gif"
    ICO = "ico"
    PDF = "pdf"


class PdfOutputFormat(Enum):
    ORIGINAL = "original"
    JPG = "jpg"
    PNG = "png"
    WEBP = "webp"
    AVIF = "avif"
    BMP = "bmp"
    TIFF = "tiff"
    GIF = "gif"
    ICO = "ico"


class ArchiveFormat(Enum):
    ZIP = "zip"
    ZSTD = "zst"


class FileCategory(Enum):
    IMAGE = "Gambar"
    PDF = "PDF"
    OFFICE = "Dokumen Office"
    GENERAL = "File Umum"


class CompressionStatus(Enum):
    SUCCESS = "Berhasil"
    ALREADY_OPTIMAL = "Sudah optimal"
    SKIPPED = "Dilewati"
    FAILED = "Gagal"


@dataclass(frozen=True)
class CompressionOptions:
    preset: CompressionPreset = CompressionPreset.BALANCED
    target_size_bytes: Optional[int] = None
    output_directory: Optional[Path] = None
    archive_format: ArchiveFormat = ArchiveFormat.ZIP
    image_output_format: ImageOutputFormat = ImageOutputFormat.ORIGINAL
    pdf_output_format: PdfOutputFormat = PdfOutputFormat.ORIGINAL
    suffix: str = "_kecil"


@dataclass(frozen=True)
class CompressionResult:
    source_path: Path
    output_path: Optional[Path]
    category: FileCategory
    original_bytes: int
    compressed_bytes: int
    status: CompressionStatus
    detail: str = ""

    @property
    def saved_bytes(self) -> int:
        return max(0, self.original_bytes - self.compressed_bytes)

    @property
    def savings_percent(self) -> float:
        if self.original_bytes <= 0:
            return 0.0
        return (self.saved_bytes / self.original_bytes) * 100.0
