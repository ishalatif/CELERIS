"""Smart image compression with preset profiles and target-size fitting."""

from io import BytesIO
from pathlib import Path
from typing import Optional

from PIL import Image, ImageOps

from shrinker.base import (
    FileCompressor,
    keep_original_copy,
    write_best_bytes,
    write_converted_bytes,
)
from shrinker.formatters import build_output_path
from shrinker.models import (
    CompressionOptions,
    CompressionPreset,
    CompressionResult,
    FileCategory,
    ImageOutputFormat,
)
from shrinker.presets import PresetProfile, get_profile

MIN_LOSSY_QUALITY = 20
MAX_LOSSY_QUALITY = 92
MIN_IMAGE_DIMENSION = 160
SCALE_STEP_FACTOR = 0.82
MAX_SCALE_ATTEMPTS = 8
PNG_QUANTIZE_COLORS = 256
PNG_AGGRESSIVE_COLORS = 128
PDF_OUTPUT_RESOLUTION_DPI = 150.0

FORMAT_BY_EXTENSION = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
    ".avif": "AVIF",
    ".gif": "GIF",
    ".ico": "ICO",
    ".pdf": "PDF",
}

LOSSY_FORMATS = frozenset({"JPEG", "WEBP", "AVIF", "PDF"})
OPAQUE_FORMATS = frozenset({"JPEG", "BMP", "PDF"})
ALPHA_CONVERTIBLE_FORMATS = frozenset({"WEBP", "AVIF"})


class ImageCompressor(FileCompressor):
    @property
    def category(self) -> FileCategory:
        return FileCategory.IMAGE

    def compress(self, source_path: Path, options: CompressionOptions) -> CompressionResult:
        target_extension, is_format_change = _resolve_target_extension(
            source_path,
            options.image_output_format,
        )
        output_path = build_output_path(
            source_path=source_path,
            output_directory=options.output_directory,
            suffix="" if is_format_change else options.suffix,
            extension_override=target_extension,
        )
        original_size = source_path.stat().st_size

        if not is_format_change and _should_keep_original(original_size, options):
            return keep_original_copy(
                source_path=source_path,
                output_path=output_path,
                category=self.category,
                detail=_describe_skipped_compression(options),
            )

        raw_bytes = source_path.read_bytes()
        encoded_bytes = compress_image_bytes(
            raw_bytes=raw_bytes,
            extension=target_extension,
            preset=options.preset,
            target_size_bytes=options.target_size_bytes,
        )
        if is_format_change:
            return write_converted_bytes(
                source_path=source_path,
                output_path=output_path,
                converted_bytes=encoded_bytes,
                category=self.category,
                detail=_describe_conversion(
                    source_path.suffix,
                    target_extension,
                    len(encoded_bytes),
                    options.target_size_bytes,
                ),
            )

        return write_best_bytes(
            source_path=source_path,
            output_path=output_path,
            candidate_bytes=encoded_bytes,
            category=self.category,
            detail=_describe_result(len(encoded_bytes), options.target_size_bytes),
        )


def compress_image_bytes(
    raw_bytes: bytes,
    extension: str,
    preset: CompressionPreset,
    target_size_bytes: Optional[int] = None,
) -> bytes:
    image = _load_normalized_image(raw_bytes)
    return encode_pil_image(
        image=image,
        extension=extension,
        preset=preset,
        target_size_bytes=target_size_bytes,
    )


def encode_pil_image(
    image: Image.Image,
    extension: str,
    preset: CompressionPreset,
    target_size_bytes: Optional[int] = None,
) -> bytes:
    image_format = FORMAT_BY_EXTENSION.get(extension.lower(), "JPEG")
    profile = get_profile(preset)

    if target_size_bytes is not None:
        return _compress_to_target(image, image_format, target_size_bytes)
    return _compress_with_profile(image, image_format, profile)


def _load_normalized_image(raw_bytes: bytes) -> Image.Image:
    with Image.open(BytesIO(raw_bytes)) as opened:
        transposed = ImageOps.exif_transpose(opened)
        return transposed.copy()


def _compress_with_profile(
    image: Image.Image,
    image_format: str,
    profile: PresetProfile,
) -> bytes:
    resized = _downscale_to_max_dimension(image, profile.image_max_dimension)
    if image_format == "PNG":
        return _encode_png_for_profile(resized, profile)
    return _encode_image(resized, image_format, profile.image_quality)


