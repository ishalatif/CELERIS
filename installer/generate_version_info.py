"""Generates PyInstaller Windows VSVersionInfo metadata from shrinker.version."""

import sys
from pathlib import Path
from typing import Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from shrinker.version import APP_NAME, APP_VERSION

DEFAULT_OUTPUT_PATH = ROOT_DIR / "build" / "version_info.txt"


def parse_windows_version_tuple(raw_version: str) -> Tuple[int, int, int, int]:
    numeric_parts = [int(part) for part in raw_version.strip().split(".") if part.isdigit()]
    while len(numeric_parts) < 4:
        numeric_parts.append(0)
    return (numeric_parts[0], numeric_parts[1], numeric_parts[2], numeric_parts[3])


def render_version_info(version: str = APP_VERSION, app_name: str = APP_NAME) -> str:
    version_tuple = parse_windows_version_tuple(version)
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version_tuple},
    prodvers={version_tuple},
    mask=0x3F,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', '{app_name}'),
          StringStruct('FileDescription', '{app_name} — Kompresor & Konverter File Cepat'),
          StringStruct('FileVersion', '{version}'),
          StringStruct('InternalName', '{app_name}'),
          StringStruct('LegalCopyright', 'Copyright (c) {app_name} Contributors (MIT License)'),
          StringStruct('OriginalFilename', '{app_name}.exe'),
          StringStruct('ProductName', '{app_name}'),
          StringStruct('ProductVersion', '{version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def write_version_info(output_path: Path = DEFAULT_OUTPUT_PATH) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_version_info(), encoding="utf-8")
    return output_path


if __name__ == "__main__":
    written_path = write_version_info()
    print(f"Generated version info: {written_path}")
