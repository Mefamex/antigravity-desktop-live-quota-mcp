"""
In-Browser (DOM) Live Quota Badge Payload Builder (src/ui/payload.py)

Assembles the isolated, idempotent JavaScript injected into Antigravity Desktop
windows from modular JS source files under `src/ui/js/` plus runtime `config`
constants.
"""

from __future__ import annotations

import json
from pathlib import Path

import config

# Results of `build_injection_js()`.
INJECT_OK = "OK"
INJECT_NO_TARGET_BAR = "NO_TARGET_BAR"

# Results of `build_check_badge_js()`.
BADGE_CHECK_ACTIVE = "ACTIVE"            # badge mounted and payload running
BADGE_CHECK_WAITING_BAR = "WAITING_BAR"  # payload running, waiting for a title bar to mount
BADGE_CHECK_MISSING = "MISSING"          # payload absent (fresh window or page reload)

_JS_DIR = Path(__file__).resolve().parent / "js"
_JS_PARTS = (
    "01_state.js",
    "02_card.js",
    "03_quota.js",
    "04_layout.js",
    "05_badge_lifecycle.js",
)


def _load_js_bundle() -> str:
    return "\n".join((_JS_DIR / name).read_text(encoding="utf-8") for name in _JS_PARTS)


def build_check_badge_js(
    update_notice: str = "",
    update_info: dict[str, object] | None = None,
    update_status: dict[str, object] | None = None,
) -> str:
    """
    Returns the JS expression checking whether the badge is active in the DOM.
    Also publishes safe, read-only update metadata (`available`, `version`, status)
    to `window` — never any URL, command, or executable payload.
    """
    badge_id = json.dumps(config.BADGE_ELEMENT_ID)
    safe_info = {
        "available": bool((update_info or {}).get("available", False)),
        "version": str((update_info or {}).get("version") or ""),
    }
    safe_status = {
        "state": str((update_status or {}).get("state") or "idle"),
        "message": str((update_status or {}).get("message") or ""),
        "version": str((update_status or {}).get("version") or ""),
    }
    return (
        f"(window.__AGY_UPDATE_NOTICE__ = {json.dumps(update_notice)}, "
        f"window.__AGY_UPDATE_INFO__ = {json.dumps(safe_info)}, "
        f"window.__AGY_UPDATE_STATUS__ = {json.dumps(safe_status)}, "
        f"(() => {{ const s = window.__AGY_QUOTA_STATE__; "
        f"if (!s || !s.active) return {json.dumps(BADGE_CHECK_MISSING)}; "
        f"if (typeof s.onUpdateMeta === 'function') {{ try {{ s.onUpdateMeta(); }} catch (_e) {{}} }} "
        f"if (document.getElementById({badge_id})) return {json.dumps(BADGE_CHECK_ACTIVE)}; "
        f"return s.barMissing ? {json.dumps(BADGE_CHECK_WAITING_BAR)} : {json.dumps(BADGE_CHECK_MISSING)}; }})())"
    )


def build_poll_update_request_js() -> str:
    """
    Returns a read-only JS expression that reads the parameterless update request
    sequence counter incremented when the user clicks 'Click to Update'.
    """
    return "Number(window.__AGY_UPDATE_REQUEST_SEQ__ || 0)"


def build_dom_probe_js() -> str:
    """
    Returns a read-only JS expression describing the badge mount state of a window,
    used by status diagnostics to surface Antigravity UI changes.
    """
    badge_id = json.dumps(config.BADGE_ELEMENT_ID)
    return (
        "(() => { const s = window.__AGY_QUOTA_STATE__; return {"
        f"badge_mounted: Boolean(document.getElementById({badge_id})), "
        "injected: Boolean(s && s.active), "
        "bar_missing: Boolean(s && s.barMissing), "
        "app_version: (window.__APP_CONFIG__ && window.__APP_CONFIG__.appVersion) || null"
        "}; })()"
    )


