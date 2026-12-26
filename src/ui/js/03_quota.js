    function mapGroupDisplayName(displayName) {
        const gLower = String(displayName || '').toLowerCase();
        if (gLower.includes('argon')) return 'argon';
        if (gLower.includes('claude') || gLower.includes('gpt')) return 'claude';
        if (gLower.includes('gemini')) return 'gemini';
        return '';
    }

    function stripTrailingSentence(rawLabel) {
        return String(rawLabel || '')
            .replace(/\s+/g, ' ')
            .trim()
            // Antigravity 2.39+ appends sentences such as ". Applies to /btw and ..." or a trailing ".";
            // CJK locales may use full-width "。...". Requiring whitespace or end-of-string after "."
            // keeps version dots like "2.5" intact.
            .replace(/(?:\.(?:\s+.*)?|\u3002.*)$/, '')
            .trim();
    }

    function normalizeModelLabel(rawLabel) {
        let normalized = stripTrailingSentence(rawLabel)
            .replace(/^select model,\s*current:\s*/i, '')
            .trim();
        const effortRe = /(?:\s*\((?:low|medium|high|xhigh|extra\s+high|extra|minimal)\)|\s+(?:low|medium|high|xhigh|extra\s+high|extra|minimal))\s*$/i;
        while (effortRe.test(normalized)) {
            normalized = normalized.replace(effortRe, '').trim();
        }
        return normalized.replace(/^(?:low|medium|high|xhigh|extra\s+high|extra|minimal)$/i, '').trim().toLowerCase();
    }

    function matchLabelToGroup(rawLabel, descCandidates, nameCandidates) {
        const lower = normalizeModelLabel(rawLabel);
        if (!lower) return '';

        for (const c of descCandidates) {
            if (lower === c.text) return c.group;
        }
        for (const c of nameCandidates) {
            if (lower === c.text) return c.group;
        }

        const allCandidates = descCandidates.concat(nameCandidates).sort((a, b) => b.text.length - a.text.length);
        for (const c of allCandidates) {
            if (lower.includes(c.text)) return c.group;
        }

        if (lower.length >= 3) {
            for (const c of descCandidates) {
                if (c.text.includes(lower)) return c.group;
            }
        }

        if (lower.includes('argon')) return 'argon';
        if (lower.includes('claude') || /\bgpt\b/.test(lower) || lower.includes('sonnet') || lower.includes('opus')) return 'claude';
        if (lower.includes('flash') || lower.includes('gemini') || /\bpro\b/.test(lower) || lower.includes('neon') || /\bcarbon\b/.test(lower) || lower.includes('helium') || lower.includes('hydrogen') || lower.includes('orchestrator')) return 'gemini';
        return '';
    }

    function detectActiveModelGroup(quota) {
        try {
            const descCandidates = [];
            const nameCandidates = [];
            for (const g of quota?.groups || []) {
                const groupKey = mapGroupDisplayName(g.displayName);
                if (!groupKey) continue;
                const gNameNorm = String(g.displayName || '').replace(/\s+/g, ' ').trim().toLowerCase();
                if (gNameNorm && gNameNorm.length <= 50) {
                    nameCandidates.push({ text: gNameNorm, group: groupKey });
                }
                const desc = String(g.description || '').trim();
                if (desc.includes(':')) {
                    const listPart = desc.slice(desc.indexOf(':') + 1);
                    for (const chunk of listPart.split(',')) {
                        const entry = chunk.replace(/\s+/g, ' ').trim().toLowerCase();
                        if (entry && entry.length <= 50) {
                            descCandidates.push({ text: entry, group: groupKey });
                        }
                    }
                }
            }
            descCandidates.sort((a, b) => b.text.length - a.text.length);
            nameCandidates.sort((a, b) => b.text.length - a.text.length);

            const btn = document.querySelector(
                'button[data-testid="model-selector-trigger"], button[aria-label*="Select model, current:"]'
            );
            let skipButtonScan = false;
            if (btn) {
                const rawAria = typeof btn.getAttribute === 'function' ? btn.getAttribute('aria-label') : '';
                const cleanedAria = stripTrailingSentence(rawAria);
                const innerText = String(btn.innerText || '').trim();
                if (cleanedAria) {
                    const lastColon = Math.max(cleanedAria.lastIndexOf(':'), cleanedAria.lastIndexOf('\uFF1A'));
                    if (lastColon !== -1) {
                        const afterColonMatch = matchLabelToGroup(cleanedAria.slice(lastColon + 1), descCandidates, nameCandidates);
                        if (afterColonMatch) return afterColonMatch;
                    } else {
                        const directMatch = matchLabelToGroup(cleanedAria, descCandidates, nameCandidates);
                        if (directMatch) return directMatch;
                    }
                }
                if (innerText) {
                    const textMatch = matchLabelToGroup(innerText, descCandidates, nameCandidates);
                    if (textMatch) return textMatch;
                    skipButtonScan = true;
                }
            }
            if (skipButtonScan) return '';

            const buttons = Array.from(document.querySelectorAll('button'));
            const dynBtn = descCandidates.length > 0
                ? buttons.find(b => {
                    const t = (b.innerText || '').toLowerCase();
                    return descCandidates.some(c => t.includes(c.text));
                })
                : null;
            const fallbackBtnRe = /\b(?:neon|carbon|helium|hydrogen|orchestrator|flash|pro|argon|claude|gpt|sonnet|opus)\b/;
            const anyBtn = dynBtn || buttons.find(b => {
                const t = (b.innerText || '').toLowerCase();
                return fallbackBtnRe.test(t);
            });
            if (anyBtn) {
                return matchLabelToGroup(anyBtn.innerText || '', descCandidates, nameCandidates);
            }
        } catch (_err) {}
        return '';
    }

    function applyQuotaResponse(data, seq) {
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
        if (argonGroup) {
            state.lastArgonGroup = argonGroup;
            state.lastArgonAt = now;
        } else if (argonMergedIntoGemini) {
            state.lastArgonGroup = null;
            state.lastArgonAt = 0;
        } else if (state.lastArgonGroup && (now - state.lastArgonAt) <= ARGON_TTL_MS) {
            mergedData = Object.assign({}, data, { groups: [...rawGroups, state.lastArgonGroup] });
        }
        state.lastQuota = mergedData;
        state.lastQuotaAt = now;
        state.refreshFailed = false;
        let curG5h = null;
        let curC5h = null;
        let hasG5h = false;
        let hasC5h = false;
        for (const g of mergedData.groups || []) {
            const gKey = mapGroupDisplayName(g.displayName);
            for (const b of g.buckets || []) {
                if (b.window === "5h") {
                    const pct = Math.round((b.remainingFraction ?? 1) * 100);
                    if (gKey === "gemini") {
                        curG5h = pct;
                        hasG5h = true;
                    } else if (gKey === "claude") {
                        curC5h = pct;
                        hasC5h = true;
                    }
                }
            }
        }
        function recordHistory(key, pct) {
            const arr = state.history[key] || (state.history[key] = []);
            const prev = arr.length > 0 ? arr[arr.length - 1] : null;
            if (prev && pct > prev.pct + 5) {
                state.history[key] = [{ t: now, pct }];
            } else {
                arr.push({ t: now, pct });
                if (arr.length > 30) arr.shift();
            }
        }
        if (hasG5h) recordHistory("g5h", curG5h);
        if (hasC5h) recordHistory("c5h", curC5h);
        return true;
    }

    async function fetchQuotaFromLocalServer(forceRefresh = false) {
        const PRIMARY_RPC = "/exa.language_server_pb.LanguageServerService/RetrieveUserQuotaSummary";
        const FALLBACK_RPC = "/exa.language_server_pb.LanguageServerService/GetUserQuotaSummary";
        let controller = null;
        let timeoutId = null;
        try {
            // Empty after a window reload; Antigravity keeps its own copy in localStorage.
            let token = String(window.__APP_CONFIG__?.csrfToken || "").trim();
            if (!token) {
                try {
                    token = String(window.localStorage.getItem("agy_session_csrf_token") || "").trim();
                } catch (e) {
                    token = "";
                }
            }
            const bodyStr = forceRefresh ? JSON.stringify({ forceRefresh: true }) : "{}";
            const fetchOpts = {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Codeium-Csrf-Token": token
                },
                body: bodyStr
            };
            if (typeof AbortController === "function" && typeof setTimeout === "function") {
                controller = new AbortController();
                fetchOpts.signal = controller.signal;
                timeoutId = setTimeout(() => controller.abort(), 10000);
            }

            const unwrapEnvelope = (raw) => {
                if (!raw || typeof raw !== "object") return null;
                const envelope = (raw.response && typeof raw.response === "object")
                    ? raw
                    : ((raw.summary && typeof raw.summary === "object" && raw.summary.response && typeof raw.summary.response === "object")
                        ? raw.summary
                        : null);
                if (!envelope) return null;
                const inner = envelope.response;
                if (envelope.overageInfo && typeof envelope.overageInfo === "object") {
                    return Object.assign({}, inner, { overageInfo: envelope.overageInfo });
                }
                return inner;
            };

            const isUnimplementedResp = async (resp) => {
                if (resp.status === 404 || resp.status === 501) return true;
                try {
                    const errBody = await resp.json();
                    return Boolean(errBody && String(errBody.code || "").toLowerCase() === "unimplemented");
                } catch (_e) {
                    return false;
                }
            };

            const activePath = state.rpcPath || PRIMARY_RPC;
            const resp = await fetch(activePath, fetchOpts);
            if (resp.ok) {
                const data = await resp.json();
                return unwrapEnvelope(data);
            }
            if (!(await isUnimplementedResp(resp))) return null;

            const altPath = activePath === PRIMARY_RPC ? FALLBACK_RPC : PRIMARY_RPC;
            const altResp = await fetch(altPath, fetchOpts);
            if (!altResp.ok) return null;
            const altData = await altResp.json();
            const unwrapped = unwrapEnvelope(altData);
            if (unwrapped) {
                state.rpcPath = altPath;
            }
            return unwrapped;
        } catch (_err) {
            return null;
        } finally {
            if (timeoutId !== null && typeof clearTimeout === "function") {
                clearTimeout(timeoutId);
            }
        }
    }

