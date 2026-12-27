# antigravity-desktop-live-quota-mcp

**English** · [Türkçe](./README.tr.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Release](https://img.shields.io/github/v/release/Mefamex/antigravity-desktop-live-quota-mcp)](https://github.com/Mefamex/antigravity-desktop-live-quota-mcp/releases)
[![Python](https://img.shields.io/badge/Python-%E2%89%A53.10-blue.svg)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](./pyproject.toml)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%2011-lightgrey.svg)](#4-tech-stack--prerequisites)
[![M8ven Score](https://m8ven.ai/badge/mcp/mefamex-antigravity-desktop-live-quota-mcp-x4iar3?v=a81c4f72c2b6e121537554a860f6ce40)](https://m8ven.ai/mcp/mefamex-antigravity-desktop-live-quota-mcp-x4iar3?s=readme)

**See your AI model quotas at a glance - right in the Antigravity title bar.**

Google Antigravity Desktop hides your Gemini, Claude and GPT quotas behind menus. This tool puts them where you can always see them: a live badge in the window's title bar with remaining percentages, reset countdowns and the model you're using right now. It is also a zero-dependency MCP server, so your AI agents can query the same quota data.

|              |                                                              |
| ------------ | ------------------------------------------------------------ |
| **Author**   | [Mefamex (Mehmet Akif Akkoç)](https://github.com/Mefamex)    |
| **Website**  | [https://www.mefamex.com](https://www.mefamex.com)           |
| **License**  | MIT                                                          |
| **Created**  | 2026-11-07                                                   |
| **Updated**  | 2026-12-27                                                   |
| **Stack**    | Python 3.10–3.15, pure standard library (zero dependencies)  |
| **Platform** | Linux (Arch, Ubuntu, Wayland/X11) & Windows 11               |
| **Status**   | 🧪 Active / Beta (v1.11.4 - Linux & Windows 11)              |

<p align="center">
  <img src="assets/preview.png" alt="Live quota badge in the Antigravity Desktop title bar (full tier)" width="100%"><br>
  <img src="assets/tier-active.png" alt="Active-only adaptive badge tier" width="100%"><br>
  <img src="assets/tier-compact.png" alt="Compact adaptive badge tier" width="100%">
</p>

<p align="center">
  <img src="assets/hover-card.png" alt="Detailed quota hover card showing weekly and 5-hour limits, reset countdowns, and clock times" width="420">
</p>

```bash
git clone https://github.com/Mefamex/antigravity-desktop-live-quota-mcp.git
cd antigravity-desktop-live-quota-mcp
make install   # then fully restart Antigravity Desktop once
```

> **What is Antigravity?** [Google Antigravity](https://antigravity.google/) is Google's agentic IDE / desktop app for working with AI coding agents (Gemini, Claude, GPT). Its usage is limited by rolling 5-hour and weekly quotas per model group.

---

## 1. Architecture & Preview

### Data Flow

```text
[ Antigravity Desktop Window ]
         │
         ├── DevToolsActivePort ──> [ discovery.py ] ──> [ cdp_client.py (RFC-6455) ]
         │                                                      │
         └── language_server   ──> [ quota_client.py ] ────────┴──> [ title bar ]
              (ConnectRPC)           (forceRefresh=true)            (live badge)
```

The badge is injected into the Antigravity title bar (`@container/titlebar` on 2.39+, split-view drag spacer when open, or legacy `[data-testid="title-menu-bar"]`) over the Chrome DevTools Protocol. Quota data comes from Antigravity's own local `language_server` - nothing leaves your machine.

### Key Metrics

- **Cold start:** `~56–68 ms` (about 6× faster than the official Python MCP SDK).
- **Memory:** `~9–12 MB RAM` (no extra runtime or virtualenv).
- **External dependencies:** `0` (standard library only: `socket`, `fcntl`/`msvcrt`, `struct`, `urllib`).
- **UI footprint:** `~400 px` wide, `24 px` tall - does not squeeze the title bar controls.

---

## 2. Repository Doc Map

| File | Purpose |
| :--- | :--- |
| [`README.md`](./README.md) | Project overview, architecture and usage guide (this file) |
| [`README.tr.md`](./README.tr.md) | Turkish version of this README |
| [`SECURITY.md`](./SECURITY.md) | Security model and the local CDP trade-off |
| [`AGENTS.md`](./AGENTS.md) | AI agent instructions, conventions and GitHub issue reporting guide |
| [`docs/NOTES.md`](./docs/NOTES.md) | Internal technical memory, rejected approaches, constraints (Turkish) |
| [`docs/TODO.md`](./docs/TODO.md) / [`docs/TODO.DONE.md`](./docs/TODO.DONE.md) | Roadmap and completed-work log (Turkish) |
| [`docs/STRUCTURE.md`](./docs/STRUCTURE.md) | Folder layout and key entry points (Turkish) |
| [`config.py`](./config.py) | 3-layer settings engine (`ENV > config.py > defaults`) |
| [`Makefile`](./Makefile) | Self-documenting lifecycle commands (`make help`) |
| [`install.sh`](./install.sh) | Linux one-command MCP registration and CDP launcher setup |
| [`scripts/install.ps1`](./scripts/install.ps1) | Windows 11 one-command MCP registration, CDP shortcuts & badge injection |

---

## 3. Key Features

* **All active quota groups in one place:** tracks `⚡G` (Gemini Models, 5-hour and weekly) and `C` (Claude/GPT, 5-hour and weekly) simultaneously, and dynamically adds `Ar` whenever a separate Argon quota group is reported by the backend.
* **Live reset countdowns:** computed from `resetTime` instead of static labels (`0:50h`, `6.8d`; a weekly limit switches to `3:39h` in its last 24 hours). A local DOM loop (every 5 s) ticks the timers without any network traffic.
* **Hover card:** hovering the badge opens a small aligned table with every model group (active one first, with dynamic group titles): percentage left, time until reset and the local clock time it resets, plus optional `Banked resets` and `Overage enabled` indicators whenever reported by the backend. A 5-hour row is dimmed while the weekly limit is used up, because it does not apply then. With the keyboard, Tab to the badge opens the card, Enter or Space refreshes and Escape closes it.
* **Out-of-date marker:** if the numbers are older than about 2.5 polls (150 s by default) or a click to refresh fails, the badge shows `⚠` and the card says how old they are. If nothing was ever loaded it reads `Quota: Unavailable`. A successful refresh clears it.
* **Active model highlight:** the model used in the current chat is matched against the API's `quota.groups[].description` / `displayName` (with keyword fallback so new models are picked up automatically), and its label (`⚡G:`, `Ar:`, `C:`) is highlighted with a bright pill and soft glow.
* **Smart active-group pulse & exhausted-quota display:** the critical pulse animation only triggers when the currently active model group is running low (`0 < pct <= 15%`). Weekly-exhausted (`0%`) groups render dimmed and compact (hiding the redundant `5h` window), and an exhausted active group shows a calm steady red border instead of blinking.
* **Click to force refresh:** clicking the badge sends `{ forceRefresh: true }` to refresh the language server's cache. A monotonic sequence (`fetchSeq`) stops stale responses from overwriting fresh data.
* **Rate-limit friendly:** background polling is tuned to avoid cloud rate limits (`60 s` browser loop, `120 s` notification check, no double refresh while the badge is active), and the working `language_server` endpoint is cached for instant local calls.
* **Full RFC-6455 WebSocket client, no dependencies:** reassembles fragmented frames and handles `Ping`/`Pong`/`Close` control frames. The in-page `MutationObserver` is debounced with `requestAnimationFrame` to avoid needless re-injection on React re-renders.
* **Multi-window safe:** a cross-platform OS file lock (`fcntl.flock` on Linux, `msvcrt.locking` on Windows) elects a single `LEADER` when several windows or CLIs run. Others wait in `STANDBY` and take over automatically if the leader exits.
* **Adaptive 3-tier layout & split-view aware:** `ResizeObserver` measures visible title-bar siblings (skipping `flex-grow` spacers) and automatically steps from `full` → `active_only` → `compact` on narrow windows so conversation titles are never crushed, while the hover card always retains all models. In split view, the badge moves cleanly to the wider side-panel header when available; `clamp(6px, 1vw, 12px)` and `flex-shrink: 0` keep it sharp on HiDPI/fractional-scaling displays.
* **Pace warning:** the hover card shows `Runs out in ~48m at this pace` only when a 5-hour quota (Gemini or Claude/GPT) would run out before it resets. It needs at least 5 minutes of history, and a quota's history resets automatically when it refills by more than 5%.
* **Light & dark themes:** the badge and hover card follow Antigravity's theme, with higher-contrast colors on light backgrounds. Custom `COLOR_*` values in `config.py` are kept.
* **Desktop notifications:** a native notification (`notify-send` on Linux, WinRT Toast / balloon via PowerShell on Windows 11) when a quota drops to a critical level (`≤ 15%`) or refills back to `90%+` (with a 30-minute anti-spam cooldown), plus a one-shot `🛑 AI Quota Exhausted` alert when a pool hits `0%` (muted until quota recovers, deduplicated when `weekly=0`).
* **Portable one-command install:** `install.sh` on Linux resolves the real `antigravity` binary from `$PATH` and standard locations (skipping the managed wrapper to avoid recursion); `scripts/install.ps1` and `python -B main.py --install-windows` provide one-command parity on Windows 11 with fast-path CDP diagnostics.
* **One-click scratch cleanup:** the `clean_scratch_cache` tool and `make clean-scratch` safely remove temporary session leftovers from Antigravity's brain directory.

---

## 4. Tech Stack & Prerequisites

- **OS:** Linux (Arch, Ubuntu, Debian, Fedora, … - Wayland or X11) and Windows 11 (`v1.4.0+`).
- **Interpreter:** Python 3.10–3.15 (system Python is fine, no virtualenv needed).
- **Target app:** Google Antigravity Desktop 2.x.
- **External dependencies:** none (`dependencies = []`, no `pip` or `npm` packages).

---

## 5. Installation & Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/Mefamex/antigravity-desktop-live-quota-mcp.git
cd antigravity-desktop-live-quota-mcp
```

### 2. Install with one command
```bash
# Registers the MCP server, displays the local CDP notice, and asks [Y/n] before installing the 2.33+ CDP launcher
make install
```

> **Note for Antigravity Desktop ≥ 2.33.0:** starting with `2.33.0`, Google turned off the default `--remote-debugging-port=0` switch. During interactive installation, `make install` explains the local `127.0.0.1` CDP trade-off and asks `[Y/n]` (default `Y` on Enter) before configuring a user-level copy of the system desktop entry in `~/.local/share/applications/` (`antigravity.desktop`, or `antigravity-app.desktop` on the Arch package since `2.42.0`) and a `~/.local/bin/antigravity` wrapper - no `sudo` needed. If the badge disappears after an Antigravity package update or downgrade, run `make enable-cdp` again (only these two entry names are handled; a manual install is also found under `/usr/local/share/applications` or in your own `~/.local/share/applications`, where the original entry is kept as `.bak`). Non-interactive shells skip CDP overrides unless `--with-cdp` is passed. After enabling CDP, fully close and reopen Antigravity Desktop once. You can skip CDP with `./install.sh --no-cdp` (alias: `--no-cdp-launcher`), or remove the CDP launcher anytime without touching MCP via `make disable-cdp` (see [Section 8](#8-security--privacy)).

#### Windows 11 quick start (`v1.9.0+`)
```powershell
# One-command install (registers mcp_config.json, enables CDP shortcuts, and triggers badge injection):
.\scripts\install.ps1
# Or via Python CLI directly (supports --skip-cdp):
python -B main.py --install-windows

# Fully close and reopen Antigravity Desktop, then verify:
python -B main.py --status
python -B main.py --inject
# To undo the shortcut CDP flag later while keeping MCP tools:
python -B main.py --disable-cdp-windows
```

### 3. Manual setup (alternative)
Add this entry to the `"mcpServers"` block in `~/.gemini/config/mcp_config.json`:

```json
"antigravity-desktop-live-quota-mcp": {
  "command": "python3",
  "args": [
    "-B",
    "/path/to/antigravity-desktop-live-quota-mcp/main.py"
  ],
  "disabled": false
}
```

### Updating
The server checks GitHub once a day for a new release (never downloads or modifies files automatically). When a newer release exists, you get a desktop notification, a subtle `↑` indicator on the badge, a one-time 5-second bubble, and a **Click to Update** button inside the hover card. You can also ask your AI agent:

> update live-quota

Both **Click to Update** and the `update_server` MCP tool share the same guarded Python update core (`src/self_update.py`):
- **Git checkouts:** runs a safe `git fetch origin main` + `git merge --ff-only` (refuses without changing anything if not on `main`, if tracked files have local edits, or if history has diverged).
- **Non-Git (ZIP) installations:** downloads the official GitHub release archive over HTTPS with strict host/redirect/size/Zip-Slip checks, atomic file replacement, POSIX `+x` preservation, and automatic rollback on failure.
- **No app restart forced:** refreshes the live UI badge immediately. Restart Antigravity Desktop when convenient so the host-managed MCP server process loads the new Python code.

Updating only replaces the project files; it does not rerun the installer. On Linux, run `make enable-cdp` once after updating to `v1.11.0` or later and reopen Antigravity Desktop, so the launcher matches your package.

Manual alternative: `git pull` in the repo folder. Turn off update checks with `AGY_UPDATE_CHECK=false`.

> **Updating from v1.7.0 fails?** The published history was rewritten once on 2026-12-11 (v1.8.0), so clones from the v1.7.0 period cannot fast-forward. If you have no commits of your own, run this once in the repo folder (it discards local changes), then restart Antigravity Desktop:
> ```bash
> git fetch origin
> git reset --hard origin/main
> ```

---

## 6. Configuration

[`config.py`](./config.py) applies 3 layers of settings:
```text
Environment variable (ENV)  ──>  config.py constants  ──>  safe in-code defaults
```

Any setting can be overridden with an environment variable, without touching the code:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `AGY_BROWSER_FETCH_MS` | `60000` | How often the in-page JS loop polls the local quota (ms) |
| `AGY_WATCHER_CHECK_SEC` | `5` | How often the leader checks that the window and badge exist (s) |
| `AGY_WATCHER_NOTIFY_SEC` | `120` | How often the leader checks quotas for desktop notifications (s) |
| `AGY_FORCE_REFRESH_COOLDOWN_SEC` | `5` | Minimum cooldown between forced cloud refreshes on click or `force_refresh=true` (s) |
| `AGY_UI_INJECTION_ENABLED` | `true` | Enables automatic CDP title-bar badge injection (`false` disables UI injection only; background desktop notifications remain independently controlled by `AGY_ENABLE_NOTIFICATIONS`) |
| `AGY_TARGET_BAR_SELECTOR` | `[class*="@container/titlebar"]` | Custom CSS selector for the target title bar (with built-in fallback selectors including legacy `[data-testid="title-menu-bar"]`). If an Antigravity update moves the title bar, the badge logs a one-time warning and `--status` shows `bar_missing: true`; attach the output of `python -B main.py --dom-report` (title bar structure only, no conversation text) to an issue. |
| `AGY_THRESHOLD_HIGH` | `50` | Green indicator threshold (`> 50%`) |
| `AGY_THRESHOLD_LOW` | `20` | Yellow indicator threshold (`> 20%`, red below) |
| `AGY_PULSE_ALERT_THRESHOLD_PCT` | `15` | Critical quota red pulse animation threshold (`≤ 15%`) |
| `AGY_ENABLE_PULSE_ALERT` | `true` | Enables the pulse animation |
| `AGY_ENABLE_NOTIFICATIONS` | `true` | Enables desktop notifications |
| `AGY_NOTIFY_THRESHOLD_PCT` | `15` | Critical quota notification threshold (`≤ 15%`) |
| `AGY_NOTIFY_COOLDOWN_MIN` | `30` | Cooldown between repeated alerts for the same quota pool (min) |
| `AGY_ENABLE_RESET_NOTIFY` | `true` | Sends a notification when a quota refills to `90%+` |
| `AGY_UPDATE_CHECK` | `true` | Checks GitHub once a day for a new release (anonymous request, no data sent) |
| `AGY_NETWORK_TIMEOUT_SEC` | `2` | Timeout for local HTTP and CDP WebSocket connections (s, min `1`). A quota lookup across several ports and tokens stops starting new requests after 5 times this value |
| `AGY_LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `AGY_LOG_FILE` | *(empty)* | Optional path to a UTF-8 rotating log file (1 MB × 2 backups); useful under `pythonw.exe` on Windows where `stderr` is `None` |

---

## 7. Usage & CLI Reference

### 7.1. Make targets

```bash
make help           # List all targets with descriptions
make status         # Print the live quota report and open windows as JSON
make inject         # Force-inject the badge into the open Antigravity window
make enable-cdp     # Install the user-level persistent CDP launcher (2.33+)
make disable-cdp    # Remove managed CDP launcher overrides (keep MCP registered)
make test-notify    # Send a sample critical-quota desktop notification
make test           # Run cold start, leader lock, failover and injection tests
make verify         # Clean build leftovers and run the full test chain (pre-commit/push)
make clean          # Remove bytecode and cache leftovers
make clean-scratch  # Remove Antigravity brain scratch/ temporary session files
```

Without `make` (Windows), use the same actions as flags of `python -B main.py`: `--status`, `--inject`, `--test-notify`, `--clean-scratch` (add `--dry-run` to only list, `--older-than-hours N` to keep recent files), `--enable-cdp-windows` and `--disable-cdp-windows`. `python -B main.py --help` lists them all.

### 7.2. MCP tools

AI agents in Antigravity (or any MCP stdio client) can call these tools:

| Tool | Parameters | What it does |
| :--- | :--- | :--- |
| `get_quota_status` | `include_raw: bool`<br>`force_refresh: bool` | Returns Gemini and Claude/GPT quota percentages (plus Argon when reported separately), time until reset, and optionally the raw language_server output. |
| `reinject_badge` | `force: bool` | Rebuilds the badge in the Antigravity Desktop window and refreshes it with current data. |
| `get_instance_status` | *(none)* | Reports the process PID, its `LEADER` / `STANDBY` role, the active lock file path, whether an update is available, and `disk_version` / `restart_required` after an update. |
| `clean_scratch_cache` | `dry_run: bool`<br>`older_than_hours: float` | Safely removes temporary scratch files under Antigravity's brain directory. |
| `update_server` | `check_only: bool` | Updates the install to the latest release with the guarded update core (`git fetch` + `git merge --ff-only` on Git checkouts, verified GitHub release ZIP otherwise), or only reports versions. |

---

## 8. Security & Privacy

- **No data leaves your machine:** neither the server nor the injected script sends quota data, tokens or analytics anywhere. The only outbound request is a once-a-day anonymous check of the public GitHub "latest release" endpoint (`AGY_UPDATE_CHECK=false` disables it).
- **Localhost only:** all communication stays on `127.0.0.1` sockets and the local `language_server` process.
- **The local CDP trade-off (`--remote-debugging-port=0`):** showing the live badge inside the Antigravity title bar requires launching Antigravity with `--remote-debugging-port=0` on `127.0.0.1` (without `--remote-allow-origins`, so it is inaccessible from the network or web pages). Other local processes running under the same OS user could attach via CDP (`Runtime.evaluate`), though on a personal dev machine a malicious local process running as your user already has broad local access without needing Antigravity - making this trade-off generally acceptable for the live badge. `make install` displays this notice and prompts `[Y/n]` (default `Y`) before configuring any CDP launcher override, while non-interactive runs skip CDP unless `--with-cdp` is passed. Skipping CDP (`./install.sh --no-cdp`) or running `make disable-cdp` automatically sets `AGY_UI_INJECTION_ENABLED=false` in `mcp_config.json` which turns the badge off (`make enable-cdp` re-enables it). Note: on Antigravity `2.34.0` and later the access token can only be read from an Antigravity window over CDP, so without CDP the quota tools and notifications report that the token is unavailable. The token is read from the window (including its `localStorage` copy), kept in memory and sent only to `127.0.0.1`. Set `AGY_ENABLE_NOTIFICATIONS=false` as well to stop the background watcher completely. See [`SECURITY.md`](./SECURITY.md) for details.
- **Clean stdout:** nothing is logged to `stdout`, so the JSON-RPC 2.0 stream stays intact; all logs go to `sys.stderr` (and optionally `AGY_LOG_FILE`).
- **No binary patching:** Antigravity Desktop's binaries are never modified; the UI is changed only through the Chrome DevTools Protocol (`Runtime.evaluate`).

---

## 9. License & Contributing

Released under the **MIT License** - see [`LICENSE`](./LICENSE).
Issues and pull requests are welcome. If this saves you a few clicks, a ⭐ helps others find it.

© 2026 [Mefamex](https://www.mefamex.com)

---

> **Migration note (`v1.10.4` - Legacy Windows Startup launcher removed):** The old standalone Windows login watcher (`scripts/install-windows-startup.cmd`, `-WithStartup`, `--with-startup`, and `--watch-only`) has been removed so the server runs strictly as a standard host-managed MCP stdio process (started and stopped automatically by Antigravity Desktop, with no lingering background `pythonw.exe` holding stale code). If you previously installed it on Windows, re-run `.\scripts\install.ps1` (which automatically deletes the old `.vbs`) or remove it manually in PowerShell and stop any lingering `pythonw.exe` process:
> ```powershell
> Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\antigravity-live-quota-mcp.vbs" -ErrorAction SilentlyContinue
> Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*main.py*--watch-only*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
> ```
