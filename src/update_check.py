"""
Release Update Check Module (src/update_check.py)

Asks GitHub once per `UPDATE_CHECK_INTERVAL_SEC` whether a newer release of this
server exists. This is the server's only outbound request: an anonymous GET of the
public "latest release" endpoint with a generic User-Agent. No quota data, tokens
or identifiers are sent. Disable with `AGY_UPDATE_CHECK=0`.

State is cached in a small JSON file in the runtime dir so restarts and multiple
instances neither re-check early nor notify twice for the same version.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from typing import Any

import config
from src.logger import get_logger
from src.notifier import send_desktop_notification

log = get_logger("update")

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_DISK_VERSION_RE = re.compile(r'^SERVER_VERSION\s*:\s*str\s*=\s*"([^"]+)"', re.MULTILINE)
UPDATE_PHRASE = "update live-quota"

# In-process copy of the last state this process wrote. Used together with the file
# so throttling and notify-once still hold when the state file cannot be written.
_MEM_STATE: dict[str, Any] = {}
_FAILED_NOTIFY_VERSIONS: set[str] = set()
_MAX_TAG_METADATA_BYTES = 1 * 1024 * 1024


def parse_version(text: str) -> tuple[int, int, int] | None:
    """Parses `1.7.0` / `v1.7.0`; anything else (including pre-release suffixes) -> None."""
    m = _VERSION_RE.match(str(text or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def is_newer(latest: str, current: str) -> bool:
    """True when `latest` is a valid stable version strictly greater than `current`."""
    lv, cv = parse_version(latest), parse_version(current)
    return lv is not None and cv is not None and lv > cv


def _read_raw_state() -> dict[str, Any]:
    try:
        data = json.loads(config.UPDATE_STATE_PATH.read_text(encoding="utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    if not _MEM_STATE:
        return data
    merged = {**data, **_MEM_STATE}
    file_ts, mem_ts = data.get("last_check_ts"), _MEM_STATE.get("last_check_ts")
    if isinstance(file_ts, (int, float)) and isinstance(mem_ts, (int, float)) and file_ts > mem_ts:
        merged["last_check_ts"] = file_ts
        if "latest_version" in data:
            merged["latest_version"] = data["latest_version"]
    return merged


def _write_raw_state(data: dict[str, Any]) -> None:
    _MEM_STATE.clear()
    _MEM_STATE.update(data)
    path = config.UPDATE_STATE_PATH
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.debug(f"Could not persist update state: {exc}")
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def get_disk_version() -> str:
    """Reads `SERVER_VERSION` from on-disk `config.py`, falling back to `config.SERVER_VERSION`."""
    try:
        text = (config.REPO_ROOT / "config.py").read_text(encoding="utf-8")
        m = _DISK_VERSION_RE.search(text)
        if m and parse_version(m.group(1)):
            return m.group(1)
    except OSError:
        pass
    return config.SERVER_VERSION


def is_restart_required() -> bool:
    """True when the version on disk is strictly newer than the running in-memory `SERVER_VERSION`."""
    return is_newer(get_disk_version(), config.SERVER_VERSION)


def _effective_installed_version() -> str:
    """
    Returns the newer of in-memory `config.SERVER_VERSION` and on-disk `config.py`
    so a running MCP stdio process stops reporting `update_available=True` right
    after an on-demand update finishes.
    """
    current = config.SERVER_VERSION
    disk_ver = get_disk_version()
    return disk_ver if is_newer(disk_ver, current) else current


def _public_state(raw: dict[str, Any]) -> dict[str, Any]:
    latest = raw.get("latest_version")
    latest = latest if isinstance(latest, str) and parse_version(latest) else None
    ts = raw.get("last_check_ts")
    installed = _effective_installed_version()
    return {
        "latest_version": latest,
        "update_available": bool(latest and is_newer(latest, installed)),
        "last_check_ts": float(ts) if isinstance(ts, (int, float)) else 0.0,
    }


def get_update_state() -> dict[str, Any]:
    """Returns the cached update state without touching the network."""
    return _public_state(_read_raw_state())


def _fetch_latest_tag() -> str | None:
    req = urllib.request.Request(
        config.RELEASES_API_URL,
        headers={
            "User-Agent": f"{config.SERVER_NAME}/{config.SERVER_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=config.UPDATE_CHECK_TIMEOUT_SEC) as resp:
            raw_bytes = resp.read(_MAX_TAG_METADATA_BYTES + 1)
            if len(raw_bytes) > _MAX_TAG_METADATA_BYTES:
                return None
            data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except Exception as exc:  # network, HTTP 403 rate limit, bad JSON: all silent
        log.debug(f"Update check failed: {exc}")
        return None
    tag = data.get("tag_name") if isinstance(data, dict) else None
    return tag if isinstance(tag, str) and parse_version(tag) else None


def check_for_update(now: float | None = None, force: bool = False) -> dict[str, Any]:
    """
    Returns `{latest_version, update_available, last_check_ts}`; queries GitHub only when
    enabled and the cached result is older than `UPDATE_CHECK_INTERVAL_SEC` (or `force`).
    """
    raw = _read_raw_state()
    if not config.UPDATE_CHECK_ENABLED:
        return {"latest_version": None, "update_available": False, "last_check_ts": 0.0}

    now = time.time() if now is None else now
    pub = _public_state(raw)
    last = pub["last_check_ts"]
    if not force and last and (now - last) < config.UPDATE_CHECK_INTERVAL_SEC:
        return pub

    tag = _fetch_latest_tag()
    raw["last_check_ts"] = now
    if tag is not None:
        raw["latest_version"] = tag.lstrip("v")
    # On failure keep the previously known version so a brief outage does not hide it.
    _write_raw_state(raw)
    return _public_state(raw)


def update_notice_text(state: dict[str, Any]) -> str:
    """Tooltip line for the title-bar badge, or `""` when no update is available."""
    if not state.get("update_available") or not state.get("latest_version"):
        return ""
    return f'Update available: v{state["latest_version"]} (ask your agent: "{UPDATE_PHRASE}")'


def maybe_notify_update(state: dict[str, Any]) -> bool:
    """Sends one desktop notification per newly available version. Returns True if sent."""
    latest = state.get("latest_version")
    if not state.get("update_available") or not latest:
        return False
    if not config.ENABLE_DESKTOP_NOTIFICATIONS:
        return False
    raw = _read_raw_state()
    if raw.get("notified_version") == latest or latest in _FAILED_NOTIFY_VERSIONS:
        return False
    message = f'Live Quota v{latest} is available. Ask your AI agent: "{UPDATE_PHRASE}".'
    sent = send_desktop_notification("Live Quota update available", message, urgency="normal", icon="software-update-available")
    if sent:
        raw["notified_version"] = latest
        _write_raw_state(raw)
    else:
        _FAILED_NOTIFY_VERSIONS.add(latest)
    return sent