def _compress_to_target(
    image: Image.Image,
    image_format: str,
    target_bytes: int,
) -> bytes:
    if image_format in LOSSY_FORMATS:
        return _fit_lossy_to_target(image, image_format, target_bytes)
    if image_format == "PNG":
        return _fit_png_to_target(image, target_bytes)
    return _fit_rescaled_to_target(image, image_format, target_bytes)


def _fit_lossy_to_target(
    image: Image.Image,
    image_format: str,
    target_bytes: int,
) -> bytes:
    current = image
    best_candidate = _encode_image(current, image_format, MIN_LOSSY_QUALITY)

    for _ in range(MAX_SCALE_ATTEMPTS):
        fitted = _binary_search_quality(current, image_format, target_bytes)
        if fitted is not None:
            return fitted
        low_quality = _encode_image(current, image_format, MIN_LOSSY_QUALITY)
        if len(low_quality) < len(best_candidate):
            best_candidate = low_quality
        next_scaled = _scale_image(current, SCALE_STEP_FACTOR)
        if next_scaled is None:
            break
        current = next_scaled

    return best_candidate


def _binary_search_quality(
    image: Image.Image,
    image_format: str,
    target_bytes: int,
) -> Optional[bytes]:
    low = MIN_LOSSY_QUALITY
    high = MAX_LOSSY_QUALITY
    best_fit: Optional[bytes] = None

    while low <= high:
        mid = (low + high) // 2
        candidate = _encode_image(image, image_format, mid)
        if len(candidate) <= target_bytes:
            best_fit = candidate
            low = mid + 1
        else:
            high = mid - 1

    return best_fit


def _fit_png_to_target(image: Image.Image, target_bytes: int) -> bytes:
    current = image
    best_candidate = _encode_png_quantized(current, PNG_AGGRESSIVE_COLORS)

    for _ in range(MAX_SCALE_ATTEMPTS):
        for candidate in _png_candidates(current):
            if len(candidate) < len(best_candidate):
                best_candidate = candidate
            if len(candidate) <= target_bytes:
                return candidate
        next_scaled = _scale_image(current, SCALE_STEP_FACTOR)
        if next_scaled is None:
            break
        current = next_scaled

    return best_candidate


def _png_candidates(image: Image.Image) -> list[bytes]:
    return [
        _encode_image(image, "PNG", quality=85),
        _encode_png_quantized(image, PNG_QUANTIZE_COLORS),
        _encode_png_quantized(image, PNG_AGGRESSIVE_COLORS),
    ]


def _fit_rescaled_to_target(
    image: Image.Image,
    image_format: str,
    target_bytes: int,
) -> bytes:
    current = image
    best_candidate = _encode_image(current, image_format, quality=75)

    for _ in range(MAX_SCALE_ATTEMPTS):
        candidate = _encode_image(current, image_format, quality=75)
        if len(candidate) < len(best_candidate):
            best_candidate = candidate
        if len(candidate) <= target_bytes:
            return candidate
        next_scaled = _scale_image(current, SCALE_STEP_FACTOR)
        if next_scaled is None:
            break
        current = next_scaled

    return best_candidate


def _encode_png_for_profile(image: Image.Image, profile: PresetProfile) -> bytes:
    lossless = _encode_image(image, "PNG", quality=profile.image_quality)
    if profile.image_quality >= 80:
        return lossless
    colors = PNG_QUANTIZE_COLORS if profile.image_quality >= 65 else PNG_AGGRESSIVE_COLORS
    quantized = _encode_png_quantized(image, colors)
    return quantized if len(quantized) < len(lossless) else lossless


def _encode_png_quantized(image: Image.Image, colors: int) -> bytes:
    rgba = image.convert("RGBA") if _has_alpha(image) else image.convert("RGB")
    method = Image.Quantize.FASTOCTREE if _has_alpha(image) else Image.Quantize.MEDIANCUT
    quantized = rgba.quantize(colors=colors, method=method)
    buffer = BytesIO()
    quantized.save(buffer, format="PNG", optimize=True, compress_level=9)
    return buffer.getvalue()


