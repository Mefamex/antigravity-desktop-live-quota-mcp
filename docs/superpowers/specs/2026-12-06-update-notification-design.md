# Update Notification & Agent-Driven Update - Design (v1.7.0)

## Intent
Friends install the server once with `git clone` and never update it. Most people will not run
`git pull` by hand, but they will ask their AI agent to do it. So: tell users when a new release
exists, and let their agent perform the update with one sentence ("update live-quota" /
"live-quota güncelle").

## Goals
- Users learn about a new release without visiting GitHub.
- One sentence to any MCP-capable agent updates the install safely.
- Opt-out with a single setting.

## Non-goals
- Silent or automatic code updates (nothing changes unless the user asks).
- Restarting Antigravity Desktop automatically.
- Update channels, pre-releases, rollback tooling.

## Anti-goals (failure even if it works)
- Sending quota data, tokens, usernames or any identifier off-machine.
- Spamming: more than one notification per new version.
- Leaving a broken install (merge conflicts, half-applied updates, lost local edits).

## Approaches
- **A) `update_server` MCP tool performs the update (picked by Mefamex).** The tool checks
  safety conditions and runs `git pull --ff-only` itself. Same behaviour in every agent, one
  sentence for the user.
- B) Tool only returns instructions; the agent runs the commands. Less code, but each agent
  behaves differently and many ask extra approvals for shell commands.

## Design

### 1. Update check (new `src/update_check.py`)
- Leader process only, once at startup and then every 24 h.
- `GET https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/releases/latest`,
  timeout 5 s, generic `User-Agent: antigravity-desktop-live-quota-mcp/<version>`, no auth, no
  other data sent. Any failure is silent (debug log only).
- Compares `tag_name` (e.g. `v1.7.1`) with `SERVER_VERSION` as integer tuples.
- State cached in the runtime dir (`update-state.json`: `last_check_ts`, `latest_version`,
  `notified_version`) so restarts and multiple instances do not re-check or re-notify.
- Opt-out: `AGY_UPDATE_CHECK=0` (config flag `UPDATE_CHECK_ENABLED`).

### 2. Where the user sees it
- **Desktop notification**, once per new version, English:
  `Live Quota v1.7.1 is available. Ask your AI agent: "update live-quota".`
  Respects the existing `AGY_ENABLE_NOTIFICATIONS` switch.
- **Title-bar badge tooltip**: one extra line `Update available: v1.7.1 (ask your agent: "update live-quota")`.
  No change to the badge face itself.
- **`get_instance_status`**: new fields `latest_version`, `update_available`.

### 3. `update_server` MCP tool
- Description tells agents to call it when the user asks to update live-quota /
  antigravity-desktop-live-quota-mcp in any language (e.g. "live-quota güncelle").
- Argument `check_only` (bool, default false): report current vs latest without changing files.
- Refuses with a clear message (no changes) when: repo dir is not a git checkout, `git` missing,
  tracked files have local modifications, or the branch is not `main`.
- Otherwise: `git pull --ff-only origin main` (timeout 60 s), then re-reads the version from
  `config.py` on disk and returns old -> new version plus the commit range.
- Windows: if the startup launcher `.vbs` exists, rewrites it with the current content (same
  as `scripts/install-windows-startup.cmd`).
- Result always ends with: restart Antigravity Desktop (and re-run nothing else) to load the
  new version; the running process keeps the old code until then.

### 4. Docs & rules
- `README.md` / `README.tr.md`: "Updating" section (agent sentence + manual `git pull`) and the
  opt-out variable.
- `SECURITY.md`, `AGENTS.md` "Local-only" rule, `NOTES.md` decision: the only outbound request
  is the anonymous release check; quota data never leaves the machine.
- Version: 1.7.0 (new feature).

### 5. Tests
- Version comparison, 24 h throttle, notify-once-per-version, opt-out, network failure is silent
  (mocked `urlopen`).
- `update_server`: refuses on non-git dir, dirty tree, wrong branch; succeeds with a fast-forward
  using temporary local git repos; `check_only` makes no changes.

## Calls made by Claude (correct if wrong)
- 24 h check interval; leader-only; tooltip line instead of changing the badge face.
- Update pulls `main` (releases are cut from `main`), not a specific tag.
- Notification respects the existing `AGY_ENABLE_NOTIFICATIONS` switch.
- Phrase in user-facing text is "update live-quota" (English core rule); agents also match the
  Turkish request through the tool description.
