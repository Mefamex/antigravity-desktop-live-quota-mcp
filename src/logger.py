"""
Standard MCP-Compliant Logging Module (src/logger.py)

Golden Rule:
In MCP stdio servers, `stdout` carries ONLY JSON-RPC 2.0 messages.
Printing even a single extra character to `stdout` breaks the protocol.
This module strictly directs all output to `sys.stderr` and aligns
severity labels to 4 characters (`INFO`, `WARN`, `ERR `, `DBG `).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import config


class AlignedStderrFormatter(logging.Formatter):
    """Formatter that aligns log levels to 4 characters."""

    LEVEL_MAP = {
        logging.DEBUG: "DBG ",
        logging.INFO: "INFO",
        logging.WARNING: "WARN",
        logging.ERROR: "ERR ",
        logging.CRITICAL: "CRIT",
    }

    def format(self, record: logging.LogRecord) -> str:
        lvl = self.LEVEL_MAP.get(record.levelno, "INFO")
        ts = self.formatTime(record, "%H:%M:%S")
        pid = os.getpid()
        return f"[{ts}] [{lvl}] [pid:{pid}] [{record.name}] {record.getMessage()}"


class _TolerantRotatingFileHandler(RotatingFileHandler):
    """
    Rotating handler that keeps logging when the rollover itself fails. On Windows a
    file that another process (second MCP instance, login watcher) still has open
    cannot be renamed, and the stock handler would drop every record from then on.
    Applies a brief backoff after a failed rollover to avoid thrashing open/close
    on every subsequent log record while the file stays locked.
    """

    _ROLLOVER_BACKOFF_SEC: float = 60.0

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._rollover_retry_after: float = 0.0

    def shouldRollover(self, record: logging.LogRecord) -> int:  # noqa: N802 (stdlib name)
        if self._rollover_retry_after and time.monotonic() < self._rollover_retry_after:
            return 0
        return super().shouldRollover(record)

    def doRollover(self) -> None:  # noqa: N802 (stdlib name)
        try:
            super().doRollover()
            self._rollover_retry_after = 0.0
        except OSError:
            self._rollover_retry_after = time.monotonic() + self._ROLLOVER_BACKOFF_SEC
            if self.stream is None:
                try:
                    self.stream = self._open()
                except OSError:
                    pass


# One handler per log file: separate handlers on the same path rotate independently
# and would rename the file away from each other.
_FILE_HANDLERS_LOCK = threading.Lock()
_FILE_HANDLERS: dict[str, logging.Handler] = {}


def _get_file_handler(log_file: str) -> logging.Handler | None:
    """Returns the process-wide handler for `log_file`, or None if it cannot be opened."""
    try:
        log_path = Path(log_file).expanduser().absolute()
        key = os.path.normcase(str(log_path))
        with _FILE_HANDLERS_LOCK:
            handler = _FILE_HANDLERS.get(key)
            if handler is None:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                handler = _TolerantRotatingFileHandler(
                    str(log_path),
                    maxBytes=1_048_576,
                    backupCount=2,
                    encoding="utf-8",
                )
                handler.setFormatter(AlignedStderrFormatter())
                _FILE_HANDLERS[key] = handler
            return handler
    except (OSError, RuntimeError):
        return None


def get_logger(name: str) -> logging.Logger:
    """
    Returns a stderr-based logger (with optional `AGY_LOG_FILE` file output).
    Safe under `pythonw.exe` on Windows where `sys.stderr` can be `None`.
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        formatter = AlignedStderrFormatter()
        if sys.stderr is not None:
            handler: logging.Handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        log_file = (os.environ.get("AGY_LOG_FILE") or getattr(config, "LOG_FILE", "") or "").strip()
        if log_file:
            file_handler = _get_file_handler(log_file)
            if file_handler is not None:
                logger.addHandler(file_handler)

        if not logger.handlers:
            logger.addHandler(logging.NullHandler())

        raw_level = getattr(logging, str(config.LOG_LEVEL).upper(), logging.INFO)
        level = raw_level if isinstance(raw_level, int) else logging.INFO
        logger.setLevel(level)
        logger.propagate = False
    return logger
