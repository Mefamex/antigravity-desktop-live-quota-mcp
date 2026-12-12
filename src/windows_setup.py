"""
Windows Setup & CDP Shortcut Patcher (src/windows_setup.py)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import config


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


def register_mcp_config(
    repo_dir: Path | None = None,
    mcp_config_path: Path | None = None,
    python_exe: str | None = None,
    ui_injection_enabled: bool | None = None,
) -> dict[str, Any]:
    """
    Safely registers `antigravity-desktop-live-quota-mcp` in `~/.gemini/config/mcp_config.json`,
    backing up any existing file, preserving sibling MCP servers and existing `env` overrides,
    and writing atomically.
    """
    resolved_repo = (repo_dir or config.REPO_ROOT).resolve()
    main_py = resolved_repo / "main.py"
    if not main_py.is_file():
        return {"ok": False, "error": f"main.py not found under {resolved_repo}"}

    target_path = (mcp_config_path or (config.HOME_DIR / ".gemini" / "config" / "mcp_config.json")).expanduser()
    backup_path: Path | None = None
    data: dict[str, Any] = {}

    if target_path.exists():
        try:
            # utf-8-sig: Notepad and Windows PowerShell often save JSON with a BOM
            raw_text = target_path.read_text(encoding="utf-8-sig")
            parsed = json.loads(raw_text) if raw_text.strip() else {}
        except (OSError, ValueError) as exc:  # ValueError: bad JSON or non-UTF-8 bytes
            return {
                "ok": False,
                "config_path": str(target_path),
                "error": f"Refusing to overwrite invalid JSON at {target_path}: {exc}",
            }
        if not isinstance(parsed, dict):
            return {
                "ok": False,
                "config_path": str(target_path),
                "error": f"Refusing to overwrite non-object JSON at {target_path}.",
            }
        data = parsed
        backup_path = target_path.with_suffix(target_path.suffix + ".bak")
        try:
            shutil.copy2(target_path, backup_path)
        except OSError:
            backup_path = None

    servers = data.get("mcpServers")
    if servers is None:
        servers = {}
        data["mcpServers"] = servers
    elif not isinstance(servers, dict):
        return {
            "ok": False,
            "config_path": str(target_path),
            "error": f"'mcpServers' in {target_path} must be a JSON object.",
        }

    existing_env: dict[str, Any] | None = None
    for old_key in (config.SERVER_NAME, "antigravity-quota"):
        entry = servers.get(old_key)
        if isinstance(entry, dict) and isinstance(entry.get("env"), dict) and existing_env is None:
            existing_env = dict(entry["env"])
    servers.pop("antigravity-quota", None)

    new_entry: dict[str, Any] = {
        "command": python_exe or sys.executable,
        "args": ["-B", str(main_py)],
    }
    env_map: dict[str, Any] = dict(existing_env) if existing_env else {}
    if ui_injection_enabled is False:
        env_map["AGY_UI_INJECTION_ENABLED"] = "false"
    elif ui_injection_enabled is True and str(env_map.get("AGY_UI_INJECTION_ENABLED", "")).strip().lower() in (
        "0",
        "false",
        "no",
        "off",
    ):
        env_map["AGY_UI_INJECTION_ENABLED"] = "true"
    if env_map:
        new_entry["env"] = env_map
    servers[config.SERVER_NAME] = new_entry

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".mcp_config.", suffix=".tmp", dir=str(target_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp_name, target_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        return {
            "ok": False,
            "config_path": str(target_path),
            "error": f"Failed to write {target_path}: {exc}",
        }

    return {
        "ok": True,
        "config_path": str(target_path),
        "backup_path": str(backup_path) if backup_path else None,
        "server_name": config.SERVER_NAME,
        "command": new_entry["command"],
        "args": new_entry["args"],
        "preserved_env": bool(existing_env),
    }


def install_windows(
    repo_dir: Path | None = None,
    mcp_config_path: Path | None = None,
    enable_cdp: bool = True,
    install_startup: bool = False,
) -> dict[str, Any]:
    """
    One-command Windows setup: registers the MCP server in `mcp_config.json`,
    optionally patches Antigravity Desktop `.lnk` shortcuts for CDP, and optionally
    installs the silent Windows login watcher launcher.
    """
    if sys.platform != "win32":
        return {
            "ok": False,
            "error": "--install-windows is only supported on Windows (win32).",
        }

    resolved_repo = (repo_dir or config.REPO_ROOT).resolve()
    mcp_res = register_mcp_config(
        repo_dir=resolved_repo,
        mcp_config_path=mcp_config_path,
        ui_injection_enabled=enable_cdp,
    )
    if not mcp_res.get("ok"):
        return {"ok": False, "mcp_config": mcp_res}

    cdp_res: dict[str, Any] | None = None
    if enable_cdp:
        cdp_script = resolved_repo / "scripts" / "enable-cdp.ps1"
        cdp_res = enable_cdp_windows(script_path=cdp_script if cdp_script.is_file() else None)

    startup_res: dict[str, Any] | None = None
    if install_startup:
        cmd_script = resolved_repo / "scripts" / "install-windows-startup.cmd"
        if not cmd_script.is_file():
            startup_res = {"ok": False, "error": f"Startup script not found: {cmd_script}"}
        else:
            env = dict(os.environ)
            try:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                if not pythonw.is_file():
                    pythonw = Path(sys.executable).resolve().with_name("pythonw.exe")
                if pythonw.is_file():
                    env["PYTHONW_PATH"] = str(pythonw)
            except OSError:
                pass
            try:
                proc = subprocess.run(
                    ["cmd", "/c", str(cmd_script)],
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=30.0,
                    env=env,
                    creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)),
                )
                combined_out = "\n".join(
                    part for part in ((proc.stdout or "").strip(), (proc.stderr or "").strip()) if part
                )
                startup_res = {
                    "ok": proc.returncode == 0,
                    "output": combined_out,
                }
            except (OSError, subprocess.SubprocessError) as exc:
                startup_res = {"ok": False, "error": str(exc)}

    overall_ok = bool(mcp_res.get("ok"))
    if cdp_res is not None:
        overall_ok = overall_ok and bool(cdp_res.get("ok"))
    if startup_res is not None:
        overall_ok = overall_ok and bool(startup_res.get("ok"))

    return {
        "ok": overall_ok,
        "mcp_config": mcp_res,
        "cdp": cdp_res,
        "startup": startup_res,
    }
