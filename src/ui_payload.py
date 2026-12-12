"""
Compatibility facade for the modular UI payload package (`src/ui/payload.py`).
"""

from src.ui.payload import (
    BADGE_CHECK_ACTIVE,
    BADGE_CHECK_MISSING,
    BADGE_CHECK_WAITING_BAR,
    INJECT_NO_TARGET_BAR,
    INJECT_OK,
    build_check_badge_js,
    build_dom_probe_js,
    build_dom_report_js,
    build_injection_js,
    build_poll_update_request_js,
)

__all__ = [
    "BADGE_CHECK_ACTIVE",
    "BADGE_CHECK_MISSING",
    "BADGE_CHECK_WAITING_BAR",
    "INJECT_NO_TARGET_BAR",
    "INJECT_OK",
    "build_check_badge_js",
    "build_dom_probe_js",
    "build_dom_report_js",
    "build_injection_js",
    "build_poll_update_request_js",
]
