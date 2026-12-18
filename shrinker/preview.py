"""Lightweight Before/After thumbnail generator for image and PDF inspection."""

import base64
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Optional

import pypdfium2 as pdfium
from PIL import Image, ImageOps

from shrinker.error_messages import format_friendly_error
from shrinker.presets import IMAGE_EXTENSIONS, PDF_EXTENSIONS

PREVIEW_MAX_DIMENSION = 900
PREVIEW_JPEG_QUALITY = 82
PDF_PREVIEW_SCALE = 1.4


@dataclass(frozen=True)
class PreviewAsset:
    data_url: str
    width: int
    height: int
    size_bytes: int
    file_name: str


def is_previewable_file(file_path: Path) -> bool:
    return file_path.suffix.lower() in (IMAGE_EXTENSIONS | PDF_EXTENSIONS)


def build_preview_asset(file_path: Path) -> Optional[PreviewAsset]:
    """Renders a lightweight JPEG data URL for an image or the first page of a PDF."""
    if not file_path.is_file() or not is_previewable_file(file_path):
        return None
    try:
        rendered = _load_visual_frame(file_path)
        if rendered is None:
            return None
        width, height = rendered.size
        encoded = _encode_preview_jpeg(rendered)
        return PreviewAsset(
            data_url=f"data:image/jpeg;base64,{encoded}",
            width=width,
            height=height,
            size_bytes=file_path.stat().st_size,
            file_name=file_path.name,
        )
    except Exception as error:
        raise ValueError(format_friendly_error(error)) from error


def _load_visual_frame(file_path: Path) -> Optional[Image.Image]:
    if file_path.suffix.lower() in PDF_EXTENSIONS:
        return _render_pdf_first_page(file_path)
    with Image.open(file_path) as opened:
        transposed = ImageOps.exif_transpose(opened)
        return _flatten_to_rgb(transposed)


def _render_pdf_first_page(pdf_path: Path) -> Optional[Image.Image]:
    document = pdfium.PdfDocument(str(pdf_path))
    try:
        if len(document) == 0:
            return None
        page = document[0]
        try:
            bitmap = page.render(scale=PDF_PREVIEW_SCALE)
            pil_image = bitmap.to_pil()
            bitmap.close()
            return _flatten_to_rgb(pil_image)
        finally:
            page.close()
    finally:
        document.close()


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    if image.mode == "RGB":
        return image.copy()
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return image.convert("RGB")


def _encode_preview_jpeg(image: Image.Image) -> str:
    thumbnail = image.copy()
    thumbnail.thumbnail((PREVIEW_MAX_DIMENSION, PREVIEW_MAX_DIMENSION), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    thumbnail.save(buffer, format="JPEG", quality=PREVIEW_JPEG_QUALITY, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")
