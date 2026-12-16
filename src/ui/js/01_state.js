    // Clean up timers and observer from any previous instance (Idempotency)
    const prevHistory = window.__AGY_QUOTA_STATE__?.history;
    const history = { g5h: [], c5h: [] };
    if (Array.isArray(prevHistory)) {
        history.g5h = prevHistory
            .filter(e => e && typeof e.t === "number" && typeof e.g5h === "number")
            .map(e => ({ t: e.t, pct: e.g5h }))
            .slice(-30);
        history.c5h = prevHistory
            .filter(e => e && typeof e.t === "number" && typeof e.c5h === "number")
            .map(e => ({ t: e.t, pct: e.c5h }))
            .slice(-30);
    } else if (prevHistory && typeof prevHistory === "object") {
        if (Array.isArray(prevHistory.g5h)) {
            history.g5h = prevHistory.g5h
                .filter(e => e && typeof e.t === "number" && typeof e.pct === "number")
                .slice(-30);
        }
        if (Array.isArray(prevHistory.c5h)) {
            history.c5h = prevHistory.c5h
                .filter(e => e && typeof e.t === "number" && typeof e.pct === "number")
                .slice(-30);
        }
    }
    const prevQuota = window.__AGY_QUOTA_STATE__?.lastQuota || null;
    const prevInstalledAt = window.__AGY_QUOTA_STATE__?.installedAt || Date.now();
    if (window.__AGY_QUOTA_STATE__) {
        window.__AGY_QUOTA_STATE__.active = false;
        if (window.__AGY_QUOTA_STATE__.fetchTimerId) {
            clearInterval(window.__AGY_QUOTA_STATE__.fetchTimerId);
        }
        if (window.__AGY_QUOTA_STATE__.renderTimerId) {
            clearInterval(window.__AGY_QUOTA_STATE__.renderTimerId);
        }
        if (window.__AGY_QUOTA_STATE__.flashTimerId && typeof clearTimeout === "function") {
            clearTimeout(window.__AGY_QUOTA_STATE__.flashTimerId);
        }
        if (window.__AGY_QUOTA_STATE__.bubbleTimerId && typeof clearTimeout === "function") {
            clearTimeout(window.__AGY_QUOTA_STATE__.bubbleTimerId);
        }
        if (window.__AGY_QUOTA_STATE__.hideCardTimerId && typeof clearTimeout === "function") {
            clearTimeout(window.__AGY_QUOTA_STATE__.hideCardTimerId);
        }
        if (window.__AGY_QUOTA_STATE__.reattachFrameId !== null && window.__AGY_QUOTA_STATE__.reattachFrameId !== undefined) {
            cancelAnimationFrame(window.__AGY_QUOTA_STATE__.reattachFrameId);
        }
        if (window.__AGY_QUOTA_STATE__.resizeFrameId !== null && window.__AGY_QUOTA_STATE__.resizeFrameId !== undefined) {
            cancelAnimationFrame(window.__AGY_QUOTA_STATE__.resizeFrameId);
        }
        if (window.__AGY_QUOTA_STATE__.observer) {
            window.__AGY_QUOTA_STATE__.observer.disconnect();
        }
        if (window.__AGY_QUOTA_STATE__.resizeObserver) {
            window.__AGY_QUOTA_STATE__.resizeObserver.disconnect();
        }
        if (window.__AGY_QUOTA_STATE__.onBlur && typeof window.removeEventListener === "function") {
            window.removeEventListener("blur", window.__AGY_QUOTA_STATE__.onBlur);
        }
        if (window.__AGY_QUOTA_STATE__.onOutsideClick && typeof document.removeEventListener === "function") {
            document.removeEventListener("mousedown", window.__AGY_QUOTA_STATE__.onOutsideClick);
        }
        if (window.__AGY_QUOTA_STATE__.onDocKeyDown && typeof document.removeEventListener === "function") {
            document.removeEventListener("keydown", window.__AGY_QUOTA_STATE__.onDocKeyDown);
        }
    }
    // Always rebuild any leftover badge/card (even if __AGY_QUOTA_STATE__ was cleared)
    // so stale event handlers bound to a previous state can never fire.
    for (const id of [BADGE_ID, CARD_ID, BUBBLE_ID]) {
        const stale = document.getElementById(id);
        if (stale && typeof stale.remove === "function") stale.remove();
    }

    const state = {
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
        rpcPath: "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary",
        barMissing: false,
        installedAt: prevInstalledAt,
        history: history
    };
    window.__AGY_QUOTA_STATE__ = state;

    // Append CSS pulse animation (Keyframes) to document head once
    if (!document.getElementById(STYLE_ID)) {
        const style = document.createElement("style");
        style.id = STYLE_ID;
        style.textContent = `
            @keyframes agy-quota-pulse {
                0%, 100% {
                    box-shadow: 0 0 0 0 rgba(248, 113, 113, 0);
                    border-color: rgba(248, 113, 113, 0.35);
                }
                50% {
                    box-shadow: 0 0 8px 1px rgba(248, 113, 113, 0.5);
                    border-color: rgba(248, 113, 113, 0.85);
                }
            }
        `;
        document.head.appendChild(style);
    }

    function pickColor(pct) {
        if (pct > HIGH_PCT) return COLOR_HIGH;
        if (pct > LOW_PCT) return COLOR_MED;
        return COLOR_LOW;
    }

    // Minutes until a bucket runs dry at the recent pace, or null when it is not
    // draining, is already empty, or the history is too short to extrapolate from.
    function estimateMinutesToEmpty(key, currentPct) {
        const arr = state.history?.[key];
        if (!arr || arr.length < 2 || currentPct <= 0) return null;
        const elapsedMin = (arr[arr.length - 1].t - arr[0].t) / 60000;
        const drop = arr[0].pct - currentPct;
        if (elapsedMin < BURN_MIN_HISTORY_MIN || drop <= 0) return null;
        return Math.round(currentPct / (drop / elapsedMin));
    }

    function formatTimeRemaining(resetTimeStr, windowType) {
        if (!resetTimeStr) return windowType === "5h" ? "5h" : "w";
        try {
            const resetDate = new Date(resetTimeStr);
            const diffMs = resetDate.getTime() - Date.now();
            if (!Number.isFinite(diffMs)) {
                return windowType === "5h" ? "5h" : "w";
            }
            if (diffMs <= 0) {
                return windowType === "5h" ? "0m" : "0d";
            }
            const diffMin = Math.floor(diffMs / 60000);
            const diffHours = Math.floor(diffMin / 60);

            // Under a day, "3:39h" says more than "0.2d"
            if (windowType === "5h" || diffHours < 24) {
                const remMin = diffMin % 60;
                return `${diffHours}:${remMin.toString().padStart(2, '0')}h`;
            } else {
                const days = diffMs / 86400000;
                return `${days.toFixed(1)}d`;
            }
        } catch (_err) {
            return windowType === "5h" ? "5h" : "w";
        }
    }

    function escapeHtml(text) {
        return String(text ?? "")
            .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    }

    function formatDuration(totalMin) {
        const min = Math.max(0, Math.floor(totalMin));
        const d = Math.floor(min / 1440);
        const h = Math.floor((min % 1440) / 60);
        if (d > 0) return `${d}d ${h}h`;
        if (h > 0) return `${h}h ${min % 60}m`;
        return `${min}m`;
    }

    function formatClock(resetMs) {
        const at = new Date(resetMs);
        const hhmm = `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
        if (resetMs - Date.now() < 86400000) return hhmm;
        return `${["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][at.getDay()]} ${hhmm}`;
    }

    function toSafePct(rawFraction) {
        if (typeof rawFraction === "boolean" || rawFraction === null || rawFraction === undefined) return 100;
        const num = Number(rawFraction);
        if (!Number.isFinite(num)) return 100;
        return Math.round(Math.max(0, Math.min(1, num)) * 100);
    }

