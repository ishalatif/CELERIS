"""Native WebView2 desktop window launcher for Celeris."""

import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import webview
from webview.dom import DOMEventHandler

from shrinker.ui.bridge import APP_NAME, CelerisApi, format_js_dispatch

WINDOW_TITLE = f"{APP_NAME} — Kompresor File Cepat & Pintar"
WINDOW_WIDTH = 1040
WINDOW_HEIGHT = 720
MIN_WINDOW_WIDTH = 860
MIN_WINDOW_HEIGHT = 580

FILE_DIALOG_TYPES = (
    "Semua File (*.*)",
    "PDF & Dokumen (*.pdf;*.docx;*.xlsx;*.pptx)",
    "Gambar (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.tif;*.tiff;*.avif)",
)


def launch_app(initial_files: Iterable[Path] = ()) -> None:
    api = CelerisApi(initial_files=initial_files)
    index_url = _resolve_web_asset("index.html").as_uri()

    window = webview.create_window(
        title=WINDOW_TITLE,
        url=index_url,
        js_api=api,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
        background_color="#0B1120",
    )
    if window is None:
        return

    _wire_window_callbacks(window, api)
    webview.start(
        func=_attach_native_drag_drop,
        args=(window, api),
        gui="edgechromium",
        icon=_resolve_icon_path(),
    )


def _wire_window_callbacks(window: webview.Window, api: CelerisApi) -> None:
    def emit_event(event_name: str, payload: Dict[str, Any]) -> None:
        window.evaluate_js(format_js_dispatch(event_name, payload))

    def pick_files() -> List[Path]:
        selected = window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=FILE_DIALOG_TYPES,
        )
        return [Path(item) for item in selected] if selected else []

    def pick_folder() -> Optional[Path]:
        selected = window.create_file_dialog(webview.FileDialog.FOLDER)
        return Path(selected[0]) if selected else None

    api.bind_window_hooks(
        emit=emit_event,
        pick_files=pick_files,
        pick_folder=pick_folder,
        pick_output=pick_folder,
    )


def _attach_native_drag_drop(window: webview.Window, api: CelerisApi) -> None:
    def on_dragover(_event: Dict[str, Any]) -> None:
        return

    def on_drop(event: Dict[str, Any]) -> None:
        dropped_files = event.get("dataTransfer", {}).get("files", [])
        full_paths = [
            item["pywebviewFullPath"]
            for item in dropped_files
            if isinstance(item, dict) and item.get("pywebviewFullPath")
        ]
        if full_paths:
            api.add_paths(full_paths)

    document = window.dom.document
    document.events.dragover += DOMEventHandler(on_dragover, prevent_default=True)
    document.events.drop += DOMEventHandler(on_drop, prevent_default=True, stop_propagation=True)


def _resolve_web_asset(filename: str) -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root) / "shrinker" / "ui" / "web" / filename
    return Path(__file__).resolve().parent / "web" / filename


def _resolve_icon_path() -> Optional[str]:
    bundle_root = getattr(sys, "_MEIPASS", None)
    base_dir = Path(bundle_root) if bundle_root else Path(__file__).resolve().parent.parent.parent
    icon_path = base_dir / "assets" / "icon.ico"
    return str(icon_path) if icon_path.is_file() else None
