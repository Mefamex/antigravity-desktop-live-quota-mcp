# Update Notification & Agent-Driven Update Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tell users when a new release exists and let their agent update the install with one sentence via an `update_server` MCP tool.

**Architecture:** New `src/update_check.py` (leader-only, 24 h throttled GitHub release check with a JSON state cache) feeds a desktop notification, a badge tooltip line and `get_instance_status`. New `src/self_update.py` implements the guarded `git pull --ff-only` behind the `update_server` tool.

**Tech Stack:** Python >= 3.10 stdlib only (`urllib.request`, `subprocess`, `json`), unittest.

**Spec:** `docs/superpowers/specs/2026-12-06-update-notification-design.md`

## Global Constraints
- Zero dependencies; stdlib only.
- All code, logs, badge/notification text, tool descriptions in English.
- Only outbound request: `GET https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/releases/latest`, timeout 5 s, header `User-Agent: antigravity-desktop-live-quota-mcp/<SERVER_VERSION>`, no other data.
- Opt-out: `AGY_UPDATE_CHECK=0` -> `config.UPDATE_CHECK_ENABLED = False`.
- Notification copy: `Live Quota v{latest} is available. Ask your AI agent: "update live-quota".`
- Tooltip copy: `Update available: v{latest} (ask your agent: "update live-quota")`
- No em dash in new user-facing text, commit messages or docs.
- Version becomes 1.7.0 in every file listed in AGENTS.md section 4.

## Review Focus
- GitHub API returns 403 rate limit / non-JSON / missing `tag_name` -> no crash, no notification (Task 1 test).
- Tag with suffix like `v1.8.0-beta` or garbage -> treated as not newer (Task 1 test).
- State file corrupt or unwritable -> check still works, just re-checks (Task 1 test).
- `update_server` run from a ZIP download (no `.git`) or with local edits -> refuses, changes nothing (Task 3 tests).
- `git pull` fails mid-way (network, diverged history) -> error returned with git stderr, no claim of success (Task 3 test with diverged repo).

---

### Task 1: Release check core

**Files:**
- Modify: `config.py` (after notification settings): `UPDATE_CHECK_ENABLED: bool = _env_bool("AGY_UPDATE_CHECK", True)`, `UPDATE_CHECK_INTERVAL_SEC: int = _env_int("AGY_UPDATE_CHECK_SEC", 86400)`, `UPDATE_STATE_PATH: Path = Path(_runtime_dir) / "antigravity-desktop-live-quota.update.json"`, `RELEASES_API_URL: str` (URL above).
- Create: `src/update_check.py`
- Test: `tests/test_windows_and_v234.py` new class `TestUpdateCheck`

**Interfaces:**
- Produces:
  - `parse_version(text: str) -> tuple[int, int, int] | None` (accepts `"1.7.0"`, `"v1.7.0"`; anything else, including pre-release suffixes, -> None)
  - `is_newer(latest: str, current: str) -> bool`
  - `get_update_state() -> dict[str, Any]` returns `{"latest_version": str|None, "update_available": bool, "last_check_ts": float}` from the cache file (missing/corrupt -> defaults).
  - `check_for_update(now: float | None = None, force: bool = False) -> dict[str, Any]` same shape; skips the network when disabled or when `now - last_check_ts < UPDATE_CHECK_INTERVAL_SEC` (unless `force`); persists state.
  - `maybe_notify_update(state: dict[str, Any]) -> bool` sends the notification once per `latest_version` (tracks `notified_version` in the state file), respects `ENABLE_DESKTOP_NOTIFICATIONS`.
  - `update_notice_text(state) -> str` tooltip copy or `""`.

