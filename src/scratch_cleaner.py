"""
Antigravity Scratch & Temporary File Cleaner (src/scratch_cleaner.py)

This module safely and selectively cleans temporary `scratch` directories
(~/.gemini/antigravity/brain/*/scratch/) created by Antigravity Desktop
during sessions.

Red Lines & Safety Constraints:
- NEVER touches `transcript.jsonl`, plans, or root session files.
- Targets only files inside the `scratch/` subdirectory.
- Supports `dry_run=True` to calculate cleanable size and file count without deleting.
"""

from __future__ import annotations

import os
import stat as stat_mod
import time
from pathlib import Path
from typing import Any

from src.logger import get_logger

log = get_logger("scratch_cleaner")

DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat_mod, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _is_link_or_reparse(path: Path) -> bool:
    """
    Returns True for POSIX/Windows symlinks AND Windows NTFS directory junctions /
    reparse points (for which `Path.is_symlink()` returns False on Windows).
    """
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if callable(is_junction):
        try:
            if is_junction(path):
                return True
        except OSError:
            return True
    try:
        st = path.lstat()
        if getattr(st, "st_reparse_tag", 0):
            return True
        if getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT:
            return True
    except OSError:
        return True
    return False


def _format_bytes(bytes_count: int) -> str:
    """Converts a byte count into a human-readable unit (KB, MB, GB)."""
    if bytes_count < 1024:
        return f"{bytes_count} B"
    elif bytes_count < 1024 * 1024:
        return f"{bytes_count / 1024:.1f} KB"
    elif bytes_count < 1024 * 1024 * 1024:
        return f"{bytes_count / (1024 * 1024):.1f} MB"
    return f"{bytes_count / (1024 * 1024 * 1024):.2f} GB"


def clean_scratch_cache(
    brain_dir: Path | str | None = None,
    older_than_hours: float = 0.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Cleans `scratch` folders under Antigravity brain directories.

    :param brain_dir: Brain root directory (default: ~/.gemini/antigravity/brain)
    :param older_than_hours: Cleans files older than the specified hours (0 means all).
    :param dry_run: If True, reports cleanable files without deleting them.
    :return: Dictionary containing cleaned file count and freed space info.
    """
    root = Path(brain_dir) if brain_dir else DEFAULT_BRAIN_DIR
    if not root.is_dir():
        return {
            "ok": True,
            "freed_bytes": 0,
            "freed_human": "0 B",
            "deleted_files_count": 0,
            "dry_run": dry_run,
            "message": f"Directory not found: {root}",
            "cleaned_dirs": [],
        }

    now = time.time()
    cutoff_time = now - (older_than_hours * 3600.0) if older_than_hours > 0 else now + 1.0

    total_bytes = 0
    total_files = 0
    cleaned_scratch_dirs: list[str] = []

    try:
        # Scan UUID directories under brain (never follow symlinks/junctions)
        for session_dir in root.iterdir():
            if _is_link_or_reparse(session_dir) or not session_dir.is_dir():
                continue

            scratch_dir = session_dir / "scratch"
            if _is_link_or_reparse(scratch_dir) or not scratch_dir.is_dir():
                continue

            # Safely scan only real files inside the scratch folder without following symlinks/junctions
            dir_matched_files = False
            empty_dir_candidates: list[Path] = []
            for walk_root, dirnames, filenames in os.walk(scratch_dir, topdown=True, followlinks=False):
                walk_root_path = Path(walk_root)
                # Prune symlinked/junction subdirectories so os.walk never escapes scratch/
                dirnames[:] = [
                    d for d in dirnames
                    if not _is_link_or_reparse(walk_root_path / d)
                ]
                if walk_root_path != scratch_dir:
                    empty_dir_candidates.append(walk_root_path)

                for fname in filenames:
                    item = walk_root_path / fname
                    if _is_link_or_reparse(item):
                        continue
                    try:
                        stat = item.lstat()
                        if not stat_mod.S_ISREG(stat.st_mode):
                            continue
                        if older_than_hours > 0 and stat.st_mtime > cutoff_time:
                            continue

                        if not dry_run:
                            try:
                                item.unlink(missing_ok=True)
                            except OSError as err:
                                log.warning(f"Failed to delete file: {item} ({err})")
                                continue

                        dir_matched_files = True
                        total_bytes += stat.st_size
                        total_files += 1
                    except OSError:
                        continue

            if dir_matched_files:
                cleaned_scratch_dirs.append(str(scratch_dir))
                if not dry_run:
                    # Remove empty subdirectories deepest-first (never touch symlinks/junctions)
                    for sub in sorted(empty_dir_candidates, key=lambda p: len(p.parts), reverse=True):
                        if not _is_link_or_reparse(sub) and sub.is_dir():
                            try:
                                if not any(sub.iterdir()):
                                    sub.rmdir()
                            except OSError:
                                pass

    except Exception as exc:
        log.error(f"Error occurred during scratch cleanup: {exc}")
        return {
            "ok": False,
            "error": str(exc),
            "freed_bytes": total_bytes,
            "freed_human": _format_bytes(total_bytes),
            "deleted_files_count": total_files,
            "dry_run": dry_run,
            "cleaned_dirs": cleaned_scratch_dirs,
        }

    action_word = "Simulated (dry_run)" if dry_run else "Cleaned"
    log.info(
        f"Scratch Cleanup: {action_word} - {total_files} files, {_format_bytes(total_bytes)} freed."
    )

    return {
        "ok": True,
        "freed_bytes": total_bytes,
        "freed_human": _format_bytes(total_bytes),
        "deleted_files_count": total_files,
        "dry_run": dry_run,
        "cleaned_dirs": cleaned_scratch_dirs,
    }
