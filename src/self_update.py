"""
Safe On-Demand Self-Update Orchestrator (src/self_update.py)

Single shared Python entrypoint backing both the UI "Click to Update" button
and the `update_server` MCP tool. Delegates Git fast-forward updates, hardened
GitHub release ZIP updates, locking/state, and post-update reload to `src/update/`.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import config
from src.lock import LeaderLock
from src.logger import get_logger
from src.update import git_updater, reload as update_reload, state as update_state, zip_updater
from src.update.git_updater import _git, _has_diverged
from src.update.reload import (
    _resolve_pythonw_path,
    reload_service_after_update,
    respawn_watch_only_daemon,
)
from src.update.state import (
    _CrossProcessUpdateLock,
    _GitError,
    _RESTART_HINT,
    _UPDATE_THREAD_LOCK,
    _UpdateError,
    _result,
    get_update_operation_status,
    read_version_from_disk,
    set_update_operation_status,
)
from src.update.zip_updater import (
    _MAX_EXTRACTED_BYTES,
    _StrictGitHubRedirectHandler,
    _atomic_copy_file,
    _download_release_archive,
    _fetch_latest_release_info,
    _validate_download_url,
)
from src.update_check import check_for_update, is_newer, parse_version

log = get_logger("self-update")


def _refresh_windows_startup_launcher(repo_dir: Path) -> bool:
    return update_reload._refresh_windows_startup_launcher(
        repo_dir, resolve_pythonw_fn=_resolve_pythonw_path
    )


def _safe_extract_release_zip(zip_path: Path, staging_dir: Path) -> Path:
    return zip_updater._safe_extract_release_zip(
        zip_path, staging_dir, max_extracted_bytes=_MAX_EXTRACTED_BYTES
    )


def _apply_staged_release(repo_dir: Path, staged_root: Path) -> None:
    zip_updater._apply_staged_release(repo_dir, staged_root, copy_fn=_atomic_copy_file)


def _finalize_successful_update(
    repo_dir: Path,
    old_version: str,
    new_version: str | None,
    *,
    commits: str | None = None,
    watch_only: bool = False,
    auto_reload: bool = True,
) -> dict[str, Any]:
    return update_reload._finalize_successful_update(
        repo_dir,
        old_version,
        new_version,
        commits=commits,
        watch_only=watch_only,
        auto_reload=auto_reload,
        reload_fn=reload_service_after_update,
    )


def run_self_update(
    repo_dir: Path = config.REPO_ROOT,
    check_only: bool = False,
    *,
    lock: LeaderLock | None = None,
    watch_only: bool = False,
    auto_reload: bool = True,
) -> dict[str, Any]:
    """
    Single shared update core for both UI ("Click to Update") and MCP (`update_server`).

    - With `check_only=True`: checks GitHub for a newer version without changing files.
    - Serializes concurrent invocations across threads and processes (`status="in_progress"`).
    - For Git checkouts (`.git` present): runs a guarded fast-forward `git fetch` + `merge --ff-only`
      on clean `main` without overwriting local edits.
    - For non-Git (ZIP) installations: downloads and safely applies the latest GitHub release archive
      with atomic replace and rollback.
    - Refreshes the UI injection (and requests a clean restart of only our `--watch-only` daemon).
    """
    old_version = read_version_from_disk(repo_dir) or config.SERVER_VERSION

    if check_only:
        state = check_for_update(force=True)
        latest = state.get("latest_version")
        if state.get("update_available"):
            msg = f"Update available: v{old_version} -> v{latest}. Click 'Click to Update' or call update_server to install it."
        elif latest:
            msg = f"Up to date (installed v{old_version}, latest release v{latest})."
        else:
            msg = f"Installed v{old_version}; the latest release could not be determined (offline or update check disabled)."
        return _result(True, "check_only", msg, old_version, latest)

    if not _UPDATE_THREAD_LOCK.acquire(blocking=False):
        msg = "An update is already in progress."
        return _result(False, "in_progress", msg, old_version)

    proc_lock = _CrossProcessUpdateLock()
    if not proc_lock.acquire():
        _UPDATE_THREAD_LOCK.release()
        msg = "An update is already in progress in another process."
        return _result(False, "in_progress", msg, old_version)

    try:
        if (repo_dir / ".git").exists():
            return git_updater.run_git_update(
                repo_dir,
                old_version,
                watch_only=watch_only,
                auto_reload=auto_reload,
                finalize_fn=_finalize_successful_update,
            )

        set_update_operation_status("updating", "Checking latest release...", None)
        latest_version, zipball_url = _fetch_latest_release_info()
        if not is_newer(latest_version, old_version):
            msg = f"Already up to date (v{old_version})."
            set_update_operation_status("up_to_date", msg, old_version)
            return _result(True, "up_to_date", msg, old_version, old_version)

        set_update_operation_status("updating", f"Downloading v{latest_version}...", latest_version)
        with tempfile.TemporaryDirectory(prefix="agy-release-stage-") as tmp:
            tmp_path = Path(tmp)
            archive_path = tmp_path / f"v{latest_version}.zip"
            _download_release_archive(zipball_url, archive_path)
            staged_root = _safe_extract_release_zip(archive_path, tmp_path)
            staged_ver = read_version_from_disk(staged_root)
            if not staged_ver or not parse_version(staged_ver):
                raise _UpdateError(f"Invalid or missing version in downloaded release: {staged_ver!r}")
            if not is_newer(staged_ver, old_version) and staged_ver != old_version:
                raise _UpdateError(f"Refusing downgrade from v{old_version} to v{staged_ver}.")
            set_update_operation_status("updating", f"Applying v{latest_version}...", latest_version)
            _apply_staged_release(repo_dir, staged_root)

        new_version = read_version_from_disk(repo_dir) or latest_version
        return _finalize_successful_update(
            repo_dir,
            old_version,
            new_version,
            watch_only=watch_only,
            auto_reload=auto_reload,
        )

    except _UpdateError as exc:
        msg = f"Update failed: {exc}"
        log.warning(msg)
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)
    except Exception as exc:
        msg = f"Unexpected update error: {exc}"
        log.warning(msg)
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)
    finally:
        proc_lock.release()
        _UPDATE_THREAD_LOCK.release()


__all__ = [
    "_CrossProcessUpdateLock",
    "_GitError",
    "_MAX_EXTRACTED_BYTES",
    "_RESTART_HINT",
    "_StrictGitHubRedirectHandler",
    "_UPDATE_THREAD_LOCK",
    "_UpdateError",
    "_apply_staged_release",
    "_atomic_copy_file",
    "_download_release_archive",
    "_fetch_latest_release_info",
    "_finalize_successful_update",
    "_git",
    "_has_diverged",
    "_refresh_windows_startup_launcher",
    "_resolve_pythonw_path",
    "_result",
    "_safe_extract_release_zip",
    "_validate_download_url",
    "get_update_operation_status",
    "read_version_from_disk",
    "reload_service_after_update",
    "respawn_watch_only_daemon",
    "run_self_update",
    "set_update_operation_status",
    "subprocess",
    "sys",
    "update_state",
]
