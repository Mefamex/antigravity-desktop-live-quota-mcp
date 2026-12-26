"""
Background UI Watcher and Injector Module (src/ui_watcher.py)

How It Works:
1. Checks leadership using `LeaderLock` (`fcntl.flock`).
   - If another `antigravity-quota-mcp` process on the system is already the leader,
     this process stays in **STANDBY** mode and does not touch CDP sockets.
   - The leader process monitors open Antigravity Desktop windows; if the badge
     is not yet present (or the page was refreshed via `Ctrl+R`), it injects
     the badge into the window.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from typing import Any

import config
from src.cdp_client import cdp_evaluate
from src.discovery import diagnose_cdp_status, discover_cdp_page_targets
from src.lock import LeaderLock
from src.logger import get_logger
from src.notifier import QuotaNotifier
from src.quota_client import fetch_live_quota
from src.self_update import get_update_operation_status, run_self_update
from src.ui_payload import (
    BADGE_CHECK_ACTIVE,
    BADGE_CHECK_WAITING_BAR,
    INJECT_NO_TARGET_BAR,
    INJECT_OK,
    build_check_badge_js,
    build_dom_probe_js,
    build_dom_report_js,
    build_injection_js,
    build_poll_update_request_js,
)
from src.update_check import check_for_update, is_restart_required, maybe_notify_update, update_notice_text

log = get_logger("watcher")

NO_TARGET_BAR_HINT = (
    "Antigravity title bar not found in the DOM; the badge is waiting for it to mount. "
    "The Antigravity UI may have changed: set AGY_TARGET_BAR_SELECTOR or report it at "
    "https://github.com/Mefamex/antigravity-desktop-live-quota-mcp/issues"
)


def _run_fresh_inject_subprocess() -> dict[str, Any] | None:
    """
    Runs `main.py --inject` in a fresh Python subprocess so an already-running MCP/watcher
    process whose on-disk code was updated never overwrites the UI with stale in-memory JS.
    Returns the parsed JSON dict on success, or `None` to fall back to in-process injection.
    """
    if os.environ.get("AGY_FRESH_INJECT_SUBPROCESS") == "1":
        return None
    main_py = config.REPO_ROOT / "main.py"
    if not main_py.is_file():
        return None
    kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
    env = dict(os.environ, AGY_FRESH_INJECT_SUBPROCESS="1")
    try:
        proc = subprocess.run(
            [sys.executable, "-B", str(main_py), "--inject"],
            cwd=str(config.REPO_ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
            env=env,
            **kwargs,
        )
        raw = (proc.stdout or "").strip()
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                parsed.setdefault("update_request_seqs", {})
                parsed["delegated_to_disk_version"] = True
                return parsed
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log.warning(f"Fresh-subprocess UI inject fallback failed: {exc}")
    return None


def inject_into_all_windows(
    force: bool = False,
    update_notice: str = "",
    update_info: dict[str, Any] | None = None,
    update_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Scans all open Antigravity Desktop windows and injects the badge.
    When `force=False`, only injects into windows where the badge is missing.
    Publishes safe read-only update metadata and polls the parameterless
    user-initiated update request sequence counter.
    """
    disk_newer = is_restart_required()
    if force and disk_newer:
        fresh = _run_fresh_inject_subprocess()
        if fresh is not None:
            return fresh

    pages = discover_cdp_page_targets()
    if not pages:
        diag = diagnose_cdp_status()
        msg = diag.get("fix_hint") or "No open Antigravity Desktop window (CDP target) found."
        return {
            "ok": False,
            "injected_count": 0,
            "already_active_count": 0,
            "waiting_for_bar_count": 0,
            "update_request_seqs": {},
            "message": msg,
            "diagnostics": diag,
        }

    check_js = build_check_badge_js(
        update_notice,
        update_info=update_info,
        update_status=update_status,
    )
    poll_req_js = build_poll_update_request_js()
    # Combine badge check + parameterless update-seq read into a single CDP round-trip.
    combined_check_js = f"JSON.stringify({{s: ({check_js}), q: ({poll_req_js})}})"
    inject_js = build_injection_js()

    injected = 0
    already_active = 0
    waiting_for_bar = 0
    update_request_seqs: dict[str, int] = {}
    errors: list[str] = []

    should_poll_update_req = bool(
        (update_info and update_info.get("available"))
        or (update_status and update_status.get("state") == "updating")
    )

    for page in pages:
        ws_url = str(page.get("webSocketDebuggerUrl", ""))
        page_key = str(page.get("id") or ws_url or "default")
        title = str(page.get("title", "Antigravity"))
        try:
            if not force:
                eval_js = combined_check_js if should_poll_update_req else check_js
                chk = cdp_evaluate(ws_url, eval_js)
                raw_val = chk.get("result", {}).get("result", {}).get("value")
                chk_val = raw_val
                if should_poll_update_req and isinstance(raw_val, str) and raw_val.startswith("{"):
                    try:
                        parsed_chk = json.loads(raw_val)
                        if isinstance(parsed_chk, dict):
                            chk_val = parsed_chk.get("s")
                            req_val = parsed_chk.get("q")
                            if isinstance(req_val, (int, float)) and not isinstance(req_val, bool):
                                update_request_seqs[page_key] = int(req_val)
                    except (ValueError, TypeError):
                        pass
                if chk_val == BADGE_CHECK_ACTIVE:
                    already_active += 1
                    continue
                if chk_val == BADGE_CHECK_WAITING_BAR:
                    # Payload is running and its MutationObserver will attach the badge
                    # once a title bar mounts; re-injecting would only restart its timers.
                    waiting_for_bar += 1
                    continue

            if not force and disk_newer:
                fresh = _run_fresh_inject_subprocess()
                if fresh is not None:
                    merged_seqs = dict(fresh.get("update_request_seqs") or {})
                    merged_seqs.update(update_request_seqs)
                    fresh["update_request_seqs"] = merged_seqs
                    return fresh

            if force:
                cdp_evaluate(ws_url, check_js)  # publish the update metadata before rendering
            res = cdp_evaluate(ws_url, inject_js)
            val = res.get("result", {}).get("result", {}).get("value")
            if val == INJECT_OK:
                injected += 1
                log.info(f"Live quota badge injected -> '{title}'")
            elif val == INJECT_NO_TARGET_BAR:
                waiting_for_bar += 1
            else:
                errors.append(f"{title}: {val}")
        except Exception as exc:
            errors.append(f"{title}: {exc}")

    result: dict[str, Any] = {
        "ok": (injected > 0 or already_active > 0),
        "injected_count": injected,
        "already_active_count": already_active,
        "waiting_for_bar_count": waiting_for_bar,
        "total_pages": len(pages),
        "update_request_seqs": update_request_seqs,
        "errors": errors,
    }
    if waiting_for_bar and not result["ok"]:
        result["message"] = NO_TARGET_BAR_HINT
    return result


