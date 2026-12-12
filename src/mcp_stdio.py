"""
Zero-Dependency MCP Stdio (JSON-RPC 2.0) Protocol Server (src/mcp_stdio.py)

Why Pure Stdlib JSON-RPC Instead of the Official `mcp` SDK?
Even just for `stdio` communication, the official Python `mcp` package loads
28 packages into memory in the background, including `starlette`, `uvicorn`,
`sse-starlette`, `pydantic`, and `cryptography` (~455 ms startup latency and
~45 MB RAM consumption).

This module implements the MCP protocol directly using only Python's built-in
`sys.stdin`, `sys.stdout`, and `json` modules:
- Startup latency: ~18 ms (25x faster)
- Memory footprint: ~9 MB (5x lighter)
- External package dependencies: 0
"""

from __future__ import annotations

import json
import math
import os
import sys
from typing import Any

import config
from src.discovery import diagnose_cdp_status
from src.lock import LeaderLock
from src.logger import get_logger
from src.quota_client import fetch_live_quota
from src.scratch_cleaner import clean_scratch_cache
from src.self_update import get_update_operation_status, run_self_update
from src.update_check import get_disk_version, get_update_state, is_newer, update_notice_text
from src.ui_watcher import inject_into_all_windows, probe_badge_status

log = get_logger("mcp")

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)


def _negotiate_protocol_version(client_version: Any) -> str:
    """Negotiates MCP protocol version per spec instead of blindly echoing unknown versions."""
    if isinstance(client_version, str) and client_version in SUPPORTED_PROTOCOL_VERSIONS:
        return client_version
    return config.PROTOCOL_VERSION

TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "get_quota_status",
        "description": (
            "Read-only query for live Antigravity AI model quota percentages and reset times "
            "(Gemini 5h/weekly, Claude/GPT 5h/weekly, plus Argon when reported separately) "
            "via the local Antigravity language_server. "
            "When to use: when the user asks about remaining quota, reset countdowns, or before planning heavy model usage. "
            "Rate-limit guidance: keep force_refresh=false by default to read the local cache instantly; "
            "set force_refresh=true only when the user explicitly requests a fresh cloud sync (subject to a 5s cooldown)."
        ),
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_raw": {
                    "type": "boolean",
                    "description": "If true, also includes the raw RetrieveUserQuotaSummary response for debugging (default: false).",
                    "default": False,
                },
                "force_refresh": {
                    "type": "boolean",
                    "description": (
                        "If true, bypasses the local language_server cache to sync from the cloud. "
                        "Rate-limited by a 5s cooldown; keep false unless fresh cloud data is explicitly needed."
                    ),
                    "default": False,
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "reinject_badge",
        "description": (
            "Reinjects or refreshes the live quota badge inside open Antigravity Desktop window title bars via local CDP. "
            "When to use: only when the user reports the title-bar badge is missing, frozen, or after restarting Antigravity. "
            "When NOT to use: do not call routinely—the background leader watcher already maintains the badge automatically."
        ),
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "force": {
                    "type": "boolean",
                    "description": "If true, forces reinstallation even if the badge is already active (default: true).",
                    "default": True,
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_instance_status",
        "description": (
            "Read-only diagnostics for this MCP server: returns PID, Leader/Standby role, lock status, "
            "UI injection and notification flags, and CDP availability/fix hints. "
            "When to use: when troubleshooting missing badges, CDP port issues, or multi-window leadership."
        ),
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "clean_scratch_cache",
        "description": (
            "Optional maintenance tool that inspects or removes temporary files inside "
            "~/.gemini/antigravity/brain/*/scratch/ (never touches transcripts, configs, or workspace files). "
            "Safety & side effects: safe-by-default (dry_run=true). Setting dry_run=false permanently deletes matched scratch files. "
            "Always preview with dry_run=true first and obtain explicit user confirmation before calling with dry_run=false."
        ),
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {
                    "type": "boolean",
                    "description": "If true (default), previews cleanable files and size without deleting anything. Set false only after user confirmation.",
                    "default": True,
                },
                "older_than_hours": {
                    "type": "number",
                    "description": "Only target scratch files older than this many hours (default: 24 to preserve active sessions; pass 0 to include all).",
                    "default": 24,
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "update_server",
        "description": (
            "Updates this Live Quota MCP server (antigravity-desktop-live-quota-mcp) to the latest release "
            "on explicit user request and reloads the Live Quota UI without restarting Antigravity Desktop. "
            "When to use: the user asks to update live-quota, the live quota badge, or this MCP server, in any "
            "language (e.g. \"update live-quota\", \"live-quota güncelle\"). "
            "Safety: for Git checkouts, uses a guarded fast-forward pull of 'main' and refuses if not on 'main' "
            "or if tracked files have local edits; for non-Git ZIP installations, downloads the official GitHub "
            "release archive with atomic replace and rollback. Locks against concurrent updates and never restarts "
            "Antigravity Desktop. Set check_only=true to only report installed and latest versions. "
            "Only call when the user explicitly asks for an update; never on your own initiative, even if "
            "get_instance_status reports update_available (mention it to the user instead)."
        ),
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "check_only": {
                    "type": "boolean",
                    "description": "If true, only reports the installed and latest released versions without changing files.",
                    "default": False,
                },
            },
            "additionalProperties": False,
        },
    },
]


