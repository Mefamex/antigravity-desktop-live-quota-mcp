"""
Safe On-Demand Self-Update Core (src/self_update.py)

Single shared Python core backing both the UI "Click to Update" button and the
`update_server` MCP tool.

Security & Safety Invariants:
- Never runs automatically in the background; executes only on explicit user action.
- Accepts NO URL, version, or shell command arguments from UI/JS callers.
- Supports both Git checkouts (safe fast-forward `git fetch` + `git merge --ff-only`
  on clean `main` with diverged-history detection) and ZIP installations (hardened
  HTTPS GitHub release archive download with atomic replace and rollback).
- Enforces both in-process (`threading.Lock`) and cross-process file locking so
  concurrent UI/MCP triggers or double-clicks cannot race.
- Downloads release archives strictly over HTTPS (port 443, no userinfo) from
  allowlisted GitHub hosts scoped to this repository, enforces compressed and
  decompressed size + entry-count caps, validates against Zip-Slip / symlinks /
  drive prefixes, stages and verifies version before replacing files atomically
  with Windows lock retries, and rolls back on failure.
- After applying an update, reloads only our own watcher/UI injection and NEVER
  touches or closes Antigravity Desktop.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat as stat_mod
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:
    msvcrt = None  # type: ignore[assignment]

import config
from src.lock import LeaderLock
from src.logger import get_logger
from src.update_check import check_for_update, is_newer, parse_version

log = get_logger("self-update")

_GIT_TIMEOUT_SEC = 60.0
_VERSION_LINE_RE = re.compile(r'^SERVER_VERSION\s*:\s*str\s*=\s*"([^"]+)"', re.MULTILINE)
_RESTART_HINT = "Please restart Antigravity Desktop to load the new version."
_STARTUP_VBS_NAME = "antigravity-live-quota-mcp.vbs"
_REPO_SLUG = "mefamex/antigravity-desktop-live-quota-mcp"
_ALLOWED_DOWNLOAD_HOSTS = frozenset({"api.github.com", "github.com", "codeload.github.com"})
_MAX_METADATA_BYTES = 1 * 1024 * 1024     # 1 MiB cap for GitHub JSON metadata
_MAX_ARCHIVE_BYTES = 25 * 1024 * 1024     # 25 MiB cap for compressed archive
_MAX_EXTRACTED_BYTES = 50 * 1024 * 1024   # 50 MiB cap for decompressed files (zip-bomb guard)
_MAX_ARCHIVE_ENTRIES = 2000               # Entry count cap (inode-bomb guard)
_DOWNLOAD_TIMEOUT_SEC = 30.0
_REQUIRED_RELEASE_ENTRIES = ("main.py", "config.py", "src")
_PRESERVED_ROOT_NAMES = frozenset({".git", ".venv", "venv", ".env"})

_UPDATE_THREAD_LOCK = threading.Lock()
_STATUS_LOCK = threading.Lock()
_OPERATION_STATUS: dict[str, Any] = {
    "state": "idle",
    "message": "",
    "version": None,
}


class _UpdateError(Exception):
    pass


class _GitError(Exception):
    pass


def _git(repo_dir: Path, *args: str) -> str:
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    # Never let git (or ssh / credential helpers it spawns) read the MCP JSON-RPC
    # stdin pipe or wait for an interactive prompt.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT_SEC,
            env=env,
            **kwargs,
        )
    except FileNotFoundError as exc:
        raise _GitError("git is not installed or not on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise _GitError(f"git {' '.join(args)} timed out after {int(_GIT_TIMEOUT_SEC)} s.") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise _GitError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.strip()


def _has_diverged(repo_dir: Path) -> bool:
    """True if HEAD has commits that the just-fetched upstream `main` does not contain."""
    try:
        return int(_git(repo_dir, "rev-list", "--count", "FETCH_HEAD..HEAD")) > 0
    except (_GitError, ValueError):
        return False


def get_update_operation_status() -> dict[str, Any]:
    """Returns a snapshot of the current/last on-demand update operation status for UI display."""
    with _STATUS_LOCK:
        return dict(_OPERATION_STATUS)


def set_update_operation_status(state: str, message: str = "", version: str | None = None) -> None:
    """Updates the shared in-process update status exposed to the title-bar hover card."""
    with _STATUS_LOCK:
        _OPERATION_STATUS["state"] = state
        _OPERATION_STATUS["message"] = message
        _OPERATION_STATUS["version"] = version


def read_version_from_disk(repo_dir: Path) -> str | None:
    """Reads `SERVER_VERSION` from `config.py` on disk (without importing it)."""
    try:
        text = (repo_dir / "config.py").read_text(encoding="utf-8")
    except OSError:
        return None
    m = _VERSION_LINE_RE.search(text)
    return m.group(1) if m else None


def _result(
    ok: bool,
    status: str,
    message: str,
    old: str | None,
    new: str | None = None,
    commits: str | None = None,
    reloaded: bool = False,
    restart_daemon: bool = False,
) -> dict[str, Any]:
    return {
        "ok": ok,
        "status": status,
        "message": message,
        "old_version": old,
        "new_version": new,
        "commits": commits,
        "reloaded": reloaded,
        "restart_daemon": restart_daemon,
    }


def _resolve_pythonw_path() -> str | None:
    """Returns `pythonw.exe` next to the active `sys.executable` when available on Windows."""
    if sys.platform != "win32":
        return None
    for base in (Path(sys.executable).resolve(), Path(sys.executable)):
        try:
            candidate = base.with_name("pythonw.exe")
            if candidate.is_file() and "windowsapps" not in str(candidate).lower():
                return str(candidate)
        except OSError:
            continue
    return None


def _refresh_windows_startup_launcher(repo_dir: Path) -> bool:
    """
    If the silent startup `.vbs` is installed, re-runs the freshly updated
    `scripts/install-windows-startup.cmd` so the launcher matches the new code.
    """
    if sys.platform != "win32":
        return False
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False
    vbs = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / _STARTUP_VBS_NAME
    installer = repo_dir / "scripts" / "install-windows-startup.cmd"
    if not vbs.exists() or not installer.exists():
        return False
    env = dict(os.environ)
    pythonw = _resolve_pythonw_path()
    if pythonw:
        env["PYTHONW_PATH"] = pythonw
    try:
        proc = subprocess.run(
            ["cmd", "/c", str(installer)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30.0,
            env=env,
            creationflags=int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning(f"Could not refresh startup launcher: {exc}")
        return False
    if proc.returncode != 0:
        log.warning(f"Startup launcher refresh failed: {(proc.stderr or proc.stdout).strip()}")
        return False
    return True


class _CrossProcessUpdateLock:
    """Non-blocking cross-process file lock preventing concurrent updates across instances."""

    def __init__(self, lock_path: Path = config.UPDATE_LOCK_PATH) -> None:
        self._path = lock_path
        self._fp: Any = None

    def acquire(self) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._fp = open(self._path, "a+b")
            if fcntl is not None:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif msvcrt is not None:
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if self._fp is not None:
                try:
                    self._fp.close()
                except OSError:
                    pass
                self._fp = None
            return False

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            try:
                self._fp.close()
            except OSError:
                pass
            self._fp = None


def _validate_download_url(url: str) -> str:
    """
    Ensures the URL uses HTTPS on port 443 with no userinfo, on an allowlisted
    GitHub host, and scoped to this repository's path prefix.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _ALLOWED_DOWNLOAD_HOSTS:
        raise _UpdateError(f"Refusing untrusted download URL host: {host!r}")
    if parsed.username or parsed.password:
        raise _UpdateError("Refusing URL containing credentials.")
    if parsed.port not in (None, 443):
        raise _UpdateError(f"Refusing non-standard HTTPS port: {parsed.port}")
    raw_path = parsed.path or ""
    decoded_path = unquote(raw_path)
    if "\\" in raw_path or "\\" in decoded_path or any(ord(ch) < 32 for ch in decoded_path):
        raise _UpdateError(f"Refusing unsafe characters in URL path: {raw_path!r}")
    if ".." in decoded_path.split("/"):
        raise _UpdateError(f"Refusing path traversal in URL path: {raw_path!r}")
    path_lower = decoded_path.lower()
    allowed_prefixes = (
        f"/repos/{_REPO_SLUG}/",
        f"/{_REPO_SLUG}/",
    )
    if not any(path_lower.startswith(pref) for pref in allowed_prefixes):
        raise _UpdateError(f"Refusing URL outside allowed repository path: {parsed.path!r}")
    return url