def _encode_image(image: Image.Image, image_format: str, quality: int) -> bytes:
    prepared = _prepare_mode_for_format(image, image_format)
    buffer = BytesIO()
    save_kwargs = _build_save_kwargs(image_format, quality)
    prepared.save(buffer, format=image_format, **save_kwargs)
    return buffer.getvalue()


def _prepare_mode_for_format(image: Image.Image, image_format: str) -> Image.Image:
    if image_format in OPAQUE_FORMATS:
        return _convert_for_opaque_format(image)
    if image_format in ALPHA_CONVERTIBLE_FORMATS and image.mode not in {"RGB", "RGBA"}:
        return image.convert("RGBA" if _has_alpha(image) else "RGB")
    if image_format == "ICO" and image.mode != "RGBA":
        return image.convert("RGBA")
    if image_format == "GIF" and image.mode not in {"P", "RGB", "RGBA", "L"}:
        return image.convert("RGBA" if _has_alpha(image) else "RGB")
    return image


def _convert_for_opaque_format(image: Image.Image) -> Image.Image:
    if _has_alpha(image):
        return _flatten_alpha_to_white(image)
    if image.mode not in {"RGB", "L"}:
        return image.convert("RGB")
    return image


def _flatten_alpha_to_white(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def _build_save_kwargs(image_format: str, quality: int) -> dict:
    if image_format == "JPEG":
        return {"quality": quality, "optimize": True, "progressive": True}
    if image_format == "WEBP":
        return {"quality": quality, "method": 6}
    if image_format == "AVIF":
        return {"quality": quality, "speed": 6}
    if image_format == "PDF":
        return {"resolution": PDF_OUTPUT_RESOLUTION_DPI, "quality": quality, "optimize": True}
    if image_format == "PNG":
        return {"optimize": True, "compress_level": 9}
    if image_format == "GIF":
        return {"optimize": True}
    if image_format == "TIFF":
        return {"compression": "tiff_adobe_deflate"}
    return {}


def _downscale_to_max_dimension(image: Image.Image, max_dimension: int) -> Image.Image:
    if max_dimension <= 0:
        return image
    longest_side = max(image.width, image.height)
    if longest_side <= max_dimension:
        return image
    ratio = max_dimension / longest_side
    new_size = (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
    return image.resize(new_size, Image.Resampling.LANCZOS)


def _scale_image(image: Image.Image, factor: float) -> Optional[Image.Image]:
    new_width = int(image.width * factor)
    new_height = int(image.height * factor)
    if min(new_width, new_height) < MIN_IMAGE_DIMENSION:
        return None
    return image.resize((new_width, new_height), Image.Resampling.LANCZOS)


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in {"RGBA", "LA"} or (image.mode == "P" and "transparency" in image.info)


def _resolve_target_extension(
    source_path: Path,
    output_format: ImageOutputFormat,
) -> tuple[str, bool]:
    source_ext = source_path.suffix.lower()
    if output_format == ImageOutputFormat.ORIGINAL:
        return source_ext, False
    target_ext = f".{output_format.value}"
    return target_ext, target_ext != source_ext


def _should_keep_original(original_size: int, options: CompressionOptions) -> bool:
    if options.target_size_bytes is not None:
        return original_size <= options.target_size_bytes
    return options.preset == CompressionPreset.ORIGINAL


def _describe_skipped_compression(options: CompressionOptions) -> str:
    if options.target_size_bytes is not None:
        return "Sudah di bawah target ukuran"
    return "Format tetap asli (tanpa kompresi)"


def _describe_conversion(
    source_extension: str,
    target_extension: str,
    output_size: int,
    target_size_bytes: Optional[int],
) -> str:
    from_label = source_extension.lstrip(".").upper() or "IMG"
    to_label = target_extension.lstrip(".").upper()
    base = f"Konversi {from_label} → {to_label}"
    if target_size_bytes is None:
        return base
    if output_size <= target_size_bytes:
        return f"{base} (mencapai target)"
    return f"{base} (ukuran terkecil)"


def _describe_result(compressed_size: int, target_size_bytes: Optional[int]) -> str:
    if target_size_bytes is None:
        return "Kompresi gambar"
    if compressed_size <= target_size_bytes:
        return "Mencapai target ukuran"
    return "Ukuran terkecil yang memungkinkan"
