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
    const prevQuotaAt = prevQuota ? (window.__AGY_QUOTA_STATE__.lastQuotaAt || Date.now()) : 0;
    const prevRefreshFailed = Boolean(window.__AGY_QUOTA_STATE__?.refreshFailed);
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
        lastQuotaAt: prevQuotaAt,
        refreshFailed: prevRefreshFailed,
        lastArgonGroup: null,
        lastArgonAt: 0,
        lastForceRefreshAt: 0,
        rpcPath: "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary",
        barMissing: false,
        isLightTheme: false,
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

    const LIGHT_COLOR_MAP = {
        "#4ade80": "#15803d",
        "#facc15": "#a16207",
        "#fbbf24": "#a16207",
        "#f87171": "#dc2626",
    };

    const DARK_THEME_PALETTE = {
        badgeBg: "rgba(255, 255, 255, 0.07)",
        badgeHoverBg: "rgba(255, 255, 255, 0.13)",
        badgeBorder: "rgba(255, 255, 255, 0.12)",
        badgeExhaustedBorder: "rgba(248, 113, 113, 0.55)",
        badgeFlashBorder: "rgba(96, 165, 250, 0.8)",
        badgeText: "#d1d5db",
        timeTag: "#e2e8f0",
        divider: "#6b7280",
        inactiveGroup: "#9ca3af",
        gActiveStyle: "color:#93c5fd; font-weight:700; background:rgba(96,165,250,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(147,197,253,0.7);",
        arActiveStyle: "color:#7dd3fc; font-weight:700; background:rgba(56,189,248,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(125,211,252,0.7);",
        cActiveStyle: "color:#d8b4fe; font-weight:700; background:rgba(192,132,252,0.2); padding:1px 4px; border-radius:4px; text-shadow:0 0 6px rgba(216,180,254,0.7);",
        updateIndicatorStyle: "color:#93c5fd; font-weight:700; font-size:11px; background:rgba(96,165,250,0.18); padding:0 4px; border-radius:4px; line-height:1.2;",
        cardBg: "#1f2023",
        cardBorder: "rgba(255, 255, 255, 0.14)",
        cardShadow: "0 8px 28px rgba(0, 0, 0, 0.45)",
        cardText: "#d1d5db",
        cardHeading: "#f3f4f6",
        cardValue: "#e5e7eb",
        cardMuted: "#9ca3af",
        cardSubMuted: "#6b7280",
        rowDivider: "rgba(255,255,255,0.09)",
        barTrack: "rgba(255,255,255,0.12)",
        activeChipColor: "#93c5fd",
        activeChipBg: "rgba(96,165,250,0.18)",
        readyChipColor: "#4ade80",
        readyChipBg: "rgba(74,222,128,0.16)",
        paceWarn: "#fbbf24",
        updateAccent: "#93c5fd",
        updateBtnBorder: "rgba(147,197,253,0.45)",
        updateBtnBg: "rgba(96,165,250,0.22)",
        updateBtnUpdatingBg: "rgba(96,165,250,0.10)",
        updateBtnText: "#dbeafe",
        bubbleBg: "#1f2023",
        bubbleBorder: "rgba(147, 197, 253, 0.45)",
        bubbleShadow: "0 6px 20px rgba(0, 0, 0, 0.45)",
        bubbleText: "#dbeafe",
        statusColors: {
            updating: "#93c5fd",
            updated: "#4ade80",
            up_to_date: "#9ca3af",
            git_repo: "#fbbf24",
            refused: "#fbbf24",
            diverged: "#fbbf24",
            in_progress: "#93c5fd",
            error: "#f87171",
        },
    };

    const LIGHT_THEME_PALETTE = {
        badgeBg: "rgba(0, 0, 0, 0.06)",
        badgeHoverBg: "rgba(0, 0, 0, 0.11)",
        badgeBorder: "rgba(0, 0, 0, 0.14)",
        badgeExhaustedBorder: "rgba(220, 38, 38, 0.55)",
        badgeFlashBorder: "rgba(29, 78, 216, 0.7)",
        badgeText: "#1f2937",
        timeTag: "#374151",
        divider: "#9ca3af",
        inactiveGroup: "#4b5563",
        gActiveStyle: "color:#1d4ed8; font-weight:700; background:rgba(29,78,216,0.12); padding:1px 4px; border-radius:4px;",
        arActiveStyle: "color:#0369a1; font-weight:700; background:rgba(3,105,161,0.12); padding:1px 4px; border-radius:4px;",
        cActiveStyle: "color:#7e22ce; font-weight:700; background:rgba(126,34,206,0.12); padding:1px 4px; border-radius:4px;",
        updateIndicatorStyle: "color:#1d4ed8; font-weight:700; font-size:11px; background:rgba(29,78,216,0.12); padding:0 4px; border-radius:4px; line-height:1.2;",
        cardBg: "#ffffff",
        cardBorder: "rgba(0, 0, 0, 0.14)",
        cardShadow: "0 8px 28px rgba(0, 0, 0, 0.16)",
        cardText: "#1f2937",
        cardHeading: "#111827",
        cardValue: "#1f2937",
        cardMuted: "#6b7280",
        cardSubMuted: "#6b7280",
        rowDivider: "rgba(0, 0, 0, 0.09)",
        barTrack: "rgba(0, 0, 0, 0.10)",
        activeChipColor: "#1d4ed8",
        activeChipBg: "rgba(29, 78, 216, 0.12)",
        readyChipColor: "#15803d",
        readyChipBg: "rgba(21, 128, 61, 0.12)",
        paceWarn: "#a16207",
        updateAccent: "#1d4ed8",
        updateBtnBorder: "rgba(37, 99, 235, 0.35)",
        updateBtnBg: "rgba(37, 99, 235, 0.12)",
        updateBtnUpdatingBg: "rgba(37, 99, 235, 0.06)",
        updateBtnText: "#1e3a8a",
        bubbleBg: "#ffffff",
        bubbleBorder: "rgba(37, 99, 235, 0.35)",
        bubbleShadow: "0 6px 20px rgba(0, 0, 0, 0.16)",
        bubbleText: "#1e3a8a",
        statusColors: {
            updating: "#1d4ed8",
            updated: "#15803d",
            up_to_date: "#6b7280",
            git_repo: "#a16207",
            refused: "#a16207",
            diverged: "#a16207",
            in_progress: "#1d4ed8",
            error: "#dc2626",
        },
    };

    function getThemePalette(isLight) {
        return isLight ? LIGHT_THEME_PALETTE : DARK_THEME_PALETTE;
    }

    function parseOpaqueRgb(colorStr) {
        if (typeof colorStr !== "string" || !colorStr) return null;
        const m = colorStr.trim().match(
            /^rgba?\(\s*(\d+(?:\.\d+)?)\s*[,\s]\s*(\d+(?:\.\d+)?)\s*[,\s]\s*(\d+(?:\.\d+)?)(?:\s*[,\/]\s*(\d+(?:\.\d+)?))?\s*\)$/i
        );
        if (!m) return null;
        const r = Number(m[1]);
        const g = Number(m[2]);
        const b = Number(m[3]);
        const a = m[4] === undefined ? 1 : Number(m[4]);
        if (!Number.isFinite(r) || !Number.isFinite(g) || !Number.isFinite(b) || !Number.isFinite(a)) {
            return null;
        }
        if (a < 0.5) return null;
        return { r, g, b, a };
    }

    function classifyThemeNode(node) {
        if (!node || typeof node !== "object") return null;
        try {
            if (typeof node.getAttribute === "function") {
                for (const attr of ["data-theme", "data-color-scheme", "data-color-mode"]) {
                    const val = String(node.getAttribute(attr) || "").trim().toLowerCase();
                    if (!val) continue;
                    const hasLight = val === "light" || val === "theme-light" || val === "light-theme" || /(?:^|[-_\s])light(?:$|[-_\s])/.test(val);
                    const hasDark = val === "dark" || val === "theme-dark" || val === "dark-theme" || /(?:^|[-_\s])dark(?:$|[-_\s])/.test(val);
                    if (hasLight && !hasDark) return true;
                    if (hasDark && !hasLight) return false;
                }
            }
            const rawClass = typeof node.className === "string"
                ? node.className
                : (node.className && typeof node.className.baseVal === "string" ? node.className.baseVal : "");
            if (rawClass) {
                const tokens = rawClass.toLowerCase().split(/\s+/).filter(Boolean);
                let hasLight = false;
                let hasDark = false;
                for (const tok of tokens) {
                    if (tok === "theme-light" || tok === "light-theme" || tok === "light" || tok === "vscode-light" || tok === "light-mode") {
                        hasLight = true;
                    } else if (tok === "theme-dark" || tok === "dark-theme" || tok === "dark" || tok === "vscode-dark" || tok === "dark-mode" || tok === "hc-black") {
                        hasDark = true;
                    }
                }
                if (hasLight && !hasDark) return true;
                if (hasDark && !hasLight) return false;
            }
            const colorScheme = String((node.style && node.style.colorScheme) || "").trim().toLowerCase();
            if (colorScheme === "light") return true;
            if (colorScheme === "dark") return false;
        } catch (_err) {
            // Ignore malformed DOM mocks
        }
        return null;
    }

    function detectLightTheme(bar) {
        try {
            const docEl = typeof document !== "undefined" ? document.documentElement : null;
            const body = typeof document !== "undefined" ? document.body : null;
            for (const node of [docEl, body]) {
                const classified = classifyThemeNode(node);
                if (classified !== null) return classified;
            }
            if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
                const candidates = [];
                let cur = bar;
                let depth = 0;
                while (cur && depth < 20) {
                    if (candidates.indexOf(cur) === -1) candidates.push(cur);
                    cur = cur.parentElement;
                    depth++;
                }
                for (const fallback of [body, docEl]) {
                    if (fallback && candidates.indexOf(fallback) === -1) {
                        candidates.push(fallback);
                    }
                }
                for (const el of candidates) {
                    try {
                        const cs = window.getComputedStyle(el);
                        if (!cs) continue;
                        const bg = cs.backgroundColor || (typeof cs.getPropertyValue === "function" ? cs.getPropertyValue("background-color") : "");
                        const rgb = parseOpaqueRgb(bg);
                        if (rgb) {
                            const luminance = 0.299 * rgb.r + 0.587 * rgb.g + 0.114 * rgb.b;
                            return luminance > 150;
                        }
                    } catch (_err) {
                        // Continue checking ancestors
                    }
                }
            }
        } catch (_err) {
            // Default safely to dark theme
        }
        return false;
    }

    function pickColor(pct, isLight) {
        const useLight = isLight === undefined ? Boolean(state.isLightTheme) : Boolean(isLight);
        let base;
        if (pct > HIGH_PCT) base = COLOR_HIGH;
        else if (pct > LOW_PCT) base = COLOR_MED;
        else base = COLOR_LOW;
        if (!useLight) return base;
        const mapped = LIGHT_COLOR_MAP[String(base || "").toLowerCase()];
        return mapped || base;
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

