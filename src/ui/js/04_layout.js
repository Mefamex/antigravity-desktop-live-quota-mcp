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
        const queryPrimaryBar = () => {
            try {
                const primary = document.querySelector(BAR_SELECTOR);
                if (!primary) return null;
                if (!isCustomSelector && typeof primary.getBoundingClientRect === "function") {
                    const rect = primary.getBoundingClientRect();
                    if (!rect || rect.height <= 0 || rect.height > 72 || rect.top > 24) {
                        return null;
                    }
                }
                return primary;
            } catch (_err) {
                // Ignore invalid custom CSS selector syntax and continue to fallbacks
                return null;
            }
        };

        if (isCustomSelector) {
            const primary = queryPrimaryBar();
            if (primary) {
                state.barMissing = false;
                return primary;
            }
        }
        try {
            const spacer = document.querySelector('[data-testid="side-panel-drag-spacer"]');
            if (spacer && spacer.parentElement && typeof spacer.getBoundingClientRect === "function") {
                const spRect = spacer.getBoundingClientRect();
                if (isVisibleHeaderRect(spRect) && spRect.width >= 340) {
                    const tb = document.querySelector(DEFAULT_BAR_SELECTOR);
                    const tbRect = tb && typeof tb.getBoundingClientRect === "function" ? tb.getBoundingClientRect() : null;
                    if (!tbRect || spRect.width > tbRect.width) {
                        state.barMissing = false;
                        return spacer.parentElement;
                    }
                }
            }
        } catch (_err) {
            // Ignore and continue to primary / fallback selectors
        }
        if (!isCustomSelector) {
            const primary = queryPrimaryBar();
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

    function attachBadgeToBar(badge, bar) {
        const rightToolbar = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="pane-titlebar-toolbar"]')
            : null;
        const spacer = typeof bar.querySelector === "function"
            ? bar.querySelector(':scope > [data-testid="side-panel-drag-spacer"]')
            : null;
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

