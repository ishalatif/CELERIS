"""Python-to-WebView API bridge for Celeris desktop application."""

import json
import os
import subprocess
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from shrinker.engine import CompressionEngine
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
from shrinker.ui.update_controller import ExitRequester, UpdateController
from shrinker.updater import AppUpdater
from shrinker.version import APP_NAME, APP_VERSION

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

EventEmitter = Callable[[str, Dict[str, Any]], None]
FilePicker = Callable[[], List[Path]]
FolderPicker = Callable[[], Optional[Path]]


class CelerisApi:
    """Exposes clean, thread-safe file compression operations to the WebView UI."""

    def __init__(
        self,
        initial_files: Iterable[Path] = (),
        engine: Optional[CompressionEngine] = None,
        updater: Optional[AppUpdater] = None,
    ) -> None:
        self._engine = engine if engine is not None else CompressionEngine()
        self._update_controller = UpdateController(updater=updater)
        self._files: List[Path] = []
        self._file_set: set[Path] = set()
        self._cancel_event = threading.Event()
        self._is_running = False
        self._last_output_dir: Optional[Path] = None
        self._emit: EventEmitter = _noop_emitter
        self._pick_files_dialog: Optional[FilePicker] = None
        self._pick_folder_dialog: Optional[FolderPicker] = None
        self._pick_output_dialog: Optional[FolderPicker] = None

        self._collect_paths(initial_files)

    def bind_window_hooks(
        self,
        emit: EventEmitter,
        pick_files: FilePicker,
        pick_folder: FolderPicker,
        pick_output: FolderPicker,
        request_exit: Optional[ExitRequester] = None,
    ) -> None:
        self._emit = emit
        self._pick_files_dialog = pick_files
        self._pick_folder_dialog = pick_folder
        self._pick_output_dialog = pick_output
        self._update_controller.bind_hooks(
            emit=emit,
            request_exit=request_exit if request_exit is not None else _noop_exit,
        )

    def get_initial_state(self) -> Dict[str, Any]:
        return {
            "appName": APP_NAME,
            "appVersion": APP_VERSION,
            "files": [self._serialize_queued_file(path) for path in self._files],
            "isRunning": self._is_running,
            "lastOutputDir": str(self._last_output_dir) if self._last_output_dir else "",
        }

    def pick_files(self) -> Dict[str, Any]:
        if self._is_running or self._pick_files_dialog is None:
            return {"added": [], "skippedDuplicates": 0}
        try:
            selected = self._pick_files_dialog()
        except Exception as error:
            return {"added": [], "skippedDuplicates": 0, "error": str(error)}
        added, skipped = self._collect_paths(selected)
        return {
            "added": [self._serialize_queued_file(path) for path in added],
            "skippedDuplicates": skipped,
        }

    def pick_folder(self) -> Dict[str, Any]:
        if self._is_running or self._pick_folder_dialog is None:
            return {"added": [], "skippedDuplicates": 0}
        try:
            folder = self._pick_folder_dialog()
        except Exception as error:
            return {"added": [], "skippedDuplicates": 0, "error": str(error)}
        if folder is None:
            return {"added": [], "skippedDuplicates": 0}
        added, skipped = self._collect_paths([folder])
        return {
            "added": [self._serialize_queued_file(path) for path in added],
            "skippedDuplicates": skipped,
        }

    def pick_output_folder(self) -> Dict[str, str]:
        if self._is_running or self._pick_output_dialog is None:
            return {"path": ""}
        try:
            folder = self._pick_output_dialog()
        except Exception as error:
            return {"path": "", "error": str(error)}
        return {"path": str(folder) if folder is not None else ""}

    def add_paths(self, raw_paths: List[str]) -> Dict[str, Any]:
        if self._is_running:
            return {"added": [], "skippedDuplicates": 0}
        added, skipped = self._collect_paths(Path(item) for item in raw_paths if item)
        serialized = [self._serialize_queued_file(path) for path in added]
        if serialized:
            self._emit("files_added", {"files": serialized})
        return {"added": serialized, "skippedDuplicates": skipped}

    def remove_file(self, raw_path: str) -> Dict[str, bool]:
        if self._is_running:
            return {"removed": False}
        resolved = Path(raw_path).resolve()
        if resolved not in self._file_set:
            return {"removed": False}
        self._file_set.remove(resolved)
        self._files = [item for item in self._files if item != resolved]
        return {"removed": True}

    def clear_files(self) -> Dict[str, bool]:
        if self._is_running:
            return {"cleared": False}
        self._files.clear()
        self._file_set.clear()
        return {"cleared": True}

    def start_compression(self, config: Dict[str, Any]) -> Dict[str, Any]:
        if self._is_running:
            return {"started": False, "error": "Kompresi sedang berjalan."}
        if not self._files:
            return {"started": False, "error": "Tambahkan file terlebih dahulu."}

        options, overrides, error = _parse_start_config(config)
        if error is not None or options is None:
            return {"started": False, "error": error or "Pengaturan tidak valid."}

        self._launch_worker(list(self._files), options, overrides)
        return {"started": True, "total": len(self._files)}

    def cancel_compression(self) -> Dict[str, bool]:
        if not self._is_running:
            return {"cancelling": False}
        self._cancel_event.set()
        return {"cancelling": True}

    def reveal_in_explorer(self, raw_path: str) -> Dict[str, bool]:
        target = Path(raw_path)
        if not target.exists():
            return {"opened": False}
        return {"opened": _open_windows_explorer(target)}

    def open_last_output_folder(self) -> Dict[str, bool]:
        if self._last_output_dir is None or not self._last_output_dir.exists():
            return {"opened": False}
        return {"opened": _open_windows_explorer(self._last_output_dir)}

    def check_for_updates(self) -> Dict[str, Any]:
        return self._update_controller.check_for_updates()

    def start_update_download(self) -> Dict[str, Any]:
        if self._is_running:
            return {"started": False, "error": "Tunggu proses kompresi selesai sebelum memperbarui."}
        return self._update_controller.start_download()

    def cancel_update_download(self) -> Dict[str, bool]:
        return self._update_controller.cancel_download()

    def install_downloaded_update(self) -> Dict[str, Any]:
        if self._is_running:
            return {"launched": False, "error": "Tunggu proses kompresi selesai sebelum memasang update."}
        return self._update_controller.install_downloaded_update()

    def open_release_page(self) -> Dict[str, bool]:
        return self._update_controller.open_release_page()

    def _launch_worker(
        self,
        file_paths: List[Path],
        options: CompressionOptions,
        format_overrides: Dict[str, str],
    ) -> None:
        self._is_running = True
        self._cancel_event.clear()
        worker = threading.Thread(
            target=self._run_compression_worker,
            args=(file_paths, options, format_overrides),
            daemon=True,
        )
        worker.start()

    def _run_compression_worker(
        self,
        file_paths: List[Path],
        options: CompressionOptions,
        format_overrides: Dict[str, str],
    ) -> None:
        results: List[CompressionResult] = []
        total = len(file_paths)

        try:
            for index, file_path in enumerate(file_paths, start=1):
                if self._cancel_event.is_set():
                    break
                self._emit("file_start", {"path": str(file_path), "index": index, "total": total})
                file_options = _apply_file_override(
                    options,
                    self._engine.classify_file(file_path),
                    format_overrides.get(str(file_path)),
                )
                result = self._engine.compress_file(file_path, file_options)
                results.append(result)
                if result.output_path is not None:
                    self._last_output_dir = result.output_path.parent
                self._emit(
                    "file_done",
                    {
                        "index": index,
                        "total": total,
                        "result": _serialize_result(result),
                    },
                )
        finally:
            self._is_running = False
            self._emit("batch_done", _build_batch_summary(results, self._cancel_event.is_set(), self._last_output_dir))

    def _collect_paths(self, raw_paths: Iterable[Path]) -> tuple[List[Path], int]:
        added: List[Path] = []
        skipped_duplicates = 0
        for candidate in raw_paths:
            for file_path in _expand_candidate_path(candidate):
                resolved = file_path.resolve()
                if resolved in self._file_set:
                    skipped_duplicates += 1
                    continue
                self._file_set.add(resolved)
                self._files.append(resolved)
                added.append(resolved)
        return added, skipped_duplicates

    def _serialize_queued_file(self, file_path: Path) -> Dict[str, Any]:
        category = self._engine.classify_file(file_path)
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


