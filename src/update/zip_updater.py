"""
Hardened GitHub Release ZIP Updater (src/update/zip_updater.py)

Handles strict HTTPS URL/redirect validation, Zip-Slip / symlink / zip-bomb
protection, POSIX executable-bit preservation, atomic file replacement with
Windows lock retries, and automatic rollback on failure.
"""

from __future__ import annotations

import json
import os
import shutil
import stat as stat_mod
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse

import config
from src.logger import get_logger
from src.update.state import _UpdateError
from src.update_check import parse_version

log = get_logger("self-update")

_REPO_SLUG = "mefamex/antigravity-desktop-live-quota-mcp"
_ALLOWED_DOWNLOAD_HOSTS = frozenset({"api.github.com", "github.com", "codeload.github.com"})
_MAX_METADATA_BYTES = 1 * 1024 * 1024     # 1 MiB cap for GitHub JSON metadata
_MAX_ARCHIVE_BYTES = 25 * 1024 * 1024     # 25 MiB cap for compressed archive
_MAX_EXTRACTED_BYTES = 50 * 1024 * 1024   # 50 MiB cap for decompressed files (zip-bomb guard)
_MAX_ARCHIVE_ENTRIES = 2000               # Entry count cap (inode-bomb guard)
_DOWNLOAD_TIMEOUT_SEC = 30.0
_REQUIRED_RELEASE_ENTRIES = ("main.py", "config.py", "src")
_PRESERVED_ROOT_NAMES = frozenset({".git", ".venv", "venv", ".env"})


def _validate_download_url(url: str) -> str:
    """
    Ensures the URL uses HTTPS on port 443 with no userinfo, on an allowlisted
    GitHub host, and scoped to this repository's path prefix without traversal.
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


def _safe_extract_release_zip(
    zip_path: Path,
    staging_dir: Path,
    *,
    max_extracted_bytes: int | None = None,
) -> Path:
    """
    Safely extracts a GitHub release zipball into `staging_dir` with Zip-Slip,
    symlink/special-file, drive-prefix, entry-count, and zip-bomb decompression
    protections, stripping the single top-level repository directory.
    """
    byte_cap = _MAX_EXTRACTED_BYTES if max_extracted_bytes is None else max_extracted_bytes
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
                if info.file_size > byte_cap:
                    raise _UpdateError(f"Entry exceeds decompressed size limit: {info.filename!r}")
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, open(dest_path, "wb") as dst_f:
                    while True:
                        chunk = src_f.read(65536)
                        if not chunk:
                            break
                        total_extracted += len(chunk)
                        if total_extracted > byte_cap:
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


def _apply_staged_release(
    repo_dir: Path,
    staged_root: Path,
    *,
    copy_fn: Callable[[Path, Path], None] | None = None,
) -> None:
    """
    Applies files from `staged_root` into `repo_dir` file-by-file using atomic
    `os.replace`, backing up modified files and rolling back cleanly on failure.
    Preserves `.git`, `.venv`, `venv`, `.env`, and any non-overlapping user files.
    """
    atomic_copy = _atomic_copy_file if copy_fn is None else copy_fn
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
            atomic_copy(src_file, target)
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
                atomic_copy(backup_dir / rel, repo_dir / rel)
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
