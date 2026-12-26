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
import urllib.error
import urllib.request
from typing import Any

import config
from src.discovery import discover_language_servers, is_language_server_running
from src.logger import get_logger
from src.models import BankedReset, BucketQuota, GroupQuota, QuotaReport

log = get_logger("quota")

PRIMARY_RPC_PATH = "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary"
FALLBACK_RPC_PATH = "/exa.language_server_pb.LanguageServerService/GetUserQuotaSummary"
RPC_PATH = PRIMARY_RPC_PATH

_CACHE_LOCK = threading.Lock()
_CACHED_ENDPOINT: tuple[int, int, str, str] | None = None
_ACTIVE_RPC_PATH: str = PRIMARY_RPC_PATH
_LAST_FORCE_REFRESH_TS: float = 0.0
_ARGON_TTL_SEC = 600.0
_CACHED_ARGON: tuple[float, GroupQuota, int | None] | None = None


class _Probe:
    """What one `fetch_live_quota` call has learned about the endpoints it tried."""

    def __init__(self, deadline: float) -> None:
        self.deadline = deadline  # time.monotonic() after which no new request starts
        self.dead_ports: set[int] = set()  # refused or could not connect
        self.slow: set[tuple[int, str]] = set()  # (port, scheme) that timed out
        self.rejected: set[tuple[int, str]] = set()  # (port, token) answered with 401/403


def _unwrap_quota_envelope(data: Any) -> dict[str, Any] | None:
    """Unwraps either `RetrieveUserQuotaSummaryResponse` or `GetUserQuotaSummaryResponse.summary`."""
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("response"), dict):
        return data
    summary = data.get("summary")
    if isinstance(summary, dict) and isinstance(summary.get("response"), dict):
        return summary
    return None


def _is_unimplemented_http_error(exc: urllib.error.HTTPError) -> bool:
    """Returns True when an HTTP error indicates an unimplemented or removed RPC endpoint."""
    if exc.code in (404, 501):
        return True
    try:
        body = exc.read(4096)
        parsed = json.loads(body.decode("utf-8", errors="ignore"))
        if isinstance(parsed, dict) and str(parsed.get("code") or "").lower() == "unimplemented":
            return True
    except Exception:
        pass
    return False


def _post_rpc_path(
    port: int,
    scheme: str,
    rpc_path: str,
    csrf_token: str,
    payload: bytes,
    probe: _Probe | None = None,
) -> tuple[dict[str, Any] | None, bool]:
    """
    Posts a single ConnectRPC request to `rpc_path`.
    Returns `(data, should_fallback)` where `should_fallback` is True only on
    HTTP 404/501 or ConnectRPC `unimplemented` responses (never on connection/timeout errors).
    """
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Codeium-Csrf-Token": csrf_token,
    }
    url = f"{scheme}://127.0.0.1:{port}{rpc_path}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    ctx = ssl._create_unverified_context() if scheme == "https" else None
    timeout = config.NETWORK_TIMEOUT_SEC
    if probe is not None:
        timeout = min(timeout, probe.deadline - time.monotonic())
        if timeout <= 0:
            return None, False
    try:
        with urllib.request.urlopen(
            req, timeout=timeout, context=ctx
        ) as resp:
            raw_bytes = resp.read()
            data = json.loads(raw_bytes.decode("utf-8", errors="ignore"))
            if _unwrap_quota_envelope(data) is not None:
                return data, False
    except urllib.error.HTTPError as exc:
        with exc:
            if probe is not None and exc.code in (401, 403):
                probe.rejected.add((port, csrf_token))
            return None, _is_unimplemented_http_error(exc)
    except urllib.error.URLError as exc:
        # urllib wraps connect failures. Only a refusal proves that nothing listens on the port.
        if probe is not None:
            if isinstance(exc.reason, ConnectionRefusedError):
                probe.dead_ports.add(port)
            elif isinstance(exc.reason, TimeoutError):
                probe.slow.add((port, scheme))
    except TimeoutError:
        if probe is not None:
            probe.slow.add((port, scheme))
    except Exception:
        pass
    return None, False


def _call_rpc_single(
    port: int,
    scheme: str,
    csrf_token: str,
    force_refresh: bool = False,
    probe: _Probe | None = None,
) -> dict[str, Any] | None:
    """
    Sends a single HTTP or HTTPS ConnectRPC request to the specified local port.
    Falls back between `RetrieveUserQuotaSummary` and `GetUserQuotaSummary` only when
    the active RPC returns HTTP 404/501 or ConnectRPC `unimplemented`.
    """
    global _ACTIVE_RPC_PATH
    payload = json.dumps({"forceRefresh": True}).encode("utf-8") if force_refresh else b"{}"
    with _CACHE_LOCK:
        active_path = _ACTIVE_RPC_PATH

    data, should_fallback = _post_rpc_path(port, scheme, active_path, csrf_token, payload, probe)
    if data is not None:
        return data
    if not should_fallback:
        return None

    alt_path = FALLBACK_RPC_PATH if active_path == PRIMARY_RPC_PATH else PRIMARY_RPC_PATH
    alt_data, _ = _post_rpc_path(port, scheme, alt_path, csrf_token, payload, probe)
    if alt_data is not None:
        with _CACHE_LOCK:
            if _ACTIVE_RPC_PATH != alt_path:
                _ACTIVE_RPC_PATH = alt_path
                log.info(
                    f"Quota RPC endpoint switched: {active_path.rsplit('/', 1)[-1]} -> "
                    f"{alt_path.rsplit('/', 1)[-1]}."
                )
        return alt_data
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


