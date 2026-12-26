# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.11.x  | :white_check_mark: |
| < 1.11  | :x:                |

## Local CDP Security Trade-off

To inject the live quota badge into the Antigravity Desktop title bar, the optional CDP launcher configuration passes `--remote-debugging-port=0` (without `--remote-allow-origins`). This binds a Chrome DevTools Protocol (CDP) socket to the `127.0.0.1` loopback interface - inaccessible from the network or web pages, though other local processes running under the same OS user account could attach via CDP (e.g., `Runtime.evaluate`). This local attack surface is why Antigravity Desktop `2.33.0+` made remote debugging opt-in by default.

In practice, on a single-user personal development machine, any malicious local process already running under your OS user account can access your local files, configs, and credentials without needing Antigravity or CDP - making this trade-off generally acceptable for the live title-bar badge. On shared or strictly isolated environments where you prefer not to open any CDP debug port, you can skip or undo the CDP launcher overrides anytime (this also automatically sets `AGY_UI_INJECTION_ENABLED=false` in `mcp_config.json`):

```bash
# Install without CDP launcher overrides
./install.sh --no-cdp                     # Linux (alias: --no-cdp-launcher)
python -B main.py --install-windows --skip-cdp   # Windows (or .\scripts\install.ps1 -SkipCdp)

# Remove managed CDP launcher overrides later while keeping MCP registered
make disable-cdp                          # Linux
python -B main.py --disable-cdp-windows   # Windows
```

During interactive installation (`make install` / `./install.sh`), the installer displays this notice and prompts `[Y/n]` (default `Y` on Enter) before installing any CDP launcher override; non-interactive shells skip CDP overrides unless `--with-cdp` is explicitly passed.

With `AGY_UI_INJECTION_ENABLED=false`, CDP UI badge injection is disabled; the notification watcher (`AGY_ENABLE_NOTIFICATIONS=true`) keeps running. Note: on Antigravity `2.34.0` and later the access token can only be read from an Antigravity window over CDP, so without CDP the quota tools and notifications report that the token is unavailable.

To call the local `language_server`, this project reads Antigravity's session token from the process command line, its logs, or an open window (`window.__APP_CONFIG__`, `localStorage`, URL hash). The token is kept in memory and sent only to `127.0.0.1`. Ports found in old log files are used only when the operating system's port table cannot be read. To stop the background watcher thread (`UIWatcherThread`) entirely so that only on-demand MCP stdio tools (`get_quota_status`, `get_instance_status`, etc.) remain active, set **both** `AGY_UI_INJECTION_ENABLED=false` and `AGY_ENABLE_NOTIFICATIONS=false`.

## Outbound Network Requests

The server sends no quota data, tokens or telemetry anywhere. Its only automatic outbound request is an anonymous `GET https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/releases/latest`, at most once a day, from the leader process, with a generic `User-Agent` (`antigravity-desktop-live-quota-mcp/<version>`). Set `AGY_UPDATE_CHECK=false` to disable it.

On explicit user action (clicking **Click to Update** in the hover card or asking an AI agent to call `update_server`), the shared Python update core (`src/self_update.py`) runs with in-process and cross-process locking (`UPDATE_LOCK_PATH`) and accepts no URL, version, or command arguments from JS/UI:

- **Git checkouts (`.git` present):** runs a guarded `git fetch origin main` + `git merge --ff-only FETCH_HEAD`. It refuses, changing nothing, if not on `main`, if tracked files have local edits, or if local commits have diverged from `origin/main`.
- **Non-Git (ZIP) installations:** downloads the official GitHub release zipball strictly over HTTPS (port 443, no userinfo) from allowlisted hosts (`api.github.com`, `github.com`, `codeload.github.com`) scoped to this repository, with redirect validation, 25 MiB compressed / 50 MiB extracted / 2000-entry caps, Zip-Slip and symlink rejection, POSIX executable-bit preservation, atomic file-by-file `os.replace`, and automatic rollback on failure.

Updates never close or restart Antigravity Desktop; they refresh the injected UI badge immediately, and the host-managed MCP stdio process loads the new Python code on the next Antigravity Desktop restart.

## Local Filesystem Safety

- `clean_scratch_cache` defaults to `dry_run=true` and `older_than_hours=24` to protect active sessions. It walks only `scratch/` subdirectories with `followlinks=False`, checks `S_ISREG`, and skips POSIX symlinks as well as Windows NTFS directory junctions / reparse points.
- `cdp_evaluate` validates strict `HTTP/... 101` WebSocket upgrades, verifies `Sec-WebSocket-Accept`, caps frames at `16 MiB`, and enforces a monotonic total read deadline.
- CDP target discovery (`_is_antigravity_app_target` in `src/detect/cdp.py`) injects only into real Antigravity Desktop workbench windows (loopback `http`/`https` or `file:`/`vscode-file:` URLs with `antigravity` in the window title), explicitly rejecting embedded browser tabs (external websites and local dev servers) as well as malformed URLs.

## Reporting a Vulnerability

If you discover a security vulnerability in this project, please report it responsibly:

1. **Email:** Send details directly to `info@mefamex.com` or via GitHub Private Vulnerability Reporting.
2. **Details:** Include a clear description, reproduction steps, and potential impact.
3. **Response:** You will receive an acknowledgment within 48 hours.

Please do not open public issues for security vulnerabilities until a patch is released.

---

> **Deprecation Note (`v1.10.4`):** The legacy Windows Startup `.vbs` launcher (`scripts/install-windows-startup.cmd`, `-WithStartup`, `--watch-only`) has been removed so no standalone background `pythonw.exe` process persists outside Antigravity Desktop. If you installed it previously, delete `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\antigravity-live-quota-mcp.vbs` (or re-run `.\scripts\install.ps1`) and stop any lingering `pythonw.exe` watcher process.
