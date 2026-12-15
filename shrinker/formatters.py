"""Formatting and output path resolution helpers."""

from pathlib import Path
from typing import Optional

from shrinker.presets import BYTES_PER_KB, BYTES_PER_MB

BYTES_PER_GB = BYTES_PER_MB * 1024


def format_byte_size(num_bytes: int) -> str:
    if num_bytes < BYTES_PER_KB:
        return f"{num_bytes} B"
    if num_bytes < BYTES_PER_MB:
        return f"{num_bytes / BYTES_PER_KB:.1f} KB"
    if num_bytes < BYTES_PER_GB:
        return f"{num_bytes / BYTES_PER_MB:.2f} MB"
    return f"{num_bytes / BYTES_PER_GB:.2f} GB"


def parse_target_size_bytes(raw_value: str, unit: str) -> Optional[int]:
    cleaned = raw_value.strip().replace(",", ".")
    if not cleaned:
        return None
    numeric_value = float(cleaned)
    if numeric_value <= 0:
        raise ValueError("Target ukuran harus lebih besar dari 0.")
    multiplier = BYTES_PER_MB if unit.upper() == "MB" else BYTES_PER_KB
    return int(numeric_value * multiplier)


def build_output_path(
    source_path: Path,
    output_directory: Optional[Path],
    suffix: str,
    extension_override: Optional[str] = None,
) -> Path:
    target_dir = output_directory if output_directory is not None else source_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    extension = extension_override if extension_override is not None else source_path.suffix
    base_name = f"{source_path.stem}{suffix}"
    candidate = target_dir / f"{base_name}{extension}"
    return _ensure_unique_path(candidate, source_path)


def _ensure_unique_path(candidate: Path, source_path: Path) -> Path:
    if candidate != source_path and not candidate.exists():
        return candidate
    counter = 2
    while True:
        numbered = candidate.with_name(f"{candidate.stem}_{counter}{candidate.suffix}")
        if numbered != source_path and not numbered.exists():
            return numbered
        counter += 1
