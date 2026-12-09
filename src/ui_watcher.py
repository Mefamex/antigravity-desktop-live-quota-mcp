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
from src.ui_payload import (
    BADGE_CHECK_ACTIVE,
    BADGE_CHECK_WAITING_BAR,
    INJECT_NO_TARGET_BAR,
    INJECT_OK,
    build_check_badge_js,
    build_dom_probe_js,
    build_dom_report_js,
    build_injection_js,
)
from src.update_check import check_for_update, maybe_notify_update, update_notice_text

log = get_logger("watcher")

NO_TARGET_BAR_HINT = (
    "Antigravity title bar not found in the DOM; the badge is waiting for it to mount. "
    "The Antigravity UI may have changed: set AGY_TARGET_BAR_SELECTOR or report it at "
    "https://github.com/Mefamex/antigravity-desktop-live-quota-mcp/issues"
)


def inject_into_all_windows(force: bool = False, update_notice: str = "") -> dict[str, Any]:
    """
    Scans all open Antigravity Desktop windows and injects the badge.
    When `force=False`, only injects into windows where the badge is missing.
    `update_notice` is published to each window for the badge tooltip.
    """
    pages = discover_cdp_page_targets()
    if not pages:
        diag = diagnose_cdp_status()
        msg = diag.get("fix_hint") or "No open Antigravity Desktop window (CDP target) found."
        return {
            "ok": False,
            "injected_count": 0,
            "already_active_count": 0,
            "waiting_for_bar_count": 0,
            "message": msg,
            "diagnostics": diag,
        }

    check_js = build_check_badge_js(update_notice)
    inject_js = build_injection_js()

    injected = 0
    already_active = 0
    waiting_for_bar = 0
    errors: list[str] = []

    for page in pages:
        ws_url = str(page.get("webSocketDebuggerUrl", ""))
        title = str(page.get("title", "Antigravity"))
        try:
            if not force:
                chk = cdp_evaluate(ws_url, check_js)
                chk_val = chk.get("result", {}).get("result", {}).get("value")
                if chk_val == BADGE_CHECK_ACTIVE:
                    already_active += 1
                    continue
                if chk_val == BADGE_CHECK_WAITING_BAR:
                    # Payload is running and its MutationObserver will attach the badge
                    # once a title bar mounts; re-injecting would only restart its timers.
                    waiting_for_bar += 1
                    continue

            if force:
                cdp_evaluate(ws_url, check_js)  # publish the update notice before rendering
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
        self._last_notify_check_ts = 0.0
        self._notifier = QuotaNotifier()

    def stop(self) -> None:
        """Stops the watcher loop and releases the lock."""
        self._stop_event.set()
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
                try:
                    update_state = check_for_update()
                    maybe_notify_update(update_state)
                    update_notice = update_notice_text(update_state)
                except Exception as exc:
                    log.debug(f"Update check error: {exc}")
                if config.UI_Injection_Enabled:
                    try:
                        res = inject_into_all_windows(force=False, update_notice=update_notice)
                        cdp_active = bool(res.get("ok"))
                        cdp_reason = str(res.get("diagnostics", {}).get("reason") or "")
                        waiting_for_bar = int(res.get("waiting_for_bar_count") or 0) > 0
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
