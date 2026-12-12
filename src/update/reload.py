"""
Post-Update Reload, Daemon Respawn & Windows Startup Launcher Refresh (src/update/reload.py)
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import config
from src.lock import LeaderLock
from src.logger import get_logger
from src.update.state import _RESTART_HINT, _result, set_update_operation_status

log = get_logger("self-update")
_STARTUP_VBS_NAME = "antigravity-live-quota-mcp.vbs"


def _resolve_pythonw_path() -> str | None:
    """Returns `pythonw.exe` next to the active `sys.executable` when available on Windows."""
    if sys.platform != "win32":
        return None
    for base in (Path(sys.executable).resolve(), Path(sys.executable)):
        try:
            candidate = base.with_name("pythonw.exe")
            if candidate.is_file() and "windowsapps" not in str(candidate).lower():
                return str(candidate)
        except OSError:
            continue
    return None


def _refresh_windows_startup_launcher(
    repo_dir: Path,
    *,
    resolve_pythonw_fn: Callable[[], str | None] | None = None,
) -> bool:
    """
    If the silent startup `.vbs` is installed, re-runs the freshly updated
    `scripts/install-windows-startup.cmd` so the launcher matches the new code.
    """
    if sys.platform != "win32":
        return False
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return False
    vbs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / _STARTUP_VBS_NAME
    installer = repo_dir / "scripts" / "install-windows-startup.cmd"
    if not vbs.is_file() or not installer.is_file():
        return False
    env = dict(os.environ)
    resolver = _resolve_pythonw_path if resolve_pythonw_fn is None else resolve_pythonw_fn
    pythonw = resolver()
    if pythonw:
        env["PYTHONW_PATH"] = pythonw
    try:
        proc = subprocess.run(
            ["cmd", "/c", str(installer)],
            cwd=str(repo_dir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30.0,
            env=env,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning(f"Could not refresh Windows startup launcher: {exc}")
        return False
    if proc.returncode != 0:
        log.warning(f"Windows startup launcher refresh exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()}")
        return False
    return True


def reload_service_after_update(
    repo_dir: Path = config.REPO_ROOT,
    *,
    watch_only: bool = False,
) -> dict[str, Any]:
    """
    Refreshes the UI badge immediately using the newly installed code on disk.
    Does NOT call `os.execv` from a worker thread or release `LeaderLock` early;
    if `watch_only=True`, signals the caller to restart ONLY our `--watch-only`
    daemon cleanly after `run_self_update()` finishes.
    Antigravity Desktop itself is NEVER restarted or closed.
    """
    main_py = repo_dir / "main.py"
    ui_reinjected = False

    if main_py.is_file():
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        try:
            proc = subprocess.run(
                [sys.executable, "-B", str(main_py), "--inject"],
                cwd=str(repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=15.0,
                **kwargs,
            )
            ui_reinjected = proc.returncode == 0
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning(f"Post-update UI reinject failed: {exc}")

    return {
        "ui_reinjected": ui_reinjected,
        "restart_daemon": bool(watch_only and main_py.is_file()),
    }


def respawn_watch_only_daemon(repo_dir: Path = config.REPO_ROOT, lock: LeaderLock | None = None) -> bool:
    """
    Restarts ONLY our own `--watch-only` daemon process from the main thread after
    stopping the watcher loop and releasing `LeaderLock`. Never touches Antigravity Desktop.
    """
    main_py = repo_dir / "main.py"
    if not main_py.is_file():
        return False
    if lock is not None:
        lock.release()
    if sys.platform == "win32":
        py_exec = _resolve_pythonw_path() or sys.executable
        spawn_argv = [py_exec, "-B", str(main_py), "--watch-only"]
        flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)) | int(
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        try:
            subprocess.Popen(
                spawn_argv,
                cwd=str(repo_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
            )
            return True
        except OSError as exc:
            log.warning(f"Failed to respawn --watch-only daemon: {exc}")
            return False
    try:
        logging.shutdown()
        os.execv(sys.executable, [sys.executable, "-B", str(main_py), "--watch-only"])
    except OSError as exc:
        log.warning(f"Failed to execv --watch-only daemon: {exc}")
        return False


def _finalize_successful_update(
    repo_dir: Path,
    old_version: str,
    new_version: str | None,
    *,
    commits: str | None = None,
    watch_only: bool = False,
    auto_reload: bool = True,
    reload_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Refreshes launchers/UI after an update and builds the standardized result dict."""
    launcher = _refresh_windows_startup_launcher(repo_dir)
    do_reload = reload_service_after_update if reload_fn is None else reload_fn

    reloaded = False
    restart_daemon = False
    if auto_reload:
        set_update_operation_status("updated", f"Updated to v{new_version}. Reloading UI...", new_version)
        reload_info = do_reload(repo_dir=repo_dir, watch_only=watch_only)
        reloaded = bool(reload_info.get("ui_reinjected"))
        restart_daemon = bool(reload_info.get("restart_daemon"))

    msg = f"Updated v{old_version} -> v{new_version}."
    if reloaded and restart_daemon:
        msg += " Live Quota UI and background watcher reloaded automatically (Antigravity Desktop was not restarted)."
    elif restart_daemon:
        msg += " Background watcher will restart automatically with the new version."
    elif reloaded:
        msg += (
            " Live Quota UI reloaded automatically. "
            "Restart Antigravity Desktop when convenient so the MCP server loads the new Python code."
        )
    else:
        msg += f" {_RESTART_HINT}"

    if launcher:
        msg += " The Windows startup launcher was refreshed too."
    if not restart_daemon:
        holder_pid = LeaderLock().read_holder_pid()
        if holder_pid is not None and holder_pid != os.getpid():
            msg += (
                f" Note: an existing background watcher (PID {holder_pid}) still holds the UI leader lock; "
                "restart it so the updated watcher takes over."
            )

    set_update_operation_status("updated", msg, new_version)
    log.info(
        f"Self update complete: {old_version} -> {new_version} "
        f"(reloaded={reloaded}, restart_daemon={restart_daemon})"
    )
    return _result(
        True,
        "updated",
        msg,
        old_version,
        new_version,
        commits=commits,
        reloaded=reloaded,
        restart_daemon=restart_daemon,
    )
