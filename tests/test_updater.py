"""Unit tests for the Celeris in-app auto-updater and bridge update lifecycle."""

import hashlib
import io
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from typing import Any, Dict, List, Tuple

from shrinker.ui.bridge import CelerisApi
from shrinker.updater import (
    SILENT_INSTALLER_FLAGS,
    AppUpdater,
    DownloadProgress,
    ReleaseAsset,
    UpdateCancelledError,
    UpdateError,
    UpdateStatus,
    is_newer_version,
    parse_sha256_for_filename,
    parse_version,
)


class _FakeHttpResponse:
    def __init__(self, body: bytes, headers: Dict[str, str] | None = None) -> None:
        self._stream = io.BytesIO(body)
        self.headers = headers if headers is not None else {"Content-Length": str(len(body))}

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        return


class VersionParsingTest(unittest.TestCase):
    def test_parse_version_handles_prefix_and_prerelease_suffix(self) -> None:
        self.assertEqual(parse_version("v2.2.0"), (2, 2, 0))
        self.assertEqual(parse_version("V2.10.3-beta.1"), (2, 10, 3))
        self.assertEqual(parse_version(""), (0,))

    def test_is_newer_version_compares_numeric_segments(self) -> None:
        self.assertTrue(is_newer_version("v2.3.0", "2.2.0"))
        self.assertTrue(is_newer_version("2.10.0", "2.2.0"))
        self.assertFalse(is_newer_version("2.2.0", "2.2.0"))
        self.assertFalse(is_newer_version("2.2", "2.2.0"))
        self.assertFalse(is_newer_version("2.1.9", "2.2.0"))

    def test_parse_sha256_for_filename_matches_valid_entries(self) -> None:
        digest = "a" * 64
        checksum_text = f"invalidhash  Celeris-Setup-2.3.0.exe\n{digest}  *Celeris-Setup-2.3.0.exe\n"
        self.assertEqual(
            parse_sha256_for_filename(checksum_text, "celeris-setup-2.3.0.exe"),
            digest,
        )
        self.assertEqual(parse_sha256_for_filename(checksum_text, "other.exe"), "")


