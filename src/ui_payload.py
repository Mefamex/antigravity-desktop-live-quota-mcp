"""
In-Browser (DOM) Live Quota Badge Payload (src/ui_payload.py)

This module generates the isolated JavaScript code injected into the
Antigravity Desktop window.

Features:
1. Dynamic Time Remaining Counter: Displays remaining time computed from
   `resetTime` instead of static `/w` and `/5h` labels (e.g., `1:20h`, `3.5d`).
2. Active Model Highlight: Reads the currently selected model in the DOM and
   highlights the corresponding group tag (`⚡G`, `Ar`, `C`) with a bright background and glow.
3. Critical Threshold Pulse Alert: Activates a subtle red pulse animation around
   the badge when quota drops below the threshold (`config.PULSE_ALERT_THRESHOLD_PCT`).
4. Hover Card: A small aligned table (limit, percentage left, time to reset, clock
   time) replaces the native tooltip, which cannot align columns.
5. Double-Layer Collision Guard (Idempotency): Cleans up previous timers and
   observers to prevent duplicate loops or memory leaks.
"""

from __future__ import annotations

import json

import config

# Results of `build_injection_js()`.
INJECT_OK = "OK"
INJECT_NO_TARGET_BAR = "NO_TARGET_BAR"

# Results of `build_check_badge_js()`.
BADGE_CHECK_ACTIVE = "ACTIVE"            # badge mounted and payload running
BADGE_CHECK_WAITING_BAR = "WAITING_BAR"  # payload running, waiting for a title bar to mount
BADGE_CHECK_MISSING = "MISSING"          # payload absent (fresh window or page reload)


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

    return f"""
(() => {{
    const BADGE_ID = {json.dumps(config.BADGE_ELEMENT_ID)};
    const CARD_ID = BADGE_ID + "-card";
    const BUBBLE_ID = BADGE_ID + "-bubble";
    const UPDATE_BTN_ID = BADGE_ID + "-update-btn";
    const CARD_HIDE_DELAY_MS = 1000;
    const STYLE_ID = "agy-quota-pulse-style";
    const BAR_SELECTOR = {json.dumps(config.TARGET_BAR_SELECTOR)};
    const FALLBACK_BAR_SELECTORS = [
        '[class*="@container/titlebar"]',
        '[class*="titlebar"]',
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
    const COLOR_HIGH = "{config.COLOR_HIGH}";
    const COLOR_MED = "{config.COLOR_MEDIUM}";
    const COLOR_LOW = "{config.COLOR_LOW}";

    // Clean up timers and observer from any previous instance (Idempotency)
    const prevHistory = window.__AGY_QUOTA_STATE__?.history;
    const history = {{ g5h: [], c5h: [] }};
    if (Array.isArray(prevHistory)) {{
        history.g5h = prevHistory
            .filter(e => e && typeof e.t === "number" && typeof e.g5h === "number")
            .map(e => ({{ t: e.t, pct: e.g5h }}))
            .slice(-30);
        history.c5h = prevHistory
            .filter(e => e && typeof e.t === "number" && typeof e.c5h === "number")
            .map(e => ({{ t: e.t, pct: e.c5h }}))
            .slice(-30);
    }} else if (prevHistory && typeof prevHistory === "object") {{
        if (Array.isArray(prevHistory.g5h)) {{
            history.g5h = prevHistory.g5h
                .filter(e => e && typeof e.t === "number" && typeof e.pct === "number")
                .slice(-30);
        }}
        if (Array.isArray(prevHistory.c5h)) {{
            history.c5h = prevHistory.c5h
                .filter(e => e && typeof e.t === "number" && typeof e.pct === "number")
                .slice(-30);
        }}
    }}
    const prevQuota = window.__AGY_QUOTA_STATE__?.lastQuota || null;
    const prevInstalledAt = window.__AGY_QUOTA_STATE__?.installedAt || Date.now();
    if (window.__AGY_QUOTA_STATE__) {{
        window.__AGY_QUOTA_STATE__.active = false;
        if (window.__AGY_QUOTA_STATE__.fetchTimerId) {{
            clearInterval(window.__AGY_QUOTA_STATE__.fetchTimerId);
        }}
        if (window.__AGY_QUOTA_STATE__.renderTimerId) {{
            clearInterval(window.__AGY_QUOTA_STATE__.renderTimerId);
        }}
        if (window.__AGY_QUOTA_STATE__.flashTimerId && typeof clearTimeout === "function") {{
            clearTimeout(window.__AGY_QUOTA_STATE__.flashTimerId);
        }}
        if (window.__AGY_QUOTA_STATE__.bubbleTimerId && typeof clearTimeout === "function") {{
            clearTimeout(window.__AGY_QUOTA_STATE__.bubbleTimerId);
        }}
        if (window.__AGY_QUOTA_STATE__.hideCardTimerId && typeof clearTimeout === "function") {{
            clearTimeout(window.__AGY_QUOTA_STATE__.hideCardTimerId);
        }}
        if (window.__AGY_QUOTA_STATE__.reattachFrameId !== null && window.__AGY_QUOTA_STATE__.reattachFrameId !== undefined) {{
            cancelAnimationFrame(window.__AGY_QUOTA_STATE__.reattachFrameId);
        }}
        if (window.__AGY_QUOTA_STATE__.resizeFrameId !== null && window.__AGY_QUOTA_STATE__.resizeFrameId !== undefined) {{
            cancelAnimationFrame(window.__AGY_QUOTA_STATE__.resizeFrameId);
        }}
        if (window.__AGY_QUOTA_STATE__.observer) {{
            window.__AGY_QUOTA_STATE__.observer.disconnect();
        }}
        if (window.__AGY_QUOTA_STATE__.resizeObserver) {{
            window.__AGY_QUOTA_STATE__.resizeObserver.disconnect();
        }}
        if (window.__AGY_QUOTA_STATE__.onBlur && typeof window.removeEventListener === "function") {{
            window.removeEventListener("blur", window.__AGY_QUOTA_STATE__.onBlur);
        }}
        if (window.__AGY_QUOTA_STATE__.onOutsideClick && typeof document.removeEventListener === "function") {{
            document.removeEventListener("mousedown", window.__AGY_QUOTA_STATE__.onOutsideClick);
        }}
        if (window.__AGY_QUOTA_STATE__.onDocKeyDown && typeof document.removeEventListener === "function") {{
            document.removeEventListener("keydown", window.__AGY_QUOTA_STATE__.onDocKeyDown);
        }}
    }}
    // Always rebuild any leftover badge/card (even if __AGY_QUOTA_STATE__ was cleared)
    // so stale event handlers bound to a previous state can never fire.
    for (const id of [BADGE_ID, CARD_ID, BUBBLE_ID]) {{
        const stale = document.getElementById(id);
        if (stale && typeof stale.remove === "function") stale.remove();
    }}

    const state = {{
        active: true,
        isRefreshing: false,
        fetchSeq: 0,
        lastAppliedSeq: 0,
        fetchTimerId: null,
        renderTimerId: null,
        flashTimerId: null,
        bubbleTimerId: null,
        hideCardTimerId: null,
        badgeHovered: false,
        cardHovered: false,
        localUpdatePending: false,
        localUpdatePendingAt: 0,
        lastRenderedCardHtml: "",
        onUpdateMeta: null,
        isPolling: false,
        reattachFrameId: null,
        resizeFrameId: null,
        observer: null,
        resizeObserver: null,
        onBlur: null,
        onOutsideClick: null,
        onDocKeyDown: null,
        observedBar: null,
        layoutTier: "full",
        activeGroup: "",
        cardHtml: "",
        lastQuota: prevQuota,
        lastArgonGroup: null,
        lastArgonAt: 0,
        lastForceRefreshAt: 0,
        barMissing: false,
        installedAt: prevInstalledAt,
        history: history
    }};
    window.__AGY_QUOTA_STATE__ = state;

    // Append CSS pulse animation (Keyframes) to document head once
    if (!document.getElementById(STYLE_ID)) {{
        const style = document.createElement("style");
        style.id = STYLE_ID;
        style.textContent = `
            @keyframes agy-quota-pulse {{
                0%, 100% {{
                    box-shadow: 0 0 0 0 rgba(248, 113, 113, 0);
                    border-color: rgba(248, 113, 113, 0.35);
                }}
                50% {{
                    box-shadow: 0 0 8px 1px rgba(248, 113, 113, 0.5);
                    border-color: rgba(248, 113, 113, 0.85);
                }}
            }}
        `;
        document.head.appendChild(style);
    }}

    function pickColor(pct) {{
        if (pct > HIGH_PCT) return COLOR_HIGH;
        if (pct > LOW_PCT) return COLOR_MED;
        return COLOR_LOW;
    }}

    // Minutes until a bucket runs dry at the recent pace, or null when it is not
    // draining, is already empty, or the history is too short to extrapolate from.
    function estimateMinutesToEmpty(key, currentPct) {{
        const arr = state.history?.[key];
        if (!arr || arr.length < 2 || currentPct <= 0) return null;
        const elapsedMin = (arr[arr.length - 1].t - arr[0].t) / 60000;
        const drop = arr[0].pct - currentPct;
        if (elapsedMin < BURN_MIN_HISTORY_MIN || drop <= 0) return null;
        return Math.round(currentPct / (drop / elapsedMin));
    }}

    function formatTimeRemaining(resetTimeStr, windowType) {{
        if (!resetTimeStr) return windowType === "5h" ? "5h" : "w";
        try {{
            const resetDate = new Date(resetTimeStr);
            const diffMs = resetDate.getTime() - Date.now();
            if (!Number.isFinite(diffMs)) {{
                return windowType === "5h" ? "5h" : "w";
            }}
            if (diffMs <= 0) {{
                return windowType === "5h" ? "0m" : "0d";
            }}
            const diffMin = Math.floor(diffMs / 60000);
            const diffHours = Math.floor(diffMin / 60);

            // Under a day, "3:39h" says more than "0.2d"
            if (windowType === "5h" || diffHours < 24) {{
                const remMin = diffMin % 60;
                return `${{diffHours}}:${{remMin.toString().padStart(2, '0')}}h`;
            }} else {{
                const days = diffMs / 86400000;
                return `${{days.toFixed(1)}}d`;
            }}
        }} catch (_err) {{
            return windowType === "5h" ? "5h" : "w";
        }}
    }}

    function escapeHtml(text) {{
        return String(text ?? "")
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }}

    function formatDuration(totalMin) {{
        const min = Math.max(0, Math.floor(totalMin));
        const d = Math.floor(min / 1440);
        const h = Math.floor((min % 1440) / 60);
        if (d > 0) return `${{d}}d ${{h}}h`;
        if (h > 0) return `${{h}}h ${{min % 60}}m`;
        return `${{min}}m`;
    }}

    function formatClock(resetMs) {{
        const at = new Date(resetMs);
        const hhmm = `${{String(at.getHours()).padStart(2, "0")}}:${{String(at.getMinutes()).padStart(2, "0")}}`;
        if (resetMs - Date.now() < 86400000) return hhmm;
        return `${{["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][at.getDay()]}} ${{hhmm}}`;
    }}

    function toSafePct(rawFraction) {{
        if (typeof rawFraction === "boolean" || rawFraction === null || rawFraction === undefined) return 100;
        const num = Number(rawFraction);
        if (!Number.isFinite(num)) return 100;
        return Math.round(Math.max(0, Math.min(1, num)) * 100);
    }}

    // Hover card: one block per model group (active group first), one aligned row per limit.
    function getUpdateMeta() {{
        const info = window.__AGY_UPDATE_INFO__;
        const status = window.__AGY_UPDATE_STATUS__;
        const available = Boolean(info && info.available);
        const version = String((info && info.version) || "");
        let stState = String((status && status.state) || "idle");
        let stMsg = String((status && status.message) || "");
        const stVersion = String((status && status.version) || "");
        // If a newer release arrives after an earlier in-process update, do not keep old "updated" state sticky.
        if (stState === "updated" && available && version && stVersion && stVersion !== version) {{
            stState = "idle";
            stMsg = "";
        }}
        const LOCAL_PENDING_TIMEOUT_MS = 20000;
        if (state.localUpdatePending && stState === "idle") {{
            if (state.localUpdatePendingAt > 0 && (Date.now() - state.localUpdatePendingAt) >= LOCAL_PENDING_TIMEOUT_MS) {{
                state.localUpdatePending = false;
                state.localUpdatePendingAt = 0;
                stState = "error";
                stMsg = 'Update did not start. Try again or ask your agent: "update live-quota".';
            }} else {{
                stState = "updating";
                if (!stMsg) stMsg = "Starting update...";
            }}
        }} else if (stState !== "updating" && stState !== "in_progress" && stState !== "idle") {{
            state.localUpdatePending = false;
            state.localUpdatePendingAt = 0;
        }}
        const updatedForCurrent = stState === "updated" && (!version || !stVersion || stVersion === version);
        return {{
            available,
            version,
            statusState: stState,
            statusMessage: stMsg,
            updatedForCurrent,
        }};
    }}

    function hideBubble() {{
        if (state.bubbleTimerId && typeof clearTimeout === "function") {{
            clearTimeout(state.bubbleTimerId);
            state.bubbleTimerId = null;
        }}
        const bubble = document.getElementById(BUBBLE_ID);
        if (bubble && typeof bubble.remove === "function") bubble.remove();
    }}

    function maybeShowUpdateBubble(badge) {{
        if (!state.active || !badge || !document.body) return;
        if (document.getElementById(CARD_ID)) return;
        const meta = getUpdateMeta();
        if (!meta.available || meta.updatedForCurrent) return;
        const bubbleKey = meta.version || window.__AGY_UPDATE_NOTICE__ || "update";
        if (window.__AGY_UPDATE_BUBBLE_SHOWN_VERSION__ === bubbleKey) return;
        window.__AGY_UPDATE_BUBBLE_SHOWN_VERSION__ = bubbleKey;
        hideBubble();
        const bubble = document.createElement("div");
        bubble.id = BUBBLE_ID;
        bubble.style.cssText = [
            "position: fixed",
            "z-index: 2147483647",
            "pointer-events: none",
            "box-sizing: border-box",
            "padding: 6px 10px",
            "border-radius: 8px",
            "background: #1f2023",
            "border: 1px solid rgba(147, 197, 253, 0.45)",
            "box-shadow: 0 6px 20px rgba(0, 0, 0, 0.45)",
            "color: #dbeafe",
            "font: 11px/1.35 ui-sans-serif, system-ui, -apple-system, sans-serif",
            "white-space: nowrap"
        ].join(";");
        const label = meta.version ? `↑ Update available: v${{meta.version}}` : "↑ Update available";
        bubble.textContent = label;
        bubble.innerHTML = escapeHtml(label);
        document.body.appendChild(bubble);
        const anchor = badge.getBoundingClientRect();
        const vw = window.innerWidth || 0;
        const bw = bubble.offsetWidth || 160;
        const maxLeft = vw > 0 ? Math.max(8, vw - bw - 8) : anchor.left;
        bubble.style.top = `${{Math.round(anchor.bottom + 6)}}px`;
        bubble.style.left = `${{Math.round(Math.max(8, Math.min(anchor.left, maxLeft)))}}px`;
        if (typeof setTimeout === "function") {{
            state.bubbleTimerId = setTimeout(() => {{
                state.bubbleTimerId = null;
                hideBubble();
            }}, 5000);
        }}
    }}

    function buildCardHtml(quota, activeGroup) {{
        const NAMES = {{ gemini: "Gemini", argon: "Gemini Argon", claude: "Claude / GPT" }};
        const WINDOWS = {{ "5h": "5 hour", weekly: "Weekly" }};
        const HISTORY_KEYS = {{ gemini: "g5h", claude: "c5h" }};
        const MUTED = "color:#9ca3af;";
        const CELL = "padding:3px 0 3px 18px; text-align:right; white-space:nowrap;";

        const groups = (quota.groups || [])
            .map(g => ({{ key: mapGroupDisplayName(g.displayName), name: g.displayName || "", buckets: g.buckets || [] }}))
            .filter(g => g.buckets.length > 0);
        groups.sort((a, b) => Number(b.key === activeGroup && activeGroup !== "") - Number(a.key === activeGroup && activeGroup !== ""));

        const rows = groups.map((g, index) => {{
            const buckets = g.buckets
                .map(b => {{
                    const resetMs = b.resetTime ? new Date(b.resetTime).getTime() : NaN;
                    return {{
                        window: String(b.window || ""),
                        pct: toSafePct(b.remainingFraction),
                        resetMs: Number.isFinite(resetMs) ? resetMs : null
                    }};
                }})
                // Same order as the badge: weekly, then 5h
                .sort((a, b) => Number(a.window === "5h") - Number(b.window === "5h"));
            const weeklyEmpty = buckets.some(b => b.window === "weekly" && b.pct === 0);
            const isActive = g.key !== "" && g.key === activeGroup;

            const top = index > 0 ? "border-top:1px solid rgba(255,255,255,0.09); padding:9px 0 3px;" : "padding:0 0 3px;";
            const chip = isActive
                ? '<span style="margin-left:7px; padding:1px 6px; border-radius:9999px; font-size:10px; font-weight:600; color:#93c5fd; background:rgba(96,165,250,0.18);">active</span>'
                : "";
            let html = `<tr><td colspan="5" style="${{top}} font-weight:600; color:#f3f4f6;">${{escapeHtml(NAMES[g.key] || g.name)}}${{chip}}</td></tr>`;

            buckets.forEach((b, i) => {{
                // The 5-hour limit does not apply while the weekly one is used up
                const idle = weeklyEmpty && b.window !== "weekly";
                const last = i === buckets.length - 1 && index < groups.length - 1 ? "padding-bottom:9px;" : "";
                const color = pickColor(b.pct);
                const leftMin = b.resetMs === null ? null : (b.resetMs - Date.now()) / 60000;
                html += `<tr style="${{idle ? "opacity:0.4;" : ""}}">`
                    + `<td style="padding:3px 0; ${{MUTED}} white-space:nowrap; ${{last}}">${{escapeHtml(WINDOWS[b.window] || b.window)}}</td>`
                    + `<td style="padding:3px 0 3px 18px; ${{last}}"><div style="width:72px; height:4px; border-radius:2px; background:rgba(255,255,255,0.12); overflow:hidden;"><div style="width:${{Math.max(0, Math.min(100, b.pct))}}%; height:100%; background:${{color}};"></div></div></td>`
                    + `<td style="${{CELL}} padding-left:10px; font-weight:700; color:${{color}}; ${{last}}">${{b.pct}}%</td>`
                    + `<td style="${{CELL}} color:#e5e7eb; ${{last}}">${{leftMin === null ? "-" : formatDuration(leftMin)}}</td>`
                    + `<td style="${{CELL}} ${{MUTED}} ${{last}}">${{leftMin === null ? "-" : formatClock(b.resetMs)}}</td>`
                    + `</tr>`;
                // Pace warning only when the quota would run out before it resets
                if (b.window === "5h" && !idle && HISTORY_KEYS[g.key]) {{
                    const emptyMin = estimateMinutesToEmpty(HISTORY_KEYS[g.key], b.pct);
                    if (emptyMin !== null && leftMin !== null && emptyMin < leftMin) {{
                        html += `<tr><td colspan="5" style="padding:1px 0 4px; color:#fbbf24;">Runs out in ~${{formatDuration(emptyMin)}} at this pace</td></tr>`;
                    }}
                }}
            }});
            return html;
        }}).join("");

        const head = `<tr style="font-size:10px; color:#6b7280;"><td colspan="3"></td>`
            + `<td style="${{CELL}} padding-top:0;">Resets in</td><td style="${{CELL}} padding-top:0;">At</td></tr>`;
        const meta = getUpdateMeta();
        const showButton = meta.available && !meta.updatedForCurrent;
        const noticeText = meta.updatedForCurrent
            ? ""
            : (showButton
                ? (meta.version ? `Update available: v${{meta.version}}` : "Update available")
                : String(window.__AGY_UPDATE_NOTICE__ || ""));
        const notice = noticeText
            ? `<div style="margin-top:8px; color:#93c5fd; width:0; min-width:100%; white-space:normal; word-break:break-word;">${{escapeHtml(noticeText)}}</div>`
            : "";
        let updateActionHtml = "";
        if (meta.available || (meta.statusState && meta.statusState !== "idle")) {{
            const isUpdating = meta.statusState === "updating" || meta.statusState === "in_progress" || state.localUpdatePending;
            const btnLabel = isUpdating ? "Updating..." : "Click to Update";
            const btnHtml = showButton
                ? `<button id="${{UPDATE_BTN_ID}}" type="button"${{isUpdating ? " disabled" : ""}} style="margin-top:6px; width:100%; padding:5px 10px; border-radius:6px; border:1px solid rgba(147,197,253,0.45); background:${{isUpdating ? "rgba(96,165,250,0.10)" : "rgba(96,165,250,0.22)"}}; color:#dbeafe; font:600 11px/1.2 ui-sans-serif, system-ui, sans-serif; cursor:${{isUpdating ? "wait" : "pointer"}}; opacity:${{isUpdating ? "0.65" : "1"}};">${{btnLabel}}</button>`
                : "";
            const helperHtml = showButton
                ? `<div style="margin-top:4px; font-size:9.5px; color:#6b7280; opacity:0.85; width:0; min-width:100%; white-space:normal; word-break:break-word;">Or ask your AI agent: &quot;update live-quota&quot;</div>`
                : "";
            const statusColors = {{
                updating: "#93c5fd",
                updated: "#4ade80",
                up_to_date: "#9ca3af",
                git_repo: "#fbbf24",
                refused: "#fbbf24",
                diverged: "#fbbf24",
                in_progress: "#93c5fd",
                error: "#f87171",
            }};
            const stColor = statusColors[meta.statusState] || "#9ca3af";
            const statusHtml = meta.statusMessage
                ? `<div role="status" aria-live="polite" data-agy-update-status="${{escapeHtml(meta.statusState)}}" style="margin-top:5px; font-size:10px; color:${{stColor}}; width:0; min-width:100%; white-space:normal; word-break:break-word;">${{escapeHtml(meta.statusMessage)}}</div>`
                : "";
            updateActionHtml = notice + btnHtml + helperHtml + statusHtml;
        }} else {{
            updateActionHtml = notice;
        }}
        return `<table style="border-collapse:collapse; border-spacing:0; width:100%;">${{head}}${{rows}}</table>`
            + `<div style="margin-top:8px; padding-top:7px; border-top:1px solid rgba(255,255,255,0.09); font-size:10px; color:#6b7280;">Click to refresh</div>`
            + updateActionHtml;
    }}

    function cancelScheduledHideCard() {{
        if (state.hideCardTimerId && typeof clearTimeout === "function") {{
            clearTimeout(state.hideCardTimerId);
            state.hideCardTimerId = null;
        }}
    }}

    function hideCard() {{
        cancelScheduledHideCard();
        state.badgeHovered = false;
        state.cardHovered = false;
        state.lastRenderedCardHtml = "";
        const card = document.getElementById(CARD_ID);
        if (card && typeof card.remove === "function") card.remove();
    }}

    function scheduleHideCard() {{
        if (typeof setTimeout !== "function") {{
            hideCard();
            return;
        }}
        cancelScheduledHideCard();
        state.hideCardTimerId = setTimeout(() => {{
            state.hideCardTimerId = null;
            if (!state.badgeHovered && !state.cardHovered) hideCard();
        }}, CARD_HIDE_DELAY_MS);
    }}

    function showCard(badge) {{
        if (!state.active || !state.cardHtml || !document.body) return;
        hideBubble();
        let card = document.getElementById(CARD_ID);
        if (!card) {{
            card = document.createElement("div");
            card.id = CARD_ID;
            card.style.cssText = [
                "position: fixed",
                "z-index: 2147483647",
                "pointer-events: auto",
                "user-select: text",
                "-webkit-user-select: text",
                "box-sizing: border-box",
                "width: max-content",
                "max-width: calc(100vw - 16px)",
                "max-height: calc(100vh - 16px)",
                "overflow: hidden",
                "padding: 11px 14px 9px",
                "border-radius: 10px",
                "background: #1f2023",
                "border: 1px solid rgba(255, 255, 255, 0.14)",
                "box-shadow: 0 8px 28px rgba(0, 0, 0, 0.45)",
                "color: #d1d5db",
                "font: 12px/1.35 ui-sans-serif, system-ui, -apple-system, sans-serif",
                "font-variant-numeric: tabular-nums"
            ].join(";");
            card.onmouseenter = () => {{
                state.cardHovered = true;
                cancelScheduledHideCard();
            }};
            card.onmouseleave = () => {{
                state.cardHovered = false;
                scheduleHideCard();
            }};
            card.onkeydown = (ev) => {{
                if (ev && ev.key === "Escape") hideCard();
            }};
            card.onfocusout = (ev) => {{
                const nextFocus = ev && ev.relatedTarget;
                const badgeEl = document.getElementById(BADGE_ID);
                if (nextFocus && ((typeof card.contains === "function" && card.contains(nextFocus)) || nextFocus === badgeEl)) {{
                    return;
                }}
                if (!state.badgeHovered && !state.cardHovered) scheduleHideCard();
            }};
            document.body.appendChild(card);
        }}
        card.style.pointerEvents = "auto";
        if (state.lastRenderedCardHtml !== state.cardHtml) {{
            card.innerHTML = state.cardHtml;
            state.lastRenderedCardHtml = state.cardHtml;
            if (typeof card.querySelector === "function") {{
                const btn = card.querySelector(`#${{UPDATE_BTN_ID}}`);
                if (btn) {{
                    btn.onclick = (ev) => {{
                        if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
                        if (!state.active || state.localUpdatePending) return;
                        const curStatus = window.__AGY_UPDATE_STATUS__;
                        if (curStatus && (curStatus.state === "updating" || curStatus.state === "in_progress")) return;
                        state.localUpdatePending = true;
                        state.localUpdatePendingAt = Date.now();
                        window.__AGY_UPDATE_STATUS__ = {{ state: "updating", message: "Starting update..." }};
                        // Parameterless user-intent signal only; Python core owns URL/version validation.
                        window.__AGY_UPDATE_REQUEST_SEQ__ = Number(window.__AGY_UPDATE_REQUEST_SEQ__ || 0) + 1;
                        if (state.lastQuota) {{
                            state.cardHtml = buildCardHtml(state.lastQuota, state.activeGroup);
                            showCard(badge);
                        }}
                    }};
                }}
            }}
        }}
        const anchor = badge.getBoundingClientRect();
        const vw = window.innerWidth || 0;
        const vh = window.innerHeight || 0;
        const cardW = card.offsetWidth || 0;
        const cardH = card.offsetHeight || 0;
        const maxLeft = vw > 0 ? Math.max(8, vw - cardW - 8) : anchor.left;
        let top = anchor.bottom + 6;
        if (vh > 0 && cardH > 0 && top + cardH > vh - 8) {{
            const aboveTop = anchor.top - cardH - 6;
            top = aboveTop >= 8 ? aboveTop : Math.max(8, vh - cardH - 8);
        }}
        card.style.top = `${{Math.round(top)}}px`;
        card.style.left = `${{Math.round(Math.max(8, Math.min(anchor.left, maxLeft)))}}px`;
    }}

    function mapGroupDisplayName(displayName) {{
        const gLower = String(displayName || '').toLowerCase();
        if (gLower.includes('argon')) return 'argon';
        if (gLower.includes('claude') || gLower.includes('gpt')) return 'claude';
        if (gLower.includes('gemini')) return 'gemini';
        return '';
    }}

    function normalizeModelLabel(rawLabel) {{
        let normalized = String(rawLabel || '')
            .replace(/\\s+/g, ' ')
            .trim()
            .replace(/^select model,\\s*current:\\s*/i, '')
            // Antigravity 2.39+ appends sentences such as ". Applies to /btw and ..." or a trailing ".";
            // requiring whitespace or end-of-string after the dot keeps version dots like "2.5" intact.
            .replace(/\\.(?:\\s+.*)?$/, '')
            .trim();
        const effortRe = /(?:\\s*\\((?:low|medium|high|minimal)\\)|\\s+(?:low|medium|high|minimal))\\s*$/i;
        while (effortRe.test(normalized)) {{
            normalized = normalized.replace(effortRe, '').trim();
        }}
        return normalized.replace(/^(?:low|medium|high|minimal)$/i, '').trim().toLowerCase();
    }}

    function detectActiveModelGroup(quota) {{
        try {{
            const descCandidates = [];
            const nameCandidates = [];
            for (const g of quota?.groups || []) {{
                const groupKey = mapGroupDisplayName(g.displayName);
                if (!groupKey) continue;
                const gNameNorm = String(g.displayName || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                if (gNameNorm && gNameNorm.length <= 50) {{
                    nameCandidates.push({{ text: gNameNorm, group: groupKey }});
                }}
                const desc = String(g.description || '').trim();
                if (desc.includes(':')) {{
                    const listPart = desc.slice(desc.indexOf(':') + 1);
                    for (const chunk of listPart.split(',')) {{
                        const entry = chunk.replace(/\\s+/g, ' ').trim().toLowerCase();
                        if (entry && entry.length <= 50) {{
                            descCandidates.push({{ text: entry, group: groupKey }});
                        }}
                    }}
                }}
            }}
            descCandidates.sort((a, b) => b.text.length - a.text.length);
            nameCandidates.sort((a, b) => b.text.length - a.text.length);

            const btn = document.querySelector(
                'button[data-testid="model-selector-trigger"], button[aria-label*="Select model, current:"]'
            );
            let label = btn ? (btn.getAttribute('aria-label') || btn.innerText || '') : '';
            if (btn && !normalizeModelLabel(label) && btn.innerText) {{
                label = btn.innerText;
            }}
            if (!label) {{
                const buttons = Array.from(document.querySelectorAll('button'));
                const dynBtn = descCandidates.length > 0
                    ? buttons.find(b => {{
                        const t = (b.innerText || '').toLowerCase();
                        return descCandidates.some(c => t.includes(c.text));
                    }})
                    : null;
                const fallbackBtnRe = /\\b(?:neon|carbon|hydrogen|orchestrator|flash|pro|argon|claude|gpt|sonnet|opus)\\b/;
                const anyBtn = dynBtn || buttons.find(b => {{
                    const t = (b.innerText || '').toLowerCase();
                    return fallbackBtnRe.test(t);
                }});
                if (anyBtn) label = anyBtn.innerText || '';
            }}

            const lower = normalizeModelLabel(label);
            if (!lower) return '';

            for (const c of descCandidates) {{
                if (lower === c.text) return c.group;
            }}
            for (const c of nameCandidates) {{
                if (lower === c.text) return c.group;
            }}

            const allCandidates = descCandidates.concat(nameCandidates).sort((a, b) => b.text.length - a.text.length);
            for (const c of allCandidates) {{
                if (lower.includes(c.text)) return c.group;
            }}

            if (lower.length >= 3) {{
                for (const c of descCandidates) {{
                    if (c.text.includes(lower)) return c.group;
                }}
            }}

            if (lower.includes('argon')) return 'argon';
            if (lower.includes('claude') || /\\bgpt\\b/.test(lower) || lower.includes('sonnet') || lower.includes('opus')) return 'claude';
            if (lower.includes('flash') || lower.includes('gemini') || /\\bpro\\b/.test(lower) || lower.includes('neon') || /\\bcarbon\\b/.test(lower) || lower.includes('hydrogen') || lower.includes('orchestrator')) return 'gemini';
        }} catch (_err) {{}}
        return '';
    }}

    function applyQuotaResponse(data, seq) {{
        if (!data || seq < state.lastAppliedSeq) return false;
        state.lastAppliedSeq = seq;
        const now = Date.now();
        const ARGON_TTL_MS = 600000;
        const rawGroups = Array.isArray(data.groups) ? data.groups : [];
        const argonGroup = rawGroups.find((g) => mapGroupDisplayName(g && g.displayName) === "argon");
        const argonMergedIntoGemini = rawGroups.some(
            (g) => mapGroupDisplayName(g && g.displayName) === "gemini" && String((g && g.description) || "").toLowerCase().includes("argon")
        );
        let mergedData = data;
        if (argonGroup) {{
            state.lastArgonGroup = argonGroup;
            state.lastArgonAt = now;
        }} else if (argonMergedIntoGemini) {{
            state.lastArgonGroup = null;
            state.lastArgonAt = 0;
        }} else if (state.lastArgonGroup && (now - state.lastArgonAt) <= ARGON_TTL_MS) {{
            mergedData = Object.assign({{}}, data, {{ groups: [...rawGroups, state.lastArgonGroup] }});
        }}
        state.lastQuota = mergedData;
        let curG5h = null;
        let curC5h = null;
        let hasG5h = false;
        let hasC5h = false;
        for (const g of mergedData.groups || []) {{
            const gKey = mapGroupDisplayName(g.displayName);
            for (const b of g.buckets || []) {{
                if (b.window === "5h") {{
                    const pct = Math.round((b.remainingFraction ?? 1) * 100);
                    if (gKey === "gemini") {{
                        curG5h = pct;
                        hasG5h = true;
                    }} else if (gKey === "claude") {{
                        curC5h = pct;
                        hasC5h = true;
                    }}
                }}
            }}
        }}
        function recordHistory(key, pct) {{
            const arr = state.history[key] || (state.history[key] = []);
            const prev = arr.length > 0 ? arr[arr.length - 1] : null;
            if (prev && pct > prev.pct + 5) {{
                state.history[key] = [{{ t: now, pct }}];
            }} else {{
                arr.push({{ t: now, pct }});
                if (arr.length > 30) arr.shift();
            }}
        }}
        if (hasG5h) recordHistory("g5h", curG5h);
        if (hasC5h) recordHistory("c5h", curC5h);
        return true;
    }}

    async function fetchQuotaFromLocalServer(forceRefresh = false) {{
        let controller = null;
        let timeoutId = null;
        try {{
            const token = window.__APP_CONFIG__?.csrfToken || "";
            const bodyStr = forceRefresh ? JSON.stringify({{ forceRefresh: true }}) : "{{}}";
            const fetchOpts = {{
                method: "POST",
                headers: {{
                    "Content-Type": "application/json",
                    "X-Codeium-Csrf-Token": token
                }},
                body: bodyStr
            }};
            if (typeof AbortController === "function" && typeof setTimeout === "function") {{
                controller = new AbortController();
                fetchOpts.signal = controller.signal;
                timeoutId = setTimeout(() => controller.abort(), 10000);
            }}
            const resp = await fetch(
                "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary",
                fetchOpts
            );
            if (!resp.ok) return null;
            const data = await resp.json();
            return data?.response || null;
        }} catch (_err) {{
            return null;
        }} finally {{
            if (timeoutId !== null && typeof clearTimeout === "function") {{
                clearTimeout(timeoutId);
            }}
        }}
    }}

    function isVisibleHeaderRect(rect) {{
        if (!rect || rect.height <= 0 || rect.height > 72 || rect.top > 24 || rect.width <= 0) {{
            return false;
        }}
        const vw = window.innerWidth || document.documentElement?.clientWidth || 0;
        if (vw > 0 && (rect.left < 0 || rect.right > vw + 2)) {{
            return false;
        }}
        return true;
    }}

    function findTargetBar() {{
        try {{
            const primary = document.querySelector(BAR_SELECTOR);
            if (primary) {{
                state.barMissing = false;
                return primary;
            }}
        }} catch (_err) {{
            // Ignore invalid custom CSS selector syntax and continue to fallbacks
        }}
        try {{
            const spacer = document.querySelector('[data-testid="side-panel-drag-spacer"]');
            if (spacer && spacer.parentElement && typeof spacer.getBoundingClientRect === "function") {{
                const spRect = spacer.getBoundingClientRect();
                if (isVisibleHeaderRect(spRect) && spRect.width >= 340) {{
                    const tb = document.querySelector('[class*="@container/titlebar"]');
                    const tbRect = tb && typeof tb.getBoundingClientRect === "function" ? tb.getBoundingClientRect() : null;
                    if (!tbRect || spRect.width > tbRect.width) {{
                        state.barMissing = false;
                        return spacer.parentElement;
                    }}
                }}
            }}
        }} catch (_err) {{
            // Ignore and continue to fallback selectors
        }}
        for (const sel of FALLBACK_BAR_SELECTORS) {{
            try {{
                const el = document.querySelector(sel);
                if (!el) continue;
                if (typeof el.getBoundingClientRect === "function") {{
                    const rect = el.getBoundingClientRect();
                    // Reject hidden (zero-height) elements and anything that is not a
                    // thin strip at the very top of the window (title bar heuristics).
                    if (!rect || rect.height <= 0 || rect.height > 72 || rect.top > 24) {{
                        continue;
                    }}
                }}
                state.barMissing = false;
                return el;
            }} catch (_err) {{
                continue;
            }}
        }}
        state.barMissing = true;
        return null;
    }}

    function attachBadgeToBar(badge, bar) {{
        const rightToolbar = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="pane-titlebar-toolbar"]')
            : null;
        const spacer = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="side-panel-drag-spacer"]')
            : null;
        const anchor = rightToolbar || spacer;
        if (anchor && typeof bar.insertBefore === "function") {{
            bar.insertBefore(badge, anchor);
        }} else {{
            bar.appendChild(badge);
        }}
    }}

    function getAvailableBarWidth(bar) {{
        if (!bar || typeof bar.getBoundingClientRect !== "function") return 0;
        const barRect = bar.getBoundingClientRect();
        if (!barRect || typeof barRect.width !== "number" || barRect.width <= 0) return 0;
        let toolbarWidth = 0;
        let otherSiblingsWidth = 0;
        let countedToolbar = false;
        const children = bar.children ? Array.from(bar.children) : [];
        for (const child of children) {{
            if (!child || child.id === BADGE_ID) continue;
            const testid = typeof child.getAttribute === "function" ? child.getAttribute("data-testid") : null;
            if (testid === "side-panel-drag-spacer" || testid === "titlebar-service-announcement-slot") continue;
            if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {{
                try {{
                    const cs = window.getComputedStyle(child);
                    if (cs) {{
                        if (cs.display === "none" || cs.position === "absolute" || cs.position === "fixed") continue;
                        if (parseFloat(cs.flexGrow) > 0) continue;
                    }}
                }} catch (_err) {{}}
            }} else if (typeof child.className === "string" && /\\bflex-1\\b|\\bgrow\\b/.test(child.className)) {{
                continue;
            }}
            if (typeof child.getBoundingClientRect !== "function") continue;
            const cRect = child.getBoundingClientRect();
            if (!cRect || typeof cRect.width !== "number" || cRect.width <= 0) continue;
            if (testid === "pane-titlebar-toolbar") {{
                toolbarWidth += cRect.width;
                countedToolbar = true;
            }} else {{
                otherSiblingsWidth += cRect.width;
            }}
        }}
        if (!countedToolbar && typeof bar.querySelector === "function") {{
            const toolbar = bar.querySelector(':scope > [data-testid="pane-titlebar-toolbar"]');
            if (toolbar && typeof toolbar.getBoundingClientRect === "function") {{
                const tbRect = toolbar.getBoundingClientRect();
                if (tbRect && typeof tbRect.width === "number" && tbRect.width > 0) {{
                    toolbarWidth = tbRect.width;
                }}
            }}
        }}
        return {{
            barAvail: Math.max(0, barRect.width - toolbarWidth),
            freeSpace: Math.max(0, barRect.width - toolbarWidth - otherSiblingsWidth),
            hasOtherSiblings: otherSiblingsWidth > 0
        }};
    }}

    function resolveLayoutTier(widthInfo) {{
        if (typeof widthInfo === "number") {{
            if (!widthInfo || widthInfo <= 0 || widthInfo >= 820) return "full";
            if (widthInfo >= 480) return "active_only";
            return "compact";
        }}
        if (!widthInfo || widthInfo.barAvail <= 0) return "full";
        if (widthInfo.hasOtherSiblings) {{
            if (widthInfo.freeSpace >= 440 && widthInfo.barAvail >= 480) return "full";
            if (widthInfo.freeSpace >= 240) return "active_only";
            return "compact";
        }}
        if (widthInfo.barAvail >= 820) return "full";
        if (widthInfo.barAvail >= 480) return "active_only";
        return "compact";
    }}

    function ensureResizeObserver(bar) {{
        if (typeof ResizeObserver !== "function" || !bar) return;
        if (state.observedBar === bar && state.resizeObserver) return;
        if (state.resizeObserver) {{
            state.resizeObserver.disconnect();
        }}
        state.observedBar = bar;
        state.resizeObserver = new ResizeObserver(() => {{
            if (state.resizeFrameId !== null) return;
            let ran = false;
            state.resizeFrameId = requestAnimationFrame(() => {{
                ran = true;
                state.resizeFrameId = null;
                if (!state.active) return;
                const currentBar = findTargetBar();
                if (!currentBar) return;
                const nextTier = resolveLayoutTier(getAvailableBarWidth(currentBar));
                const existingBadge = document.getElementById(BADGE_ID);
                const parentChanged = Boolean(existingBadge && existingBadge.parentElement !== currentBar);
                if (nextTier !== state.layoutTier || parentChanged) {{
                    renderBadge(state.lastQuota);
                }} else if (existingBadge && document.getElementById(CARD_ID)) {{
                    showCard(existingBadge);
                }}
            }});
            if (ran) {{
                state.resizeFrameId = null;
            }}
        }});
        state.resizeObserver.observe(bar);
    }}

    function renderBadge(quota) {{
        if (!state.active) return false;
        const bar = findTargetBar();
        if (!bar) return false;
        ensureResizeObserver(bar);
        const layoutTier = resolveLayoutTier(getAvailableBarWidth(bar));
        state.layoutTier = layoutTier;

        let badge = document.getElementById(BADGE_ID);
        if (badge && badge.parentElement !== bar) {{
            attachBadgeToBar(badge, bar);
        }}
        if (!badge) {{
            hideCard();
            badge = document.createElement("div");
            badge.id = BADGE_ID;
            if (typeof badge.setAttribute === "function") {{
                badge.setAttribute("role", "button");
                badge.setAttribute("aria-label", "Live AI Quota Status");
            }}
            badge.tabIndex = 0;
            badge.style.cssText = [
                "margin-left: clamp(6px, 1vw, 12px)",
                "margin-right: auto",
                "display: inline-flex",
                "align-items: center",
                "gap: clamp(6px, 0.8vw, 9px)",
                "white-space: nowrap",
                "flex-shrink: 0",
                "font-size: 11px",
                "font-family: inherit, ui-sans-serif, system-ui, -apple-system, sans-serif",
                "padding: 2.5px clamp(8px, 1vw, 12px)",
                "border-radius: 9999px",
                "background: rgba(255, 255, 255, 0.07)",
                "border: 1px solid rgba(255, 255, 255, 0.12)",
                "color: #d1d5db",
                "line-height: 1.2",
                "app-region: no-drag",
                "-webkit-app-region: no-drag",
                "cursor: pointer",
                "transition: background 0.15s ease, opacity 0.15s ease, border-color 0.2s ease",
                "user-select: none"
            ].join(";");

            badge.onmouseenter = () => {{
                state.badgeHovered = true;
                cancelScheduledHideCard();
                badge.style.background = "rgba(255, 255, 255, 0.13)";
                showCard(badge);
            }};
            badge.onmouseleave = () => {{
                state.badgeHovered = false;
                badge.style.background = "rgba(255, 255, 255, 0.07)";
                scheduleHideCard();
            }};
            // A mouse click must not move focus here: Space/Enter would then refresh instead of
            // typing into the chat box.
            badge.onmousedown = (ev) => {{
                if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
            }};
            badge.onfocus = () => {{
                // Keyboard focus only: returning to the window also restores focus and fires this
                if (typeof badge.matches === "function" && !badge.matches(":focus-visible")) return;
                cancelScheduledHideCard();
                badge.style.background = "rgba(255, 255, 255, 0.13)";
                showCard(badge);
            }};
            badge.onblur = (ev) => {{
                badge.style.background = "rgba(255, 255, 255, 0.07)";
                const card = document.getElementById(CARD_ID);
                const nextFocus = ev && ev.relatedTarget;
                if (card && nextFocus && typeof card.contains === "function" && card.contains(nextFocus)) {{
                    return;
                }}
                scheduleHideCard();
            }};
            badge.onkeydown = (ev) => {{
                const key = ev && ev.key;
                if (key === "Escape") {{
                    hideCard();
                }} else if (key === "Enter" || key === " ") {{
                    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
                    if (typeof badge.onclick === "function") badge.onclick();
                }}
            }};
            badge.onclick = async () => {{
                if (!state.active || state.isRefreshing) return;
                const nowMs = Date.now();
                if (CLICK_COOLDOWN_MS > 0 && (nowMs - state.lastForceRefreshAt) < CLICK_COOLDOWN_MS) {{
                    return;
                }}
                // Stamp at click time so failed/slow requests are rate-limited too
                state.lastForceRefreshAt = nowMs;
                state.isRefreshing = true;
                badge.style.opacity = "0.5";
                badge.style.cursor = "wait";
                const seq = ++state.fetchSeq;
                try {{
                    const fresh = await fetchQuotaFromLocalServer(true);
                    if (!state.active) return;
                    if (applyQuotaResponse(fresh, seq)) {{
                        if (state.fetchTimerId) {{
                            clearInterval(state.fetchTimerId);
                        }}
                        state.fetchTimerId = setInterval(updateCycle, POLL_MS);
                        renderBadge(state.lastQuota);
                        badge.style.borderColor = "rgba(96, 165, 250, 0.8)";
                        if (state.flashTimerId && typeof clearTimeout === "function") {{
                            clearTimeout(state.flashTimerId);
                        }}
                        state.flashTimerId = setTimeout(() => {{
                            state.flashTimerId = null;
                            if (!state.active || badge.isConnected === false) return;
                            if (state.lastQuota) {{
                                renderBadge(state.lastQuota);
                            }} else {{
                                badge.style.borderColor = "rgba(255, 255, 255, 0.12)";
                            }}
                        }}, 350);
                    }}
                }} finally {{
                    badge.style.opacity = "1";
                    badge.style.cursor = "pointer";
                    state.isRefreshing = false;
                }}
            }};
            attachBadgeToBar(badge, bar);
        }}

        if (!quota) {{
            badge.innerHTML = "<span>⚡ Quota: Loading...</span>";
            return true;
        }}

        let geminiWeekly = 100;
        let geminiWeeklyReset = "";
        let gemini5h = 100;
        let gemini5hReset = "";
        let hasGeminiWeekly = false;
        let hasGemini5h = false;

        let argonWeekly = 100;
        let argonWeeklyReset = "";
        let hasArgon = false;

        let claudeWeekly = 100;
        let claudeWeeklyReset = "";
        let claude5h = 100;
        let claude5hReset = "";
        let hasClaudeWeekly = false;
        let hasClaude5h = false;

        for (const g of quota.groups || []) {{
            const gKey = mapGroupDisplayName(g.displayName);
            for (const b of g.buckets || []) {{
                const pct = toSafePct(b.remainingFraction);

                if (gKey === "gemini") {{
                    if (b.window === "weekly") {{
                        geminiWeekly = pct;
                        geminiWeeklyReset = b.resetTime || "";
                        hasGeminiWeekly = true;
                    }}
                    if (b.window === "5h") {{
                        gemini5h = pct;
                        gemini5hReset = b.resetTime || "";
                        hasGemini5h = true;
                    }}
                }} else if (gKey === "argon") {{
                    if (b.window === "weekly") {{
                        argonWeekly = pct;
                        argonWeeklyReset = b.resetTime || "";
                        hasArgon = true;
                    }}
                }} else if (gKey === "claude") {{
                    if (b.window === "weekly") {{
                        claudeWeekly = pct;
                        claudeWeeklyReset = b.resetTime || "";
                        hasClaudeWeekly = true;
                    }}
                    if (b.window === "5h") {{
                        claude5h = pct;
                        claude5hReset = b.resetTime || "";
                        hasClaude5h = true;
                    }}
                }}
            }}
        }}

        const hasGemini = hasGeminiWeekly || hasGemini5h;
        const hasClaude = hasClaudeWeekly || hasClaude5h;

        // Remaining time formatting
        const gWeeklyTime = formatTimeRemaining(geminiWeeklyReset, "weekly");
        const g5hTime = formatTimeRemaining(gemini5hReset, "5h");
        const arWeeklyTime = formatTimeRemaining(argonWeeklyReset, "weekly");
        const cWeeklyTime = formatTimeRemaining(claudeWeeklyReset, "weekly");
        const c5hTime = formatTimeRemaining(claude5hReset, "5h");

        // Active model group detection and visual style differentiation
        const activeGroup = detectActiveModelGroup(quota);
        state.activeGroup = activeGroup;

        const geminiWeeklyExhausted = hasGeminiWeekly && geminiWeekly === 0;
        const argonWeeklyExhausted = hasArgon && argonWeekly === 0;
        const claudeWeeklyExhausted = hasClaudeWeekly && claudeWeekly === 0;

        // Pulse only for low-but-usable (0 < pct <= PULSE_THRESHOLD) buckets of the active group
        // (or non-weekly-exhausted groups when activeGroup is unknown). Exhausted (0%) buckets
        // do not blink continuously; if the active group is exhausted, show a calm steady red border.
        const groupBuckets = {{
            gemini: {{
                exhausted: geminiWeeklyExhausted,
                pcts: [
                    ...(hasGeminiWeekly ? [geminiWeekly] : []),
                    ...(hasGemini5h ? [gemini5h] : []),
                ],
            }},
            argon: {{
                exhausted: argonWeeklyExhausted,
                pcts: hasArgon ? [argonWeekly] : [],
            }},
            claude: {{
                exhausted: claudeWeeklyExhausted,
                pcts: [
                    ...(hasClaudeWeekly ? [claudeWeekly] : []),
                    ...(hasClaude5h ? [claude5h] : []),
                ],
            }},
        }};

        let shouldPulse = false;
        let activeExhausted = false;
        if (activeGroup && groupBuckets[activeGroup]) {{
            const grp = groupBuckets[activeGroup];
            if (grp.exhausted || grp.pcts.some(p => p === 0)) {{
                activeExhausted = true;
            }}
            if (!grp.exhausted && grp.pcts.some(p => p > 0 && p <= PULSE_THRESHOLD)) {{
                shouldPulse = true;
            }}
        }} else {{
            for (const grp of Object.values(groupBuckets)) {{
                if (grp.exhausted) continue;
                if (grp.pcts.some(p => p > 0 && p <= PULSE_THRESHOLD)) {{
                    shouldPulse = true;
                    break;
                }}
            }}
        }}

        if (ENABLE_PULSE && shouldPulse) {{
            badge.style.animation = "agy-quota-pulse 2s infinite ease-in-out";
        }} else if (activeExhausted) {{
            badge.style.animation = "none";
            badge.style.borderColor = "rgba(248, 113, 113, 0.55)";
        }} else {{
            badge.style.animation = "none";
            badge.style.borderColor = "rgba(255, 255, 255, 0.12)";
        }}

        const isGActive = activeGroup === 'gemini';
        const isArActive = activeGroup === 'argon';
        const isCActive = activeGroup === 'claude';

        const gLabelStyle = isGActive
            ? "color:#93c5fd; font-weight:700; background:rgba(96,165,250,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(147,197,253,0.7);"
            : "color:#9ca3af; font-weight:500; opacity:0.8;";

        const arLabelStyle = isArActive
            ? "color:#7dd3fc; font-weight:700; background:rgba(56,189,248,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(125,211,252,0.7);"
            : "color:#9ca3af; font-weight:500; opacity:0.8;";

        const cLabelStyle = isCActive
            ? "color:#d8b4fe; font-weight:700; background:rgba(192,132,252,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(216,180,254,0.7);"
            : "color:#9ca3af; font-weight:500; opacity:0.8;";

        const timeTagStyle = "color:#e2e8f0; font-size:9.5px; font-weight:500; opacity:0.95; margin-left:1px;";

        function renderPct(val) {{
            return `<span style="color:${{pickColor(val)}}; font-weight:700; font-size:12px; letter-spacing:-0.2px;">${{val}}%</span>`;
        }}

        const showAllGroups = layoutTier === "full";
        const showTimeTags = layoutTier !== "compact";
        badge.style.padding = showTimeTags ? "2.5px clamp(8px, 1vw, 12px)" : "2px 7px";
        badge.style.gap = showTimeTags ? "clamp(6px, 0.8vw, 9px)" : "5px";

        const availableGroups = [];
        if (hasGemini) availableGroups.push({{ key: "gemini", minPct: Math.min(...(hasGeminiWeekly ? [geminiWeekly] : [100]), ...(hasGemini5h ? [gemini5h] : [100])) }});
        if (hasArgon) availableGroups.push({{ key: "argon", minPct: argonWeekly }});
        if (hasClaude) availableGroups.push({{ key: "claude", minPct: Math.min(...(hasClaudeWeekly ? [claudeWeekly] : [100]), ...(hasClaude5h ? [claude5h] : [100])) }});

        let primaryGroup = activeGroup && availableGroups.some(g => g.key === activeGroup)
            ? activeGroup
            : null;
        if (!primaryGroup && availableGroups.length > 0) {{
            primaryGroup = availableGroups.slice().sort((a, b) => a.minPct - b.minPct)[0].key;
        }}

        const segments = [];
        if (hasGemini && (showAllGroups || primaryGroup === "gemini")) {{
            const gParts = [];
            if (hasGeminiWeekly) gParts.push(`${{renderPct(geminiWeekly)}}${{showTimeTags ? `<span style="${{timeTagStyle}}">${{gWeeklyTime}}</span>` : ""}}`);
            if (hasGemini5h && !geminiWeeklyExhausted) gParts.push(`${{renderPct(gemini5h)}}${{showTimeTags ? `<span style="${{timeTagStyle}}">${{g5hTime}}</span>` : ""}}`);
            const gSegOpacity = geminiWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${{gSegOpacity}}">
                    <span style="${{gLabelStyle}}">⚡G:</span>
                    ${{gParts.join('<span style="color:#6b7280; font-size:10px; margin:0 1px;">/</span>')}}
                </div>
            `);
        }}
        if (hasArgon && (showAllGroups || primaryGroup === "argon")) {{
            const arSegOpacity = argonWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${{arSegOpacity}}">
                    <span style="${{arLabelStyle}}">Ar:</span>
                    ${{renderPct(argonWeekly)}}${{showTimeTags ? `<span style="${{timeTagStyle}}">${{arWeeklyTime}}</span>` : ""}}
                </div>
            `);
        }}
        if (hasClaude && (showAllGroups || primaryGroup === "claude")) {{
            const cParts = [];
            if (hasClaudeWeekly) cParts.push(`${{renderPct(claudeWeekly)}}${{showTimeTags ? `<span style="${{timeTagStyle}}">${{cWeeklyTime}}</span>` : ""}}`);
            if (hasClaude5h && !claudeWeeklyExhausted) cParts.push(`${{renderPct(claude5h)}}${{showTimeTags ? `<span style="${{timeTagStyle}}">${{c5hTime}}</span>` : ""}}`);
            const cSegOpacity = claudeWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${{cSegOpacity}}">
                    <span style="${{cLabelStyle}}">C:</span>
                    ${{cParts.join('<span style="color:#6b7280; font-size:10px; margin:0 1px;">/</span>')}}
                </div>
            `);
        }}

        const updateMeta = getUpdateMeta();
        const updateIndicatorHtml = (updateMeta.available && !updateMeta.updatedForCurrent)
            ? '<span data-agy-update-indicator="1" style="color:#93c5fd; font-weight:700; font-size:11px; background:rgba(96,165,250,0.18); padding:0 4px; border-radius:4px; line-height:1.2;">↑</span>'
            : "";
        const baseBadgeHtml = segments.length > 0
            ? segments.join('<span style="color:#6b7280; margin:0 1px;">|</span>')
            : "<span>⚡ Quota: No Data</span>";
        badge.innerHTML = updateIndicatorHtml
            ? `${{baseBadgeHtml}}${{updateIndicatorHtml}}`
            : baseBadgeHtml;
        if (typeof badge.setAttribute === "function") {{
            const summaryParts = [];
            if (hasGemini) {{
                const gBits = [];
                if (hasGeminiWeekly) gBits.push(`${{geminiWeekly}}% weekly`);
                if (hasGemini5h) gBits.push(`${{gemini5h}}% 5h`);
                summaryParts.push(`Gemini ${{gBits.join(' / ')}}`);
            }}
            if (hasArgon) summaryParts.push(`Argon ${{argonWeekly}}% weekly`);
            if (hasClaude) {{
                const cBits = [];
                if (hasClaudeWeekly) cBits.push(`${{claudeWeekly}}% weekly`);
                if (hasClaude5h) cBits.push(`${{claude5h}}% 5h`);
                summaryParts.push(`Claude/GPT ${{cBits.join(' / ')}}`);
            }}
            badge.setAttribute(
                "aria-label",
                summaryParts.length > 0 ? `Live AI Quota: ${{summaryParts.join(', ')}}` : "Live AI Quota: No Data"
            );
        }}
        state.cardHtml = buildCardHtml(quota, activeGroup);
        if (document.getElementById(CARD_ID)) showCard(badge);
        maybeShowUpdateBubble(badge);
        return true;
    }}

    state.onUpdateMeta = () => {{
        if (!state.active) return;
        const badge = document.getElementById(BADGE_ID);
        if (badge && state.lastQuota) {{
            renderBadge(state.lastQuota);
        }}
    }};

    async function updateCycle() {{
        if (!state.active || state.isRefreshing || state.isPolling) return;
        // No title bar to render into: skip the (forced) quota fetch entirely.
        // The MutationObserver below resumes the cycle once a bar mounts.
        if (!findTargetBar()) return;
        state.isPolling = true;
        try {{
            const seq = ++state.fetchSeq;
            const q = await fetchQuotaFromLocalServer(true);
            if (!state.active) return;
            if (q) {{
                applyQuotaResponse(q, seq);
            }}
            renderBadge(state.lastQuota);
        }} finally {{
            state.isPolling = false;
        }}
    }}

    // Reattach badge on the next animation frame if removed by React DOM mutations
    const observer = new MutationObserver(() => {{
        if (!state.active) return;
        if (document.getElementById(BADGE_ID)) return;
        hideCard();
        if (state.reattachFrameId !== null) return;
        state.reattachFrameId = requestAnimationFrame(() => {{
            state.reattachFrameId = null;
            if (!state.active) return;
            if (!document.getElementById(BADGE_ID) && findTargetBar()) {{
                if (state.lastQuota) {{
                    renderBadge(state.lastQuota);
                }} else {{
                    // Bar mounted after a NO_TARGET_BAR start: fetch now instead of
                    // showing "Loading..." until the next POLL_MS tick.
                    updateCycle();
                }}
            }}
        }});
    }});
    if (document.body) {{
        observer.observe(document.body, {{ childList: true, subtree: true }});
    }}
    state.observer = observer;
    if (typeof window.addEventListener === "function") {{
        state.onBlur = () => hideCard();
        window.addEventListener("blur", state.onBlur);
    }}
    if (typeof document.addEventListener === "function") {{
        state.onOutsideClick = (ev) => {{
            const card = document.getElementById(CARD_ID);
            if (!card) return;
            const target = ev && ev.target;
            const badgeEl = document.getElementById(BADGE_ID);
            if (target) {{
                if (target === card || (typeof card.contains === "function" && card.contains(target))) return;
                if (badgeEl && (target === badgeEl || (typeof badgeEl.contains === "function" && badgeEl.contains(target)))) return;
            }}
            hideCard();
        }};
        state.onDocKeyDown = (ev) => {{
            if (ev && ev.key === "Escape" && document.getElementById(CARD_ID)) hideCard();
        }};
        document.addEventListener("mousedown", state.onOutsideClick);
        document.addEventListener("keydown", state.onDocKeyDown);
    }}

    // Initial load and periodic loops; show the previous quota while the first fetch runs
    if (state.lastQuota) renderBadge(state.lastQuota);
    updateCycle();
    // 1. Network quota fetch loop (interval: POLL_MS)
    state.fetchTimerId = setInterval(updateCycle, POLL_MS);
    // 2. Lightweight local render loop for countdown and active model check (5s)
    state.renderTimerId = setInterval(() => {{
        if (state.lastQuota) {{
            renderBadge(state.lastQuota);
        }}
    }}, 5000);

    // Report a missing title bar instead of a false-positive "OK"; timers and the
    // observer stay installed so a late-mounting bar still gets the badge.
    return state.barMissing ? {json.dumps(INJECT_NO_TARGET_BAR)} : {json.dumps(INJECT_OK)};
}})()
"""
