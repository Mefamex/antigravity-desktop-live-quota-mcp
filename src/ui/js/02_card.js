    // Hover card: one block per model group (active group first), one aligned row per limit.
    function getUpdateMeta() {
        const info = window.__AGY_UPDATE_INFO__;
        const status = window.__AGY_UPDATE_STATUS__;
        const available = Boolean(info && info.available);
        const version = String((info && info.version) || "");
        let stState = String((status && status.state) || "idle");
        let stMsg = String((status && status.message) || "");
        const stVersion = String((status && status.version) || "");
        // If a newer release arrives after an earlier in-process update, do not keep old "updated" state sticky.
        if (stState === "updated" && available && version && stVersion && stVersion !== version) {
            stState = "idle";
            stMsg = "";
        }
        const LOCAL_PENDING_TIMEOUT_MS = 20000;
        if (state.localUpdatePending && stState === "idle") {
            if (state.localUpdatePendingAt > 0 && (Date.now() - state.localUpdatePendingAt) >= LOCAL_PENDING_TIMEOUT_MS) {
                state.localUpdatePending = false;
                state.localUpdatePendingAt = 0;
                stState = "error";
                stMsg = 'Update did not start. Try again or ask your agent: "update live-quota".';
            } else {
                stState = "updating";
                if (!stMsg) stMsg = "Starting update...";
            }
        } else if (stState !== "updating" && stState !== "in_progress" && stState !== "idle") {
            state.localUpdatePending = false;
            state.localUpdatePendingAt = 0;
        }
        const updatedForCurrent = stState === "updated" && (!version || !stVersion || stVersion === version);
        return {
            available,
            version,
            statusState: stState,
            statusMessage: stMsg,
            updatedForCurrent,
        };
    }

    function hideBubble() {
        if (state.bubbleTimerId && typeof clearTimeout === "function") {
            clearTimeout(state.bubbleTimerId);
            state.bubbleTimerId = null;
        }
        const bubble = document.getElementById(BUBBLE_ID);
        if (bubble && typeof bubble.remove === "function") bubble.remove();
    }

    function getBrowserOcclusionRight(anchor, popupWidth, popupTop, popupHeight) {
        const vw = window.innerWidth || 0;
        let effectiveRight = vw;
        let occluded = false;
        try {
            let panes = [];
            if (typeof document.querySelectorAll === "function") {
                panes = Array.from(document.querySelectorAll('[data-testid="builtin-browser-pane"]') || []);
            }
            if (panes.length === 0) {
                const single = document.querySelector('[data-testid="builtin-browser-pane"]');
                if (single) panes = [single];
            }
            for (const pane of panes) {
                if (!pane || typeof pane.getBoundingClientRect !== "function") continue;
                if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
                    try {
                        const cs = window.getComputedStyle(pane);
                        if (cs && (cs.display === "none" || cs.visibility === "hidden")) continue;
                    } catch (_err) {}
                }
                const rect = pane.getBoundingClientRect();
                if (!rect || !Number.isFinite(rect.left) || !Number.isFinite(rect.right) ||
                    !Number.isFinite(rect.top) || !Number.isFinite(rect.bottom) ||
                    !Number.isFinite(rect.width) || !Number.isFinite(rect.height)) {
                    continue;
                }
                if (rect.width <= 0 || rect.height <= 0 || rect.left <= 16) continue;
                // Ignore a browser pane positioned completely to the left of the anchor
                if (anchor && Number.isFinite(anchor.left) && rect.right <= anchor.left) continue;
                // Ignore a browser pane that does not overlap the popup vertically
                if (Number.isFinite(popupTop) && Number.isFinite(popupHeight) && popupHeight > 0) {
                    if (popupTop + popupHeight <= rect.top || popupTop >= rect.bottom) continue;
                }
                const popupRight = (anchor && Number.isFinite(anchor.left) ? anchor.left : 0) + (popupWidth || 0);
                if (popupRight > rect.left - 8 || (anchor && anchor.left >= rect.left - 8)) {
                    effectiveRight = effectiveRight > 0 ? Math.min(effectiveRight, rect.left) : rect.left;
                    occluded = true;
                }
            }
        } catch (_err) {
            // Fall back to viewport width
        }
        return { effectiveRight, occluded };
    }

    function maybeShowUpdateBubble(badge) {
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
        const label = meta.version ? `↑ Update available: v${meta.version}` : "↑ Update available";
        bubble.textContent = label;
        bubble.innerHTML = escapeHtml(label);
        document.body.appendChild(bubble);
        const anchor = badge.getBoundingClientRect();
        const bw = bubble.offsetWidth || 160;
        const bh = bubble.offsetHeight || 28;
        const top = anchor.bottom + 6;
        const { effectiveRight } = getBrowserOcclusionRight(anchor, bw, top, bh);
        const maxLeft = effectiveRight > 0 ? Math.max(8, effectiveRight - bw - 8) : anchor.left;
        bubble.style.top = `${Math.round(top)}px`;
        bubble.style.left = `${Math.round(Math.max(8, Math.min(anchor.left, maxLeft)))}px`;
        if (typeof setTimeout === "function") {
            state.bubbleTimerId = setTimeout(() => {
                state.bubbleTimerId = null;
                hideBubble();
            }, 5000);
        }
    }

    function formatGroupTitle(group) {
        const raw = String((group && group.name) || "").replace(/\s+/g, " ").trim();
        const stripped = raw.replace(/\s+models$/i, "").trim();
        if (group && group.key === "argon") {
            return stripped && !/^gemini\s+\d+\s+argon$/i.test(stripped) ? stripped : "Gemini Argon";
        }
        if (/^claude\s+and\s+gpt$/i.test(stripped)) {
            return "Claude / GPT";
        }
        if (stripped) {
            return stripped;
        }
        const fallback = { gemini: "Gemini", argon: "Gemini Argon", claude: "Claude / GPT" };
        return fallback[group && group.key] || raw || "Models";
    }

    function buildQuotaExtrasHtml(quota) {
        const extras = [];
        const rawResets = Array.isArray(quota && quota.bankedResets) ? quota.bankedResets : [];
        const activeResets = rawResets.filter((r) => {
            if (!r || typeof r !== "object") return false;
            const cnt = Number(r.remainingCount);
            const hasCount = Number.isFinite(cnt) && cnt > 0;
            return r.claimable === true || hasCount;
        });
        if (activeResets.length > 0) {
            const items = activeResets.map((r) => {
                const label = String(r.displayLabel || "Banked reset").trim() || "Banked reset";
                const rawCnt = Number(r.remainingCount);
                const count = Number.isFinite(rawCnt) && rawCnt > 0 ? Math.floor(rawCnt) : 0;
                const countSuffix = count > 1 ? ` (×${count})` : "";
                const expMs = r.expireTime ? new Date(r.expireTime).getTime() : NaN;
                const expLeftMin = Number.isFinite(expMs) ? (expMs - Date.now()) / 60000 : null;
                const expText = (expLeftMin !== null && expLeftMin > 0) ? ` · ${formatDuration(expLeftMin)}` : "";
                const statusChip = r.claimable === true
                    ? '<span style="margin-left:6px; padding:1px 5px; border-radius:9999px; font-size:9.5px; font-weight:600; color:#4ade80; background:rgba(74,222,128,0.16);">ready</span>'
                    : "";
                const reasonRaw = String(r.ineligibleReason || "").trim();
                const showReason = r.claimable !== true && reasonRaw && !/UNSPECIFIED$/i.test(reasonRaw);
                const reasonHtml = showReason
                    ? `<div style="margin-top:2px; font-size:10px; color:#9ca3af; width:0; min-width:100%; white-space:normal; word-break:break-word;">${escapeHtml(reasonRaw)}</div>`
                    : "";
                return `<div style="margin-top:3px; color:#e5e7eb; width:0; min-width:100%; white-space:normal; word-break:break-word;">${escapeHtml(label + countSuffix + expText)}${statusChip}${reasonHtml}</div>`;
            }).join("");
            extras.push(
                `<div style="margin-top:8px; padding-top:7px; border-top:1px solid rgba(255,255,255,0.09); font-size:11px;">`
                + `<div style="font-size:10px; font-weight:600; color:#9ca3af;">Banked resets</div>`
                + items
                + `</div>`
            );
        }
        if (quota && quota.overageInfo && typeof quota.overageInfo === "object" && quota.overageInfo.enabled === true) {
            const topBorder = extras.length > 0 ? "margin-top:6px;" : "margin-top:8px; padding-top:7px; border-top:1px solid rgba(255,255,255,0.09);";
            extras.push(
                `<div style="${topBorder} font-size:11px; color:#93c5fd;">Overage enabled</div>`
            );
        }
        return extras.join("");
    }

    function buildCardHtml(quota, activeGroup) {
        const WINDOWS = { "5h": "5 hour", weekly: "Weekly" };
        const HISTORY_KEYS = { gemini: "g5h", claude: "c5h" };
        const MUTED = "color:#9ca3af;";
        const CELL = "padding:3px 0 3px 18px; text-align:right; white-space:nowrap;";

        const groups = (quota.groups || [])
            .map(g => ({ key: mapGroupDisplayName(g.displayName), name: g.displayName || "", buckets: g.buckets || [] }))
            .filter(g => g.buckets.length > 0);
        groups.sort((a, b) => Number(b.key === activeGroup && activeGroup !== "") - Number(a.key === activeGroup && activeGroup !== ""));

        const rows = groups.map((g, index) => {
            const buckets = g.buckets
                .map(b => {
                    const resetMs = b.resetTime ? new Date(b.resetTime).getTime() : NaN;
                    return {
                        window: String(b.window || ""),
                        pct: toSafePct(b.remainingFraction),
                        resetMs: Number.isFinite(resetMs) ? resetMs : null
                    };
                })
                // Same order as the badge: weekly, then 5h
                .sort((a, b) => Number(a.window === "5h") - Number(b.window === "5h"));
            const weeklyEmpty = buckets.some(b => b.window === "weekly" && b.pct === 0);
            const isActive = g.key !== "" && g.key === activeGroup;

            const top = index > 0 ? "border-top:1px solid rgba(255,255,255,0.09); padding:9px 0 3px;" : "padding:0 0 3px;";
            const chip = isActive
                ? '<span style="margin-left:7px; padding:1px 6px; border-radius:9999px; font-size:10px; font-weight:600; color:#93c5fd; background:rgba(96,165,250,0.18);">active</span>'
                : "";
            let html = `<tr><td colspan="5" style="${top} font-weight:600; color:#f3f4f6;">${escapeHtml(formatGroupTitle(g))}${chip}</td></tr>`;

            buckets.forEach((b, i) => {
                // The 5-hour limit does not apply while the weekly one is used up
                const idle = weeklyEmpty && b.window !== "weekly";
                const last = i === buckets.length - 1 && index < groups.length - 1 ? "padding-bottom:9px;" : "";
                const color = pickColor(b.pct);
                const leftMin = b.resetMs === null ? null : (b.resetMs - Date.now()) / 60000;
                html += `<tr style="${idle ? "opacity:0.4;" : ""}">`
                    + `<td style="padding:3px 0; ${MUTED} white-space:nowrap; ${last}">${escapeHtml(WINDOWS[b.window] || b.window)}</td>`
                    + `<td style="padding:3px 0 3px 18px; ${last}"><div style="width:72px; height:4px; border-radius:2px; background:rgba(255,255,255,0.12); overflow:hidden;"><div style="width:${Math.max(0, Math.min(100, b.pct))}%; height:100%; background:${color};"></div></div></td>`
                    + `<td style="${CELL} padding-left:10px; font-weight:700; color:${color}; ${last}">${b.pct}%</td>`
                    + `<td style="${CELL} color:#e5e7eb; ${last}">${leftMin === null ? "-" : formatDuration(leftMin)}</td>`
                    + `<td style="${CELL} ${MUTED} ${last}">${leftMin === null ? "-" : formatClock(b.resetMs)}</td>`
                    + `</tr>`;
                // Pace warning only when the quota would run out before it resets
                if (b.window === "5h" && !idle && HISTORY_KEYS[g.key]) {
                    const emptyMin = estimateMinutesToEmpty(HISTORY_KEYS[g.key], b.pct);
                    if (emptyMin !== null && leftMin !== null && emptyMin < leftMin) {
                        html += `<tr><td colspan="5" style="padding:1px 0 4px; color:#fbbf24;">Runs out in ~${formatDuration(emptyMin)} at this pace</td></tr>`;
                    }
                }
            });
            return html;
        }).join("");

        const head = `<tr style="font-size:10px; color:#6b7280;"><td colspan="3"></td>`
            + `<td style="${CELL} padding-top:0;">Resets in</td><td style="${CELL} padding-top:0;">At</td></tr>`;
        const meta = getUpdateMeta();
        const showButton = meta.available && !meta.updatedForCurrent;
        const noticeText = meta.updatedForCurrent
            ? ""
            : (showButton
                ? (meta.version ? `Update available: v${meta.version}` : "Update available")
                : String(window.__AGY_UPDATE_NOTICE__ || ""));
        const notice = noticeText
            ? `<div style="margin-top:8px; color:#93c5fd; width:0; min-width:100%; white-space:normal; word-break:break-word;">${escapeHtml(noticeText)}</div>`
            : "";
        let updateActionHtml = "";
        if (meta.available || (meta.statusState && meta.statusState !== "idle")) {
            const isUpdating = meta.statusState === "updating" || meta.statusState === "in_progress" || state.localUpdatePending;
            const btnLabel = isUpdating ? "Updating..." : "Click to Update";
            const btnHtml = showButton
                ? `<button id="${UPDATE_BTN_ID}" type="button"${isUpdating ? " disabled" : ""} style="margin-top:6px; width:100%; padding:5px 10px; border-radius:6px; border:1px solid rgba(147,197,253,0.45); background:${isUpdating ? "rgba(96,165,250,0.10)" : "rgba(96,165,250,0.22)"}; color:#dbeafe; font:600 11px/1.2 ui-sans-serif, system-ui, sans-serif; cursor:${isUpdating ? "wait" : "pointer"}; opacity:${isUpdating ? "0.65" : "1"};">${btnLabel}</button>`
                : "";
            const helperHtml = showButton
                ? `<div style="margin-top:4px; font-size:9.5px; color:#6b7280; opacity:0.85; width:0; min-width:100%; white-space:normal; word-break:break-word;">Or ask your AI agent: &quot;update live-quota&quot;</div>`
                : "";
            const statusColors = {
                updating: "#93c5fd",
                updated: "#4ade80",
                up_to_date: "#9ca3af",
                git_repo: "#fbbf24",
                refused: "#fbbf24",
                diverged: "#fbbf24",
                in_progress: "#93c5fd",
                error: "#f87171",
            };
            const stColor = statusColors[meta.statusState] || "#9ca3af";
            const statusHtml = meta.statusMessage
                ? `<div role="status" aria-live="polite" data-agy-update-status="${escapeHtml(meta.statusState)}" style="margin-top:5px; font-size:10px; color:${stColor}; width:0; min-width:100%; white-space:normal; word-break:break-word;">${escapeHtml(meta.statusMessage)}</div>`
                : "";
            updateActionHtml = notice + btnHtml + helperHtml + statusHtml;
        } else {
            updateActionHtml = notice;
        }
        const extrasHtml = buildQuotaExtrasHtml(quota);
        return `<table style="border-collapse:collapse; border-spacing:0; width:100%;">${head}${rows}</table>`
            + extrasHtml
            + `<div style="margin-top:8px; padding-top:7px; border-top:1px solid rgba(255,255,255,0.09); font-size:10px; color:#6b7280;">Click to refresh</div>`
            + updateActionHtml;
    }

    function cancelScheduledHideCard() {
        if (state.hideCardTimerId && typeof clearTimeout === "function") {
            clearTimeout(state.hideCardTimerId);
            state.hideCardTimerId = null;
        }
    }

    function hideCard() {
        cancelScheduledHideCard();
        state.badgeHovered = false;
        state.cardHovered = false;
        state.lastRenderedCardHtml = "";
        const card = document.getElementById(CARD_ID);
        if (card && typeof card.remove === "function") card.remove();
    }

    function scheduleHideCard() {
        if (typeof setTimeout !== "function") {
            hideCard();
            return;
        }
        cancelScheduledHideCard();
        state.hideCardTimerId = setTimeout(() => {
            state.hideCardTimerId = null;
            if (!state.badgeHovered && !state.cardHovered) hideCard();
        }, CARD_HIDE_DELAY_MS);
    }

    function showCard(badge) {
        if (!state.active || !state.cardHtml || !document.body) return;
        hideBubble();
        let card = document.getElementById(CARD_ID);
        if (!card) {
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
            card.onmouseenter = () => {
                state.cardHovered = true;
                cancelScheduledHideCard();
            };
            card.onmouseleave = () => {
                state.cardHovered = false;
                scheduleHideCard();
            };
            card.onkeydown = (ev) => {
                if (ev && ev.key === "Escape") hideCard();
            };
            card.onfocusout = (ev) => {
                const nextFocus = ev && ev.relatedTarget;
                const badgeEl = document.getElementById(BADGE_ID);
                if (nextFocus && ((typeof card.contains === "function" && card.contains(nextFocus)) || nextFocus === badgeEl)) {
                    return;
                }
                if (!state.badgeHovered && !state.cardHovered) scheduleHideCard();
            };
            document.body.appendChild(card);
        }
        card.style.pointerEvents = "auto";
        if (state.lastRenderedCardHtml !== state.cardHtml) {
            card.innerHTML = state.cardHtml;
            state.lastRenderedCardHtml = state.cardHtml;
            if (typeof card.querySelector === "function") {
                const btn = card.querySelector(`#${UPDATE_BTN_ID}`);
                if (btn) {
                    btn.onclick = (ev) => {
                        if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
                        if (!state.active || state.localUpdatePending) return;
                        const curStatus = window.__AGY_UPDATE_STATUS__;
                        if (curStatus && (curStatus.state === "updating" || curStatus.state === "in_progress")) return;
                        state.localUpdatePending = true;
                        state.localUpdatePendingAt = Date.now();
                        window.__AGY_UPDATE_STATUS__ = { state: "updating", message: "Starting update..." };
                        // Parameterless user-intent signal only; Python core owns URL/version validation.
                        window.__AGY_UPDATE_REQUEST_SEQ__ = Number(window.__AGY_UPDATE_REQUEST_SEQ__ || 0) + 1;
                        if (state.lastQuota) {
                            state.cardHtml = buildCardHtml(state.lastQuota, state.activeGroup);
                            showCard(badge);
                        }
                    };
                }
            }
        }
        const anchor = badge.getBoundingClientRect();
        const vh = window.innerHeight || 0;
        const cardW = card.offsetWidth || 0;
        const cardH = card.offsetHeight || 0;
        let top = anchor.bottom + 6;
        if (vh > 0 && cardH > 0 && top + cardH > vh - 8) {
            const aboveTop = anchor.top - cardH - 6;
            top = aboveTop >= 8 ? aboveTop : Math.max(8, vh - cardH - 8);
        }
        const { effectiveRight, occluded } = getBrowserOcclusionRight(anchor, cardW, top, cardH);
        if (occluded && effectiveRight > 16 && cardW > effectiveRight - 16) {
            card.style.maxWidth = `${Math.max(120, Math.floor(effectiveRight - 16))}px`;
            card.style.overflowX = "auto";
        } else {
            card.style.maxWidth = "calc(100vw - 16px)";
            card.style.overflowX = "hidden";
        }
        const effectiveCardW = occluded && effectiveRight > 16
            ? Math.min(cardW, Math.max(120, Math.floor(effectiveRight - 16)))
            : cardW;
        const maxLeft = effectiveRight > 0 ? Math.max(8, effectiveRight - effectiveCardW - 8) : anchor.left;
        card.style.top = `${Math.round(top)}px`;
        card.style.left = `${Math.round(Math.max(8, Math.min(anchor.left, maxLeft)))}px`;
    }