def configure_utf8_stdio() -> None:
    """
    Forces UTF-8 on `sys.stdin`, `sys.stdout`, and `sys.stderr` when supported.
    Prevents `UnicodeEncodeError` and invalid non-UTF-8 bytes (e.g. `cp1254` em-dash `\\x97`)
    when spawned by GUI apps on Windows without `PYTHONIOENCODING=utf-8`.
    """
    for stream, err_mode in (
        (sys.stdin, "replace"),
        (sys.stdout, "strict"),
        (sys.stderr, "replace"),
    ):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                if stream is sys.stdout:
                    reconfigure(encoding="utf-8", errors=err_mode, newline="\n")
                else:
                    reconfigure(encoding="utf-8", errors=err_mode)
            except Exception:
                pass


def _write_jsonrpc(payload: dict[str, Any]) -> None:
    """
    Writes a single-line JSON-RPC message to `sys.stdout` and flushes immediately.
    Uses `ensure_ascii=True` as defense-in-depth alongside UTF-8 stdio so non-UTF-8
    Windows codepages can never fail or emit malformed bytes.
    """
    line = json.dumps(payload, ensure_ascii=True)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


TOOL_NAMES: frozenset[str] = frozenset(t["name"] for t in TOOLS_SCHEMA)
_TOOL_ALLOWED_ARGS: dict[str, frozenset[str]] = {
    t["name"]: frozenset(t["inputSchema"].get("properties", {}).keys()) for t in TOOLS_SCHEMA
}


class ToolInputError(ValueError):
    """Tool argument validation failure (reported as `isError: true` per MCP 2025-11-25 / SEP-1303)."""


def _get_bool_arg(arguments: dict[str, Any], key: str, default: bool) -> bool:
    """Reads a strictly typed boolean tool argument (rejects e.g. the string "false")."""
    value = arguments.get(key, default)
    if not isinstance(value, bool):
        raise ToolInputError(f"'{key}' must be a boolean (true/false), got {type(value).__name__}.")
    return value


def _validate_tool_arguments(name: str, arguments: dict[str, Any]) -> None:
    """Rejects unknown argument keys (inputSchema declares `additionalProperties: false`)."""
    allowed = _TOOL_ALLOWED_ARGS.get(name, frozenset())
    unknown = sorted(k for k in arguments if k not in allowed)
    if unknown:
        raise ToolInputError(
            f"Unknown argument(s) for '{name}': {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(allowed)) or '(none)'}."
        )


def _handle_tool_call(
    name: str, arguments: dict[str, Any], lock: LeaderLock
) -> tuple[bool, Any]:
    """Executes the specified MCP tool and returns `(is_error, result_dict)`."""
    _validate_tool_arguments(name, arguments)

    if name == "get_quota_status":
        include_raw = _get_bool_arg(arguments, "include_raw", False)
        force_refresh = _get_bool_arg(arguments, "force_refresh", False)
        report = fetch_live_quota(force_refresh=force_refresh)
        data = report.to_dict()
        if not include_raw:
            data.pop("raw_response", None)
        data["summary_text"] = report.format_compact()
        return (not report.ok, data)

    if name == "reinject_badge":
        force = _get_bool_arg(arguments, "force", True)
        u_state = get_update_state()
        result = inject_into_all_windows(
            force=force,
            update_notice=update_notice_text(u_state),
            update_info={
                "available": bool(u_state.get("update_available")),
                "version": str(u_state.get("latest_version") or ""),
            },
            update_status=get_update_operation_status(),
        )
        return (not result.get("ok", False), result)

    if name == "get_instance_status":
        holder_pid = lock.read_holder_pid()
        status = {
            "server_version": config.SERVER_VERSION,
            "pid": os.getpid(),
            "role": "LEADER" if lock.is_leader else "STANDBY",
            "leader_pid": holder_pid,
            "lock_file": str(config.LOCK_FILE_PATH),
            "devtools_port_file": str(config.DEVTOOLS_PORT_FILE),
            "ui_injection_enabled": config.UI_Injection_Enabled,
            "desktop_notifications_enabled": config.ENABLE_DESKTOP_NOTIFICATIONS,
            "cdp_status": diagnose_cdp_status(),
            "ui_badge_status": probe_badge_status() if config.UI_Injection_Enabled else [],
            "update_check_enabled": config.UPDATE_CHECK_ENABLED,
        }
        update_state = get_update_state()
        disk_ver = get_disk_version()
        status["disk_version"] = disk_ver
        status["restart_required"] = is_newer(disk_ver, config.SERVER_VERSION)
        status["latest_version"] = update_state["latest_version"]
        status["update_available"] = update_state["update_available"]
        return (False, status)

    if name == "clean_scratch_cache":
        dry_run = _get_bool_arg(arguments, "dry_run", True)
        raw_hours = arguments.get("older_than_hours", 24.0)
        if isinstance(raw_hours, bool) or not isinstance(raw_hours, (int, float)):
            raise ToolInputError(f"'older_than_hours' must be a number, got {raw_hours!r}.")
        older_than_hours = float(raw_hours)
        if not math.isfinite(older_than_hours) or older_than_hours < 0:
            raise ToolInputError("'older_than_hours' must be a finite number >= 0.")
        result = clean_scratch_cache(older_than_hours=older_than_hours, dry_run=dry_run)
        return (not result.get("ok", False), result)

    if name == "update_server":
        check_only = _get_bool_arg(arguments, "check_only", False)
        result = run_self_update(check_only=check_only, lock=lock, watch_only=False, auto_reload=True)
        return (not result.get("ok", False), result)

    raise ToolInputError(f"Unknown tool: {name}")


