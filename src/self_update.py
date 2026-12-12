"""
Self Update Module (src/self_update.py)

Backs the `update_server` MCP tool: updates this git checkout to the latest `main`
with a guarded fast-forward `git pull`. It never merges, rebases, stashes or
discards anything; when the checkout is not in a safe state it refuses and
explains why, leaving every file untouched.

The running process keeps executing the old code; the result tells the user to
restart Antigravity Desktop so the new version is loaded.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import config
from src.lock import LeaderLock
from src.logger import get_logger
from src.update_check import check_for_update

log = get_logger("self-update")

_GIT_TIMEOUT_SEC = 60.0
_VERSION_LINE_RE = re.compile(r'^SERVER_VERSION\s*:\s*str\s*=\s*"([^"]+)"', re.MULTILINE)
_RESTART_HINT = "Please restart Antigravity Desktop to load the new version."
_STARTUP_VBS_NAME = "antigravity-live-quota-mcp.vbs"


class _GitError(Exception):
    pass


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


def read_version_from_disk(repo_dir: Path) -> str | None:
    """Reads `SERVER_VERSION` from `config.py` on disk (without importing it)."""
    try:
        text = (repo_dir / "config.py").read_text(encoding="utf-8")
    except OSError:
        return None
    m = _VERSION_LINE_RE.search(text)
    return m.group(1) if m else None


def _result(ok: bool, status: str, message: str, old: str | None, new: str | None = None,
            commits: str | None = None) -> dict[str, Any]:
    return {
        "ok": ok,
        "status": status,
        "message": message,
        "old_version": old,
        "new_version": new,
        "commits": commits,
    }


def _resolve_pythonw_path() -> str | None:
    """Returns `pythonw.exe` next to the active `sys.executable` when available on Windows."""
    if sys.platform != "win32":
        return None
    try:
        candidate = Path(sys.executable).resolve().with_name("pythonw.exe")
        if candidate.is_file():
            return str(candidate)
    except OSError:
        pass
    return None


def _refresh_windows_startup_launcher(repo_dir: Path) -> bool:
    """
    If the silent startup `.vbs` is installed, re-runs the freshly pulled
    `scripts/install-windows-startup.cmd` so the launcher matches the new code
    (same codepage and line endings as a manual install).
    """
    if sys.platform != "win32":
        return False
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False
    vbs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / _STARTUP_VBS_NAME
    installer = repo_dir / "scripts" / "install-windows-startup.cmd"
    if not vbs.exists() or not installer.exists():
        return False
    env = dict(os.environ)
    pythonw = _resolve_pythonw_path()
    if pythonw:
        env["PYTHONW_PATH"] = pythonw
    try:
        proc = subprocess.run(
            ["cmd", "/c", str(installer)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30.0,
            env=env,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning(f"Could not refresh startup launcher: {exc}")
        return False
    if proc.returncode != 0:
        log.warning(f"Startup launcher refresh failed: {(proc.stderr or proc.stdout).strip()}")
        return False
    return True


def run_self_update(repo_dir: Path = config.REPO_ROOT, check_only: bool = False) -> dict[str, Any]:
    """
    Updates `repo_dir` to `origin/main` with `git pull --ff-only`, or with
    `check_only=True` only reports the current and latest released versions.
    """
    old_version = read_version_from_disk(repo_dir) or config.SERVER_VERSION

    if check_only:
        state = check_for_update(force=True)
        latest = state.get("latest_version")
        if state.get("update_available"):
            msg = f"Update available: v{old_version} -> v{latest}. Call update_server without check_only to install it."
        elif latest:
            msg = f"Up to date (installed v{old_version}, latest release v{latest})."
        else:
            msg = f"Installed v{old_version}; the latest release could not be determined (offline or update check disabled)."
        return _result(True, "check_only", msg, old_version, latest)

    if not (repo_dir / ".git").exists():
        return _result(
            False, "refused",
            f"{repo_dir} is not a git checkout (for example a ZIP download), so it cannot be updated "
            "automatically. Re-install with: git clone https://github.com/Mefamex/antigravity-desktop-live-quota-mcp.git",
            old_version,
        )
    fetched = False
    try:
        branch = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD")
        if branch != "main":
            return _result(
                False, "refused",
                f"The checkout is on branch '{branch}', not 'main'. Switch with 'git checkout main' and try again.",
                old_version,
            )
        dirty = _git(repo_dir, "status", "--porcelain", "--untracked-files=no")
        if dirty:
            files = ", ".join(line.split(maxsplit=1)[-1] for line in dirty.splitlines() if line.strip())
            return _result(
                False, "refused",
                f"Local changes in tracked files would be overwritten: {files}. "
                "Commit, stash or revert them, then try again. Nothing was changed.",
                old_version,
            )
        head_before = _git(repo_dir, "rev-parse", "HEAD")
        _git(repo_dir, "fetch", "origin", "main")
        fetched = True
        _git(repo_dir, "merge", "--ff-only", "FETCH_HEAD")
        head_after = _git(repo_dir, "rev-parse", "HEAD")
    except _GitError as exc:
        log.warning(f"Self update failed: {exc}")
        if fetched and _has_diverged(repo_dir):
            return _result(
                False, "diverged",
                "Nothing was changed: this checkout contains commits that are not on origin/main, so it cannot "
                "be fast-forwarded. The published history was rewritten once on 2026-12-11 (v1.8.0), so a "
                "clone from the v1.7.0 period needs this one-time step. If you have no commits of your own, run "
                f"'git fetch origin' and then 'git reset --hard origin/main' in {repo_dir}; "
                "otherwise rebase your commits onto origin/main first.",
                old_version,
            )
        return _result(False, "error", f"Update failed, nothing was changed: {exc}", old_version)

    if head_after == head_before:
        return _result(True, "up_to_date", f"Already up to date (v{old_version}).", old_version, old_version)

    try:
        commits = _git(repo_dir, "log", "--oneline", f"{head_before}..{head_after}")
    except _GitError:
        commits = None
    new_version = read_version_from_disk(repo_dir)
    launcher = _refresh_windows_startup_launcher(repo_dir)
    msg = f"Updated v{old_version} -> v{new_version}. {_RESTART_HINT}"
    if launcher:
        msg += " The Windows startup launcher was refreshed too."
        holder_pid = LeaderLock().read_holder_pid()
        if holder_pid is not None and holder_pid != os.getpid():
            msg += (
                f" Note: an existing background watcher (PID {holder_pid}) still holds the UI leader lock; "
                "restart it (or sign out and back in) so the updated watcher takes over."
            )
    log.info(f"Self update complete: {old_version} -> {new_version}")
    return _result(True, "updated", msg, old_version, new_version, commits)
