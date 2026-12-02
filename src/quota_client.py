"""
ConnectRPC Quota Client Module (src/quota_client.py)

Invokes `RetrieveUserQuotaSummary` on the local `language_server` process,
preserves the raw response (`raw_response`), and parses model groups into
a `QuotaReport`.
"""

from __future__ import annotations

import json
import ssl
import threading
import time
import urllib.request
from typing import Any

import config
from src.discovery import discover_language_servers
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


def _parse_quota_response(raw_data: dict[str, Any]) -> QuotaReport:
    """Parses the raw RPC response into a QuotaReport object."""
    resp_obj = raw_data.get("response", {})
    raw_groups = resp_obj.get("groups", [])

    parsed_groups: list[GroupQuota] = []
    gemini_weekly = 100
    gemini_5h = 100
    claude_weekly = 100
    claude_5h = 100
    argon_weekly: int | None = None

    for g in raw_groups:
        g_name = str(g.get("displayName", ""))
        g_desc = str(g.get("description", ""))
        parsed_buckets: list[BucketQuota] = []

        for b in g.get("buckets", []):
            frac = float(b.get("remainingFraction", 1.0))
            pct = int(round(frac * 100))
            window = str(b.get("window", ""))
            bucket = BucketQuota(
                bucket_id=str(b.get("bucketId", "")),
                display_name=str(b.get("displayName", "")),
                window=window,
                remaining_fraction=frac,
                remaining_percent=pct,
                reset_time=str(b.get("resetTime", "")),
                description=str(b.get("description", "")),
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
    now = time.time()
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
        elif _CACHED_ARGON is not None and (now - _CACHED_ARGON[0]) <= _ARGON_TTL_SEC:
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

    if cached is not None:
        _, port, scheme, token = cached
        raw_data = _call_rpc_single(port, scheme, token, force_refresh=effective_force_refresh)
        if raw_data is not None:
            if effective_force_refresh:
                with _CACHE_LOCK:
                    _LAST_FORCE_REFRESH_TS = time.monotonic()
            return _parse_quota_response(raw_data)
        with _CACHE_LOCK:
            if _CACHED_ENDPOINT == cached:
                _CACHED_ENDPOINT = None

    endpoints = discover_language_servers()
    if not endpoints:
        return QuotaReport(
            ok=False,
            gemini_weekly_pct=0,
            gemini_5h_pct=0,
            claude_weekly_pct=0,
            claude_5h_pct=0,
            argon_weekly_pct=None,
            error="No running Antigravity language_server process found.",
        )

    for ep in endpoints:
        for port in ep.ports:
            for scheme in ("http", "https"):
                raw_data = _call_rpc_single(
                    port, scheme, ep.csrf_token, force_refresh=effective_force_refresh
                )
                if raw_data is not None:
                    with _CACHE_LOCK:
                        _CACHED_ENDPOINT = (ep.pid, port, scheme, ep.csrf_token)
                        if effective_force_refresh:
                            _LAST_FORCE_REFRESH_TS = time.monotonic()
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
