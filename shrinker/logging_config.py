"""Local rotating file logging for diagnostics without external telemetry."""

import logging
import os
import sys
import tempfile
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from shrinker.version import APP_NAME

LOG_FILENAME = "celeris.log"
MAX_LOG_BYTES = 1024 * 1024
BACKUP_LOG_COUNT = 3
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def resolve_log_directory() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / APP_NAME / "logs"
    return Path(tempfile.gettempdir()) / APP_NAME / "logs"


def configure_logging(log_dir: Optional[Path] = None) -> Optional[Path]:
    """Configures a rotating file logger for the application and installs crash hooks."""
    target_dir = log_dir if log_dir is not None else resolve_log_directory()
    log_path = _attach_file_handler(target_dir)
    _install_exception_hooks()
    return log_path


def shutdown_logging() -> None:
    """Flushes, closes, and detaches all file handlers attached to the shrinker logger."""
    logger = logging.getLogger("shrinker")
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def _attach_file_handler(target_dir: Path) -> Optional[Path]:
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        log_path = target_dir / LOG_FILENAME
        logger = logging.getLogger("shrinker")
        logger.setLevel(logging.INFO)
        if _has_handler_for_path(logger, log_path):
            return log_path
        handler = RotatingFileHandler(
            log_path,
            maxBytes=MAX_LOG_BYTES,
            backupCount=BACKUP_LOG_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(handler)
        return log_path
    except OSError:
        return None


def _has_handler_for_path(logger: logging.Logger, log_path: Path) -> bool:
    resolved = str(log_path.resolve())
    for existing in logger.handlers:
        base_filename = getattr(existing, "baseFilename", "")
        if base_filename and str(Path(base_filename).resolve()) == resolved:
            return True
    return False


def _install_exception_hooks() -> None:
    logger = logging.getLogger("shrinker.crash")

    def handle_uncaught(exc_type: type[BaseException], exc_value: BaseException, exc_tb: object) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        logger.error(
            "Unhandled thread exception in %s",
            args.thread.name if args.thread else "unknown",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = handle_uncaught
    threading.excepthook = handle_thread_exception