def _make_jsonrpc_error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {
            "code": code,
            "message": message,
        },
    }


def _dispatch_jsonrpc_message(msg: Any, lock: LeaderLock) -> dict[str, Any] | None:
    """
    Validates and dispatches a single parsed JSON-RPC 2.0 message.
    Returns a response dict, or `None` for notifications that expect no reply.
    """
    if not isinstance(msg, dict):
        return _make_jsonrpc_error(None, -32600, "Invalid Request: message must be a JSON object.")

    msg_id = msg.get("id")
    method = msg.get("method")
    if not isinstance(method, str) or not method:
        if msg_id is None:
            return None
        return _make_jsonrpc_error(msg_id, -32600, "Invalid Request: 'method' must be a non-empty string.")

    raw_params = msg.get("params")
    if raw_params is None:
        params: dict[str, Any] = {}
    elif isinstance(raw_params, dict):
        params = raw_params
    else:
        if msg_id is None:
            return None
        return _make_jsonrpc_error(msg_id, -32602, "Invalid params: 'params' must be an object.")

    # Notification messages (no id, no response expected)
    if msg_id is None:
        if method == "notifications/initialized":
            log.info("MCP client handshake (initialized) completed.")
        elif method == "notifications/cancelled":
            log.debug(f"MCP client cancelled request: {params.get('requestId')}")
        return None

    if method == "initialize":
        negotiated = _negotiate_protocol_version(params.get("protocolVersion"))
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": config.SERVER_NAME,
                    "version": config.SERVER_VERSION,
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": TOOLS_SCHEMA},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _make_jsonrpc_error(msg_id, -32602, "Invalid params: 'name' must be a non-empty string.")

        raw_args = params.get("arguments")
        if raw_args is None:
            tool_args: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            tool_args = raw_args
        else:
            return _make_jsonrpc_error(msg_id, -32602, "Invalid params: 'arguments' must be an object.")

        # Unknown tool names are protocol errors (JSON-RPC -32602) per MCP spec.
        if tool_name not in TOOL_NAMES:
            return _make_jsonrpc_error(msg_id, -32602, f"Unknown tool: {tool_name}")

        # Input validation failures are tool execution errors (isError: true) so the
        # model can read the message and self-correct (MCP 2025-11-25, SEP-1303).
        try:
            is_err, output = _handle_tool_call(tool_name, tool_args, lock)
        except ToolInputError as exc:
            is_err = True
            output = {"ok": False, "error": f"Invalid arguments: {exc}"}
        except Exception as exc:
            log.warning(f"Unhandled error in tool '{tool_name}': {exc}")
            is_err = True
            output = {"ok": False, "error": str(exc)}

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(output, ensure_ascii=False, indent=2),
                    }
                ],
                "isError": is_err,
            },
        }

    return _make_jsonrpc_error(msg_id, -32601, f"Method not found: {method}")


def run_stdio_server(lock: LeaderLock) -> None:
    """
    Reads JSON-RPC 2.0 requests from standard input (`sys.stdin`) and sends
    responses. Exits cleanly when the client closes (`EOF`).
    """
    configure_utf8_stdio()
    if sys.stdin is None:
        log.warning(
            "MCP Stdio server cannot read from sys.stdin (None, e.g. pythonw.exe without a pipe; "
            "use --watch-only for headless background mode). Exiting cleanly."
        )
        return
    log.info("MCP Stdio server started, waiting for client messages...")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue

        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            log.warning(f"Invalid JSON-RPC line: {exc}")
            _write_jsonrpc(_make_jsonrpc_error(None, -32700, f"Parse error: {exc}"))
            continue

        response = _dispatch_jsonrpc_message(msg, lock)
        if response is not None:
            _write_jsonrpc(response)

    log.info("MCP Stdio stream (EOF) closed, shutting down server.")