def build_dom_report_js(max_y: int = 80) -> str:
    """
    Returns a read-only JS expression describing the title bar area (top `max_y`
    pixels): element test ids, tags, classes and geometry, window-controls overlay
    and model selector label. It never collects text content, so conversation
    titles and messages stay out of bug reports. Used by `main.py --dom-report`
    to adapt the badge to Antigravity UI changes.
    """
    badge_id = json.dumps(config.BADGE_ELEMENT_ID)
    bar_selector = json.dumps(config.TARGET_BAR_SELECTOR)
    return f"""
(() => {{
    const MAX_Y = {int(max_y)};
    const rectOf = (el) => {{
        const r = el.getBoundingClientRect();
        return {{ x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) }};
    }};
    const describe = (el) => {{
        const style = getComputedStyle(el);
        const parent = el.parentElement;
        return {{
            tag: el.tagName.toLowerCase(),
            testid: el.getAttribute("data-testid"),
            cls: String(el.className || "").slice(0, 160),
            rect: rectOf(el),
            region: style.getPropertyValue("-webkit-app-region") || style.getPropertyValue("app-region") || null,
            display: style.display,
            justify: style.justifyContent,
            children: el.children.length,
            parent_testid: parent ? parent.getAttribute("data-testid") : null,
            parent_cls: parent ? String(parent.className || "").slice(0, 120) : null,
        }};
    }};
    const inTop = (el) => {{
        const r = el.getBoundingClientRect();
        return r.height > 0 && r.width > 0 && r.top < MAX_Y;
    }};
    const all = (sel) => Array.from(document.querySelectorAll(sel));
    const wco = navigator.windowControlsOverlay;
    let overlayRect = null;
    try {{
        if (wco && wco.visible) {{
            const r = wco.getTitlebarAreaRect();
            overlayRect = {{ x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }};
        }}
    }} catch (_err) {{}}
    const modelBtn = document.querySelector('button[data-testid="model-selector-trigger"]');
    const badge = document.getElementById({badge_id});
    let primaryMatch = null;
    try {{ primaryMatch = document.querySelector({bar_selector}) ? true : false; }} catch (_err) {{ primaryMatch = "invalid selector"; }}
    return {{
        app_version: (window.__APP_CONFIG__ && window.__APP_CONFIG__.appVersion) || null,
        user_agent_platform: navigator.platform,
        viewport: {{ w: window.innerWidth, h: window.innerHeight, dpr: window.devicePixelRatio }},
        window_controls_overlay: {{ supported: Boolean(wco), visible: Boolean(wco && wco.visible), titlebar_area: overlayRect }},
        target_bar_selector: {bar_selector},
        target_bar_selector_matches: primaryMatch,
        badge: badge ? {{ ...rectOf(badge), parent: describe(badge.parentElement) }} : null,
        bar_missing: Boolean(window.__AGY_QUOTA_STATE__ && window.__AGY_QUOTA_STATE__.barMissing),
        pane_titlebar_toolbar_count: all('[data-testid="pane-titlebar-toolbar"]').length,
        pane_titlebar_toolbars: all('[data-testid="pane-titlebar-toolbar"]').map((el) => ({{
            rect: rectOf(el),
            parent: el.parentElement ? describe(el.parentElement) : null,
        }})),
        window_control_elements: all('[data-testid*="window-control"]').map((el) => ({{ testid: el.getAttribute("data-testid"), rect: rectOf(el) }})),
        titlebar_class_elements: all('[class*="titlebar"]').filter(inTop).slice(0, 20).map(describe),
        top_testid_elements: all("[data-testid]").filter(inTop).slice(0, 80).map(describe),
        model_selector_aria_label: modelBtn ? modelBtn.getAttribute("aria-label") : null,
    }};
}})()
"""


def build_injection_js() -> str:
    """
    Returns fully isolated and idempotent JavaScript code to be injected into
    the Antigravity Desktop window.
    """
    enable_pulse_js = "true" if config.ENABLE_PULSE_ALERT else "false"
    header = f"""
(() => {{
    const BADGE_ID = {json.dumps(config.BADGE_ELEMENT_ID)};
    const CARD_ID = BADGE_ID + "-card";
    const BUBBLE_ID = BADGE_ID + "-bubble";
    const UPDATE_BTN_ID = BADGE_ID + "-update-btn";
    const CARD_HIDE_DELAY_MS = 1000;
    const STYLE_ID = "agy-quota-pulse-style";
    const INJECT_OK = {json.dumps(INJECT_OK)};
    const INJECT_NO_TARGET_BAR = {json.dumps(INJECT_NO_TARGET_BAR)};
    const DEFAULT_BAR_SELECTOR = {json.dumps(config.DEFAULT_TARGET_BAR_SELECTOR)};
    const BAR_SELECTOR = {json.dumps(config.TARGET_BAR_SELECTOR)};
    const FALLBACK_BAR_SELECTORS = [
        '[class*="@container/titlebar"]',
        '[class*="titlebar"]',
        '[data-testid="title-menu-bar"]',
        '[data-testid*="title-menu"]',
        '[data-testid*="title-bar"]',
        '[role="banner"]',
        'header'
    ];
    const POLL_MS = {config.BROWSER_FETCH_INTERVAL_MS};
    const CLICK_COOLDOWN_MS = {int(config.FORCE_REFRESH_COOLDOWN_SEC * 1000)};
    const HIGH_PCT = {config.THRESHOLD_HIGH_PCT};
    const LOW_PCT = {config.THRESHOLD_LOW_PCT};
    const PULSE_THRESHOLD = {config.PULSE_ALERT_THRESHOLD_PCT};
    const BURN_MIN_HISTORY_MIN = 5;
    const ENABLE_PULSE = {enable_pulse_js};
    const COLOR_HIGH = {json.dumps(config.COLOR_HIGH)};
    const COLOR_MED = {json.dumps(config.COLOR_MEDIUM)};
    const COLOR_LOW = {json.dumps(config.COLOR_LOW)};
"""
    return header + "\n" + _load_js_bundle() + "})()\n"
