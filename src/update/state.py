"""
Shared State, Locking & Result Helpers for Self-Update (src/update/state.py)
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:
    msvcrt = None  # type: ignore[assignment]

import config

_VERSION_LINE_RE = re.compile(r'^SERVER_VERSION\s*:\s*str\s*=\s*"([^"]+)"', re.MULTILINE)
_RESTART_HINT = "Please restart Antigravity Desktop to load the new version."

_UPDATE_THREAD_LOCK = threading.Lock()
_STATUS_LOCK = threading.Lock()
_OPERATION_STATUS: dict[str, Any] = {
    "state": "idle",
    "message": "",
    "version": None,
}


class _UpdateError(Exception):
    pass


class _GitError(Exception):
    pass


def get_update_operation_status() -> dict[str, Any]:
    """Returns a snapshot of the current/last on-demand update operation status for UI display."""
    with _STATUS_LOCK:
        return dict(_OPERATION_STATUS)


def set_update_operation_status(state: str, message: str = "", version: str | None = None) -> None:
    """Updates the shared in-process update status exposed to the title-bar hover card."""
    with _STATUS_LOCK:
        _OPERATION_STATUS["state"] = state
        _OPERATION_STATUS["message"] = message
        _OPERATION_STATUS["version"] = version


def read_version_from_disk(repo_dir: Path) -> str | None:
    """Reads `SERVER_VERSION` from `config.py` on disk (without importing it)."""
    try:
        text = (repo_dir / "config.py").read_text(encoding="utf-8")
    except OSError:
        return None
    m = _VERSION_LINE_RE.search(text)
    return m.group(1) if m else None


def _result(
    ok: bool,
    status: str,
    message: str,
    old: str | None,
    new: str | None = None,
    commits: str | None = None,
    reloaded: bool = False,
    restart_daemon: bool = False,
) -> dict[str, Any]:
    return {
        "ok": ok,
        "status": status,
        "message": message,
        "old_version": old,
        "new_version": new,
        "commits": commits,
        "reloaded": reloaded,
        "restart_daemon": restart_daemon,
    }


class _CrossProcessUpdateLock:
    """Non-blocking cross-process file lock preventing concurrent updates across instances."""

    def __init__(self, lock_path: Path | None = None) -> None:
        self._path = lock_path or config.UPDATE_LOCK_PATH
        self._fp: Any = None

    def acquire(self) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._fp = open(self._path, "a+b")
            if fcntl is not None:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif msvcrt is not None:
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if self._fp is not None:
                try:
                    self._fp.close()
                except OSError:
                    pass
                self._fp = None
            return False

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            try:
                self._fp.close()
            except OSError:
                pass
            self._fp = None
