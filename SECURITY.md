# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 1.9.x   | :white_check_mark: |
| < 1.9   | :x:                |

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

With `AGY_UI_INJECTION_ENABLED=false`, CDP UI badge injection is disabled while background desktop notifications (`AGY_ENABLE_NOTIFICATIONS=true`) continue working independently via the local `language_server`. To stop the background watcher thread (`UIWatcherThread`) entirely so that only on-demand MCP stdio tools (`get_quota_status`, `get_instance_status`, etc.) remain active, set **both** `AGY_UI_INJECTION_ENABLED=false` and `AGY_ENABLE_NOTIFICATIONS=false`.

## Outbound Network Requests

The server sends no quota data, tokens or telemetry anywhere. Its only outbound request is an anonymous `GET https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/releases/latest`, at most once a day, from the leader process, with a generic `User-Agent` (`antigravity-desktop-live-quota-mcp/<version>`). Set `AGY_UPDATE_CHECK=false` to disable it.

The `update_server` MCP tool runs `git pull --ff-only origin main` only when an agent calls it on the user's request. It refuses, changing nothing, when the install is not a git checkout, is not on `main`, has local edits in tracked files, or contains commits that are not on `origin/main`.

## Local Filesystem Safety

- `clean_scratch_cache` defaults to `dry_run=true` and `older_than_hours=24` to protect active sessions. It walks only `scratch/` subdirectories with `followlinks=False`, checks `S_ISREG`, and skips POSIX symlinks as well as Windows NTFS directory junctions / reparse points.
- `cdp_evaluate` validates strict `HTTP/... 101` WebSocket upgrades, verifies `Sec-WebSocket-Accept`, caps frames at `16 MiB`, and enforces a monotonic total read deadline.

## Reporting a Vulnerability

If you discover a security vulnerability in this project, please report it responsibly:

1. **Email:** Send details directly to `info@mefamex.com` or via GitHub Private Vulnerability Reporting.
2. **Details:** Include a clear description, reproduction steps, and potential impact.
3. **Response:** You will receive an acknowledgment within 48 hours.

Please do not open public issues for security vulnerabilities until a patch is released.
