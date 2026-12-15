"""Unit tests for the Celeris Python-WebView bridge API."""

import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

from shrinker.ui.bridge import CelerisApi, format_js_dispatch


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


if __name__ == "__main__":
    unittest.main()
