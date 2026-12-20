"""
Post-Update UI Reload & Legacy Windows Startup Check (src/update/reload.py)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import config
from src.lock import LeaderLock
from src.logger import get_logger
from src.update.state import _RESTART_HINT, _result, set_update_operation_status
from src.windows_setup import detect_legacy_windows_startup_vbs as _detect_legacy_windows_startup_vbs

log = get_logger("self-update")


def reload_service_after_update(
    repo_dir: Path = config.REPO_ROOT,
) -> dict[str, Any]:
    """
    Refreshes the UI badge immediately using the newly installed code on disk.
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

    return {"ui_reinjected": ui_reinjected}


def _finalize_successful_update(
    repo_dir: Path,
    old_version: str,
    new_version: str | None,
    *,
    commits: str | None = None,
    auto_reload: bool = True,
    reload_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Refreshes the live UI badge after an update and builds the standardized result dict."""
    do_reload = reload_service_after_update if reload_fn is None else reload_fn

    reloaded = False
    if auto_reload:
        set_update_operation_status("updated", f"Updated to v{new_version}. Reloading UI...", new_version)
        reload_info = do_reload(repo_dir=repo_dir)
        reloaded = bool(reload_info.get("ui_reinjected"))

    msg = f"Updated v{old_version} -> v{new_version}."
    if reloaded:
        msg += (
            " Live Quota UI reloaded automatically. "
            "Restart Antigravity Desktop when convenient so the MCP server loads the new Python code."
        )
    else:
        msg += f" {_RESTART_HINT}"

    legacy_vbs = _detect_legacy_windows_startup_vbs()
    if legacy_vbs is not None:
        msg += (
            f" Warning: deprecated Windows startup launcher found at {legacy_vbs}. "
            "Delete it and stop any background pythonw.exe process (or re-run --install-windows) "
            "so Antigravity Desktop manages the MCP server directly."
        )

    holder_pid = LeaderLock().read_holder_pid()
    if holder_pid is not None and holder_pid != os.getpid():
        msg += (
            f" Note: another process (PID {holder_pid}) still holds the UI leader lock; "
            "restart Antigravity Desktop (or stop that process) so the updated server takes over."
        )

    set_update_operation_status("updated", msg, new_version)
    log.info(f"Self update complete: {old_version} -> {new_version} (reloaded={reloaded})")
    return _result(
        True,
        "updated",
        msg,
        old_version,
        new_version,
        commits=commits,
        reloaded=reloaded,
    )