- [ ] **Step 1: Write failing tests** `test_parse_and_compare_versions` (`is_newer("v1.7.1","1.7.0")` True, `is_newer("1.7.0","1.7.0")` False, `is_newer("v1.8.0-beta","1.7.0")` False, `parse_version("garbage")` None), `test_check_throttles_and_persists` (mock `urllib.request.urlopen` returning `{"tag_name":"v9.0.0"}`; second call within interval does not call urlopen; state has `update_available` True), `test_check_failure_is_silent` (urlopen raises `URLError`, then returns b"not json", then `{}` -> each returns `update_available` False, no exception), `test_corrupt_state_file_recovers`, `test_disabled_makes_no_request`, `test_notify_once_per_version` (patch `send_desktop_notification`; two calls with same version -> called once; new version -> called again; message equals the Global Constraints copy). Use a temp `UPDATE_STATE_PATH` via `mock.patch.object(config, ...)`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_windows_and_v234.TestUpdateCheck -v` -> FAIL (ImportError).
- [ ] **Step 3: Implement** `src/update_check.py`; write the state file atomically (`tmp` + `os.replace`), ignore `OSError`.
- [ ] **Step 4: Run** same command -> PASS.
- [ ] **Step 5: Commit** `feat(update): add throttled GitHub release check and notify-once state`

### Task 2: Surface the update (watcher, badge tooltip, status)

**Files:**
- Modify: `src/ui_watcher.py` (`UIWatcherThread.run`, `inject_into_all_windows`)
- Modify: `src/ui_payload.py` (`build_check_badge_js`, tooltip assembly before `badge.title = ...`)
- Modify: `src/mcp_stdio.py` (`get_instance_status` result)
- Test: `TestUpdateCheck` additions

**Interfaces:**
- Consumes: Task 1 `check_for_update`, `maybe_notify_update`, `get_update_state`, `update_notice_text`.
- Produces: `build_check_badge_js(update_notice: str = "") -> str` which first assigns `window.__AGY_UPDATE_NOTICE__ = <json string>` then returns the existing boolean; injected render pushes `"\n" + window.__AGY_UPDATE_NOTICE__` to `tooltipLines` when non-empty. `inject_into_all_windows(force: bool = False, update_notice: str = "")`.

- [ ] **Step 1: Failing tests** `test_check_js_sets_update_notice_global` (string contains `__AGY_UPDATE_NOTICE__` and the JSON-escaped notice), `test_injection_js_reads_update_notice`, `test_watcher_runs_update_check_as_leader` (patch `check_for_update`/`maybe_notify_update`; one leader loop iteration calls both; standby iteration calls neither), `test_instance_status_reports_update_fields` (`latest_version`, `update_available` keys present).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.** Watcher: as leader each loop, `state = check_for_update()` (cheap when throttled) inside try/except, then `maybe_notify_update(state)` and pass `update_notice_text(state)` to `inject_into_all_windows`. Status: merge `get_update_state()` fields (no network).
- [ ] **Step 4: Run** full unit suite -> PASS.
- [ ] **Step 5: Commit** `feat(update): show update notice in notification, badge tooltip and status`

### Task 3: `update_server` tool

**Files:**
- Create: `src/self_update.py`
- Modify: `src/mcp_stdio.py` (`TOOLS_SCHEMA` entry + `_handle_tool_call` branch)
- Modify: `scripts/install-windows-startup.cmd` only if the VBS text is moved to Python (it is not; Python writes identical content)
- Test: new class `TestSelfUpdate`

**Interfaces:**
- Consumes: Task 1 `check_for_update(force=True)` for `check_only`.
- Produces: `run_self_update(repo_dir: Path = config.REPO_ROOT, check_only: bool = False) -> dict[str, Any]` returning `{"ok": bool, "status": "updated"|"up_to_date"|"refused"|"error"|"check_only", "message": str, "old_version": str, "new_version": str|None, "commits": str|None}`. Add `REPO_ROOT: Path = Path(__file__).resolve().parent` to `config.py` if absent.
- Tool schema: name `update_server`; description: `Updates this Live Quota MCP server (antigravity-desktop-live-quota-mcp) to the latest release with a safe fast-forward git pull. When to use: the user asks to update live-quota / the live quota badge / this MCP server in any language (e.g. "update live-quota", "live-quota güncelle"). Set check_only=true to only report current and latest versions. After updating, the user must restart Antigravity Desktop.`; property `check_only` boolean default false; annotations `readOnlyHint: False`, `destructiveHint: False`, `idempotentHint: True`, `openWorldHint: True`.

- [ ] **Step 1: Failing tests** using temp dirs and real `git` (skip if `shutil.which("git")` is None): `test_refuses_without_git_dir`, `test_refuses_with_tracked_local_changes`, `test_refuses_on_non_main_branch`, `test_fast_forward_update_reports_versions` (bare "origin" repo + clone; push a commit that changes `SERVER_VERSION` in a fixture `config.py`; result `status=="updated"`, `new_version` equals pushed value, message contains `restart Antigravity Desktop`), `test_up_to_date`, `test_diverged_history_returns_error` (local commit + remote commit -> `status=="error"`, repo HEAD unchanged), `test_check_only_changes_nothing`, `test_mcp_update_server_schema_and_dispatch`.
- [ ] **Step 2: Run** `python3 -m unittest tests.test_windows_and_v234.TestSelfUpdate -v` -> FAIL.
- [ ] **Step 3: Implement.** Commands (each with `timeout=60`, `capture_output`, list args, Windows `CREATE_NO_WINDOW`): `git rev-parse --is-inside-work-tree`, `git rev-parse --abbrev-ref HEAD` (must be `main`), `git status --porcelain --untracked-files=no` (must be empty), `git rev-parse HEAD`, `git pull --ff-only origin main`, `git rev-parse HEAD`, `git log --oneline old..new`. Read new version with a regex on `config.py` text (do not import). On Windows, if `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\antigravity-live-quota-mcp.vbs` exists, rewrite it with the two lines from `scripts/install-windows-startup.cmd` (`pythonw.exe -B "<repo>\main.py" --watch-only`).
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(update): add update_server MCP tool with guarded fast-forward pull`

### Task 4: Docs, version 1.7.0, release

**Files:** `README.md`, `README.tr.md` (new "Updating" / "Güncelleme" section + `AGY_UPDATE_CHECK` in config table), `SECURITY.md` (outbound request statement; supported `1.7.x`), `AGENTS.md` (Local-only rule: only the anonymous release check leaves the machine; add `src/update_check.py`, `src/self_update.py` to Key Files), `NOTES.md` (decision record), `TODO.DONE.md` (entry 38), version files per AGENTS.md, `tests/verify_all.py` expected version, `tests/verify_all.py` tool count if it asserts 4 tools.

- [ ] **Step 1:** Update docs and bump version to `1.7.0`.
- [ ] **Step 2: Run** `make verify` -> exit 0, `ALL_OK`.
- [ ] **Step 3: Commit** `feat: update notification and agent-driven update (v1.7.0)`, push `main`.
- [ ] **Step 4:** `gh release create v1.7.0` with notes; watch "Tests (Linux & Windows)" until all 4 jobs succeed.