class _StrictGitHubRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validates every redirect target stays on HTTPS allowlisted GitHub hosts/repo."""

    def redirect_request(self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: str) -> Any:
        _validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch_latest_release_info() -> tuple[str, str]:
    """Queries GitHub's official latest-release endpoint and returns `(version, zipball_url)`."""
    _validate_download_url(config.RELEASES_API_URL)
    opener = urllib.request.build_opener(_StrictGitHubRedirectHandler())
    req = urllib.request.Request(
        config.RELEASES_API_URL,
        headers={
            "User-Agent": f"{config.SERVER_NAME}/{config.SERVER_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with opener.open(req, timeout=config.UPDATE_CHECK_TIMEOUT_SEC) as resp:
            if hasattr(resp, "geturl"):
                _validate_download_url(resp.geturl())
            raw_bytes = resp.read(_MAX_METADATA_BYTES + 1)
            if len(raw_bytes) > _MAX_METADATA_BYTES:
                raise _UpdateError("GitHub release metadata exceeds size limit.")
            data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except _UpdateError:
        raise
    except Exception as exc:
        raise _UpdateError(f"Could not query GitHub latest release: {exc}") from exc

    if not isinstance(data, dict):
        raise _UpdateError("Unexpected GitHub release metadata response.")

    tag = str(data.get("tag_name") or "").strip()
    if not parse_version(tag):
        raise _UpdateError(f"Invalid release tag from GitHub: {tag!r}")
    version = tag.lstrip("v")

    zipball_url = str(data.get("zipball_url") or "").strip()
    if not zipball_url:
        zipball_url = f"https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/zipball/{tag}"
    _validate_download_url(zipball_url)
    return (version, zipball_url)


def _download_release_archive(url: str, dest_zip: Path) -> None:
    """Downloads the release zipball into `dest_zip` with host, redirect, and size limits."""
    _validate_download_url(url)
    opener = urllib.request.build_opener(_StrictGitHubRedirectHandler())
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"{config.SERVER_NAME}/{config.SERVER_VERSION}"},
    )
    total = 0
    try:
        with opener.open(req, timeout=_DOWNLOAD_TIMEOUT_SEC) as resp, open(dest_zip, "wb") as out:
            if hasattr(resp, "geturl"):
                _validate_download_url(resp.geturl())
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_ARCHIVE_BYTES:
                    raise _UpdateError("Release archive exceeds 25 MiB safety limit.")
                out.write(chunk)
    except _UpdateError:
        raise
    except Exception as exc:
        raise _UpdateError(f"Failed to download release archive: {exc}") from exc
    if total == 0:
        raise _UpdateError("Downloaded release archive is empty.")


