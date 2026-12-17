"""Unit tests for the Celeris Python-WebView bridge API."""

import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PIL import Image
from webview.util import parse_file_type

from shrinker.ui.bridge import CelerisApi, format_js_dispatch
from shrinker.ui.web_window import FILE_DIALOG_TYPES, _normalize_dialog_paths


class CelerisApiTest(unittest.TestCase):
    def test_add_paths_expands_folders_and_deduplicates_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            first = root / "doc.txt"
            second = root / "notes.txt"
            first.write_text("hello", encoding="utf-8")
            second.write_text("world", encoding="utf-8")

            api = CelerisApi(initial_files=[first])
            response = api.add_paths([str(root)])

            self.assertEqual(len(response["added"]), 1)
            self.assertEqual(response["added"][0]["name"], "notes.txt")
            self.assertEqual(len(api.get_initial_state()["files"]), 2)

    def test_start_compression_validates_empty_and_bad_target(self) -> None:
        api = CelerisApi()
        empty_res = api.start_compression({})
        self.assertFalse(empty_res["started"])

        with tempfile.TemporaryDirectory() as tmp_dir:
            sample = Path(tmp_dir) / "sample.txt"
            sample.write_text("abc" * 500, encoding="utf-8")
            api.add_paths([str(sample)])

            bad_target = api.start_compression(
                {"targetEnabled": True, "targetValue": "-5", "targetUnit": "KB"}
            )
            self.assertFalse(bad_target["started"])
            self.assertIn("lebih besar dari 0", bad_target["error"])

    def test_start_compression_emits_lifecycle_events_and_completes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            sample = Path(tmp_dir) / "catatan.txt"
            sample.write_text("Celeris compression test.\n" * 1000, encoding="utf-8")

            events: List[Tuple[str, Dict[str, Any]]] = []
            done = threading.Event()

            def capture(event_name: str, payload: Dict[str, Any]) -> None:
                events.append((event_name, payload))
                if event_name == "batch_done":
                    done.set()

            api = CelerisApi(initial_files=[sample])
            api.bind_window_hooks(
                emit=capture,
                pick_files=lambda: [],
                pick_folder=lambda: None,
                pick_output=lambda: None,
            )

            started = api.start_compression({"preset": "balanced", "archiveFormat": "zip"})
            self.assertTrue(started["started"])
            self.assertTrue(done.wait(timeout=10))

            event_names = [name for name, _ in events]
            self.assertEqual(event_names, ["file_start", "file_done", "batch_done"])
            batch_payload = events[-1][1]
            self.assertEqual(batch_payload["processedCount"], 1)
            self.assertGreater(batch_payload["savedBytes"], 0)

    def test_format_js_dispatch_escapes_paths_safely(self) -> None:
        snippet = format_js_dispatch("file_done", {"path": r"C:\Users\Test\file.pdf"})
        self.assertIn("window.__celerisReceive", snippet)
        self.assertIn("C:\\\\Users\\\\Test\\\\file.pdf", snippet)

    def test_start_compression_supports_global_and_per_file_format_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            first_png = root / "pasfoto.png"
            second_png = root / "logo.png"
            sample_pdf = root / "berkas.pdf"
            Image.new("RGBA", (180, 120), (40, 100, 200, 255)).save(first_png, format="PNG")
            Image.new("RGBA", (180, 120), (200, 80, 40, 255)).save(second_png, format="PNG")
            Image.new("RGB", (200, 260), (255, 255, 255)).save(sample_pdf, format="PDF", resolution=96.0)

            file_results: Dict[str, Dict[str, Any]] = {}
            done = threading.Event()

            def capture(event_name: str, payload: Dict[str, Any]) -> None:
                if event_name == "file_done":
                    result = payload["result"]
                    file_results[Path(result["path"]).name] = result
                if event_name == "batch_done":
                    done.set()

            api = CelerisApi(initial_files=[first_png, second_png, sample_pdf])
            api.bind_window_hooks(
                emit=capture,
                pick_files=lambda: [],
                pick_folder=lambda: None,
                pick_output=lambda: None,
            )

            started = api.start_compression(
                {
                    "preset": "original",
                    "imageFormat": "jpg",
                    "pdfFormat": "png",
                    "fileFormatOverrides": {str(second_png.resolve()): "webp"},
                }
            )
            self.assertTrue(started["started"])
            self.assertTrue(done.wait(timeout=10))

            self.assertTrue(file_results["pasfoto.png"]["converted"])
            self.assertEqual(file_results["pasfoto.png"]["outputExtension"], "jpg")
            self.assertTrue(file_results["logo.png"]["converted"])
            self.assertEqual(file_results["logo.png"]["outputExtension"], "webp")
            self.assertTrue(file_results["berkas.pdf"]["converted"])
            self.assertEqual(file_results["berkas.pdf"]["outputExtension"], "png")

    def test_start_compression_rejects_invalid_format_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            sample = Path(tmp_dir) / "foto.png"
            Image.new("RGB", (80, 80), (10, 20, 30)).save(sample, format="PNG")
            api = CelerisApi(initial_files=[sample])

            response = api.start_compression(
                {"fileFormatOverrides": {str(sample.resolve()): "exe"}}
            )
            self.assertFalse(response["started"])
            self.assertIn("tidak didukung", response["error"])

    def test_file_dialog_types_are_valid_for_pywebview(self) -> None:
        for file_filter in FILE_DIALOG_TYPES:
            description, patterns = parse_file_type(file_filter)
            self.assertTrue(description)
            self.assertTrue(patterns)

    def test_pick_files_reports_added_and_skipped_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            sample = Path(tmp_dir) / "foto.jpg"
            Image.new("RGB", (60, 60), (10, 20, 30)).save(sample, format="JPEG")

            api = CelerisApi()
            api.bind_window_hooks(
                emit=lambda _e, _p: None,
                pick_files=lambda: [sample],
                pick_folder=lambda: None,
                pick_output=lambda: None,
            )

            first_pick = api.pick_files()
            second_pick = api.pick_files()

            self.assertEqual(len(first_pick["added"]), 1)
            self.assertEqual(first_pick["skippedDuplicates"], 0)
            self.assertEqual(len(second_pick["added"]), 0)
            self.assertEqual(second_pick["skippedDuplicates"], 1)

    def test_normalize_dialog_paths_handles_none_str_and_tuple(self) -> None:
        self.assertEqual(_normalize_dialog_paths(None), [])
        self.assertEqual(_normalize_dialog_paths(r"C:\a.jpg"), [Path(r"C:\a.jpg")])
        self.assertEqual(
            _normalize_dialog_paths((r"C:\a.jpg", r"C:\b.png")),
            [Path(r"C:\a.jpg"), Path(r"C:\b.png")],
        )


if __name__ == "__main__":
    unittest.main()
