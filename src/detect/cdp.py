"""
Chrome DevTools Protocol (CDP) Target Discovery & Diagnostics (src/detect/cdp.py)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import config
from src.detect.processes import get_antigravity_desktop_process_info
from src.logger import get_logger

log = get_logger("discovery")
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _read_cdp_port_from_files() -> tuple[int | None, Path, bool]:
    """Reads the CDP port from candidate `DevToolsActivePort` files without spawning a process scan."""
    candidates: list[Path] = [config.DEVTOOLS_PORT_FILE]
    env_active = os.environ.get("AGY_BROWSER_ACTIVE_PORT_FILE")
    if env_active:
        env_path = Path(env_active)
        if env_path not in candidates:
            candidates.append(env_path)

    any_exists = False
    first_existing: Path | None = None

    for port_file in candidates:
        if not port_file.exists():
            continue
        any_exists = True
        if first_existing is None:
            first_existing = port_file
        try:
            lines = port_file.read_text(encoding="utf-8").strip().splitlines()
            if lines and lines[0].strip().isdigit():
                port_val = int(lines[0].strip())
                if port_val > 0:
                    return (port_val, port_file, True)
        except OSError:
            continue

    return (None, first_existing or config.DEVTOOLS_PORT_FILE, any_exists)


def _resolve_cdp_port_and_file(
    proc_info: dict[str, Any] | None = None,
    *,
    proc_info_fn: Callable[[], dict[str, Any]] | None = None,
) -> tuple[int | None, Path, bool]:
    """
    Resolves the active CDP port, the port file used, and whether the file exists.
    Falls back to the explicit `--remote-debugging-port=N` flag if `DevToolsActivePort`
    is unavailable.
    """
    port_val, port_file, any_exists = _read_cdp_port_from_files()
    if port_val is not None:
        return (port_val, port_file, any_exists)

    get_proc = get_antigravity_desktop_process_info if proc_info_fn is None else proc_info_fn
    resolved_proc_info = proc_info if proc_info is not None else get_proc()
    explicit_port = resolved_proc_info.get("explicit_debug_port")
    if isinstance(explicit_port, int) and explicit_port > 0:
        return (explicit_port, port_file, any_exists)

    return (None, port_file, any_exists)


def _is_antigravity_app_target(target: dict[str, Any]) -> bool:
    """
    Returns True only for real Antigravity Desktop workbench windows.
    Explicitly rejects embedded browser tabs (e.g. external websites or user local dev
    servers opened inside the built-in browser pane), malformed URLs, and splash data: URLs.
    """
    if target.get("type") != "page":
        return False
    ws_url = target.get("webSocketDebuggerUrl")
    if not isinstance(ws_url, str) or not ws_url.strip():
        return False
    title = target.get("title")
    if not isinstance(title, str) or "antigravity" not in title.lower():
        return False
    page_url = target.get("url")
    if not isinstance(page_url, str) or not page_url.strip():
        return False
    try:
        parsed = urlparse(page_url)
        scheme = (parsed.scheme or "").lower()
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if scheme in ("file", "vscode-file"):
        return True
    if scheme in ("http", "https"):
        return host in _LOOPBACK_HOSTS
    return False


def _fetch_cdp_targets_on_port(cdp_port: int) -> list[dict[str, Any]]:
    """Lists valid Antigravity window targets from the given local CDP port."""
    url = f"http://127.0.0.1:{cdp_port}/json/list"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=config.NETWORK_TIMEOUT_SEC) as resp:
            targets = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return []

    return [t for t in targets if isinstance(t, dict) and _is_antigravity_app_target(t)]


def discover_cdp_page_targets(
    proc_info: dict[str, Any] | None = None,
    *,
    fetch_targets_fn: Callable[[int], list[dict[str, Any]]] | None = None,
    proc_info_fn: Callable[[], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """
    Reads the CDP port from `DevToolsActivePort` (or process flag / `AGY_BROWSER_WS_URL`
    env var) and returns open main page (`type == "page"`) targets for Antigravity Desktop.
    """
    fetch_targets = _fetch_cdp_targets_on_port if fetch_targets_fn is None else fetch_targets_fn
    cdp_port, _port_file, _exists = _resolve_cdp_port_and_file(
        proc_info=proc_info, proc_info_fn=proc_info_fn
    )
    if cdp_port is not None:
        pages = fetch_targets(cdp_port)
        if pages:
            return pages

    ws_env = os.environ.get("AGY_BROWSER_WS_URL", "").strip()
    if ws_env.startswith("ws://"):
        parsed = urlparse(ws_env)
        host = (parsed.hostname or "").lower()
        if host not in _LOOPBACK_HOSTS:
            log.warning(f"Ignoring non-loopback AGY_BROWSER_WS_URL host: {host!r}")
            return []
        if parsed.port:
            pages = fetch_targets(parsed.port)
            if pages:
                return pages
        return [
            {
                "id": "env-ws",
                "type": "page",
                "title": "Antigravity",
                "webSocketDebuggerUrl": ws_env,
            }
        ]

    return []


def diagnose_cdp_status(
    *,
    fetch_targets_fn: Callable[[int], list[dict[str, Any]]] | None = None,
    proc_info_fn: Callable[[], dict[str, Any]] | None = None,
    resolve_port_fn: Callable[..., tuple[int | None, Path, bool]] | None = None,
    discover_pages_fn: Callable[..., list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """
    Returns CDP availability, Antigravity Desktop process status, and the exact
    reason + fix hint for any potential connection errors.
    """
    fetch_targets = _fetch_cdp_targets_on_port if fetch_targets_fn is None else fetch_targets_fn
    get_proc = get_antigravity_desktop_process_info if proc_info_fn is None else proc_info_fn
    resolve_port = (
        (lambda proc_info=None: _resolve_cdp_port_and_file(proc_info=proc_info, proc_info_fn=get_proc))
        if resolve_port_fn is None
        else resolve_port_fn
    )
    discover_pages = (
        (lambda proc_info=None: discover_cdp_page_targets(proc_info=proc_info, fetch_targets_fn=fetch_targets, proc_info_fn=get_proc))
        if discover_pages_fn is None
        else discover_pages_fn
    )

    # Fast-path: probe DevToolsActivePort (and optional AGY_BROWSER_WS_URL) without
    # spawning a slow OS process query (e.g. PowerShell Get-CimInstance on Windows).
    empty_proc: dict[str, Any] = {
        "running": False,
        "pid": None,
        "has_remote_debugging_flag": False,
        "explicit_debug_port": None,
    }
    fast_port, fast_port_file, fast_port_exists = resolve_port(proc_info=empty_proc)
    ws_env = os.environ.get("AGY_BROWSER_WS_URL", "").strip()
    fast_probed_dead_port = False
    if fast_port is not None or ws_env.startswith("ws://"):
        fast_pages = discover_pages(proc_info=empty_proc)
        if fast_pages:
            resolved_port = fast_port
            if resolved_port is None and ws_env.startswith("ws://"):
                resolved_port = urlparse(ws_env).port
            return {
                "cdp_available": True,
                "port_file": str(fast_port_file),
                "port_file_exists": fast_port_exists,
                "cdp_port": resolved_port,
                "targets_count": len(fast_pages),
                "antigravity_running": True,
                "antigravity_pid": None,
                "has_remote_debugging_flag": True,
                "reason": "ok",
                "fix_hint": "",
            }
        fast_probed_dead_port = fast_port is not None

    proc_info = get_proc()
    if fast_probed_dead_port:
        cdp_port, port_file, port_file_exists = fast_port, fast_port_file, fast_port_exists
        explicit_port = proc_info.get("explicit_debug_port")
        if isinstance(explicit_port, int) and explicit_port > 0 and explicit_port != fast_port:
            cdp_port = explicit_port
            pages = fetch_targets(explicit_port)
        else:
            pages = []
    else:
        cdp_port, port_file, port_file_exists = resolve_port(proc_info=proc_info)
        pages = discover_pages(proc_info=proc_info)

    enable_cmd = (
        "python main.py --enable-cdp-windows"
        if sys.platform == "win32"
        else "make enable-cdp (or ./install.sh)"
    )
    if pages:
        reason = "ok"
        fix_hint = ""
    elif not proc_info["running"]:
        reason = "antigravity_not_running"
        fix_hint = "Antigravity Desktop is not running. Launch the application with --remote-debugging-port=0."
    elif not proc_info["has_remote_debugging_flag"] and not port_file_exists:
        reason = "cdp_disabled_in_antigravity_2_33"
        fix_hint = (
            "Antigravity Desktop (>= 2.33.0) was started without --remote-debugging-port=0. "
            f"Run '{enable_cmd}', then completely quit and reopen Antigravity Desktop."
        )
    elif cdp_port is None:
        reason = "port_file_missing"
        fix_hint = (
            "DevToolsActivePort file was not found or could not be read. "
            "Launch Antigravity Desktop with --remote-debugging-port=0."
        )
    else:
        reason = "cdp_unreachable_or_no_pages"
        fix_hint = (
            "CDP port was read, but no open Antigravity window target could be retrieved; "
            "try completely quitting and reopening the application."
        )
        if not proc_info["has_remote_debugging_flag"]:
            fix_hint = (
                "Antigravity Desktop runs without --remote-debugging-port and the old DevToolsActivePort "
                f"file does not answer. On 2.33.0 or newer run '{enable_cmd}', then completely quit and reopen "
                "the application; older versions only need an open Antigravity window."
            )

    return {
        "cdp_available": bool(pages),
        "port_file": str(port_file),
        "port_file_exists": port_file_exists,
        "cdp_port": cdp_port,
        "targets_count": len(pages),
        "antigravity_running": proc_info["running"],
        "antigravity_pid": proc_info["pid"],
        "has_remote_debugging_flag": proc_info["has_remote_debugging_flag"],
        "reason": reason,
        "fix_hint": fix_hint,
    }
