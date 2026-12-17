"""In-app auto-updater backed by GitHub Releases and Inno Setup silent upgrades."""

import hashlib
import json
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

from shrinker.version import (
    APP_NAME,
    APP_VERSION,
    GITHUB_RELEASES_API_URL,
    GITHUB_RELEASES_PAGE_URL,
)

REQUEST_TIMEOUT_SECONDS = 15
DOWNLOAD_TIMEOUT_SECONDS = 60
DOWNLOAD_CHUNK_BYTES = 64 * 1024
UPDATE_STAGING_DIRNAME = "CelerisUpdater"
CHECKSUM_ASSET_NAME = "sha256sums.txt"
INSTALLER_PREFIX = "celeris-setup-"
SILENT_INSTALLER_FLAGS = (
    "/SILENT",
    "/CLOSEAPPLICATIONS",
    "/RESTARTAPPLICATIONS",
    "/SP-",
)
ALLOWED_DOWNLOAD_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
)

ProgressCallback = Callable[["DownloadProgress"], None]
UrlOpener = Callable[[urllib.request.Request, int], Any]
ProcessLauncher = Callable[[list[str]], Any]


class UpdateStatus(str, Enum):
    UP_TO_DATE = "up_to_date"
    UPDATE_AVAILABLE = "update_available"
    FAILED = "failed"


class UpdateError(RuntimeError):
    """Domain error raised when checking, downloading, or launching an update fails."""


class UpdateCancelledError(UpdateError):
    """Raised when the user cancels an active installer download."""


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    download_url: str
    size_bytes: int
    sha256: str = ""


@dataclass(frozen=True)
class UpdateCheckResult:
    status: UpdateStatus
    current_version: str
    latest_version: str = ""
    release_notes: str = ""
    release_url: str = GITHUB_RELEASES_PAGE_URL
    asset: Optional[ReleaseAsset] = None
    error_message: str = ""


@dataclass(frozen=True)
class DownloadProgress:
    downloaded_bytes: int
    total_bytes: int
    percent: float