def probe_badge_status() -> list[dict[str, Any]]:
    """
    Read-only per-window probe of the badge mount state (`badge_mounted`,
    `injected`, `bar_missing`, `app_version`) so status output surfaces
    Antigravity UI changes that break the title bar lookup.
    """
    probe_js = build_dom_probe_js()
    windows: list[dict[str, Any]] = []
    for page in discover_cdp_page_targets():
        entry: dict[str, Any] = {"title": str(page.get("title", "Antigravity"))}
        try:
            res = cdp_evaluate(str(page.get("webSocketDebuggerUrl", "")), probe_js)
            val = res.get("result", {}).get("result", {}).get("value")
            if isinstance(val, dict):
                entry.update(val)
            else:
                entry["error"] = "unexpected probe result"
        except Exception as exc:
            entry["error"] = str(exc)
        windows.append(entry)
    return windows


def collect_dom_report() -> dict[str, Any]:
    """
    Read-only title bar structure report for every Antigravity window, shared by
    users when a UI update breaks the badge placement. Window titles are omitted
    because they contain conversation names.
    """
    pages = discover_cdp_page_targets()
    if not pages:
        diag = diagnose_cdp_status()
        return {"ok": False, "windows": [], "message": diag.get("fix_hint") or "No CDP target found."}
    report_js = build_dom_report_js()
    windows: list[dict[str, Any]] = []
    for index, page in enumerate(pages):
        entry: dict[str, Any] = {"window_index": index}
        try:
            res = cdp_evaluate(str(page.get("webSocketDebuggerUrl", "")), report_js)
            val = res.get("result", {}).get("result", {}).get("value")
            if isinstance(val, dict):
                entry.update(val)
            else:
                entry["error"] = str(res.get("result", {}).get("exceptionDetails") or "unexpected report result")
        except Exception as exc:
            entry["error"] = str(exc)
        windows.append(entry)
    return {
        "ok": any("error" not in w for w in windows),
        "server_version": config.SERVER_VERSION,
        "os": sys.platform,
        "windows": windows,
    }


