"""
ConnectRPC Quota Client Module (src/quota_client.py)

Invokes `RetrieveUserQuotaSummary` on the local `language_server` process,
preserves the raw response (`raw_response`), and parses model groups into
a `QuotaReport`.
"""

from __future__ import annotations

import json
import math
import ssl
import threading
import time
import urllib.request
from typing import Any

import config
from src.discovery import discover_language_servers, is_language_server_running
from src.logger import get_logger
from src.models import BucketQuota, GroupQuota, QuotaReport

log = get_logger("quota")

RPC_PATH = "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary"

_CACHE_LOCK = threading.Lock()
_CACHED_ENDPOINT: tuple[int, int, str, str] | None = None
_LAST_FORCE_REFRESH_TS: float = 0.0
_ARGON_TTL_SEC = 600.0
_CACHED_ARGON: tuple[float, GroupQuota, int | None] | None = None


def _call_rpc_single(
    port: int,
    scheme: str,
    csrf_token: str,
    force_refresh: bool = False,
) -> dict[str, Any] | None:
    """Sends a single HTTP or HTTPS ConnectRPC request to the specified local port."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Codeium-Csrf-Token": csrf_token,
    }
    payload = json.dumps({"forceRefresh": True}).encode("utf-8") if force_refresh else b"{}"
    url = f"{scheme}://127.0.0.1:{port}{RPC_PATH}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    ctx = ssl._create_unverified_context() if scheme == "https" else None
    try:
        with urllib.request.urlopen(
            req, timeout=config.NETWORK_TIMEOUT_SEC, context=ctx
        ) as resp:
            raw_bytes = resp.read()
            data = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
            if isinstance(data, dict) and "response" in data:
                return data
    except Exception:
        pass
    return None


def _call_rpc_endpoint(port: int, csrf_token: str, force_refresh: bool = False) -> dict[str, Any] | None:
    """Sends a ConnectRPC request over HTTP or HTTPS to the specified local port."""
    for scheme in ("http", "https"):
        data = _call_rpc_single(port, scheme, csrf_token, force_refresh=force_refresh)
        if data is not None:
            return data

    return None


def _safe_remaining_fraction(raw_val: Any) -> float:
    """Converts `remainingFraction` to a finite float clamped to [0.0, 1.0]."""
    if isinstance(raw_val, bool) or raw_val is None:
        return 1.0
    try:
        val = float(raw_val)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(val):
        return 1.0
    return max(0.0, min(1.0, val))


def _parse_quota_response(raw_data: dict[str, Any]) -> QuotaReport:
    """Parses the raw RPC response into a QuotaReport object."""
    resp_obj = raw_data.get("response")
    if not isinstance(resp_obj, dict):
        resp_obj = {}
    raw_groups = resp_obj.get("groups")
    if not isinstance(raw_groups, list):
        raw_groups = []

    parsed_groups: list[GroupQuota] = []
    gemini_weekly = 100
    gemini_5h = 100
    claude_weekly = 100
    claude_5h = 100
    argon_weekly: int | None = None

    for g in raw_groups:
        if not isinstance(g, dict):
            continue
        g_name = str(g.get("displayName") or "")
        g_desc = str(g.get("description") or "")
        parsed_buckets: list[BucketQuota] = []

        raw_buckets = g.get("buckets")
        if not isinstance(raw_buckets, list):
            raw_buckets = []

        for b in raw_buckets:
            if not isinstance(b, dict):
                continue
            frac = _safe_remaining_fraction(b.get("remainingFraction", 1.0))
            pct = int(round(frac * 100))
            window = str(b.get("window") or "")
            bucket = BucketQuota(
                bucket_id=str(b.get("bucketId") or ""),
                display_name=str(b.get("displayName") or ""),
                window=window,
                remaining_fraction=frac,
                remaining_percent=pct,
                reset_time=str(b.get("resetTime") or ""),
                description=str(b.get("description") or ""),
            )
            parsed_buckets.append(bucket)

            if "Argon" in g_name:
                if window == "weekly":
                    argon_weekly = pct
            elif "Gemini" in g_name:
                if window == "weekly":
                    gemini_weekly = pct
                elif window == "5h":
                    gemini_5h = pct
            elif "Claude" in g_name or "GPT" in g_name:
                if window == "weekly":
                    claude_weekly = pct
                elif window == "5h":
                    claude_5h = pct

        parsed_groups.append(
            GroupQuota(
                display_name=g_name,
                description=g_desc,
                buckets=parsed_buckets,
            )
        )

    global _CACHED_ARGON
    now = time.monotonic()
    argon_group = next((g for g in parsed_groups if "Argon" in g.display_name), None)
    argon_merged_into_gemini = any(
        "Gemini" in g.display_name and "argon" in (g.description or "").lower()
        for g in parsed_groups
    )
    with _CACHE_LOCK:
        if argon_group is not None:
            _CACHED_ARGON = (now, argon_group, argon_weekly)
        elif argon_merged_into_gemini:
            _CACHED_ARGON = None
        elif parsed_groups and _CACHED_ARGON is not None and (now - _CACHED_ARGON[0]) <= _ARGON_TTL_SEC:
            parsed_groups.append(_CACHED_ARGON[1])
            argon_weekly = _CACHED_ARGON[2]

    return QuotaReport(
        ok=True,
        gemini_weekly_pct=gemini_weekly,
        gemini_5h_pct=gemini_5h,
        claude_weekly_pct=claude_weekly,
        claude_5h_pct=claude_5h,
        argon_weekly_pct=argon_weekly,
        groups=parsed_groups,
        raw_response=raw_data,
    )


def fetch_live_quota(force_refresh: bool = False) -> QuotaReport:
    """
    Uses the cached working endpoint (if available); on failure, discovers active
    language_server processes and returns a live quota report from the first one
    that succeeds. Enforces `FORCE_REFRESH_COOLDOWN_SEC` so rapid `force_refresh=True`
    calls fall back to the local cache instead of hammering the cloud endpoint.
    """
    global _CACHED_ENDPOINT, _LAST_FORCE_REFRESH_TS

    effective_force_refresh = force_refresh
    with _CACHE_LOCK:
        cached = _CACHED_ENDPOINT
        if force_refresh and config.FORCE_REFRESH_COOLDOWN_SEC > 0:
            now = time.monotonic()
            if _LAST_FORCE_REFRESH_TS > 0.0 and (now - _LAST_FORCE_REFRESH_TS) < config.FORCE_REFRESH_COOLDOWN_SEC:
                effective_force_refresh = False
                log.debug(
                    f"force_refresh suppressed by {config.FORCE_REFRESH_COOLDOWN_SEC:.0f}s cooldown; "
                    "reading local language_server cache."
                )
            else:
                # Reserve the slot atomically so concurrent callers cannot both
                # pass the check; failed attempts are rate-limited as well.
                _LAST_FORCE_REFRESH_TS = now

    if cached is not None:
        _, port, scheme, token = cached
        raw_data = _call_rpc_single(port, scheme, token, force_refresh=effective_force_refresh)
        if raw_data is not None:
            return _parse_quota_response(raw_data)

    endpoints = discover_language_servers()
    if not endpoints:
        # Keep the cached endpoint: with the window closed its token cannot be read
        # again, and the failed call may only have been a network outage.
        if is_language_server_running():
            error = (
                "Antigravity is running, but its access token is unavailable. "
                "Open an Antigravity Desktop window (with CDP enabled) and try again."
            )
        else:
            error = "No running Antigravity Desktop language_server was found."
            with _CACHE_LOCK:
                if _CACHED_ENDPOINT == cached:
                    _CACHED_ENDPOINT = None
        return QuotaReport(
            ok=False,
            gemini_weekly_pct=0,
            gemini_5h_pct=0,
            claude_weekly_pct=0,
            claude_5h_pct=0,
            argon_weekly_pct=None,
            error=error,
        )

    with _CACHE_LOCK:
        if _CACHED_ENDPOINT == cached:
            _CACHED_ENDPOINT = None

    for ep in endpoints:
        for port in ep.ports:
            for scheme in ("http", "https"):
                raw_data = _call_rpc_single(
                    port, scheme, ep.csrf_token, force_refresh=effective_force_refresh
                )
                if raw_data is not None:
                    with _CACHE_LOCK:
                        _CACHED_ENDPOINT = (ep.pid, port, scheme, ep.csrf_token)
                    return _parse_quota_response(raw_data)

    return QuotaReport(
        ok=False,
        gemini_weekly_pct=0,
        gemini_5h_pct=0,
        claude_weekly_pct=0,
        claude_5h_pct=0,
        argon_weekly_pct=None,
        error="No response received from language_server ports.",
    )
