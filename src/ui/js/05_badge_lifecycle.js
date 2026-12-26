    function renderBadge(quota) {
        if (!state.active) return false;
        const bar = findTargetBar();
        if (!bar) return false;
        const isLight = detectLightTheme(bar);
        state.isLightTheme = isLight;
        const palette = getThemePalette(isLight);
        ensureResizeObserver(bar);
        const layoutTier = resolveLayoutTier(getAvailableBarWidth(bar));
        state.layoutTier = layoutTier;

        let badge = document.getElementById(BADGE_ID);
        if (badge) {
            if (badge.parentElement !== bar) {
                attachBadgeToBar(badge, bar);
            } else {
                syncBadgeMarginRight(badge, bar);
            }
        }
        if (!badge) {
            hideCard();
            badge = document.createElement("div");
            badge.id = BADGE_ID;
            if (typeof badge.setAttribute === "function") {
                badge.setAttribute("role", "button");
                badge.setAttribute("aria-label", "Live AI Quota Status");
            }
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
                `background: ${palette.badgeBg}`,
                `border: 1px solid ${palette.badgeBorder}`,
                `color: ${palette.badgeText}`,
                "line-height: 1.2",
                "app-region: no-drag",
                "-webkit-app-region: no-drag",
                "cursor: pointer",
                "transition: background 0.15s ease, opacity 0.15s ease, border-color 0.2s ease",
                "user-select: none"
            ].join(";");

            badge.onmouseenter = () => {
                state.badgeHovered = true;
                cancelScheduledHideCard();
                badge.style.background = getThemePalette(state.isLightTheme).badgeHoverBg;
                showCard(badge);
            };
            badge.onmouseleave = () => {
                state.badgeHovered = false;
                badge.style.background = getThemePalette(state.isLightTheme).badgeBg;
                scheduleHideCard();
            };
            // A mouse click must not move focus here: Space/Enter would then refresh instead of
            // typing into the chat box.
            badge.onmousedown = (ev) => {
                if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
            };
            badge.onfocus = () => {
                // Keyboard focus only: returning to the window also restores focus and fires this
                if (typeof badge.matches === "function" && !badge.matches(":focus-visible")) return;
                cancelScheduledHideCard();
                badge.style.background = getThemePalette(state.isLightTheme).badgeHoverBg;
                showCard(badge);
            };
            badge.onblur = (ev) => {
                badge.style.background = getThemePalette(state.isLightTheme).badgeBg;
                const card = document.getElementById(CARD_ID);
                const nextFocus = ev && ev.relatedTarget;
                if (card && nextFocus && typeof card.contains === "function" && card.contains(nextFocus)) {
                    return;
                }
                scheduleHideCard();
            };
            badge.onkeydown = (ev) => {
                const key = ev && ev.key;
                if (key === "Escape") {
                    hideCard();
                } else if (key === "Enter" || key === " ") {
                    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
                    if (typeof badge.onclick === "function") badge.onclick();
                }
            };
            badge.onclick = async () => {
                if (!state.active || state.isRefreshing) return;
                const nowMs = Date.now();
                if (CLICK_COOLDOWN_MS > 0 && (nowMs - state.lastForceRefreshAt) < CLICK_COOLDOWN_MS) {
                    return;
                }
                // Stamp at click time so failed/slow requests are rate-limited too
                state.lastForceRefreshAt = nowMs;
                state.isRefreshing = true;
                badge.style.opacity = "0.5";
                badge.style.cursor = "wait";
                const seq = ++state.fetchSeq;
                try {
                    const fresh = await fetchQuotaFromLocalServer(true);
                    if (!state.active) return;
                    if (applyQuotaResponse(fresh, seq)) {
                        if (state.fetchTimerId) {
                            clearInterval(state.fetchTimerId);
                        }
                        state.fetchTimerId = setInterval(updateCycle, POLL_MS);
                        renderBadge(state.lastQuota);
                        badge.style.borderColor = getThemePalette(state.isLightTheme).badgeFlashBorder;
                        if (state.flashTimerId && typeof clearTimeout === "function") {
                            clearTimeout(state.flashTimerId);
                        }
                        state.flashTimerId = setTimeout(() => {
                            state.flashTimerId = null;
                            if (!state.active || badge.isConnected === false) return;
                            if (state.lastQuota) {
                                renderBadge(state.lastQuota);
                            } else {
                                badge.style.borderColor = getThemePalette(state.isLightTheme).badgeBorder;
                            }
                        }, 350);
                    } else if (!fresh && seq > state.lastAppliedSeq) {
                        // The user asked for fresh numbers and got none: say so at once.
                        state.refreshFailed = true;
                        renderBadge(state.lastQuota);
                    }
                } finally {
                    badge.style.opacity = "1";
                    badge.style.cursor = "pointer";
                    state.isRefreshing = false;
                }
            };
            attachBadgeToBar(badge, bar);
        }

        badge.style.background = state.badgeHovered ? palette.badgeHoverBg : palette.badgeBg;
        badge.style.color = palette.badgeText;

        // Numbers older than a few polls (or a failed click) must not look live.
        const staleAfterMs = Math.max(2.5 * POLL_MS, 30000);
        const isStale = state.refreshFailed || Date.now() - (state.lastQuotaAt || state.installedAt) > staleAfterMs;

        if (!quota) {
            badge.style.borderColor = palette.badgeBorder;
            badge.innerHTML = isStale
                ? "<span>⚡ Quota: Unavailable</span>"
                : "<span>⚡ Quota: Loading...</span>";
            return true;
        }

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

        for (const g of quota.groups || []) {
            const gKey = mapGroupDisplayName(g.displayName);
            for (const b of g.buckets || []) {
                const pct = toSafePct(b.remainingFraction);

                if (gKey === "gemini") {
                    if (b.window === "weekly") {
                        geminiWeekly = pct;
                        geminiWeeklyReset = b.resetTime || "";
                        hasGeminiWeekly = true;
                    }
                    if (b.window === "5h") {
                        gemini5h = pct;
                        gemini5hReset = b.resetTime || "";
                        hasGemini5h = true;
                    }
                } else if (gKey === "argon") {
                    if (b.window === "weekly") {
                        argonWeekly = pct;
                        argonWeeklyReset = b.resetTime || "";
                        hasArgon = true;
                    }
                } else if (gKey === "claude") {
                    if (b.window === "weekly") {
                        claudeWeekly = pct;
                        claudeWeeklyReset = b.resetTime || "";
                        hasClaudeWeekly = true;
                    }
                    if (b.window === "5h") {
                        claude5h = pct;
                        claude5hReset = b.resetTime || "";
                        hasClaude5h = true;
                    }
                }
            }
        }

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
        const groupBuckets = {
            gemini: {
                exhausted: geminiWeeklyExhausted,
                pcts: [
                    ...(hasGeminiWeekly ? [geminiWeekly] : []),
                    ...(hasGemini5h ? [gemini5h] : []),
                ],
            },
            argon: {
                exhausted: argonWeeklyExhausted,
                pcts: hasArgon ? [argonWeekly] : [],
            },
            claude: {
                exhausted: claudeWeeklyExhausted,
                pcts: [
                    ...(hasClaudeWeekly ? [claudeWeekly] : []),
                    ...(hasClaude5h ? [claude5h] : []),
                ],
            },
        };

        let shouldPulse = false;
        let activeExhausted = false;
        if (activeGroup && groupBuckets[activeGroup]) {
            const grp = groupBuckets[activeGroup];
            if (grp.exhausted || grp.pcts.some(p => p === 0)) {
                activeExhausted = true;
            }
            if (!grp.exhausted && grp.pcts.some(p => p > 0 && p <= PULSE_THRESHOLD)) {
                shouldPulse = true;
            }
        } else {
            for (const grp of Object.values(groupBuckets)) {
                if (grp.exhausted) continue;
                if (grp.pcts.some(p => p > 0 && p <= PULSE_THRESHOLD)) {
                    shouldPulse = true;
                    break;
                }
            }
        }

        if (ENABLE_PULSE && shouldPulse) {
            badge.style.animation = "agy-quota-pulse 2s infinite ease-in-out";
        } else if (activeExhausted) {
            badge.style.animation = "none";
            badge.style.borderColor = palette.badgeExhaustedBorder;
        } else {
            badge.style.animation = "none";
            badge.style.borderColor = palette.badgeBorder;
        }

        const isGActive = activeGroup === 'gemini';
        const isArActive = activeGroup === 'argon';
        const isCActive = activeGroup === 'claude';

        const inactiveGroupStyle = `color:${palette.inactiveGroup}; font-weight:500; opacity:0.8;`;
        const gLabelStyle = isGActive ? palette.gActiveStyle : inactiveGroupStyle;
        const arLabelStyle = isArActive ? palette.arActiveStyle : inactiveGroupStyle;
        const cLabelStyle = isCActive ? palette.cActiveStyle : inactiveGroupStyle;

        const timeTagStyle = `color:${palette.timeTag}; font-size:9.5px; font-weight:500; opacity:0.95; margin-left:1px;`;

        function renderPct(val) {
            return `<span style="color:${pickColor(val, isLight)}; font-weight:700; font-size:12px; letter-spacing:-0.2px;">${val}%</span>`;
        }

        const showAllGroups = layoutTier === "full";
        const showTimeTags = layoutTier !== "compact";
        badge.style.padding = showTimeTags ? "2.5px clamp(8px, 1vw, 12px)" : "2px 7px";
        badge.style.gap = showTimeTags ? "clamp(6px, 0.8vw, 9px)" : "5px";

        const availableGroups = [];
        if (hasGemini) availableGroups.push({ key: "gemini", minPct: Math.min(...(hasGeminiWeekly ? [geminiWeekly] : [100]), ...(hasGemini5h ? [gemini5h] : [100])) });
        if (hasArgon) availableGroups.push({ key: "argon", minPct: argonWeekly });
        if (hasClaude) availableGroups.push({ key: "claude", minPct: Math.min(...(hasClaudeWeekly ? [claudeWeekly] : [100]), ...(hasClaude5h ? [claude5h] : [100])) });

        let primaryGroup = activeGroup && availableGroups.some(g => g.key === activeGroup)
            ? activeGroup
            : null;
        if (!primaryGroup && availableGroups.length > 0) {
            primaryGroup = availableGroups.slice().sort((a, b) => a.minPct - b.minPct)[0].key;
        }

        const slashDivider = `<span style="color:${palette.divider}; font-size:10px; margin:0 1px;">/</span>`;
        const pipeDivider = `<span style="color:${palette.divider}; margin:0 1px;">|</span>`;

        const segments = [];
        if (hasGemini && (showAllGroups || primaryGroup === "gemini")) {
            const gParts = [];
            if (hasGeminiWeekly) gParts.push(`${renderPct(geminiWeekly)}${showTimeTags ? `<span style="${timeTagStyle}">${gWeeklyTime}</span>` : ""}`);
            if (hasGemini5h && !geminiWeeklyExhausted) gParts.push(`${renderPct(gemini5h)}${showTimeTags ? `<span style="${timeTagStyle}">${g5hTime}</span>` : ""}`);
            const gSegOpacity = geminiWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${gSegOpacity}">
                    <span style="${gLabelStyle}">⚡G:</span>
                    ${gParts.join(slashDivider)}
                </div>
            `);
        }
        if (hasArgon && (showAllGroups || primaryGroup === "argon")) {
            const arSegOpacity = argonWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${arSegOpacity}">
                    <span style="${arLabelStyle}">Ar:</span>
                    ${renderPct(argonWeekly)}${showTimeTags ? `<span style="${timeTagStyle}">${arWeeklyTime}</span>` : ""}
                </div>
            `);
        }
        if (hasClaude && (showAllGroups || primaryGroup === "claude")) {
            const cParts = [];
            if (hasClaudeWeekly) cParts.push(`${renderPct(claudeWeekly)}${showTimeTags ? `<span style="${timeTagStyle}">${cWeeklyTime}</span>` : ""}`);
            if (hasClaude5h && !claudeWeeklyExhausted) cParts.push(`${renderPct(claude5h)}${showTimeTags ? `<span style="${timeTagStyle}">${c5hTime}</span>` : ""}`);
            const cSegOpacity = claudeWeeklyExhausted ? "opacity:0.45;" : "";
            segments.push(`
                <div style="display:flex; align-items:center; gap:3px; ${cSegOpacity}">
                    <span style="${cLabelStyle}">C:</span>
                    ${cParts.join(slashDivider)}
                </div>
            `);
        }

        const updateMeta = getUpdateMeta();
        const updateIndicatorHtml = (updateMeta.available && !updateMeta.updatedForCurrent)
            ? `<span data-agy-update-indicator="1" style="${palette.updateIndicatorStyle}">↑</span>`
            : "";
        const baseBadgeHtml = segments.length > 0
            ? segments.join(pipeDivider)
            : "<span>⚡ Quota: No Data</span>";
        const staleHtml = isStale
            ? `<span data-agy-stale="1" style="color:${palette.paceWarn};">⚠</span>`
            : "";
        badge.innerHTML = `${staleHtml}${baseBadgeHtml}${updateIndicatorHtml}`;
        if (typeof badge.setAttribute === "function") {
            const summaryParts = [];
            if (hasGemini) {
                const gBits = [];
                if (hasGeminiWeekly) gBits.push(`${geminiWeekly}% weekly`);
                if (hasGemini5h) gBits.push(`${gemini5h}% 5h`);
                summaryParts.push(`Gemini ${gBits.join(' / ')}`);
            }
            if (hasArgon) summaryParts.push(`Argon ${argonWeekly}% weekly`);
            if (hasClaude) {
                const cBits = [];
                if (hasClaudeWeekly) cBits.push(`${claudeWeekly}% weekly`);
                if (hasClaude5h) cBits.push(`${claude5h}% 5h`);
                summaryParts.push(`Claude/GPT ${cBits.join(' / ')}`);
            }
            badge.setAttribute(
                "aria-label",
                (summaryParts.length > 0 ? `Live AI Quota: ${summaryParts.join(', ')}` : "Live AI Quota: No Data")
                    + (isStale ? " (out of date)" : "")
            );
        }
        state.cardHtml = buildCardHtml(quota, activeGroup);
        if (isStale) {
            const ageMin = Math.floor((Date.now() - (state.lastQuotaAt || state.installedAt)) / 60000);
            state.cardHtml = `<div style="margin-bottom:6px; color:${palette.paceWarn};">Last updated ${ageMin < 1 ? "under 1m" : formatDuration(ageMin)} ago</div>`
                + state.cardHtml;
        }
        if (document.getElementById(CARD_ID)) showCard(badge);
        maybeShowUpdateBubble(badge);
        return true;
    }

    state.onUpdateMeta = () => {
        if (!state.active) return;
        const badge = document.getElementById(BADGE_ID);
        if (badge && state.lastQuota) {
            renderBadge(state.lastQuota);
        }
    };

    async function updateCycle() {
        if (!state.active || state.isRefreshing || state.isPolling) return;
        // No title bar to render into: skip the (forced) quota fetch entirely.
        // The MutationObserver below resumes the cycle once a bar mounts.
        if (!findTargetBar()) return;
        state.isPolling = true;
        try {
            const seq = ++state.fetchSeq;
            const q = await fetchQuotaFromLocalServer(true);
            if (!state.active) return;
            if (q) {
                applyQuotaResponse(q, seq);
            }
            renderBadge(state.lastQuota);
        } finally {
            state.isPolling = false;
        }
    }

    // Reattach badge on the next animation frame if removed by React DOM mutations
    const observer = new MutationObserver(() => {
        if (!state.active) return;
        if (document.getElementById(BADGE_ID)) return;
        hideCard();
        if (state.reattachFrameId !== null) return;
        state.reattachFrameId = requestAnimationFrame(() => {
            state.reattachFrameId = null;
            if (!state.active) return;
            if (!document.getElementById(BADGE_ID) && findTargetBar()) {
                if (state.lastQuota) {
                    renderBadge(state.lastQuota);
                    // Polls pause while there is no bar, so refresh old numbers right away.
                    if (Date.now() - state.lastQuotaAt > POLL_MS) updateCycle();
                } else {
                    // Bar mounted after a NO_TARGET_BAR start: fetch now instead of
                    // showing "Loading..." until the next POLL_MS tick.
                    updateCycle();
                }
            }
        });
    });
    if (document.body) {
        observer.observe(document.body, { childList: true, subtree: true });
    }
    state.observer = observer;
    if (typeof window.addEventListener === "function") {
        state.onBlur = () => hideCard();
        window.addEventListener("blur", state.onBlur);
    }
    if (typeof document.addEventListener === "function") {
        state.onOutsideClick = (ev) => {
            const card = document.getElementById(CARD_ID);
            if (!card) return;
            const target = ev && ev.target;
            const badgeEl = document.getElementById(BADGE_ID);
            if (target) {
                if (target === card || (typeof card.contains === "function" && card.contains(target))) return;
                if (badgeEl && (target === badgeEl || (typeof badgeEl.contains === "function" && badgeEl.contains(target)))) return;
            }
            hideCard();
        };
        state.onDocKeyDown = (ev) => {
            if (ev && ev.key === "Escape" && document.getElementById(CARD_ID)) hideCard();
        };
        document.addEventListener("mousedown", state.onOutsideClick);
        document.addEventListener("keydown", state.onDocKeyDown);
    }

    // Initial load and periodic loops; show the previous quota while the first fetch runs
    if (state.lastQuota) renderBadge(state.lastQuota);
    updateCycle();
    // 1. Network quota fetch loop (interval: POLL_MS)
    state.fetchTimerId = setInterval(updateCycle, POLL_MS);
    // 2. Lightweight local render loop for countdown and active model check (5s)
    state.renderTimerId = setInterval(() => {
        if (state.lastQuota) {
            renderBadge(state.lastQuota);
        }
    }, 5000);

    // Report a missing title bar instead of a false-positive "OK"; timers and the
    // observer stay installed so a late-mounting bar still gets the badge.
    return state.barMissing ? INJECT_NO_TARGET_BAR : INJECT_OK;
