"""
OS Process & Listening Port Discovery (src/detect/processes.py)

Handles cross-platform process enumeration and listening TCP port lookup:
- Linux: `pgrep`, `ss`, `/proc/<pid>/cmdline`
- Windows 11: `powershell`/`pwsh` CIM (`Get-CimInstance Win32_Process`), `netstat -ano -p tcp`
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable


def _win32_creation_flags() -> int:
    """Returns CREATE_NO_WINDOW on Windows to prevent console window flashes."""
    if sys.platform == "win32":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    return 0


def _run_win32_powershell_json(ps_script: str, timeout: float = 4.0) -> list[dict[str, Any]]:
    """Executes a PowerShell command returning UTF-8 JSON objects and normalizes to a list."""
    utf8_prefix = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$OutputEncoding = [System.Text.Encoding]::UTF8; "
    )
    full_script = utf8_prefix + ps_script
    for shell in ("powershell", "pwsh"):
        try:
            out = subprocess.check_output(
                [shell, "-NoProfile", "-NonInteractive", "-Command", full_script],
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                creationflags=_win32_creation_flags(),
            ).decode("utf-8", errors="replace").strip()
            if not out:
                return []
            parsed = json.loads(out)
            if isinstance(parsed, dict):
                return [parsed]
            if isinstance(parsed, list):
                return [item for item in parsed if isinstance(item, dict)]
            return []
        except (subprocess.SubprocessError, OSError, json.JSONDecodeError):
            continue
    return []


def _parse_netstat_listening_ports(netstat_out: str) -> dict[int, list[int]]:
    """Parses `netstat -ano -p tcp` output into a `{pid: [port, ...]}` map."""
    ports_by_pid: dict[int, list[int]] = {}
    for line in netstat_out.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local_addr, foreign_addr, state, pid_str = parts[1], parts[2], parts[3], parts[-1]
        if not pid_str.isdigit():
            continue
        is_listening = (
            state.upper() == "LISTENING"
            or foreign_addr in ("0.0.0.0:0", "[::]:0", "*:*")
        )
        if not is_listening:
            continue
        m_port = re.search(r":(\d+)$", local_addr)
        if not m_port:
            continue
        pid = int(pid_str)
        port = int(m_port.group(1))
        ports = ports_by_pid.setdefault(pid, [])
        if port not in ports:
            ports.append(port)
    return ports_by_pid


def _parse_ss_listening_ports(ss_out: str) -> dict[int, list[int]]:
    """Parses `ss -tulpn` output into a `{pid: [port, ...]}` map."""
    ports_by_pid: dict[int, list[int]] = {}
    for line in ss_out.splitlines():
        if "LISTEN" not in line or "pid=" not in line:
            continue
        m_port = re.search(r":(\d+)\s+", line)
        if not m_port:
            continue
        port = int(m_port.group(1))
        for m_pid in re.finditer(r"pid=(\d+)", line):
            pid = int(m_pid.group(1))
            ports = ports_by_pid.setdefault(pid, [])
            if port not in ports:
                ports.append(port)
    return ports_by_pid


def _discover_server_processes_and_ports(
    *,
    ps_json_fn: Callable[[str], list[dict[str, Any]]] | None = None,
) -> tuple[list[tuple[int, str]], dict[int, list[int]]]:
    """Collects `(pid, cmdline)` pairs and listening ports per PID for the current OS."""
    if sys.platform == "win32":
        ps_cmd = (
            "Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -like 'language_server*' -or "
            "$_.CommandLine -match 'csrf_token|read_host_bridge_token_from_stdin' } | "
            "Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress"
        )
        run_ps = _run_win32_powershell_json if ps_json_fn is None else ps_json_fn
        rows = run_ps(ps_cmd)
        processes: list[tuple[int, str]] = []
        for row in rows:
            pid_val = row.get("ProcessId")
            cmdline = str(row.get("CommandLine") or "")
            if isinstance(pid_val, int) and cmdline:
                processes.append((pid_val, cmdline))

        try:
            netstat_out = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"],
                stderr=subprocess.DEVNULL,
                timeout=3.0,
                creationflags=_win32_creation_flags(),
            ).decode("utf-8", errors="ignore")
        except (subprocess.SubprocessError, OSError):
            netstat_out = ""
        return (processes, _parse_netstat_listening_ports(netstat_out))

    processes = []
    try:
        out = subprocess.check_output(
            ["pgrep", "-a", "language_server"],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
        ).decode("utf-8", errors="ignore")
    except (subprocess.SubprocessError, OSError):
        return ([], {})

    for line in out.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2 and parts[0].isdigit():
            processes.append((int(parts[0]), parts[1]))

    try:
        ss_out = subprocess.check_output(
            ["ss", "-tulpn"],
            stderr=subprocess.DEVNULL,
            timeout=2.0,
        ).decode("utf-8", errors="ignore")
    except (subprocess.SubprocessError, OSError):
        ss_out = ""
    return (processes, _parse_ss_listening_ports(ss_out))


def _parse_desktop_process_flags(pid: int, joined_cmd: str) -> dict[str, Any]:
    """Extracts remote-debugging flag status and explicit port from a command line."""
    has_flag = bool(re.search(r"--remote-debugging-port(?:[=\s]+\d+)?(?:\s|$)", joined_cmd))
    explicit_port: int | None = None
    m_port = re.search(r"--remote-debugging-port[=\s]+(\d+)", joined_cmd)
    if m_port:
        port_val = int(m_port.group(1))
        if port_val > 0:
            explicit_port = port_val

    return {
        "running": True,
        "pid": pid,
        "has_remote_debugging_flag": has_flag,
        "explicit_debug_port": explicit_port,
    }


def _get_win32_antigravity_desktop_process_info(
    *,
    ps_json_fn: Callable[[str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Detects the main Antigravity Desktop Electron process on Windows via CIM."""
    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        "Where-Object { $_.Name -in @('Antigravity.exe', 'antigravity-app.exe', 'Antigravity IDE.exe', 'agy.exe') } | "
        "Select-Object ProcessId, Name, CommandLine | ConvertTo-Json -Compress"
    )
    run_ps = _run_win32_powershell_json if ps_json_fn is None else ps_json_fn
    for row in run_ps(ps_cmd):
        pid_val = row.get("ProcessId")
        cmdline = str(row.get("CommandLine") or "")
        name = str(row.get("Name") or "").lower()
        if not isinstance(pid_val, int) or not cmdline:
            continue
        if "language_server" in cmdline.lower() or "python" in name:
            continue
        if "--type=" in cmdline or "--import=" in cmdline:
            continue
        return _parse_desktop_process_flags(pid_val, cmdline)

    return {
        "running": False,
        "pid": None,
        "has_remote_debugging_flag": False,
        "explicit_debug_port": None,
    }


