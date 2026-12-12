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
from logging.handlers import RotatingFileHandler
import os
import sys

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
            try:
                log_path = Path(log_file).expanduser()
                log_path.parent.mkdir(parents=True, exist_ok=True)
                file_handler = RotatingFileHandler(
                    str(log_path),
                    maxBytes=1_048_576,
                    backupCount=2,
                    encoding="utf-8",
                )
                file_handler.setFormatter(formatter)
                logger.addHandler(file_handler)
            except (OSError, RuntimeError):
                pass

        if not logger.handlers:
            logger.addHandler(logging.NullHandler())

        raw_level = getattr(logging, str(config.LOG_LEVEL).upper(), logging.INFO)
        level = raw_level if isinstance(raw_level, int) else logging.INFO
        logger.setLevel(level)
        logger.propagate = False
    return logger
