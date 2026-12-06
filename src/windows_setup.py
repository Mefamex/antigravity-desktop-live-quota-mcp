"""
Windows Setup & CDP Shortcut Patcher (src/windows_setup.py)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def _run_windows_cdp_script(
    script_name: str,
    cli_flag: str,
    script_path: Path | None = None,
) -> dict[str, Any]:
    if sys.platform != "win32":
        return {
            "ok": False,
            "error": f"{cli_flag} is only supported on Windows (win32).",
        }

    ps_script = script_path or (Path(__file__).resolve().parent.parent / "scripts" / script_name)
    if not ps_script.is_file():
        return {"ok": False, "error": f"PowerShell script not found: {ps_script}"}

    flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    for shell in ("powershell", "pwsh"):
        try:
            out = subprocess.check_output(
                [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script)],
                stderr=subprocess.PIPE,
                timeout=10.0,
                creationflags=flags,
            ).decode("utf-8", errors="replace").strip()
            if out:
                return json.loads(out)
            return {"ok": False, "error": f"Empty output from {script_name}"}
        except FileNotFoundError:
            continue
        except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
            return {"ok": False, "error": str(exc)}

    return {"ok": False, "error": "Neither powershell nor pwsh was found on PATH."}


def enable_cdp_windows(script_path: Path | None = None) -> dict[str, Any]:
    """
    Runs `scripts/enable-cdp.ps1` on Windows to add `--remote-debugging-port=0`
    to Antigravity Desktop `.lnk` shortcuts.
    """
    return _run_windows_cdp_script("enable-cdp.ps1", "--enable-cdp-windows", script_path=script_path)


def disable_cdp_windows(script_path: Path | None = None) -> dict[str, Any]:
    """
    Runs `scripts/disable-cdp.ps1` on Windows to remove `--remote-debugging-port`
    from Antigravity Desktop `.lnk` shortcuts.
    """
    return _run_windows_cdp_script("disable-cdp.ps1", "--disable-cdp-windows", script_path=script_path)
