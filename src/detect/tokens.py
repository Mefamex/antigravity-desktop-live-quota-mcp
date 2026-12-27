"""
CSRF Token & Bridge Port Extraction (src/detect/tokens.py)

Extracts `language_server` authentication tokens and ports from:
1. Process command-line flags (`--csrf_token`, `--host_bridge_url`)
2. Open Antigravity windows via CDP (`window.__APP_CONFIG__.csrfToken` / `localStorage` / `location.hash`;
   all distinct candidates, the quota client keeps the one that answers)
3. Recent `main.log` / `language_server.log` files (skipping `#t=REDACTED`)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Collection
from urllib.parse import urlparse

import config


def _extract_csrf_token_from_cmdline(cmdline: str) -> str:
    """Extracts `--csrf_token` value from a process command line if present."""
    m_token = re.search(r"--csrf_token[=\s]+([a-fA-F0-9\-]+)", cmdline)
    return m_token.group(1) if m_token else ""


def _extract_host_bridge_port_from_cmdline(cmdline: str) -> int | None:
    """Extracts `--host_bridge_url=http://127.0.0.1:<port>` port if present."""
    m_url = re.search(r"--host_bridge_url[=\s]+https?://127\.0\.0\.1:(\d+)", cmdline)
    return int(m_url.group(1)) if m_url else None


def _extract_tokens_from_cdp(
    discover_pages_fn: Callable[[], list[dict[str, Any]]],
    ls_ports: Collection[int] = (),
) -> list[str]:
    """
    Collects candidate CSRF/bridge tokens from all open Antigravity windows via CDP.

    A page can hold a stale value, and only the RPC can tell, so every distinct
    candidate is returned: all `__APP_CONFIG__` tokens first, then the
    `localStorage` copies (the only source after a window reload, issue #28),
    then `#t=`.

    A window served from one of `ls_ports` belongs to that `language_server`, so
    its candidates go first. Others (e.g. an SSH window) are still tried after.
    """
    pages = discover_pages_fn()
    if not pages:
        return []
    from src.cdp_client import cdp_evaluate

    js_expr = (
        "JSON.stringify(["
        "() => window.__APP_CONFIG__.csrfToken, "
        "() => window.localStorage.getItem('agy_session_csrf_token'), "
        "() => new URLSearchParams(window.location.hash.replace(/^#/, '')).get('t')"
        "].map((read) => { try { return String(read() || '').trim(); } catch (e) { return ''; } }))"
    )
    own: list[list[str]] = []
    others: list[list[str]] = []
    for page in pages:
        ws_url = str(page.get("webSocketDebuggerUrl", ""))
        if not ws_url:
            continue
        try:
            res = cdp_evaluate(ws_url, js_expr)
            values = json.loads(res["result"]["result"]["value"])
        except Exception:
            continue
        if isinstance(values, list) and len(values) == 3:
            try:
                page_port = urlparse(str(page.get("url", ""))).port
            except ValueError:
                page_port = None
            group = own if page_port in ls_ports else others
            group.append([v if isinstance(v, str) else "" for v in values])
    ordered = [values[source] for group in (own, others) for source in range(3) for values in group]
    return list(dict.fromkeys(token for token in ordered if token))


def _extract_from_logs(logs_dir: Path | None = None) -> tuple[list[int], str]:
    """
    Scans recent `main.log` / `language_server.log` files for v2.34.0+ Hub URLs
    (`https://127.0.0.1:<port>/#t=<token>`), returning `(ports, token)`.
    """
    root = logs_dir or config.ANTIGRAVITY_LOGS_DIR
    if not root.is_dir():
        return ([], "")

    candidates: list[Path] = []
    for name in ("main.log", "language_server.log"):
        candidates.extend(root.rglob(name))

    try:
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        pass

    ports: list[int] = []
    token = ""
    for log_file in candidates[:4]:
        try:
            text = log_file.read_text(encoding="utf-8", errors="ignore")[-32768:]
        except OSError:
            continue
        matches = list(re.finditer(r"https?://127\.0\.0\.1:(\d+)/?(?:#t=([A-Za-z0-9\-_.~]+))?", text))
        for m in reversed(matches):
            port = int(m.group(1))
            if port not in ports:
                ports.append(port)
            # Antigravity 2.39+ masks the token in its logs ("#t=REDACTED")
            if not token and m.group(2) and m.group(2).upper() != "REDACTED":
                token = m.group(2)
    return (ports, token)
