"""Named compression profiles and file extension mappings."""

from dataclasses import dataclass
from typing import FrozenSet

from shrinker.models import CompressionPreset

BYTES_PER_KB = 1024
BYTES_PER_MB = 1024 * 1024

IMAGE_EXTENSIONS: FrozenSet[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".gif", ".ico"}
)
PDF_EXTENSIONS: FrozenSet[str] = frozenset({".pdf"})
OFFICE_EXTENSIONS: FrozenSet[str] = frozenset({".docx", ".xlsx", ".pptx"})


@dataclass(frozen=True)
class PresetProfile:
    image_quality: int
    image_max_dimension: int
    pdf_image_quality: int
    pdf_raster_dpi: int
    pdf_raster_quality: int
    zstd_level: int
    zip_level: int


PRESET_PROFILES = {
    CompressionPreset.ORIGINAL: PresetProfile(
        image_quality=95,
        image_max_dimension=0,
        pdf_image_quality=95,
        pdf_raster_dpi=200,
        pdf_raster_quality=95,
        zstd_level=6,
        zip_level=6,
    ),
    CompressionPreset.LIGHT: PresetProfile(
        image_quality=85,
        image_max_dimension=2560,
        pdf_image_quality=80,
        pdf_raster_dpi=150,
        pdf_raster_quality=80,
        zstd_level=6,
        zip_level=6,
    ),
    CompressionPreset.BALANCED: PresetProfile(
        image_quality=72,
        image_max_dimension=1920,
        pdf_image_quality=65,
        pdf_raster_dpi=120,
        pdf_raster_quality=65,
        zstd_level=12,
        zip_level=9,
    ),
    CompressionPreset.MAXIMUM: PresetProfile(
        image_quality=52,
        image_max_dimension=1280,
        pdf_image_quality=45,
        pdf_raster_dpi=96,
        pdf_raster_quality=48,
        zstd_level=19,
        zip_level=9,
    ),
}


def get_profile(preset: CompressionPreset) -> PresetProfile:
    return PRESET_PROFILES[preset]
