"""Thread-safe controller coordinating in-app update checks, downloads, and upgrades."""

import threading
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from shrinker.formatters import format_byte_size
from shrinker.updater import (
    AppUpdater,
    DownloadProgress,
    ReleaseAsset,
    UpdateCancelledError,
    UpdateCheckResult,
    UpdateError,
    UpdateStatus,
)
from shrinker.version import GITHUB_RELEASES_PAGE_URL

EventEmitter = Callable[[str, Dict[str, Any]], None]
ExitRequester = Callable[[], None]

PROGRESS_EMIT_STEP_PERCENT = 1.0


class UpdateController:
    """Orchestrates asynchronous update lifecycle events for the desktop UI."""

    def __init__(
        self,
        updater: Optional[AppUpdater] = None,
        emit: Optional[EventEmitter] = None,
        request_exit: Optional[ExitRequester] = None,
    ) -> None:
        self._updater = updater if updater is not None else AppUpdater()
        self._emit: EventEmitter = emit if emit is not None else _noop_emit
        self._request_exit: ExitRequester = request_exit if request_exit is not None else _noop_exit
        self._lock = threading.Lock()
        self._is_checking = False
        self._is_downloading = False
        self._cancel_event = threading.Event()
        self._latest_result: Optional[UpdateCheckResult] = None
        self._downloaded_installer: Optional[Path] = None

    @property
    def is_downloading(self) -> bool:
        with self._lock:
            return self._is_downloading

    def bind_hooks(self, emit: EventEmitter, request_exit: ExitRequester) -> None:
        self._emit = emit
        self._request_exit = request_exit

    def check_for_updates(self) -> Dict[str, Any]:
        with self._lock:
            if self._is_checking or self._is_downloading:
                return {"started": False}
            self._is_checking = True

        worker = threading.Thread(target=self._run_check_worker, daemon=True)
        worker.start()
        return {"started": True}

    def start_download(self) -> Dict[str, Any]:
        asset = self._claim_download_asset()
        if asset is None:
            return {"started": False, "error": "Tidak ada pembaruan yang siap diunduh."}

        worker = threading.Thread(target=self._run_download_worker, args=(asset,), daemon=True)
        worker.start()
        return {"started": True, "assetName": asset.name}

    def cancel_download(self) -> Dict[str, bool]:
        with self._lock:
            if not self._is_downloading:
                return {"cancelling": False}
            self._cancel_event.set()
            return {"cancelling": True}

    def install_downloaded_update(self) -> Dict[str, Any]:
        with self._lock:
            installer_path = self._downloaded_installer
        if installer_path is None or not installer_path.is_file():
            return {"launched": False, "error": "File update belum selesai diunduh."}

        try:
            self._updater.launch_silent_upgrade(installer_path)
        except UpdateError as error:
            return {"launched": False, "error": str(error)}

        self._request_exit()
        return {"launched": True}

    def open_release_page(self) -> Dict[str, bool]:
        with self._lock:
            release_url = (
                self._latest_result.release_url
                if self._latest_result and self._latest_result.release_url
                else GITHUB_RELEASES_PAGE_URL
            )
        try:
            return {"opened": bool(webbrowser.open(release_url))}
        except Exception:
            return {"opened": False}

    def _claim_download_asset(self) -> Optional[ReleaseAsset]:
        with self._lock:
            if self._is_downloading:
                return None
            if self._latest_result is None or self._latest_result.asset is None:
                return None
            if self._latest_result.status != UpdateStatus.UPDATE_AVAILABLE:
                return None
            self._is_downloading = True
            self._downloaded_installer = None
            self._cancel_event.clear()
            return self._latest_result.asset

    def _run_check_worker(self) -> None:
        try:
            result = self._updater.check_for_updates()
            with self._lock:
                self._latest_result = result
            self._emit("update_checked", _serialize_check_result(result))
        finally:
            with self._lock:
                self._is_checking = False

    def _run_download_worker(self, asset: ReleaseAsset) -> None:
        last_emitted_percent = -PROGRESS_EMIT_STEP_PERCENT

        def handle_progress(progress: DownloadProgress) -> None:
            nonlocal last_emitted_percent
            is_complete = progress.total_bytes > 0 and progress.downloaded_bytes >= progress.total_bytes
            if not is_complete and (progress.percent - last_emitted_percent) < PROGRESS_EMIT_STEP_PERCENT:
                return
            last_emitted_percent = progress.percent
            self._emit("update_progress", _serialize_progress(progress))

        try:
            installer_path = self._updater.download_installer(
                asset=asset,
                on_progress=handle_progress,
                cancel_event=self._cancel_event,
            )
            with self._lock:
                self._downloaded_installer = installer_path
                version = self._latest_result.latest_version if self._latest_result else ""
            self._emit(
                "update_ready",
                {"version": version, "installerPath": str(installer_path)},
            )
        except UpdateCancelledError:
            self._emit("update_cancelled", {})
        except UpdateError as error:
            self._emit("update_error", {"message": str(error)})
        finally:
            with self._lock:
                self._is_downloading = False


def _serialize_check_result(result: UpdateCheckResult) -> Dict[str, Any]:
    asset = result.asset
    return {
        "status": result.status.value,
        "currentVersion": result.current_version,
        "latestVersion": result.latest_version,
        "releaseNotes": result.release_notes,
        "releaseUrl": result.release_url,
        "assetName": asset.name if asset else "",
        "assetSizeBytes": asset.size_bytes if asset else 0,
        "assetSizeLabel": format_byte_size(asset.size_bytes) if asset and asset.size_bytes > 0 else "",
        "hasChecksum": bool(asset and asset.sha256),
        "error": result.error_message,
    }


def _serialize_progress(progress: DownloadProgress) -> Dict[str, Any]:
    return {
        "downloadedBytes": progress.downloaded_bytes,
        "totalBytes": progress.total_bytes,
        "downloadedLabel": format_byte_size(progress.downloaded_bytes),
        "totalLabel": format_byte_size(progress.total_bytes) if progress.total_bytes > 0 else "",
        "percent": progress.percent,
    }


def _noop_emit(_event_name: str, _payload: Dict[str, Any]) -> None:
    return


def _noop_exit() -> None:
    return
