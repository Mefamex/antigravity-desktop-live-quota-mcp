"""
Process and Port Discovery Facade & Orchestrator (src/discovery.py)

Coordinates `src/detect/processes.py`, `src/detect/tokens.py`, and
`src/detect/cdp.py` while keeping all public and test-patched entrypoints
under `src.discovery` 100% backwards-compatible.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from typing import Any

from src.detect import cdp as _cdp_mod, processes as _proc_mod, tokens as _tok_mod
from src.detect.cdp import (
    _LOOPBACK_HOSTS,
    _fetch_cdp_targets_on_port,
    _read_cdp_port_from_files,
    _resolve_cdp_port_and_file,
)
from src.detect.processes import (
    _get_win32_antigravity_desktop_process_info,
    _parse_desktop_process_flags,
    _parse_netstat_listening_ports,
    _parse_ss_listening_ports,
    _run_win32_powershell_json,
    _win32_creation_flags,
)
from src.detect.tokens import (
    _extract_csrf_token_from_cmdline,
    _extract_from_logs,
    _extract_host_bridge_port_from_cmdline,
)
from src.models import LanguageServerEndpoint

_LAST_LS_SCAN_LOCK = threading.Lock()
_LAST_LS_SCAN_TS: float = 0.0
_LAST_LS_SCAN_PIDS: frozenset[int] = frozenset()
_LAST_LS_SCAN_TTL_SEC: float = 2.0


def _discover_server_processes_and_ports() -> tuple[list[tuple[int, str]], dict[int, list[int]]]:
    return _proc_mod._discover_server_processes_and_ports(ps_json_fn=_run_win32_powershell_json)


def get_antigravity_desktop_process_info() -> dict[str, Any]:
    return _proc_mod.get_antigravity_desktop_process_info(ps_json_fn=_run_win32_powershell_json)


def discover_cdp_page_targets(proc_info: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return _cdp_mod.discover_cdp_page_targets(
        proc_info=proc_info,
        fetch_targets_fn=_fetch_cdp_targets_on_port,
        proc_info_fn=get_antigravity_desktop_process_info,
    )


def diagnose_cdp_status() -> dict[str, Any]:
    return _cdp_mod.diagnose_cdp_status(
        fetch_targets_fn=_fetch_cdp_targets_on_port,
        proc_info_fn=get_antigravity_desktop_process_info,
        resolve_port_fn=_resolve_cdp_port_and_file,
        discover_pages_fn=discover_cdp_page_targets,
    )


def _extract_tokens_from_cdp(ls_ports: list[int] | None = None) -> list[str]:
    return _tok_mod._extract_tokens_from_cdp(discover_cdp_page_targets, ls_ports or ())


def is_language_server_running(max_cache_age_sec: float = _LAST_LS_SCAN_TTL_SEC) -> bool:
    """
    True if a `language_server` process exists, even if its access token is unavailable.
    Reuses a very recent scan from `discover_language_servers()` when available to avoid
    spawning a duplicate PowerShell/netstat (or pgrep/ss) call on failed quota lookups.
    """
    if max_cache_age_sec > 0:
        with _LAST_LS_SCAN_LOCK:
            if _LAST_LS_SCAN_TS > 0.0 and (time.monotonic() - _LAST_LS_SCAN_TS) <= max_cache_age_sec:
                return bool(_LAST_LS_SCAN_PIDS)
    processes, _ = _discover_server_processes_and_ports()
    return bool(processes)


def discover_language_servers() -> list[LanguageServerEndpoint]:
    """
    Scans running `language_server` processes on the system and returns the PID,
    token, and port list. Supports both legacy `--csrf_token` CLI flags and
    Antigravity v2.34.0+ `--read_host_bridge_token_from_stdin` via CDP/log fallback.
    """
    global _LAST_LS_SCAN_TS, _LAST_LS_SCAN_PIDS
    endpoints: list[LanguageServerEndpoint] = []
    processes, ports_by_pid = _discover_server_processes_and_ports()
    with _LAST_LS_SCAN_LOCK:
        _LAST_LS_SCAN_TS = time.monotonic()
        _LAST_LS_SCAN_PIDS = frozenset(pid for pid, _ in processes)
    if not processes:
        return endpoints

    # Prioritize Antigravity Desktop processes (--subclient_type hub) first
    processes.sort(key=lambda item: 0 if "--subclient_type hub" in item[1] else 1)

    cdp_tokens_cache: dict[tuple[int, ...], list[str]] = {}
    log_fallback_cache: tuple[list[int], str] | None = None

    for pid, cmdline in processes:
        is_v234_bridge = (
            "--read_host_bridge_token_from_stdin" in cmdline
            or "--host_bridge_url" in cmdline
        )
        csrf_token = _extract_csrf_token_from_cmdline(cmdline)
        if not csrf_token and not is_v234_bridge:
            continue

        ports = list(ports_by_pid.get(pid, []))
        bridge_port = _extract_host_bridge_port_from_cmdline(cmdline)
        if bridge_port and bridge_port not in ports and not ports:
            ports.append(bridge_port)

        tokens = [csrf_token] if csrf_token else []
        if not tokens:
            port_key = tuple(ports)
            if port_key not in cdp_tokens_cache:
                cdp_tokens_cache[port_key] = _extract_tokens_from_cdp(ports)
            tokens = cdp_tokens_cache[port_key]

        if not tokens or not ports:
            if log_fallback_cache is None:
                log_fallback_cache = _extract_from_logs()
            log_ports, log_token = log_fallback_cache
            if not tokens and log_token:
                tokens = [log_token]
            # Old log ports may belong to another program by now, so they are only used
            # when the OS port table could not be read at all.
            if not ports and not ports_by_pid:
                ports = list(log_ports)

        # One endpoint per candidate token; the quota client keeps the one that answers.
        if ports:
            endpoints.extend(
                LanguageServerEndpoint(pid=pid, csrf_token=token, ports=ports)
                for token in tokens
            )

    return endpoints


__all__ = [
    "_LAST_LS_SCAN_LOCK",
    "_LAST_LS_SCAN_PIDS",
    "_LAST_LS_SCAN_TS",
    "_LAST_LS_SCAN_TTL_SEC",
    "_LOOPBACK_HOSTS",
    "_discover_server_processes_and_ports",
    "_extract_csrf_token_from_cmdline",
    "_extract_from_logs",
    "_extract_host_bridge_port_from_cmdline",
    "_extract_tokens_from_cdp",
    "_fetch_cdp_targets_on_port",
    "_get_win32_antigravity_desktop_process_info",
    "_parse_desktop_process_flags",
    "_parse_netstat_listening_ports",
    "_parse_ss_listening_ports",
    "_read_cdp_port_from_files",
    "_resolve_cdp_port_and_file",
    "_run_win32_powershell_json",
    "_win32_creation_flags",
    "diagnose_cdp_status",
    "discover_cdp_page_targets",
    "discover_language_servers",
    "get_antigravity_desktop_process_info",
    "is_language_server_running",
    "subprocess",
    "sys",
]