# Startup takes a few seconds; only a failure that lasts this long is worth a warning.
CDP_WARN_AFTER_SEC = 60.0


class UIWatcherThread(threading.Thread):
    """
    Background watcher thread backed by leader election (`LeaderLock`).
    Runs with `daemon=True`; terminates immediately when the main MCP process exits.
    """

    def __init__(self, lock: LeaderLock) -> None:
        super().__init__(name="agy-ui-watcher", daemon=True)
        self.lock = lock
        self._stop_event = threading.Event()
        self._was_leader = False
        self._cdp_warning_logged = False
        self._bar_warning_logged = False
        self._cdp_failing_reason = ""
        self._cdp_failing_since = 0.0
        self._cdp_warned_reasons: set[str] = set()
        self._last_notify_check_ts = 0.0
        self._window_update_seqs: dict[str, int] = {}
        self._update_worker: threading.Thread | None = None
        self._notifier = QuotaNotifier()

    def _detect_new_update_request(self, seq_map: dict[str, int]) -> bool:
        """
        Tracks request sequences per window target.
        - On first sight of a window (e.g. after watcher restart or standby->leader failover),
          records any pre-existing non-zero seq as baseline without triggering an unrequested update.
        - On page reload (Ctrl+R), `seq` resets to 0 on the same CDP page ID: lower `seq` resets
          the baseline (and triggers if `seq > 0`).
        """
        triggered = False
        for page_key, seq in seq_map.items():
            if page_key not in self._window_update_seqs:
                self._window_update_seqs[page_key] = seq
                continue
            prev = self._window_update_seqs[page_key]
            if seq < prev:
                self._window_update_seqs[page_key] = seq
                if seq > 0:
                    triggered = True
            elif seq > prev:
                self._window_update_seqs[page_key] = seq
                triggered = True
        return triggered

    def _warn_if_cdp_stays_unreachable(self, res: dict[str, Any], now: float) -> None:
        """
        Warns once per reason when CDP stays unreachable while Antigravity runs.
        With the debug flag set, "no pages" only means the window is closed.
        """
        diag = res.get("diagnostics") or {}
        reason = str(diag.get("reason") or "")
        stuck = reason == "port_file_missing" or (
            reason == "cdp_unreachable_or_no_pages" and not diag.get("has_remote_debugging_flag")
        )
        if res.get("ok") or not stuck:
            self._cdp_failing_reason = ""
            if res.get("ok"):
                self._cdp_warned_reasons.clear()
            return
        if reason != self._cdp_failing_reason:
            self._cdp_failing_reason, self._cdp_failing_since = reason, now
        elif now - self._cdp_failing_since >= CDP_WARN_AFTER_SEC and reason not in self._cdp_warned_reasons:
            log.warning(f"Live quota badge is not shown: {res.get('message') or reason}")
            self._cdp_warned_reasons.add(reason)

    def _run_ui_triggered_update(self) -> None:
        """Executes the shared Python self-update core in response to a UI click signal."""
        run_self_update(
            lock=self.lock,
            auto_reload=True,
        )

    def stop(self) -> None:
        """Stops the watcher loop, waits briefly for an active update worker, and releases the lock."""
        self._stop_event.set()
        worker = self._update_worker
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=5.0)
        self.lock.release()

    def run(self) -> None:
        if not config.UI_Injection_Enabled and not config.ENABLE_DESKTOP_NOTIFICATIONS:
            log.info("Both UI injection and desktop notifications are disabled; watcher exiting.")
            return

        if not config.UI_Injection_Enabled:
            log.info("UI injection is disabled; running background watcher for desktop notifications only.")

        while not self._stop_event.is_set():
            if self.lock.try_acquire():
                if not self._was_leader:
                    log.info("This process has become active as the Leader.")
                    self._was_leader = True
                cdp_active = False
                cdp_reason = ""
                waiting_for_bar = False
                update_notice = ""
                update_info: dict[str, Any] = {"available": False, "version": ""}
                update_status = get_update_operation_status()
                try:
                    update_state = check_for_update()
                    maybe_notify_update(update_state)
                    update_notice = update_notice_text(update_state)
                    update_info = {
                        "available": bool(update_state.get("update_available")),
                        "version": str(update_state.get("latest_version") or ""),
                    }
                except Exception as exc:
                    log.debug(f"Update check error: {exc}")
                if config.UI_Injection_Enabled:
                    try:
                        res = inject_into_all_windows(
                            force=False,
                            update_notice=update_notice,
                            update_info=update_info,
                            update_status=update_status,
                        )
                        cdp_active = bool(res.get("ok"))
                        cdp_reason = str(res.get("diagnostics", {}).get("reason") or "")
                        waiting_for_bar = int(res.get("waiting_for_bar_count") or 0) > 0
                        seq_map = res.get("update_request_seqs") or {}
                        triggered_update = False
                        if isinstance(seq_map, dict):
                            if cdp_active and seq_map:
                                for stale_key in [k for k in self._window_update_seqs if k not in seq_map]:
                                    self._window_update_seqs.pop(stale_key, None)
                            if self._detect_new_update_request(seq_map):
                                triggered_update = True
                                worker = threading.Thread(
                                    target=self._run_ui_triggered_update,
                                    name="agy-ui-update-worker",
                                    daemon=True,
                                )
                                self._update_worker = worker
                                worker.start()
                        self._warn_if_cdp_stays_unreachable(res, time.monotonic())
                        if cdp_active:
                            self._cdp_warning_logged = False
                            self._bar_warning_logged = False
                        elif waiting_for_bar:
                            if not self._bar_warning_logged:
                                log.warning(NO_TARGET_BAR_HINT)
                                self._bar_warning_logged = True
                        elif (
                            cdp_reason == "cdp_disabled_in_antigravity_2_33"
                            and not self._cdp_warning_logged
                        ):
                            log.warning(res["message"])
                            self._cdp_warning_logged = True
                    except Exception as exc:
                        log.debug(f"UI watch loop error: {exc}")

                # While acting as Leader, check desktop notifications (rate-limited);
                # when the UI badge is active (`cdp_active=True`), the local cache is
                # refreshed inside the page, avoiding duplicate cloud RPC calls.
                if config.ENABLE_DESKTOP_NOTIFICATIONS:
                    now = time.monotonic()
                    if (now - self._last_notify_check_ts) >= config.WATCHER_NOTIFY_INTERVAL_SEC:
                        self._last_notify_check_ts = now
                        try:
                            live_quota = fetch_live_quota(force_refresh=(not cdp_active))
                            if live_quota.ok:
                                self._notifier.check_and_notify(live_quota, is_leader=True)
                        except Exception as exc:
                            log.debug(f"Notification check error: {exc}")

                wait_sec = float(config.WATCHER_CHECK_INTERVAL_SEC)
                if update_status.get("state") == "updating" or locals().get("triggered_update"):
                    wait_sec = min(wait_sec, 1.5)
                if (
                    config.UI_Injection_Enabled
                    and not cdp_active
                    and cdp_reason != "cdp_disabled_in_antigravity_2_33"
                    and not waiting_for_bar
                ):
                    wait_sec = min(wait_sec, 2.0)
            else:
                if self._was_leader:
                    log.info("UI Leadership moved to another process; switching to standby mode.")
                    self._was_leader = False
                wait_sec = float(config.WATCHER_CHECK_INTERVAL_SEC)

            self._stop_event.wait(timeout=wait_sec)