def _safe_extract_release_zip(zip_path: Path, staging_dir: Path) -> Path:
    """
    Safely extracts a GitHub release zipball into `staging_dir` with Zip-Slip,
    symlink/special-file, drive-prefix, entry-count, and zip-bomb decompression
    protections, stripping the single top-level repository directory.
    """
    extracted_root = staging_dir / "payload"
    extracted_root.mkdir(parents=True, exist_ok=True)
    resolved_root = extracted_root.resolve()

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as exc:
        raise _UpdateError(f"Downloaded file is not a valid ZIP archive: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if not infos:
            raise _UpdateError("Release archive contains no files.")
        if len(infos) > _MAX_ARCHIVE_ENTRIES:
            raise _UpdateError(f"Release archive exceeds maximum entry limit ({_MAX_ARCHIVE_ENTRIES}).")

        normalized_names = [info.filename.replace("\\", "/") for info in infos]
        top_prefixes = {
            name.split("/", 1)[0]
            for name in normalized_names
            if name and not name.startswith("/") and not name.startswith("..")
        }
        strip_prefix = next(iter(top_prefixes)) + "/" if len(top_prefixes) == 1 else ""

        total_extracted = 0
        for info, raw_name in zip(infos, normalized_names):
            if raw_name.startswith("/") or raw_name.startswith(".."):
                raise _UpdateError(f"Unsafe path in release archive: {info.filename!r}")
            # Reject symlinks and non-regular special file modes (FIFO, device, socket)
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode not in (0, 0o100000, 0o040000):
                raise _UpdateError(f"Refusing special/symlink entry in release archive: {info.filename!r}")

            rel_name = raw_name[len(strip_prefix):] if strip_prefix and raw_name.startswith(strip_prefix) else raw_name
            rel_name = rel_name.strip("/")
            if not rel_name:
                continue

            parts = Path(rel_name).parts
            if any(part == ".." or ":" in part for part in parts):
                raise _UpdateError(f"Zip-Slip or drive-prefixed path rejected: {info.filename!r}")
            if any(part in ("", ".") for part in parts):
                continue
            if parts[0].lower() in _PRESERVED_ROOT_NAMES:
                continue

            dest_path = (extracted_root / Path(*parts)).resolve()
            try:
                dest_path.relative_to(resolved_root)
            except ValueError as exc:
                raise _UpdateError(f"Zip-Slip path rejected: {info.filename!r}") from exc

            if info.is_dir() or raw_name.endswith("/") or unix_mode == 0o040000:
                dest_path.mkdir(parents=True, exist_ok=True)
            else:
                if info.file_size > _MAX_EXTRACTED_BYTES:
                    raise _UpdateError(f"Entry exceeds decompressed size limit: {info.filename!r}")
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, open(dest_path, "wb") as dst_f:
                    while True:
                        chunk = src_f.read(65536)
                        if not chunk:
                            break
                        total_extracted += len(chunk)
                        if total_extracted > _MAX_EXTRACTED_BYTES:
                            raise _UpdateError("Release archive exceeds 50 MiB decompressed size limit.")
                        dst_f.write(chunk)
                # Preserve safe executable bits from POSIX ZIP entries (strip SUID/SGID/world-write).
                if os.name != "nt":
                    unix_perm = (info.external_attr >> 16) & 0o755
                    if unix_perm & 0o100:
                        try:
                            os.chmod(dest_path, unix_perm | 0o600)
                        except OSError:
                            pass

    for required in _REQUIRED_RELEASE_ENTRIES:
        if not (extracted_root / required).exists():
            raise _UpdateError(f"Release archive is missing required entry: {required}")

    return extracted_root


def _atomic_copy_file(src: Path, dst: Path) -> None:
    """Atomically replaces `dst` with `src` using a temp file + `os.replace` with brief Windows retries."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".agy-upd-", suffix=".tmp", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out_f, open(src, "rb") as in_f:
            shutil.copyfileobj(in_f, out_f)
        try:
            shutil.copymode(src, tmp_path)
            # On POSIX, if the staged file has no +x (e.g. ZIP with external_attr=0)
            # but the existing target is executable, preserve its execute bits.
            if os.name != "nt" and dst.exists() and not dst.is_symlink():
                src_mode = stat_mod.S_IMODE(src.stat().st_mode)
                dst_exec = stat_mod.S_IMODE(dst.stat().st_mode) & 0o111
                if not (src_mode & 0o111) and dst_exec:
                    os.chmod(tmp_path, (src_mode | dst_exec) & 0o755)
        except OSError:
            pass
        last_err: OSError | None = None
        for attempt in range(5):
            try:
                if sys.platform == "win32" and dst.exists() and not dst.is_symlink():
                    try:
                        os.chmod(dst, stat_mod.S_IWRITE | stat_mod.S_IREAD)
                    except OSError:
                        pass
                os.replace(tmp_path, dst)
                return
            except PermissionError as exc:
                last_err = exc
                if attempt < 4:
                    time.sleep(0.08 * (attempt + 1))
        assert last_err is not None
        raise last_err
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _apply_staged_release(repo_dir: Path, staged_root: Path) -> None:
    """
    Applies files from `staged_root` into `repo_dir` file-by-file using atomic
    `os.replace`, backing up modified files and rolling back cleanly on failure.
    Preserves `.git`, `.venv`, `venv`, `.env`, and any non-overlapping user files.
    """
    backup_dir = Path(tempfile.mkdtemp(prefix="agy-update-backup-"))
    resolved_repo = repo_dir.resolve()
    replaced_files: list[Path] = []
    added_files: list[Path] = []
    rollback_failed = False

    try:
        for src_file in sorted(staged_root.rglob("*")):
            if src_file.is_dir():
                continue
            rel = src_file.relative_to(staged_root)
            if rel.parts and rel.parts[0].lower() in _PRESERVED_ROOT_NAMES:
                continue
            target = repo_dir / rel
            if target.is_symlink():
                raise _UpdateError(f"Refusing to overwrite symlink in install directory: {rel}")
            resolved_parent = target.parent.resolve()
            try:
                resolved_parent.relative_to(resolved_repo)
            except ValueError as exc:
                raise _UpdateError(f"Refusing write outside install directory via symlinked parent: {rel}") from exc
            existed = target.exists()
            if existed:
                backup_target = backup_dir / rel
                backup_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup_target)
            _atomic_copy_file(src_file, target)
            if existed:
                replaced_files.append(rel)
            else:
                added_files.append(rel)
    except Exception as exc:
        log.warning(f"Release apply failed, rolling back: {exc}")
        for rel in added_files:
            try:
                (repo_dir / rel).unlink(missing_ok=True)
            except OSError:
                rollback_failed = True
        for rel in replaced_files:
            try:
                _atomic_copy_file(backup_dir / rel, repo_dir / rel)
            except OSError as rb_exc:
                log.warning(f"Rollback failed for {rel}: {rb_exc}")
                rollback_failed = True
        if rollback_failed:
            log.warning(f"Partial rollback; backup preserved at {backup_dir}")
            raise _UpdateError(
                f"Failed to apply update (partial rollback; backup preserved at {backup_dir}): {exc}"
            ) from exc
        raise _UpdateError(f"Failed to apply update (rolled back): {exc}") from exc
    finally:
        if not rollback_failed:
            try:
                shutil.rmtree(backup_dir, ignore_errors=True)
            except OSError:
                pass


def reload_service_after_update(
    repo_dir: Path = config.REPO_ROOT,
    *,
    watch_only: bool = False,
) -> dict[str, Any]:
    """
    Refreshes the UI badge immediately using the newly installed code on disk.
    Does NOT call `os.execv` from a worker thread or release `LeaderLock` early;
    if `watch_only=True`, signals the caller to restart ONLY our `--watch-only`
    daemon cleanly after `run_self_update()` finishes.
    Antigravity Desktop itself is NEVER restarted or closed.
    """
    main_py = repo_dir / "main.py"
    ui_reinjected = False

    if main_py.is_file():
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        try:
            proc = subprocess.run(
                [sys.executable, "-B", str(main_py), "--inject"],
                cwd=str(repo_dir),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=15.0,
                **kwargs,
            )
            ui_reinjected = proc.returncode == 0
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning(f"Post-update UI reinject failed: {exc}")

    return {
        "ui_reinjected": ui_reinjected,
        "restart_daemon": bool(watch_only and main_py.is_file()),
    }


def respawn_watch_only_daemon(repo_dir: Path = config.REPO_ROOT, lock: LeaderLock | None = None) -> bool:
    """
    Restarts ONLY our own `--watch-only` daemon process from the main thread after
    stopping the watcher loop and releasing `LeaderLock`. Never touches Antigravity Desktop.
    """
    main_py = repo_dir / "main.py"
    if not main_py.is_file():
        return False
    if lock is not None:
        lock.release()
    if sys.platform == "win32":
        py_exec = _resolve_pythonw_path() or sys.executable
        spawn_argv = [py_exec, "-B", str(main_py), "--watch-only"]
        flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)) | int(
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
        try:
            subprocess.Popen(
                spawn_argv,
                cwd=str(repo_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                close_fds=True,
            )
            return True
        except OSError as exc:
            log.warning(f"Failed to respawn --watch-only daemon: {exc}")
            return False
    try:
        logging.shutdown()
        os.execv(sys.executable, [sys.executable, "-B", str(main_py), "--watch-only"])
    except OSError as exc:
        log.warning(f"Failed to execv --watch-only daemon: {exc}")
        return False


def _finalize_successful_update(
    repo_dir: Path,
    old_version: str,
    new_version: str | None,
    *,
    commits: str | None = None,
    watch_only: bool = False,
    auto_reload: bool = True,
) -> dict[str, Any]:
    """Refreshes launchers/UI after an update and builds the standardized result dict."""
    launcher = _refresh_windows_startup_launcher(repo_dir)

    reloaded = False
    restart_daemon = False
    if auto_reload:
        set_update_operation_status("updated", f"Updated to v{new_version}. Reloading UI...", new_version)
        reload_info = reload_service_after_update(repo_dir=repo_dir, watch_only=watch_only)
        reloaded = bool(reload_info.get("ui_reinjected"))
        restart_daemon = bool(reload_info.get("restart_daemon"))

    msg = f"Updated v{old_version} -> v{new_version}."
    if reloaded and restart_daemon:
        msg += " Live Quota UI and background watcher reloaded automatically (Antigravity Desktop was not restarted)."
    elif restart_daemon:
        msg += " Background watcher will restart automatically with the new version."
    elif reloaded:
        msg += (
            " Live Quota UI reloaded automatically. "
            "Restart Antigravity Desktop when convenient so the MCP server loads the new Python code."
        )
    else:
        msg += f" {_RESTART_HINT}"

    if launcher:
        msg += " The Windows startup launcher was refreshed too."
    if not restart_daemon:
        holder_pid = LeaderLock().read_holder_pid()
        if holder_pid is not None and holder_pid != os.getpid():
            msg += (
                f" Note: an existing background watcher (PID {holder_pid}) still holds the UI leader lock; "
                "restart it so the updated watcher takes over."
            )

    set_update_operation_status("updated", msg, new_version)
    log.info(
        f"Self update complete: {old_version} -> {new_version} "
        f"(reloaded={reloaded}, restart_daemon={restart_daemon})"
    )
    return _result(
        True,
        "updated",
        msg,
        old_version,
        new_version,
        commits=commits,
        reloaded=reloaded,
        restart_daemon=restart_daemon,
    )


def _run_git_update(
    repo_dir: Path,
    old_version: str,
    *,
    watch_only: bool = False,
    auto_reload: bool = True,
) -> dict[str, Any]:
    """Updates a local Git checkout via guarded `git fetch origin main` + `git merge --ff-only`."""
    set_update_operation_status("updating", "Checking Git repository...", None)
    fetched = False
    try:
        branch = _git(repo_dir, "rev-parse", "--abbrev-ref", "HEAD")
        if branch != "main":
            msg = (
                f"The checkout is on branch '{branch}', not 'main'. "
                "Switch with 'git checkout main' and try again."
            )
            set_update_operation_status("refused", msg, None)
            return _result(False, "refused", msg, old_version)
        dirty = _git(repo_dir, "status", "--porcelain", "--untracked-files=no")
        if dirty:
            files = ", ".join(line.split(maxsplit=1)[-1] for line in dirty.splitlines() if line.strip())
            msg = (
                f"Local changes in tracked files would be overwritten: {files}. "
                "Commit, stash or revert them, then try again. Nothing was changed."
            )
            set_update_operation_status("refused", msg, None)
            return _result(False, "refused", msg, old_version)
        head_before = _git(repo_dir, "rev-parse", "HEAD")
        set_update_operation_status("updating", "Fetching latest main...", None)
        _git(repo_dir, "fetch", "origin", "main")
        fetched = True
        set_update_operation_status("updating", "Applying fast-forward update...", None)
        _git(repo_dir, "merge", "--ff-only", "FETCH_HEAD")
        head_after = _git(repo_dir, "rev-parse", "HEAD")
    except _GitError as exc:
        log.warning(f"Self update failed: {exc}")
        if fetched and _has_diverged(repo_dir):
            msg = (
                "Nothing was changed: this checkout contains commits that are not on origin/main, so it cannot "
                "be fast-forwarded. The published history was rewritten once on 2026-12-11 (v1.8.0), so a "
                "clone from the v1.7.0 period needs this one-time step. If you have no commits of your own, run "
                f"'git fetch origin' and then 'git reset --hard origin/main' in {repo_dir}; "
                "otherwise rebase your commits onto origin/main first."
            )
            set_update_operation_status("diverged", msg, None)
            return _result(False, "diverged", msg, old_version)
        msg = f"Update failed, nothing was changed: {exc}"
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)

    if head_after == head_before:
        msg = f"Already up to date (v{old_version})."
        set_update_operation_status("up_to_date", msg, old_version)
        return _result(True, "up_to_date", msg, old_version, old_version)

    try:
        commits = _git(repo_dir, "log", "--oneline", f"{head_before}..{head_after}")
    except _GitError:
        commits = None
    new_version = read_version_from_disk(repo_dir) or old_version
    return _finalize_successful_update(
        repo_dir,
        old_version,
        new_version,
        commits=commits,
        watch_only=watch_only,
        auto_reload=auto_reload,
    )


def run_self_update(
    repo_dir: Path = config.REPO_ROOT,
    check_only: bool = False,
    *,
    lock: LeaderLock | None = None,
    watch_only: bool = False,
    auto_reload: bool = True,
) -> dict[str, Any]:
    """
    Single shared update core for both UI ("Click to Update") and MCP (`update_server`).

    - With `check_only=True`: checks GitHub for a newer version without changing files.
    - Serializes concurrent invocations across threads and processes (`status="in_progress"`).
    - For Git checkouts (`.git` present): runs a guarded fast-forward `git fetch` + `merge --ff-only`
      on clean `main` without overwriting local edits.
    - For non-Git (ZIP) installations: downloads and safely applies the latest GitHub release archive
      with atomic replace and rollback.
    - Refreshes the UI injection (and requests a clean restart of only our `--watch-only` daemon).
    """
    old_version = read_version_from_disk(repo_dir) or config.SERVER_VERSION

    if check_only:
        state = check_for_update(force=True)
        latest = state.get("latest_version")
        if state.get("update_available"):
            msg = f"Update available: v{old_version} -> v{latest}. Click 'Click to Update' or call update_server to install it."
        elif latest:
            msg = f"Up to date (installed v{old_version}, latest release v{latest})."
        else:
            msg = f"Installed v{old_version}; the latest release could not be determined (offline or update check disabled)."
        return _result(True, "check_only", msg, old_version, latest)

    if not _UPDATE_THREAD_LOCK.acquire(blocking=False):
        msg = "An update is already in progress."
        return _result(False, "in_progress", msg, old_version)

    proc_lock = _CrossProcessUpdateLock()
    if not proc_lock.acquire():
        _UPDATE_THREAD_LOCK.release()
        msg = "An update is already in progress in another process."
        return _result(False, "in_progress", msg, old_version)

    try:
        if (repo_dir / ".git").exists():
            return _run_git_update(
                repo_dir,
                old_version,
                watch_only=watch_only,
                auto_reload=auto_reload,
            )

        set_update_operation_status("updating", "Checking latest release...", None)
        latest_version, zipball_url = _fetch_latest_release_info()
        if not is_newer(latest_version, old_version):
            msg = f"Already up to date (v{old_version})."
            set_update_operation_status("up_to_date", msg, old_version)
            return _result(True, "up_to_date", msg, old_version, old_version)

        set_update_operation_status("updating", f"Downloading v{latest_version}...", latest_version)
        with tempfile.TemporaryDirectory(prefix="agy-release-stage-") as tmp:
            tmp_path = Path(tmp)
            archive_path = tmp_path / f"v{latest_version}.zip"
            _download_release_archive(zipball_url, archive_path)
            staged_root = _safe_extract_release_zip(archive_path, tmp_path)
            staged_ver = read_version_from_disk(staged_root)
            if not staged_ver or not parse_version(staged_ver):
                raise _UpdateError(f"Invalid or missing version in downloaded release: {staged_ver!r}")
            if not is_newer(staged_ver, old_version) and staged_ver != old_version:
                raise _UpdateError(f"Refusing downgrade from v{old_version} to v{staged_ver}.")
            set_update_operation_status("updating", f"Applying v{latest_version}...", latest_version)
            _apply_staged_release(repo_dir, staged_root)

        new_version = read_version_from_disk(repo_dir) or latest_version
        return _finalize_successful_update(
            repo_dir,
            old_version,
            new_version,
            watch_only=watch_only,
            auto_reload=auto_reload,
        )

    except _UpdateError as exc:
        msg = f"Update failed: {exc}"
        log.warning(msg)
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)
    except Exception as exc:
        msg = f"Unexpected update error: {exc}"
        log.warning(msg)
        set_update_operation_status("error", msg, None)
        return _result(False, "error", msg, old_version)
    finally:
        proc_lock.release()
        _UPDATE_THREAD_LOCK.release()
