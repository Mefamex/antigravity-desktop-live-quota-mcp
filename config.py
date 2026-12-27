"""
antigravity-desktop-live-quota-mcp - Central Configuration Module (config.py)

3-Tier Configuration Precedence:
1. Safe in-code defaults (constants in this file)
2. External/user configuration
3. Environment variable overrides (e.g., AGY_WATCHER_CHECK_SEC=15)
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def _env_int(key: str, default: int, min_value: int | None = None) -> int:
    val = os.environ.get(key)
    if val is not None:
        stripped = val.strip()
        if stripped.isascii() and stripped.isdigit():
            parsed = int(stripped)
            if min_value is not None and parsed < min_value:
                return min_value
            return parsed
    return default


def _env_bool(key: str, default: bool) -> bool:
    val = os.environ.get(key)
    if val is not None:
        return val.strip().lower() in ("1", "true", "yes", "on")
    return default


# ============================================================================
# 1. SERVER IDENTITY
# ============================================================================
SERVER_NAME: str = "antigravity-desktop-live-quota-mcp"
SERVER_VERSION: str = "1.11.4"
PROTOCOL_VERSION: str = "2025-11-25"

# ============================================================================
# 2. FILE AND DIRECTORY PATHS
# ============================================================================
HOME_DIR: Path = Path.home()


def _default_antigravity_user_data_dir() -> Path:
    """Resolves the Antigravity user data directory for the current OS."""
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or (HOME_DIR / "AppData" / "Roaming"))
        for candidate in ("Antigravity", "antigravity"):
            path = appdata / candidate
            if path.exists():
                return path
        return appdata / "Antigravity"
    return HOME_DIR / ".config" / "Antigravity"


ANTIGRAVITY_USER_DATA_DIR: Path = _default_antigravity_user_data_dir()
ANTIGRAVITY_LOGS_DIR: Path = ANTIGRAVITY_USER_DATA_DIR / "logs"

# File where Antigravity Desktop writes the active Chrome DevTools port
DEVTOOLS_PORT_FILE: Path = Path(
    os.environ.get("AGY_DEVTOOLS_PORT_FILE")
    or os.environ.get("AGY_BROWSER_ACTIVE_PORT_FILE")
    or str(ANTIGRAVITY_USER_DATA_DIR / "DevToolsActivePort")
)

# Kernel lock file (stored on tmpfs / temp dir) ensuring only a single process
# performs UI injection during multi-instance execution
_runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
LOCK_FILE_PATH: Path = Path(_runtime_dir) / "antigravity-desktop-live-quota.lock"

# ============================================================================
# 3. TIMING AND POLLING SETTINGS
# ============================================================================
# Interval (ms) for the in-window JS loop to fetch quota from the local language_server
BROWSER_FETCH_INTERVAL_MS: int = _env_int("AGY_BROWSER_FETCH_MS", 60_000, min_value=1000)

# Interval (sec) for the leader MCP process to check windows (handles Ctrl+R or new windows)
WATCHER_CHECK_INTERVAL_SEC: int = _env_int("AGY_WATCHER_CHECK_SEC", 5, min_value=1)

# Interval (sec) for the leader process to query cloud quota for desktop notifications
WATCHER_NOTIFY_INTERVAL_SEC: int = _env_int("AGY_WATCHER_NOTIFY_SEC", 120, min_value=1)

# Minimum cooldown (sec) between forced cloud quota refreshes (click / force_refresh=True)
FORCE_REFRESH_COOLDOWN_SEC: float = float(_env_int("AGY_FORCE_REFRESH_COOLDOWN_SEC", 5))

# Timeout duration (sec) for local HTTP and WebSocket connections
NETWORK_TIMEOUT_SEC: float = float(_env_int("AGY_NETWORK_TIMEOUT_SEC", 2, min_value=1))

# ============================================================================
# 4. VISUAL BADGE (UI BADGE) AND COLOR THRESHOLDS
# ============================================================================
UI_Injection_Enabled: bool = _env_bool("AGY_UI_INJECTION_ENABLED", True)

# DOM element ID and target top-bar selector (overridable via AGY_TARGET_BAR_SELECTOR)
BADGE_ELEMENT_ID: str = "agy-live-quota-pill"
DEFAULT_TARGET_BAR_SELECTOR: str = '[class*="@container/titlebar"]'
TARGET_BAR_SELECTOR: str = (
    os.environ.get("AGY_TARGET_BAR_SELECTOR") or DEFAULT_TARGET_BAR_SELECTOR
)

# Color thresholds based on remaining percentage
THRESHOLD_HIGH_PCT: int = _env_int("AGY_THRESHOLD_HIGH", 50)  # > 50% Green
THRESHOLD_LOW_PCT: int = _env_int("AGY_THRESHOLD_LOW", 20)    # > 20% Yellow, below Red

# Subtle pulse alert at critical quota threshold
PULSE_ALERT_THRESHOLD_PCT: int = _env_int("AGY_PULSE_ALERT_THRESHOLD_PCT", 15)  # <= 15% Pulse alert
ENABLE_PULSE_ALERT: bool = _env_bool("AGY_ENABLE_PULSE_ALERT", True)

COLOR_HIGH: str = "#4ade80"   # Green
COLOR_MEDIUM: str = "#fbbf24" # Yellow / Amber
COLOR_LOW: str = "#f87171"    # Red

# ============================================================================
# 5. LOGGING SETTINGS
# ============================================================================
# Note: In the MCP stdio protocol, stdout is ONLY for JSON-RPC messages.
# All logs are strictly written to stderr.
LOG_LEVEL: str = os.environ.get("AGY_LOG_LEVEL", "INFO").upper()
LOG_FILE: str = os.environ.get("AGY_LOG_FILE", "").strip()

# ============================================================================
# 6. DESKTOP NOTIFICATION SETTINGS
# ============================================================================
ENABLE_DESKTOP_NOTIFICATIONS: bool = _env_bool("AGY_ENABLE_NOTIFICATIONS", True)
NOTIFICATION_CRITICAL_THRESHOLD_PCT: int = _env_int("AGY_NOTIFY_THRESHOLD_PCT", 15)
NOTIFICATION_COOLDOWN_MINUTES: int = _env_int("AGY_NOTIFY_COOLDOWN_MIN", 30)
ENABLE_RESET_NOTIFICATION: bool = _env_bool("AGY_ENABLE_RESET_NOTIFY", True)
NOTIFICATION_APP_NAME: str = "Antigravity Quota"

# ============================================================================
# 7. UPDATE CHECK SETTINGS
# ============================================================================
# The only outbound request of this server: an anonymous GitHub "latest release"
# lookup (no quota data, tokens or identifiers). Disable with AGY_UPDATE_CHECK=0.
UPDATE_CHECK_ENABLED: bool = _env_bool("AGY_UPDATE_CHECK", True)
UPDATE_CHECK_INTERVAL_SEC: int = _env_int("AGY_UPDATE_CHECK_SEC", 86_400, min_value=1)
UPDATE_CHECK_TIMEOUT_SEC: float = 5.0
RELEASES_API_URL: str = (
    "https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/releases/latest"
)
UPDATE_STATE_PATH: Path = Path(_runtime_dir) / "antigravity-desktop-live-quota.update.json"
UPDATE_LOCK_PATH: Path = Path(_runtime_dir) / "antigravity-desktop-live-quota.update.lock"
REPO_ROOT: Path = Path(__file__).resolve().parent

