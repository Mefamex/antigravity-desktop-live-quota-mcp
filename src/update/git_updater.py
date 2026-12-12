"""
Guarded Git Fast-Forward Updater (src/update/git_updater.py)

Updates local Git checkouts on clean `main` using `git fetch origin main` +
`git merge --ff-only FETCH_HEAD`, refusing non-`main`, dirty tracked files,
and diverged history without overwriting user work.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from src.logger import get_logger
from src.update.state import (
    _GitError,
    _result,
    read_version_from_disk,
    set_update_operation_status,
)

log = get_logger("self-update")
_GIT_TIMEOUT_SEC = 60.0


def _git(repo_dir: Path, *args: str) -> str:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    # Never let git (or ssh / credential helpers it spawns) read the MCP JSON-RPC
    # stdin pipe or wait for an interactive prompt.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT_SEC,
            env=env,
            **kwargs,
        )
    except FileNotFoundError as exc:
        raise _GitError("git is not installed or not on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise _GitError(f"git {' '.join(args)} timed out after {int(_GIT_TIMEOUT_SEC)} s.") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise _GitError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.strip()


def _has_diverged(repo_dir: Path) -> bool:
    """True if HEAD has commits that the just-fetched upstream `main` does not contain."""
    try:
        return int(_git(repo_dir, "rev-list", "--count", "FETCH_HEAD..HEAD")) > 0
    except (_GitError, ValueError):
        return False


def run_git_update(
    repo_dir: Path,
    old_version: str,
    *,
    watch_only: bool = False,
    auto_reload: bool = True,
    finalize_fn: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Updates a local Git checkout via guarded `git fetch origin main` + `git merge --ff-only`."""
    set_update_operation_status("updating", "Checking Git repository...", None)
    fetched = False
    try:
        branch = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD")
        if branch != "main":
            msg = (
                f"The checkout is on branch '{branch}', not 'main'. "
                "Switch with 'git checkout main' and try again."
            )
            set_update_operation_status("refused", msg, None)
            return _result(False, "refused", msg, old_version)
        dirty = _git(repo_dir, "status", "--porcelain", "--untracked-files=no")
        if dirty:
            files = ", ".join(line.split(maxsplit=1)[-1] for line in dirty.splitlines() if line.strip())
            msg = (
                f"Local changes in tracked files would be overwritten: {files}. "
                "Commit, stash or revert them, then try again. Nothing was changed."
            )
            set_update_operation_status("refused", msg, None)
            return _result(False, "refused", msg, old_version)
        head_before = _git(repo_dir, "rev-parse", "HEAD")
        set_update_operation_status("updating", "Fetching latest main...", None)
        _git(repo_dir, "fetch", "origin", "main")
        fetched = True
        set_update_operation_status("updating", "Applying fast-forward update...", None)
        _git(repo_dir, "merge", "--ff-only", "FETCH_HEAD")
        head_after = _git(repo_dir, "rev-parse", "HEAD")
    except _GitError as exc:
        log.warning(f"Self update failed: {exc}")
        if fetched and _has_diverged(repo_dir):
            msg = (
                "Nothing was changed: this checkout contains commits that are not on origin/main, so it cannot "
                "be fast-forwarded. The published history was rewritten once on 2026-12-11 (v1.8.0), so a "
                "clone from the v1.7.0 period needs this one-time step. If you have no commits of your own, run "
                f"'git fetch origin' and then 'git reset --hard origin/main' in {repo_dir}; "
                "otherwise rebase your commits onto origin/main first."
            )
            set_update_operation_status("diverged", msg, None)
            return _result(False, "diverged", msg, old_version)
        msg = f"Update failed, nothing was changed: {exc}"
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)

    if head_after == head_before:
        msg = f"Already up to date (v{old_version})."
        set_update_operation_status("up_to_date", msg, old_version)
        return _result(True, "up_to_date", msg, old_version, old_version)

    try:
        commits = _git(repo_dir, "log", "--oneline", f"{head_before}..{head_after}")
    except _GitError:
        commits = None
    new_version = read_version_from_disk(repo_dir) or old_version
    return finalize_fn(
        repo_dir,
        old_version,
        new_version,
        commits=commits,
        watch_only=watch_only,
        auto_reload=auto_reload,
    )