class AppUpdater:
    """Checks GitHub Releases, downloads verified installers, and launches silent upgrades."""

    def __init__(
        self,
        current_version: str = APP_VERSION,
        api_url: str = GITHUB_RELEASES_API_URL,
        staging_dir: Optional[Path] = None,
        url_opener: Optional[UrlOpener] = None,
        process_launcher: Optional[ProcessLauncher] = None,
    ) -> None:
        self._current_version = current_version
        self._api_url = api_url
        self._staging_dir = staging_dir or (Path(tempfile.gettempdir()) / UPDATE_STAGING_DIRNAME)
        self._open_url = url_opener or _default_open_url
        self._launch_process = process_launcher or _default_launch_process

    @property
    def current_version(self) -> str:
        return self._current_version

    def check_for_updates(self) -> UpdateCheckResult:
        try:
            payload = self._fetch_latest_release_payload()
            return self._evaluate_release_payload(payload)
        except UpdateError as error:
            return _failed_check_result(self._current_version, str(error))

    def download_installer(
        self,
        asset: ReleaseAsset,
        on_progress: Optional[ProgressCallback] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> Path:
        _validate_download_url(asset.download_url)
        self._staging_dir.mkdir(parents=True, exist_ok=True)
        destination = self._staging_dir / _safe_filename(asset.name)
        partial_path = destination.with_suffix(destination.suffix + ".part")

        try:
            actual_hash = self._stream_to_file(
                asset=asset,
                target_path=partial_path,
                on_progress=on_progress,
                cancel_event=cancel_event,
            )
            _verify_checksum(actual_hash, asset.sha256)
            partial_path.replace(destination)
            return destination
        except Exception:
            _remove_file_silently(partial_path)
            raise

    def launch_silent_upgrade(self, installer_path: Path) -> None:
        if not installer_path.is_file():
            raise UpdateError("File installer update tidak ditemukan.")
        command = [str(installer_path), *SILENT_INSTALLER_FLAGS]
        try:
            self._launch_process(command)
        except OSError as error:
            raise UpdateError(f"Gagal menjalankan installer update: {error}") from error

    def _fetch_latest_release_payload(self) -> Dict[str, Any]:
        request = _build_request(self._api_url, accept="application/vnd.github+json")
        raw_bytes = self._read_url_bytes(request, REQUEST_TIMEOUT_SECONDS)
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise UpdateError("Respon server update tidak valid.") from error
        if not isinstance(parsed, dict):
            raise UpdateError("Format informasi rilis tidak dikenali.")
        return parsed

    def _evaluate_release_payload(self, payload: Dict[str, Any]) -> UpdateCheckResult:
        raw_tag = str(payload.get("tag_name") or "").strip()
        latest_version = normalize_version_string(raw_tag)
        if not latest_version:
            raise UpdateError("Nomor versi rilis terbaru tidak ditemukan.")

        release_url = str(payload.get("html_url") or GITHUB_RELEASES_PAGE_URL)
        release_notes = _summarize_release_notes(str(payload.get("body") or ""))

        if not is_newer_version(latest_version, self._current_version):
            return UpdateCheckResult(
                status=UpdateStatus.UP_TO_DATE,
                current_version=self._current_version,
                latest_version=latest_version,
                release_url=release_url,
            )

        asset = self._resolve_installer_asset(payload.get("assets"))
        return UpdateCheckResult(
            status=UpdateStatus.UPDATE_AVAILABLE,
            current_version=self._current_version,
            latest_version=latest_version,
            release_notes=release_notes,
            release_url=release_url,
            asset=asset,
        )

    def _resolve_installer_asset(self, raw_assets: Any) -> ReleaseAsset:
        if not isinstance(raw_assets, list):
            raise UpdateError("Installer Windows tidak ditemukan pada rilis terbaru.")
        installer_entry = _select_installer_entry(raw_assets)
        if installer_entry is None:
            raise UpdateError("File installer Windows (.exe) belum tersedia pada rilis terbaru.")

        asset_name = str(installer_entry.get("name") or "").strip()
        download_url = str(installer_entry.get("browser_download_url") or "").strip()
        size_bytes = int(installer_entry.get("size") or 0)
        _validate_download_url(download_url)

        expected_sha256 = self._fetch_optional_checksum(raw_assets, asset_name)
        return ReleaseAsset(
            name=asset_name,
            download_url=download_url,
            size_bytes=size_bytes,
            sha256=expected_sha256,
        )

    def _fetch_optional_checksum(self, raw_assets: list[Any], installer_name: str) -> str:
        checksum_url = _find_checksum_asset_url(raw_assets)
        if not checksum_url:
            return ""
        try:
            _validate_download_url(checksum_url)
            request = _build_request(checksum_url, accept="text/plain")
            content = self._read_url_bytes(request, REQUEST_TIMEOUT_SECONDS).decode("utf-8", errors="ignore")
            return parse_sha256_for_filename(content, installer_name)
        except UpdateError:
            return ""

    def _read_url_bytes(self, request: urllib.request.Request, timeout_seconds: int) -> bytes:
        try:
            with self._open_url(request, timeout_seconds) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            raise UpdateError(_format_http_error(error.code)) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpdateError("Tidak dapat terhubung ke server update. Periksa koneksi internet.") from error

    def _stream_to_file(
        self,
        asset: ReleaseAsset,
        target_path: Path,
        on_progress: Optional[ProgressCallback],
        cancel_event: Optional[threading.Event],
    ) -> str:
        request = _build_request(asset.download_url, accept="application/octet-stream")
        hasher = hashlib.sha256()
        downloaded = 0

        try:
            with self._open_url(request, DOWNLOAD_TIMEOUT_SECONDS) as response, target_path.open("wb") as handle:
                total_bytes = _resolve_total_bytes(response, asset.size_bytes)
                while True:
                    _ensure_not_cancelled(cancel_event)
                    chunk = response.read(DOWNLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    handle.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    _emit_progress(on_progress, downloaded, total_bytes)
        except UpdateCancelledError:
            raise
        except urllib.error.HTTPError as error:
            raise UpdateError(_format_http_error(error.code)) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpdateError("Unduhan update terputus. Silakan coba lagi.") from error

        if downloaded == 0:
            raise UpdateError("File installer yang diunduh kosong.")
        return hasher.hexdigest()


def normalize_version_string(raw_version: str) -> str:
    cleaned = raw_version.strip().lstrip("vV")
    match = re.match(r"(\d+(?:\.\d+)*)", cleaned)
    return match.group(1) if match else ""


def parse_version(raw_version: str) -> Tuple[int, ...]:
    normalized = normalize_version_string(raw_version)
    if not normalized:
        return (0,)
    return tuple(int(part) for part in normalized.split("."))


def is_newer_version(latest_version: str, current_version: str) -> bool:
    latest_parts = parse_version(latest_version)
    current_parts = parse_version(current_version)
    width = max(len(latest_parts), len(current_parts))
    padded_latest = latest_parts + (0,) * (width - len(latest_parts))
    padded_current = current_parts + (0,) * (width - len(current_parts))
    return padded_latest > padded_current


def parse_sha256_for_filename(checksum_text: str, filename: str) -> str:
    target_lower = filename.strip().lower()
    for line in checksum_text.splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        candidate_hash = parts[0].lower()
        candidate_name = parts[-1].lstrip("*").strip().lower()
        if candidate_name == target_lower and re.fullmatch(r"[0-9a-f]{64}", candidate_hash):
            return candidate_hash
    return ""


def _select_installer_entry(assets: Iterable[Any]) -> Optional[Dict[str, Any]]:
    fallback: Optional[Dict[str, Any]] = None
    for entry in assets:
        if not isinstance(entry, dict):
            continue
        name_lower = str(entry.get("name") or "").strip().lower()
        if not name_lower.endswith(".exe"):
            continue
        if name_lower.startswith(INSTALLER_PREFIX):
            return entry
        if fallback is None:
            fallback = entry
    return fallback


def _find_checksum_asset_url(assets: Iterable[Any]) -> str:
    for entry in assets:
        if not isinstance(entry, dict):
            continue
        name_lower = str(entry.get("name") or "").strip().lower()
        if name_lower == CHECKSUM_ASSET_NAME:
            return str(entry.get("browser_download_url") or "").strip()
    return ""


def _validate_download_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    is_allowed_host = any(host == allowed or host.endswith(f".{allowed}") for allowed in ALLOWED_DOWNLOAD_HOSTS)
    if parsed.scheme != "https" or not is_allowed_host:
        raise UpdateError("Sumber unduhan update tidak diizinkan.")


def _verify_checksum(actual_sha256: str, expected_sha256: str) -> None:
    if not expected_sha256:
        return
    if actual_sha256.lower() != expected_sha256.lower():
        raise UpdateError("Verifikasi keamanan (SHA-256) file update gagal.")


def _resolve_total_bytes(response: Any, fallback_size: int) -> int:
    headers = getattr(response, "headers", None)
    raw_length = headers.get("Content-Length") if headers is not None else None
    if raw_length and str(raw_length).isdigit():
        return int(raw_length)
    return max(0, fallback_size)


def _emit_progress(
    on_progress: Optional[ProgressCallback],
    downloaded_bytes: int,
    total_bytes: int,
) -> None:
    if on_progress is None:
        return
    percent = min(100.0, (downloaded_bytes / total_bytes) * 100.0) if total_bytes > 0 else 0.0
    on_progress(
        DownloadProgress(
            downloaded_bytes=downloaded_bytes,
            total_bytes=total_bytes,
            percent=round(percent, 1),
        )
    )


def _ensure_not_cancelled(cancel_event: Optional[threading.Event]) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise UpdateCancelledError("Unduhan update dibatalkan.")


def _safe_filename(raw_name: str) -> str:
    base_name = Path(raw_name).name
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", base_name)
    return sanitized or "Celeris-Setup.exe"


def _summarize_release_notes(raw_notes: str, max_length: int = 220) -> str:
    compact = re.sub(r"\s+", " ", raw_notes).strip()
    if len(compact) <= max_length:
        return compact
    return compact[: max_length - 1].rstrip() + "…"


def _failed_check_result(current_version: str, message: str) -> UpdateCheckResult:
    return UpdateCheckResult(
        status=UpdateStatus.FAILED,
        current_version=current_version,
        error_message=message,
    )


def _format_http_error(status_code: int) -> str:
    if status_code == 404:
        return "Belum ada rilis resmi yang dipublikasikan."
    if status_code == 403:
        return "Batas permintaan GitHub tercapai. Coba lagi beberapa menit lagi."
    return f"Server update merespons kode kesalahan HTTP {status_code}."


def _build_request(url: str, accept: str) -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            "Accept": accept,
        },
    )


def _default_open_url(request: urllib.request.Request, timeout_seconds: int) -> Any:
    return urllib.request.urlopen(request, timeout=timeout_seconds)


def _default_launch_process(command: list[str]) -> Any:
    creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    return subprocess.Popen(command, creationflags=creation_flags, close_fds=True)


def _remove_file_silently(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        return
