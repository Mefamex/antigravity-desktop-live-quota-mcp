    function isVisibleHeaderRect(rect) {
        if (!rect || rect.height <= 0 || rect.height > 72 || rect.top > 24 || rect.width <= 0) {
            return false;
        }
        const vw = window.innerWidth || document.documentElement?.clientWidth || 0;
        if (vw > 0 && (rect.left < 0 || rect.right > vw + 2)) {
            return false;
        }
        return true;
    }

    function findTargetBar() {
        const isCustomSelector = BAR_SELECTOR !== DEFAULT_BAR_SELECTOR;
        const existingBadge = document.getElementById(BADGE_ID);
        const queryCustomBar = () => {
            try {
                return document.querySelector(BAR_SELECTOR) || null;
            } catch (_err) {
                // Ignore invalid custom CSS selector syntax and continue to fallbacks
                return null;
            }
        };
        const queryWidestBar = (selector) => {
            try {
                let candidates = [];
                if (typeof document.querySelectorAll === "function") {
                    try {
                        candidates = Array.from(document.querySelectorAll(selector) || []);
                    } catch (_err) {
                        candidates = [];
                    }
                }
                if (candidates.length === 0) {
                    const single = document.querySelector(selector);
                    if (single) candidates = [single];
                }
                if (candidates.length === 0) return null;
                let best = null;
                let bestScore = -1;
                for (const el of candidates) {
                    if (!el) continue;
                    let width = 0;
                    if (typeof el.getBoundingClientRect === "function") {
                        let rect = null;
                        try {
                            rect = el.getBoundingClientRect();
                        } catch (_err) {
                            continue;
                        }
                        if (!isVisibleHeaderRect(rect)) {
                            continue;
                        }
                        width = rect.width;
                    }
                    // Small hysteresis favors the current parent so resizing near a tie never oscillates.
                    const score = width + (existingBadge && existingBadge.parentElement === el ? 16 : 0);
                    if (score > bestScore) {
                        best = el;
                        bestScore = score;
                    }
                }
                return best;
            } catch (_err) {
                return null;
            }
        };

        if (isCustomSelector) {
            const primary = queryCustomBar();
            if (primary) {
                state.barMissing = false;
                return primary;
            }
        }
        try {
            const spacer = document.querySelector('[data-testid="side-panel-drag-spacer"]');
            if (spacer && spacer.parentElement && typeof spacer.getBoundingClientRect === "function") {
                const spRect = spacer.getBoundingClientRect();
                const badgeInSpacerParent = Boolean(existingBadge && existingBadge.parentElement === spacer.parentElement);
                const parentRect = typeof spacer.parentElement.getBoundingClientRect === "function"
                    ? spacer.parentElement.getBoundingClientRect()
                    : null;
                const spacerHeaderVisible = isVisibleHeaderRect(spRect) || (
                    badgeInSpacerParent &&
                    spRect && spRect.height > 0 && spRect.height <= 72 && spRect.top <= 24 &&
                    (!parentRect || isVisibleHeaderRect(parentRect))
                );
                if (spacerHeaderVisible) {
                    // Measure spacer capacity independently of whether the badge is currently mounted
                    // inside spacer.parentElement so mounting/unmounting cannot oscillate across panes.
                    let effectiveSpacerWidth = spRect.width;
                    if (badgeInSpacerParent && typeof existingBadge.getBoundingClientRect === "function") {
                        const bRect = existingBadge.getBoundingClientRect();
                        if (bRect && typeof bRect.width === "number" && bRect.width > 0) {
                            let bExtra = 0;
                            if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
                                try {
                                    const bCs = window.getComputedStyle(existingBadge);
                                    if (bCs) {
                                        bExtra += (parseFloat(bCs.marginLeft) || 0) + (parseFloat(bCs.marginRight) || 0);
                                    }
                                    const pCs = window.getComputedStyle(spacer.parentElement);
                                    if (pCs && /(flex|grid)/i.test(String(pCs.display || ""))) {
                                        const gap = parseFloat(pCs.columnGap) || parseFloat(pCs.gap) || 0;
                                        if (gap > 0) bExtra += gap;
                                    }
                                } catch (_err) {}
                            }
                            effectiveSpacerWidth += bRect.width + bExtra;
                        }
                    }
                    const hysteresis = badgeInSpacerParent ? 16 : 0;
                    if (effectiveSpacerWidth + hysteresis >= 340) {
                        const tb = queryWidestBar(DEFAULT_BAR_SELECTOR);
                        const tbRect = tb && typeof tb.getBoundingClientRect === "function" ? tb.getBoundingClientRect() : null;
                        if (!tbRect || effectiveSpacerWidth + hysteresis > tbRect.width) {
                            state.barMissing = false;
                            return spacer.parentElement;
                        }
                    }
                }
            }
        } catch (_err) {
            // Ignore and continue to primary / fallback selectors
        }
        if (!isCustomSelector) {
            const primary = queryWidestBar(BAR_SELECTOR);
            if (primary) {
                state.barMissing = false;
                return primary;
            }
        }
        for (const sel of FALLBACK_BAR_SELECTORS) {
            try {
                const el = document.querySelector(sel);
                if (!el) continue;
                if (typeof el.getBoundingClientRect === "function") {
                    const rect = el.getBoundingClientRect();
                    // Reject hidden (zero-height) elements and anything that is not a
                    // thin strip at the very top of the window (title bar heuristics).
                    if (!rect || rect.height <= 0 || rect.height > 72 || rect.top > 24) {
                        continue;
                    }
                }
                state.barMissing = false;
                return el;
            } catch (_err) {
                continue;
            }
        }
        state.barMissing = true;
        return null;
    }

    function syncBadgeMarginRight(badge, bar) {
        if (!badge || !badge.style || !bar) return;
        const spacer = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="side-panel-drag-spacer"]')
            : null;
        // Do not let margin-right:auto collapse a sibling flex-1 drag spacer.
        badge.style.marginRight = spacer ? "4px" : "auto";
    }

    function attachBadgeToBar(badge, bar) {
        const rightToolbar = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="pane-titlebar-toolbar"]')
            : null;
        const spacer = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="side-panel-drag-spacer"]')
            : null;
        syncBadgeMarginRight(badge, bar);
        const anchor = rightToolbar || spacer;
        if (anchor && typeof bar.insertBefore === "function") {
            bar.insertBefore(badge, anchor);
        } else {
            bar.appendChild(badge);
        }
    }

    function getAvailableBarWidth(bar) {
        if (!bar || typeof bar.getBoundingClientRect !== "function") return 0;
        const barRect = bar.getBoundingClientRect();
        if (!barRect || typeof barRect.width !== "number" || barRect.width <= 0) return 0;
        let toolbarWidth = 0;
        let otherSiblingsWidth = 0;
        let countedToolbar = false;
        const children = bar.children ? Array.from(bar.children) : [];
        for (const child of children) {
            if (!child || child.id === BADGE_ID) continue;
            const testid = typeof child.getAttribute === "function" ? child.getAttribute("data-testid") : null;
            if (testid === "side-panel-drag-spacer" || testid === "titlebar-service-announcement-slot") continue;
            if (typeof window !== "undefined" && typeof window.getComputedStyle === "function") {
                try {
                    const cs = window.getComputedStyle(child);
                    if (cs) {
                        if (cs.display === "none" || cs.position === "absolute" || cs.position === "fixed") continue;
                        if (parseFloat(cs.flexGrow) > 0) continue;
                    }
                } catch (_err) {}
            } else if (typeof child.className === "string" && /\bflex-1\b|\bgrow\b/.test(child.className)) {
                continue;
            }
            if (typeof child.getBoundingClientRect !== "function") continue;
            const cRect = child.getBoundingClientRect();
            if (!cRect || typeof cRect.width !== "number" || cRect.width <= 0) continue;
            if (testid === "pane-titlebar-toolbar") {
                toolbarWidth += cRect.width;
                countedToolbar = true;
            } else {
                otherSiblingsWidth += cRect.width;
            }
        }
        if (!countedToolbar && typeof bar.querySelector === "function") {
            const toolbar = bar.querySelector(':scope > [data-testid="pane-titlebar-toolbar"]');
            if (toolbar && typeof toolbar.getBoundingClientRect === "function") {
                const tbRect = toolbar.getBoundingClientRect();
                if (tbRect && typeof tbRect.width === "number" && tbRect.width > 0) {
                    toolbarWidth = tbRect.width;
                }
            }
        }
        return {
            barAvail: Math.max(0, barRect.width - toolbarWidth),
            freeSpace: Math.max(0, barRect.width - toolbarWidth - otherSiblingsWidth),
            hasOtherSiblings: otherSiblingsWidth > 0
        };
    }

    function resolveLayoutTier(widthInfo) {
        if (typeof widthInfo === "number") {
            if (!widthInfo || widthInfo <= 0 || widthInfo >= 820) return "full";
            if (widthInfo >= 480) return "active_only";
            return "compact";
        }
        if (!widthInfo || widthInfo.barAvail <= 0) return "full";
        if (widthInfo.hasOtherSiblings) {
            if (widthInfo.freeSpace >= 440 && widthInfo.barAvail >= 480) return "full";
            if (widthInfo.freeSpace >= 240) return "active_only";
            return "compact";
        }
        if (widthInfo.barAvail >= 820) return "full";
        if (widthInfo.barAvail >= 480) return "active_only";
        return "compact";
    }

    function ensureResizeObserver(bar) {
        if (typeof ResizeObserver !== "function" || !bar) return;
        if (state.observedBar === bar && state.resizeObserver) return;
        if (state.resizeObserver) {
            state.resizeObserver.disconnect();
        }
        state.observedBar = bar;
        state.resizeObserver = new ResizeObserver(() => {
            if (state.resizeFrameId !== null) return;
            let ran = false;
            state.resizeFrameId = requestAnimationFrame(() => {
                ran = true;
                state.resizeFrameId = null;
                if (!state.active) return;
                const currentBar = findTargetBar();
                if (!currentBar) return;
                const nextTier = resolveLayoutTier(getAvailableBarWidth(currentBar));
                const existingBadge = document.getElementById(BADGE_ID);
                const parentChanged = Boolean(existingBadge && existingBadge.parentElement !== currentBar);
                if (nextTier !== state.layoutTier || parentChanged) {
                    renderBadge(state.lastQuota);
                } else if (existingBadge && document.getElementById(CARD_ID)) {
                    showCard(existingBadge);
                }
            });
            if (ran) {
                state.resizeFrameId = null;
            }
        });
        state.resizeObserver.observe(bar);
    }

