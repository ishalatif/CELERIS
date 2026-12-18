"""Configuration parsing and JSON serialization helpers for the WebView bridge."""

import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from shrinker.formatters import format_byte_size, parse_target_size_bytes
from shrinker.models import (
    ArchiveFormat,
    CompressionOptions,
    CompressionPreset,
    CompressionResult,
    CompressionStatus,
    FileCategory,
    ImageOutputFormat,
    PdfOutputFormat,
)
from shrinker.preview import PreviewAsset

CATEGORY_CODES = {
    FileCategory.IMAGE: "IMG",
    FileCategory.PDF: "PDF",
    FileCategory.OFFICE: "DOC",
    FileCategory.GENERAL: "FILE",
}

STATUS_KEYS = {
    CompressionStatus.SUCCESS: "success",
    CompressionStatus.ALREADY_OPTIMAL: "optimal",
    CompressionStatus.SKIPPED: "pending",
    CompressionStatus.FAILED: "failed",
}

VALID_OVERRIDE_FORMATS = frozenset(
    {fmt.value for fmt in ImageOutputFormat} | {fmt.value for fmt in PdfOutputFormat}
)
INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DEFAULT_OUTPUT_SUFFIX = "_kecil"


def parse_start_config(
    config: Dict[str, Any],
) -> Tuple[Optional[CompressionOptions], Dict[str, str], Optional[str]]:
    try:
        preset = CompressionPreset(config.get("preset", CompressionPreset.BALANCED.value))
        archive_format = ArchiveFormat(config.get("archiveFormat", ArchiveFormat.ZIP.value))
        image_format = ImageOutputFormat(config.get("imageFormat", ImageOutputFormat.ORIGINAL.value))
        pdf_format = PdfOutputFormat(config.get("pdfFormat", PdfOutputFormat.ORIGINAL.value))
        target_bytes = _parse_optional_target(config)
        output_dir = parse_optional_output_dir(config)
        overrides = _parse_format_overrides(config.get("fileFormatOverrides"))
        suffix = sanitize_output_suffix(str(config.get("suffix", DEFAULT_OUTPUT_SUFFIX)))
    except ValueError as error:
        return None, {}, str(error)

    return (
        CompressionOptions(
            preset=preset,
            target_size_bytes=target_bytes,
            output_directory=output_dir,
            archive_format=archive_format,
            image_output_format=image_format,
            pdf_output_format=pdf_format,
            suffix=suffix,
        ),
        overrides,
        None,
    )


def parse_optional_output_dir(config: Dict[str, Any]) -> Optional[Path]:
    if config.get("outputMode", "same") != "custom":
        return None
    raw_dir = str(config.get("outputDir", "")).strip()
    if not raw_dir:
        raise ValueError("Pilih folder output khusus terlebih dahulu.")
    return Path(raw_dir)


def sanitize_output_suffix(raw_suffix: str) -> str:
    cleaned = INVALID_FILENAME_CHARS.sub("", raw_suffix.strip())
    return cleaned or DEFAULT_OUTPUT_SUFFIX


def apply_file_override(
    base_options: CompressionOptions,
    category: FileCategory,
    override_value: Optional[str],
) -> CompressionOptions:
    if not override_value:
        return base_options
    if category == FileCategory.IMAGE:
        return replace(base_options, image_output_format=ImageOutputFormat(override_value))
    if category == FileCategory.PDF:
        return replace(base_options, pdf_output_format=PdfOutputFormat(override_value))
    return base_options


def serialize_queued_file(file_path: Path, category: FileCategory) -> Dict[str, Any]:
    byte_size = file_path.stat().st_size if file_path.exists() else 0
    return {
        "path": str(file_path),
        "name": file_path.name,
        "extension": file_path.suffix.lower().lstrip(".") or "file",
        "category": category.value,
        "categoryCode": CATEGORY_CODES[category],
        "originalBytes": byte_size,
        "originalLabel": format_byte_size(byte_size),
        "compressedBytes": None,
        "compressedLabel": "",
        "savingsPercent": 0.0,
        "status": "pending",
        "detail": "Siap dikompresi",
        "outputPath": "",
    }


def serialize_result(result: CompressionResult) -> Dict[str, Any]:
    source_ext = result.source_path.suffix.lower().lstrip(".")
    output_ext = result.output_path.suffix.lower().lstrip(".") if result.output_path else ""
    is_converted = bool(output_ext and output_ext != source_ext)

    return {
        "path": str(result.source_path),
        "outputPath": str(result.output_path) if result.output_path else "",
        "outputName": result.output_path.name if result.output_path else "",
        "outputExtension": output_ext,
        "converted": is_converted,
        "originalBytes": result.original_bytes,
        "originalLabel": format_byte_size(result.original_bytes),
        "compressedBytes": result.compressed_bytes,
        "compressedLabel": format_byte_size(result.compressed_bytes)
        if result.status != CompressionStatus.FAILED
        else "-",
        "savedBytes": result.saved_bytes,
        "savingsPercent": round(result.savings_percent, 1),
        "status": STATUS_KEYS[result.status],
        "detail": result.detail or result.status.value,
    }


def serialize_preview_asset(asset: Optional[PreviewAsset]) -> Optional[Dict[str, Any]]:
    if asset is None:
        return None
    return {
        "dataUrl": asset.data_url,
        "width": asset.width,
        "height": asset.height,
        "sizeBytes": asset.size_bytes,
        "sizeLabel": format_byte_size(asset.size_bytes),
        "fileName": asset.file_name,
    }


def build_batch_summary(
    results: List[CompressionResult],
    was_cancelled: bool,
    last_output_dir: Optional[Path],
) -> Dict[str, Any]:
    total_before = sum(item.original_bytes for item in results)
    total_after = sum(item.compressed_bytes for item in results)
    saved_bytes = max(0, total_before - total_after)
    percent = round((saved_bytes / total_before * 100.0), 1) if total_before > 0 else 0.0
    failed_count = sum(1 for item in results if item.status == CompressionStatus.FAILED)

    return {
        "cancelled": was_cancelled,
        "processedCount": len(results),
        "failedCount": failed_count,
        "totalBeforeBytes": total_before,
        "totalAfterBytes": total_after,
        "savedBytes": saved_bytes,
        "totalBeforeLabel": format_byte_size(total_before),
        "totalAfterLabel": format_byte_size(total_after),
        "savedLabel": format_byte_size(saved_bytes),
        "savingsPercent": percent,
        "lastOutputDir": str(last_output_dir) if last_output_dir else "",
    }


def _parse_format_overrides(raw_overrides: Any) -> Dict[str, str]:
    if not isinstance(raw_overrides, dict):
        return {}
    cleaned: Dict[str, str] = {}
    for path, raw_fmt in raw_overrides.items():
        if not path or not raw_fmt:
            continue
        normalized = str(raw_fmt).lower()
        if normalized not in VALID_OVERRIDE_FORMATS:
            raise ValueError(f"Format konversi tidak didukung: {raw_fmt}")
        cleaned[str(path)] = normalized
    return cleaned


def _parse_optional_target(config: Dict[str, Any]) -> Optional[int]:
    if not config.get("targetEnabled", False):
        return None
    raw_value = str(config.get("targetValue", "")).strip()
    unit = str(config.get("targetUnit", "KB"))
    parsed = parse_target_size_bytes(raw_value, unit)
    if parsed is None:
        raise ValueError("Masukkan angka target ukuran yang valid (contoh: 500).")
    return parsed