def _safe_non_negative_int(raw_val: Any) -> int:
    """Converts a proto3 integer/string count to a non-negative int (rejecting bool/NaN)."""
    if isinstance(raw_val, bool) or raw_val is None:
        return 0
    try:
        if isinstance(raw_val, str):
            stripped = raw_val.strip()
            if not stripped:
                return 0
            val = int(stripped)
        elif isinstance(raw_val, int):
            val = raw_val
        else:
            fval = float(raw_val)
            if not math.isfinite(fval):
                return 0
            val = int(fval)
    except (TypeError, ValueError):
        return 0
    return max(0, val)


def _parse_banked_resets(raw_resets: Any) -> list[BankedReset]:
    """Defensively parses optional `bankedResets` entries."""
    if not isinstance(raw_resets, list):
        return []
    parsed: list[BankedReset] = []
    for item in raw_resets:
        if not isinstance(item, dict):
            continue
        raw_ids = item.get("bucketIds")
        bucket_ids = (
            [str(bid) for bid in raw_ids if bid is not None and str(bid).strip()]
            if isinstance(raw_ids, list)
            else []
        )
        parsed.append(
            BankedReset(
                reset_id=str(item.get("resetId") or ""),
                display_label=str(item.get("displayLabel") or ""),
                expire_time=str(item.get("expireTime") or ""),
                claimable=item.get("claimable") is True,
                ineligible_reason=str(item.get("ineligibleReason") or ""),
                remaining_count=_safe_non_negative_int(item.get("remainingCount", 0)),
                bucket_ids=bucket_ids,
            )
        )
    return parsed


def _parse_quota_response(raw_data: dict[str, Any]) -> QuotaReport:
    """Parses the raw RPC response into a QuotaReport object."""
    envelope = _unwrap_quota_envelope(raw_data) if isinstance(raw_data, dict) else None
    if envelope is None:
        envelope = raw_data if isinstance(raw_data, dict) else {}
    resp_obj = envelope.get("response")
    if not isinstance(resp_obj, dict):
        resp_obj = {}
    raw_groups = resp_obj.get("groups")
    if not isinstance(raw_groups, list):
        raw_groups = []
    overage_obj = envelope.get("overageInfo")
    overage_enabled = isinstance(overage_obj, dict) and overage_obj.get("enabled") is True
    banked_resets = _parse_banked_resets(resp_obj.get("bankedResets"))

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
        overage_enabled=overage_enabled,
        banked_resets=banked_resets,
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
                "Antigravity is running, but its access token or port is unavailable. "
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

    # Bounds the whole sweep, however many tokens and ports there are. Discovery is not
    # counted, and urllib timeouts are per socket operation, so this is a soft limit.
    probe = _Probe(time.monotonic() + 5 * config.NETWORK_TIMEOUT_SEC)
    # Every port over HTTP before any HTTPS, so hung ports cannot use up the budget
    # before a healthy one is reached.
    for scheme in ("http", "https"):
        for ep in endpoints:
            for port in ep.ports:
                if time.monotonic() >= probe.deadline or port in probe.dead_ports:
                    continue
                if (port, ep.csrf_token) in probe.rejected or (port, scheme) in probe.slow:
                    continue
                raw_data = _call_rpc_single(
                    port, scheme, ep.csrf_token, force_refresh=effective_force_refresh, probe=probe
                )
                if raw_data is not None:
                    with _CACHE_LOCK:
                        _CACHED_ENDPOINT = (ep.pid, port, scheme, ep.csrf_token)
                    return _parse_quota_response(raw_data)

    # A refusal explains the failure only if no other token on that port just timed out.
    refused = {port for port, _ in probe.rejected} - {port for port, _ in probe.slow}
    return QuotaReport(
        ok=False,
        gemini_weekly_pct=0,
        gemini_5h_pct=0,
        claude_weekly_pct=0,
        claude_5h_pct=0,
        argon_weekly_pct=None,
        error=(
            "language_server refused the request (HTTP 401/403). "
            "Reopen the Antigravity window or sign in again."
            if refused
            else "No response received from language_server ports."
        ),
    )
