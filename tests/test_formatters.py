"""Unit tests for formatting and output path resolution helpers."""

import tempfile
import unittest
from pathlib import Path

from shrinker.formatters import (
    build_output_path,
    format_byte_size,
    parse_target_size_bytes,
)


class FormattersTest(unittest.TestCase):
    def test_format_byte_size_scales_across_units(self) -> None:
        self.assertEqual(format_byte_size(512), "512 B")
        self.assertEqual(format_byte_size(2048), "2.0 KB")
        self.assertEqual(format_byte_size(2 * 1024 * 1024), "2.00 MB")

    def test_parse_target_size_bytes_supports_kb_and_mb(self) -> None:
        self.assertIsNone(parse_target_size_bytes("  ", "KB"))
        self.assertEqual(parse_target_size_bytes("500", "KB"), 500 * 1024)
        self.assertEqual(parse_target_size_bytes("1,5", "MB"), int(1.5 * 1024 * 1024))

    def test_parse_target_size_bytes_rejects_non_positive_values(self) -> None:
        with self.assertRaises(ValueError):
            parse_target_size_bytes("0", "KB")
        with self.assertRaises(ValueError):
            parse_target_size_bytes("-10", "MB")

    def test_build_output_path_avoids_overwriting_existing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            source = root / "ijazah.pdf"
            source.write_bytes(b"original")
            existing_output = root / "ijazah_kecil.pdf"
            existing_output.write_bytes(b"already-there")

            resolved = build_output_path(source, None, "_kecil")

            self.assertEqual(resolved, root / "ijazah_kecil_2.pdf")


if __name__ == "__main__":
    unittest.main()