def get_antigravity_desktop_process_info(
    *,
    ps_json_fn: Callable[[str], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """
    Detects the main Antigravity Desktop Electron process running on the system
    and returns the `--remote-debugging-port` flag status.
    Excludes `language_server`, `antigravity-ide`, `python`, and `--type=` child processes.
    """
    if sys.platform == "win32":
        return _get_win32_antigravity_desktop_process_info(ps_json_fn=ps_json_fn)

    proc_root = Path("/proc")
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        entries = []

    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            raw_cmd = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        if not raw_cmd:
            continue

        args = [a for a in raw_cmd.decode("utf-8", errors="ignore").split("\x00") if a]
        if not args:
            continue
        # Split cmdline arriving as a single string due to Electron/Chromium setproctitle
        if len(args) == 1 and " " in args[0]:
            args = args[0].split()

        exe_name = Path(args[0]).name.lower()
        joined = " ".join(args)

        # Only the main Electron app (/opt/Antigravity/antigravity, or antigravity-app since 2.42.0 packages)
        if exe_name not in ("antigravity", "antigravity-app") or "antigravity-ide" in args[0].lower():
            continue
        if "language_server" in joined or "python" in exe_name:
            continue
        if any(a.startswith("--type=") or a.startswith("--import=") for a in args[1:]):
            continue

        return _parse_desktop_process_flags(pid, joined)

    return {
        "running": False,
        "pid": None,
        "has_remote_debugging_flag": False,
        "explicit_debug_port": None,
    }