def _expand_candidate_path(candidate: Path) -> List[Path]:
    if candidate.is_file():
        return [candidate]
    if candidate.is_dir():
        return sorted(entry for entry in candidate.iterdir() if entry.is_file())
    return []


def _parse_start_config(
    config: Dict[str, Any],
) -> tuple[Optional[CompressionOptions], Dict[str, str], Optional[str]]:
    try:
        preset = CompressionPreset(config.get("preset", CompressionPreset.BALANCED.value))
        archive_format = ArchiveFormat(config.get("archiveFormat", ArchiveFormat.ZIP.value))
        image_format = ImageOutputFormat(config.get("imageFormat", ImageOutputFormat.ORIGINAL.value))
        pdf_format = PdfOutputFormat(config.get("pdfFormat", PdfOutputFormat.ORIGINAL.value))
        target_bytes = _parse_optional_target(config)
        output_dir = _parse_optional_output_dir(config)
        overrides = _parse_format_overrides(config.get("fileFormatOverrides"))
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
        ),
        overrides,
        None,
    )


VALID_OVERRIDE_FORMATS = frozenset(
    {fmt.value for fmt in ImageOutputFormat} | {fmt.value for fmt in PdfOutputFormat}
)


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


def _apply_file_override(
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


def _parse_optional_target(config: Dict[str, Any]) -> Optional[int]:
    if not config.get("targetEnabled", False):
        return None
    raw_value = str(config.get("targetValue", "")).strip()
    unit = str(config.get("targetUnit", "KB"))
    parsed = parse_target_size_bytes(raw_value, unit)
    if parsed is None:
        raise ValueError("Masukkan angka target ukuran yang valid (contoh: 500).")
    return parsed


def _parse_optional_output_dir(config: Dict[str, Any]) -> Optional[Path]:
    if config.get("outputMode", "same") != "custom":
        return None
    raw_dir = str(config.get("outputDir", "")).strip()
    if not raw_dir:
        raise ValueError("Pilih folder output khusus terlebih dahulu.")
    return Path(raw_dir)


def _serialize_result(result: CompressionResult) -> Dict[str, Any]:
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


def _build_batch_summary(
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


def _open_windows_explorer(target: Path) -> bool:
    try:
        if target.is_file():
            subprocess.Popen(["explorer", "/select,", str(target)])
        else:
            os.startfile(str(target))
        return True
    except Exception:
        return False


def _noop_emitter(_event_name: str, _payload: Dict[str, Any]) -> None:
    return


def _noop_exit() -> None:
    return


def format_js_dispatch(event_name: str, payload: Dict[str, Any]) -> str:
    encoded_event = json.dumps(event_name)
    encoded_payload = json.dumps(payload, ensure_ascii=False)
    return f"window.__celerisReceive && window.__celerisReceive({encoded_event}, {encoded_payload});"
