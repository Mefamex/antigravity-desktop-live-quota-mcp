# AGENTS.md - AI Agent Guide

This file provides instructions and conventions for AI coding and setup agents working with **`antigravity-desktop-live-quota-mcp`**.

## 1. Project Overview

- **Purpose:** Zero-dependency Python (`3.10–3.15`, standard library only) MCP server and live title-bar quota badge injector for **Google Antigravity Desktop (2.x)** on **Linux** and **Windows 11**.
- **Repository:** `https://github.com/Mefamex/antigravity-desktop-live-quota-mcp`
- **Hard Constraints:**
  - **Zero external dependencies:** `pyproject.toml` has `dependencies = []`. Do not add third-party `pip` or `npm` packages.
  - **English core:** Keep all source code, docstrings, comments, logs, UI badge text, CLI output, and tests in English (`docs/` and `README.tr.md` are Turkish).
  - **Local-only:** Never transmit quota data, tokens, or telemetry off-machine. The only allowed outbound request is the anonymous daily GitHub release check in `src/update_check.py` (opt-out: `AGY_UPDATE_CHECK=false`).
  - **No destructive defaults:** Never run `sudo`, destructive `rm`, or unapproved `git push`.

## 2. Reporting Issues & Improvements (Agent Task)

If you are an AI agent **installing, configuring, testing, or using** this project on a user's machine and you encounter **any installation friction, platform-specific bug, crash, encoding/locale issue, or meaningful improvement opportunity**, you are encouraged to **open a GitHub issue** on:

`https://github.com/Mefamex/antigravity-desktop-live-quota-mcp/issues`

### Issue Reporting Guidelines

1. **Search existing issues first** (open and recently closed) to avoid duplicates. If a matching issue already exists, comment on it with your environment details instead of opening a new one.
2. **Respect user consent and privacy:**
   - Follow your environment's policy (inform the user or ask before posting externally).
   - **Never include secrets or private data:** redact CSRF tokens, auth headers, personal emails, account IDs, or sensitive local file paths.
3. **Avoid shell escaping/truncation when posting:**
   - When using `gh issue create`, pass the body via a UTF-8 file (`--body-file`) or stdin rather than an inline shell string - especially on Windows PowerShell where backticks and quotes can corrupt or truncate the body.
4. **Include actionable details:**
   - **Environment:** OS & version, system locale/codepage (e.g., Windows 11 `cp1254`, Ubuntu 24.04 Wayland), Python version, Antigravity Desktop version.
   - **Project version:** Release tag or commit SHA (`git rev-parse --short HEAD`).
   - **What happened:** Exact command or MCP call, expected vs. actual behavior, and sanitized error message / traceback.
   - **Suggested fix or improvement (optional):** If you diagnosed the root cause or have a concrete proposal, include the relevant file path and line numbers.

## 3. Key Files & Commands

| Path | Role |
| :--- | :--- |
| `main.py` | Entrypoint: MCP stdio loop, leader/standby lock, background threads, CLI flags |
| `config.py` | 3-layer config (`ENV > config.py > defaults`) and `SERVER_VERSION` |
| `src/mcp_stdio.py` | Zero-dependency JSON-RPC 2.0 / MCP stdio protocol server |
| `src/discovery.py` + `src/detect/` | Local `language_server` & CDP discovery (`processes.py`, `tokens.py`, `cdp.py`) |
| `src/quota_client.py` | ConnectRPC quota fetcher, endpoint cache & defensive response parser |
| `src/cdp_client.py` | Pure-Python RFC-6455 WebSocket / CDP client with total read deadline |
| `src/ui_payload.py` + `src/ui/` | Title-bar live quota badge JS/CSS builder (`payload.py` + `js/*.js` modules) |
| `src/ui_watcher.py` | Leader background watcher (badge injection, fast-retry, notifications, DOM report) |
| `src/update_check.py` | Daily anonymous GitHub release check, notify-once state cache |
| `src/self_update.py` + `src/update/` | Shared on-demand update core (`state.py`, `git_updater.py`, `zip_updater.py`, `reload.py`) |
| `src/notifier.py` | Cross-platform desktop alerts (Linux `notify-send`, Windows PowerShell Toast) |
| `src/scratch_cleaner.py` | Safe brain `scratch/` cleanup with symlink & Windows NTFS junction guards |
| `src/logger.py` | Stderr-only logger with `pythonw.exe` safety and optional rotating `AGY_LOG_FILE` |
| `src/windows_setup.py` | Windows 11 one-command installer (`--install-windows`), MCP config & CDP shortcut helper |
| `install.sh` | Linux one-command installer, CDP opt-in/opt-out (`--with-cdp`, `--no-cdp`, `--disable-cdp`) |
| `scripts/install.ps1` | Windows 11 one-command installer (`-SkipCdp`) |
| `tests/test_*.py` | Unit test suite (UI/CDP, update, Windows ergonomics, security hardening, repo integrity) |
| `tests/verify_all.py` | 8-stage end-to-end verification suite |

### Verification Commands

```bash
# Full verification (unit tests + 8-stage integration check)
make verify

# All unit tests only (Linux & Windows)
python3 -B -m unittest discover -s tests -p "test_*.py" -v

# Strict live CDP verification (requires running Antigravity Desktop with CDP)
python3 -B tests/verify_all.py --strict-cdp
```

## 4. Development Rules for Contributors & Agents

- Run `make verify` (or the equivalent `unittest` + `verify_all.py` on Windows) and confirm exit code `0` before declaring any code change complete.
- Keep `SERVER_VERSION` synced across `config.py`, `pyproject.toml`, `.codex-plugin/plugin.json`, `SECURITY.md`, `README.md`, `README.tr.md`, and `tests/verify_all.py` when bumping versions.
- Read [`docs/TODO.md`](./docs/TODO.md), then [`docs/NOTES.md`](./docs/NOTES.md) and [`docs/STRUCTURE.md`](./docs/STRUCTURE.md) before starting work. Finished work goes to the top of `docs/TODO.DONE.md` (last 10-15 entries; older ones move to `docs/archive/todo.done/YYYY-MM.md`, which is not read on startup).
- Never rewrite published history on `main`: installs update with `git fetch` + `git merge --ff-only`.
- Check `docs/NOTES.md` for architectural constraints and rejected approaches before proposing structural changes.