class AppUpdaterTest(unittest.TestCase):
    def test_check_for_updates_returns_asset_and_checksum_when_newer_available(self) -> None:
        installer_bytes = b"fake-installer-binary"
        expected_hash = hashlib.sha256(installer_bytes).hexdigest()
        release_payload = {
            "tag_name": "v2.3.0",
            "html_url": "https://github.com/ishalatif/CELERIS/releases/tag/v2.3.0",
            "body": "Perbaikan performa dan auto-updater.",
            "assets": [
                {
                    "name": "Celeris-Setup-2.3.0.exe",
                    "browser_download_url": "https://github.com/ishalatif/CELERIS/releases/download/v2.3.0/Celeris-Setup-2.3.0.exe",
                    "size": len(installer_bytes),
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://github.com/ishalatif/CELERIS/releases/download/v2.3.0/SHA256SUMS.txt",
                    "size": 90,
                },
            ],
        }

        def fake_opener(request: Any, _timeout: int) -> _FakeHttpResponse:
            if request.full_url.endswith("SHA256SUMS.txt"):
                return _FakeHttpResponse(f"{expected_hash}  Celeris-Setup-2.3.0.exe\n".encode("utf-8"))
            return _FakeHttpResponse(json.dumps(release_payload).encode("utf-8"))

        updater = AppUpdater(current_version="2.2.0", url_opener=fake_opener)
        result = updater.check_for_updates()

        self.assertEqual(result.status, UpdateStatus.UPDATE_AVAILABLE)
        self.assertEqual(result.latest_version, "2.3.0")
        self.assertIsNotNone(result.asset)
        assert result.asset is not None
        self.assertEqual(result.asset.name, "Celeris-Setup-2.3.0.exe")
        self.assertEqual(result.asset.sha256, expected_hash)

    def test_check_for_updates_returns_up_to_date_for_same_version(self) -> None:
        payload = {"tag_name": "v2.2.0", "assets": []}
        updater = AppUpdater(
            current_version="2.2.0",
            url_opener=lambda _req, _t: _FakeHttpResponse(json.dumps(payload).encode("utf-8")),
        )

        result = updater.check_for_updates()
        self.assertEqual(result.status, UpdateStatus.UP_TO_DATE)
        self.assertIsNone(result.asset)

    def test_check_for_updates_rejects_untrusted_download_host(self) -> None:
        payload = {
            "tag_name": "v2.3.0",
            "assets": [
                {
                    "name": "Celeris-Setup-2.3.0.exe",
                    "browser_download_url": "https://evil.example.com/Celeris-Setup-2.3.0.exe",
                    "size": 100,
                }
            ],
        }
        updater = AppUpdater(
            current_version="2.2.0",
            url_opener=lambda _req, _t: _FakeHttpResponse(json.dumps(payload).encode("utf-8")),
        )

        result = updater.check_for_updates()
        self.assertEqual(result.status, UpdateStatus.FAILED)
        self.assertIn("tidak diizinkan", result.error_message)

    def test_check_for_updates_handles_network_error(self) -> None:
        def failing_opener(_request: Any, _timeout: int) -> Any:
            raise urllib.error.URLError("offline")

        updater = AppUpdater(current_version="2.2.0", url_opener=failing_opener)
        result = updater.check_for_updates()

        self.assertEqual(result.status, UpdateStatus.FAILED)
        self.assertIn("Tidak dapat terhubung", result.error_message)

    def test_download_installer_verifies_sha256_and_reports_progress(self) -> None:
        installer_bytes = b"CelerisInstallerPayload" * 5000
        expected_hash = hashlib.sha256(installer_bytes).hexdigest()
        asset = ReleaseAsset(
            name="Celeris-Setup-2.3.0.exe",
            download_url="https://github.com/ishalatif/CELERIS/releases/download/v2.3.0/Celeris-Setup-2.3.0.exe",
            size_bytes=len(installer_bytes),
            sha256=expected_hash,
        )
        progress_updates: List[DownloadProgress] = []

        with tempfile.TemporaryDirectory() as tmp_dir:
            updater = AppUpdater(
                staging_dir=Path(tmp_dir),
                url_opener=lambda _req, _t: _FakeHttpResponse(installer_bytes),
            )
            downloaded = updater.download_installer(asset, on_progress=progress_updates.append)

            self.assertTrue(downloaded.is_file())
            self.assertEqual(downloaded.read_bytes(), installer_bytes)
            self.assertGreaterEqual(len(progress_updates), 1)
            self.assertEqual(progress_updates[-1].percent, 100.0)
            self.assertFalse(downloaded.with_suffix(".exe.part").exists())

    def test_download_installer_rejects_corrupted_checksum_and_cleans_partial(self) -> None:
        asset = ReleaseAsset(
            name="Celeris-Setup-2.3.0.exe",
            download_url="https://github.com/ishalatif/CELERIS/releases/download/v2.3.0/Celeris-Setup-2.3.0.exe",
            size_bytes=12,
            sha256="0" * 64,
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            staging = Path(tmp_dir)
            updater = AppUpdater(
                staging_dir=staging,
                url_opener=lambda _req, _t: _FakeHttpResponse(b"actual-bytes"),
            )
            with self.assertRaises(UpdateError):
                updater.download_installer(asset)
            self.assertEqual(list(staging.iterdir()), [])

    def test_download_installer_supports_cancellation(self) -> None:
        asset = ReleaseAsset(
            name="Celeris-Setup-2.3.0.exe",
            download_url="https://github.com/ishalatif/CELERIS/releases/download/v2.3.0/Celeris-Setup-2.3.0.exe",
            size_bytes=1024,
        )
        cancel_event = threading.Event()
        cancel_event.set()

        with tempfile.TemporaryDirectory() as tmp_dir:
            staging = Path(tmp_dir)
            updater = AppUpdater(
                staging_dir=staging,
                url_opener=lambda _req, _t: _FakeHttpResponse(b"x" * 1024),
            )
            with self.assertRaises(UpdateCancelledError):
                updater.download_installer(asset, cancel_event=cancel_event)
            self.assertEqual(list(staging.iterdir()), [])

    def test_launch_silent_upgrade_passes_inno_silent_flags(self) -> None:
        launched_commands: List[List[str]] = []

        with tempfile.TemporaryDirectory() as tmp_dir:
            installer = Path(tmp_dir) / "Celeris-Setup-2.3.0.exe"
            installer.write_bytes(b"exe")

            updater = AppUpdater(process_launcher=launched_commands.append)
            updater.launch_silent_upgrade(installer)

            self.assertEqual(launched_commands, [[str(installer), *SILENT_INSTALLER_FLAGS]])


class BridgeUpdateLifecycleTest(unittest.TestCase):
    def test_bridge_runs_check_download_and_silent_install_with_exit_hook(self) -> None:
        installer_bytes = b"Celeris-Update-Binary" * 100
        expected_hash = hashlib.sha256(installer_bytes).hexdigest()
        release_payload = {
            "tag_name": "v2.4.0",
            "html_url": "https://github.com/ishalatif/CELERIS/releases/tag/v2.4.0",
            "body": "Rilis terbaru.",
            "assets": [
                {
                    "name": "Celeris-Setup-2.4.0.exe",
                    "browser_download_url": "https://github.com/ishalatif/CELERIS/releases/download/v2.4.0/Celeris-Setup-2.4.0.exe",
                    "size": len(installer_bytes),
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": "https://github.com/ishalatif/CELERIS/releases/download/v2.4.0/SHA256SUMS.txt",
                    "size": 90,
                },
            ],
        }

        def fake_opener(request: Any, _timeout: int) -> _FakeHttpResponse:
            if request.full_url.endswith(".exe"):
                return _FakeHttpResponse(installer_bytes)
            if request.full_url.endswith("SHA256SUMS.txt"):
                return _FakeHttpResponse(f"{expected_hash}  Celeris-Setup-2.4.0.exe\n".encode("utf-8"))
            return _FakeHttpResponse(json.dumps(release_payload).encode("utf-8"))

        launched_commands: List[List[str]] = []
        events: List[Tuple[str, Dict[str, Any]]] = []
        checked_event = threading.Event()
        ready_event = threading.Event()
        exit_called = threading.Event()

        def capture(event_name: str, payload: Dict[str, Any]) -> None:
            events.append((event_name, payload))
            if event_name == "update_checked":
                checked_event.set()
            if event_name == "update_ready":
                ready_event.set()

        with tempfile.TemporaryDirectory() as tmp_dir:
            updater = AppUpdater(
                current_version="2.2.0",
                staging_dir=Path(tmp_dir),
                url_opener=fake_opener,
                process_launcher=launched_commands.append,
            )
            api = CelerisApi(updater=updater)
            api.bind_window_hooks(
                emit=capture,
                pick_files=lambda: [],
                pick_folder=lambda: None,
                pick_output=lambda: None,
                request_exit=exit_called.set,
            )

            self.assertTrue(api.check_for_updates()["started"])
            self.assertTrue(checked_event.wait(timeout=5))

            self.assertTrue(api.start_update_download()["started"])
            self.assertTrue(ready_event.wait(timeout=5))

            install_response = api.install_downloaded_update()
            self.assertTrue(install_response["launched"])
            self.assertTrue(exit_called.is_set())
            self.assertEqual(len(launched_commands), 1)
            self.assertIn("/SILENT", launched_commands[0])


class InstallerScriptConfigTest(unittest.TestCase):
    def test_inno_setup_script_supports_silent_upgrade_and_relaunch(self) -> None:
        iss_path = Path(__file__).resolve().parent.parent / "installer" / "celeris.iss"
        content = iss_path.read_text(encoding="utf-8")

        self.assertIn("#ifndef AppVersion", content)
        self.assertIn("CloseApplications=force", content)
        self.assertIn("RestartApplications=yes", content)
        self.assertIn("skipifnotsilent", content)


if __name__ == "__main__":
    unittest.main()
