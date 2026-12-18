"""Python-to-WebView API bridge for Celeris desktop application."""

import concurrent.futures
import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from shrinker.engine import CompressionEngine
from shrinker.formatters import format_byte_size
from shrinker.logging_config import resolve_log_directory
from shrinker.models import CompressionOptions, CompressionResult
from shrinker.pdf_merger import is_mergeable_to_pdf, merge_files_to_pdf, split_pdf_pages
from shrinker.preview import build_preview_asset
from shrinker.ui.serializers import (
    apply_file_override,
    build_batch_summary,
    parse_optional_output_dir,
    parse_start_config,
    serialize_preview_asset,
    serialize_queued_file,
    serialize_result,
)
from shrinker.ui.update_controller import ExitRequester, UpdateController
from shrinker.updater import AppUpdater
from shrinker.version import APP_NAME, APP_VERSION

MAX_PARALLEL_WORKERS = 4
IGNORED_SUBFOLDER_NAMES = frozenset({".git", "__pycache__", "node_modules", ".venv"})

EventEmitter = Callable[[str, Dict[str, Any]], None]
FilePicker = Callable[[], List[Path]]
FolderPicker = Callable[[], Optional[Path]]


class CelerisApi:
    """Exposes clean, thread-safe file compression and PDF tools to the WebView UI."""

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
        self._include_subfolders = True
        self._cancel_event = threading.Event()
        self._emit_lock = threading.Lock()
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
            emit=self._safe_emit,
            request_exit=request_exit if request_exit is not None else _noop_exit,
        )

    def get_initial_state(self) -> Dict[str, Any]:
        return {
            "appName": APP_NAME,
            "appVersion": APP_VERSION,
            "files": [self._serialize_file(path) for path in self._files],
            "isRunning": self._is_running,
            "lastOutputDir": str(self._last_output_dir) if self._last_output_dir else "",
            "folderScanMode": "recursive" if self._include_subfolders else "top_level",
        }

    def set_folder_scan_mode(self, mode: str) -> Dict[str, str]:
        self._include_subfolders = mode != "top_level"
        resolved = "recursive" if self._include_subfolders else "top_level"
        return {"folderScanMode": resolved}

    def pick_files(self) -> Dict[str, Any]:
        if self._is_running or self._pick_files_dialog is None:
            return {"added": [], "skippedDuplicates": 0}
        try:
            selected = self._pick_files_dialog()
        except Exception as error:
            return {"added": [], "skippedDuplicates": 0, "error": str(error)}
        added, skipped = self._collect_paths(selected)
        return {
            "added": [self._serialize_file(path) for path in added],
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
            "added": [self._serialize_file(path) for path in added],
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
        serialized = [self._serialize_file(path) for path in added]
        if serialized:
            self._safe_emit("files_added", {"files": serialized})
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

    def move_file_up(self, raw_path: str) -> Dict[str, Any]:
        return self._shift_file_order(raw_path, -1)

    def move_file_down(self, raw_path: str) -> Dict[str, Any]:
        return self._shift_file_order(raw_path, 1)

    def clear_files(self) -> Dict[str, bool]:
        if self._is_running:
            return {"cleared": False}
        self._files.clear()
        self._file_set.clear()
        return {"cleared": True}

    def start_compression(self, config: Dict[str, Any]) -> Dict[str, Any]:
        if self._is_running:
            return {"started": False, "error": "Proses lain sedang berjalan."}
        if not self._files:
            return {"started": False, "error": "Tambahkan file terlebih dahulu."}

        options, overrides, error = parse_start_config(config)
        if error is not None or options is None:
            return {"started": False, "error": error or "Pengaturan tidak valid."}

        self._launch_compression_worker(list(self._files), options, overrides)
        return {"started": True, "total": len(self._files)}

    def cancel_compression(self) -> Dict[str, bool]:
        if not self._is_running:
            return {"cancelling": False}
        self._cancel_event.set()
        return {"cancelling": True}

    def merge_to_pdf(self, config: Dict[str, Any]) -> Dict[str, Any]:
        if self._is_running:
            return {"started": False, "error": "Tunggu proses saat ini selesai terlebih dahulu."}
        mergeable = [path for path in self._files if is_mergeable_to_pdf(path)]
        if len(mergeable) < 2:
            return {
                "started": False,
                "error": "Tambahkan minimal 2 file Gambar atau PDF untuk digabungkan ke 1 PDF.",
            }

        options, _overrides, error = parse_start_config(config)
        if error is not None or options is None:
            return {"started": False, "error": error or "Pengaturan tidak valid."}

        self._is_running = True
        worker = threading.Thread(
            target=self._run_merge_worker,
            args=(mergeable, options),
            daemon=True,
        )
        worker.start()
        return {"started": True, "count": len(mergeable)}

    def split_pdf(self, raw_path: str, config: Dict[str, Any]) -> Dict[str, Any]:
        if self._is_running:
            return {"started": False, "error": "Tunggu proses saat ini selesai terlebih dahulu."}
        try:
            output_dir = parse_optional_output_dir(config)
        except ValueError as error:
            return {"started": False, "error": str(error)}

        source_path = Path(raw_path)
        self._is_running = True
        worker = threading.Thread(
            target=self._run_split_worker,
            args=(source_path, output_dir),
            daemon=True,
        )
        worker.start()
        return {"started": True}

    def get_file_preview(self, source_path: str, output_path: str) -> Dict[str, Any]:
        try:
            original = build_preview_asset(Path(source_path))
            compressed = build_preview_asset(Path(output_path)) if output_path else None
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        if original is None and compressed is None:
            return {"ok": False, "error": "Preview hanya tersedia untuk file Gambar dan PDF."}
        return {
            "ok": True,
            "original": serialize_preview_asset(original),
            "compressed": serialize_preview_asset(compressed),
        }

    def reveal_in_explorer(self, raw_path: str) -> Dict[str, bool]:
        target = Path(raw_path)
        if not target.exists():
            return {"opened": False}
        return {"opened": _open_windows_explorer(target)}

    def open_last_output_folder(self) -> Dict[str, bool]:
        if self._last_output_dir is None or not self._last_output_dir.exists():
            return {"opened": False}
        return {"opened": _open_windows_explorer(self._last_output_dir)}

    def open_logs_folder(self) -> Dict[str, bool]:
        log_dir = resolve_log_directory()
        log_dir.mkdir(parents=True, exist_ok=True)
        return {"opened": _open_windows_explorer(log_dir)}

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

    def _shift_file_order(self, raw_path: str, delta: int) -> Dict[str, Any]:
        if self._is_running:
            return {"moved": False}
        resolved = Path(raw_path).resolve()
        if resolved not in self._file_set:
            return {"moved": False}
        current_index = self._files.index(resolved)
        target_index = current_index + delta
        if target_index < 0 or target_index >= len(self._files):
            return {"moved": False}
        self._files[current_index], self._files[target_index] = (
            self._files[target_index],
            self._files[current_index],
        )
        return {"moved": True, "order": [str(item) for item in self._files]}

    def _launch_compression_worker(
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
        progress_lock = threading.Lock()
        started_count = 0
        completed_count = 0

        def process_single(file_path: Path) -> Optional[CompressionResult]:
            nonlocal started_count, completed_count
            if self._cancel_event.is_set():
                return None
            with progress_lock:
                started_count += 1
                start_index = started_count
            self._safe_emit("file_start", {"path": str(file_path), "index": start_index, "total": total})

            file_options = apply_file_override(
                options,
                self._engine.classify_file(file_path),
                format_overrides.get(str(file_path)),
            )
            result = self._engine.compress_file(file_path, file_options)
            with progress_lock:
                results.append(result)
                completed_count += 1
                done_index = completed_count
                if result.output_path is not None:
                    self._last_output_dir = result.output_path.parent
            self._safe_emit(
                "file_done",
                {"index": done_index, "total": total, "result": serialize_result(result)},
            )
            return result

        try:
            worker_count = _resolve_worker_count(total)
            if worker_count == 1:
                for path in file_paths:
                    if self._cancel_event.is_set():
                        break
                    process_single(path)
            else:
                with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
                    futures = [pool.submit(process_single, path) for path in file_paths]
                    for future in concurrent.futures.as_completed(futures):
                        future.result()
        finally:
            self._is_running = False
            self._safe_emit(
                "batch_done",
                build_batch_summary(results, self._cancel_event.is_set(), self._last_output_dir),
            )

    def _run_merge_worker(self, file_paths: List[Path], options: CompressionOptions) -> None:
        try:
            merged = merge_files_to_pdf(file_paths, options)
            self._last_output_dir = merged.output_path.parent
            saved = max(0, merged.total_input_bytes - merged.output_bytes)
            percent = round((saved / merged.total_input_bytes) * 100.0, 1) if merged.total_input_bytes else 0.0
            self._safe_emit(
                "merge_done",
                {
                    "ok": True,
                    "outputPath": str(merged.output_path),
                    "outputName": merged.output_path.name,
                    "lastOutputDir": str(merged.output_path.parent),
                    "sourceCount": merged.source_count,
                    "pageCount": merged.page_count,
                    "totalBeforeLabel": format_byte_size(merged.total_input_bytes),
                    "outputSizeLabel": format_byte_size(merged.output_bytes),
                    "savingsPercent": percent,
                    "detail": merged.detail,
                },
            )
        except ValueError as error:
            self._safe_emit("merge_done", {"ok": False, "error": str(error)})
        finally:
            self._is_running = False

    def _run_split_worker(self, source_path: Path, output_dir: Optional[Path]) -> None:
        try:
            split_result = split_pdf_pages(source_path, output_dir)
            last_dir = split_result.output_paths[0].parent
            self._last_output_dir = last_dir
            self._safe_emit(
                "split_done",
                {
                    "ok": True,
                    "sourceName": source_path.name,
                    "pageCount": split_result.page_count,
                    "lastOutputDir": str(last_dir),
                    "detail": split_result.detail,
                },
            )
        except ValueError as error:
            self._safe_emit("split_done", {"ok": False, "error": str(error)})
        finally:
            self._is_running = False

    def _collect_paths(self, raw_paths: Iterable[Path]) -> tuple[List[Path], int]:
        added: List[Path] = []
        skipped_duplicates = 0
        for candidate in raw_paths:
            for file_path in _expand_candidate_path(candidate, self._include_subfolders):
                resolved = file_path.resolve()
                if resolved in self._file_set:
                    skipped_duplicates += 1
                    continue
                self._file_set.add(resolved)
                self._files.append(resolved)
                added.append(resolved)
        return added, skipped_duplicates

    def _serialize_file(self, file_path: Path) -> Dict[str, Any]:
        return serialize_queued_file(file_path, self._engine.classify_file(file_path))

    def _safe_emit(self, event_name: str, payload: Dict[str, Any]) -> None:
        with self._emit_lock:
            self._emit(event_name, payload)


def _expand_candidate_path(candidate: Path, include_subfolders: bool) -> List[Path]:
    if candidate.is_file():
        return [candidate]
    if not candidate.is_dir():
        return []
    if not include_subfolders:
        return sorted(entry for entry in candidate.iterdir() if entry.is_file())
    discovered: List[Path] = []
    for root, dir_names, file_names in os.walk(candidate):
        dir_names[:] = sorted(name for name in dir_names if name not in IGNORED_SUBFOLDER_NAMES)
        root_path = Path(root)
        for name in sorted(file_names):
            discovered.append(root_path / name)
    return discovered


def _resolve_worker_count(total_files: int) -> int:
    if total_files <= 1:
        return 1
    cpu_count = os.cpu_count() or 2
    return max(1, min(MAX_PARALLEL_WORKERS, cpu_count, total_files))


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
