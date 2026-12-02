"""
Desktop Notification Manager (src/notifier.py)

Manages cross-platform desktop notifications with zero external Python
dependencies:
- Linux: `notify-send` (libnotify)
- Windows: Native WinRT Toast via `powershell.exe` (with `NotifyIcon` balloon
  fallback, `CREATE_NO_WINDOW`, and environment-variable payload passing to
  avoid shell/XML injection).

Features:
1. Critical Threshold Alert: Sends an alert when quota drops below the configured threshold (15%).
2. Quota Refresh Notification: Notifies when the 5-hour or weekly counter resets and quota is restored.
3. Cooldown & Anti-Spam: Avoids repeatedly disturbing the user with identical alerts (30-min cooldown).
4. Single-Leader Guard: Only the `LEADER` process sends notifications.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import time
from typing import Any

import config
from src.logger import get_logger
from src.models import QuotaReport

log = get_logger("notifier")

_WIN_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_WINDOWS_TOAST_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$title = $env:AGY_NOTIFY_TITLE
$msg = $env:AGY_NOTIFY_MESSAGE
$urgency = $env:AGY_NOTIFY_URGENCY
$timeoutMs = 5000
[void][int]::TryParse($env:AGY_NOTIFY_TIMEOUT_MS, [ref]$timeoutMs)
if ($timeoutMs -lt 1000) { $timeoutMs = 5000 }
try {
  [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
  [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
  $escTitle = [System.Security.SecurityElement]::Escape($title)
  $escMsg = [System.Security.SecurityElement]::Escape($msg)
  $scenarioAttr = if ($urgency -eq 'critical') { ' scenario="reminder"' } else { '' }
  $xmlStr = "<toast$scenarioAttr><visual><binding template=`"ToastText02`"><text id=`"1`">$escTitle</text><text id=`"2`">$escMsg</text></binding></visual></toast>"
  $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
  $xml.LoadXml($xmlStr)
  $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
  $appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show($toast)
} catch {
  Add-Type -AssemblyName System.Windows.Forms
  Add-Type -AssemblyName System.Drawing
  $ni = New-Object System.Windows.Forms.NotifyIcon
  $ni.Icon = [System.Drawing.SystemIcons]::Information
  $ni.Visible = $true
  $tipIcon = if ($urgency -eq 'critical') { [System.Windows.Forms.ToolTipIcon]::Warning } else { [System.Windows.Forms.ToolTipIcon]::Info }
  $ni.ShowBalloonTip($timeoutMs, $title, $msg, $tipIcon)
  Start-Sleep -Milliseconds 600
  $ni.Dispose()
}
""".strip()


def _resolve_windows_powershell() -> str | None:
    """Prefers Windows PowerShell 5.1 (`powershell.exe`) for built-in WinRT Toast support."""
    return shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")


def is_notify_send_available() -> bool:
    """Checks whether the `notify-send` binary is available on the system."""
    return shutil.which("notify-send") is not None


def is_notification_backend_available() -> bool:
    """Checks whether a desktop notification backend is available on the current OS."""
    if sys.platform == "win32":
        return _resolve_windows_powershell() is not None
    return is_notify_send_available()


def _send_windows_notification(
    title: str,
    message: str,
    urgency: str = "normal",
    timeout_ms: int = 5000,
) -> bool:
    ps_bin = _resolve_windows_powershell()
    if not ps_bin:
        log.debug("PowerShell not found; skipping Windows desktop notification.")
        return False

    env = os.environ.copy()
    env["AGY_NOTIFY_TITLE"] = str(title)
    env["AGY_NOTIFY_MESSAGE"] = str(message)
    env["AGY_NOTIFY_URGENCY"] = str(urgency)
    env["AGY_NOTIFY_TIMEOUT_MS"] = str(int(timeout_ms))

    # `-EncodedCommand` (Base64 UTF-16LE) avoids Windows command-line quoting pitfalls
    # with the embedded double quotes / newlines of the script.
    encoded_script = base64.b64encode(_WINDOWS_TOAST_PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    cmd = [
        ps_bin,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded_script,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=10,
            env=env,
            creationflags=_WIN_CREATE_NO_WINDOW,
        )
        if res.returncode == 0:
            log.info(f"Windows desktop notification sent -> {title}")
            return True
        log.warning(f"Windows notification PowerShell error: {res.stderr.strip()}")
        return False
    except Exception as exc:
        log.warning(f"Failed to send Windows desktop notification: {exc}")
        return False


def send_desktop_notification(
    title: str,
    message: str,
    urgency: str = "normal",
    icon: str = "dialog-warning",
    timeout_ms: int = 5000,
) -> bool:
    """
    Sends a local desktop notification via the OS-native backend
    (`notify-send` on Linux, WinRT Toast / NotifyIcon via PowerShell on Windows).

    :param title: Notification title.
    :param message: Notification body text.
    :param urgency: 'low', 'normal', or 'critical'.
    :param icon: Notification icon name or path (Linux).
    :param timeout_ms: Display duration on screen (ms).
    :return: True if the notification was triggered successfully, False otherwise.
    """
    if sys.platform == "win32":
        return _send_windows_notification(
            title=title,
            message=message,
            urgency=urgency,
            timeout_ms=timeout_ms,
        )

    if not is_notify_send_available():
        log.debug("`notify-send` not found; skipping notification.")
        return False

    cmd = [
        "notify-send",
        "-a",
        config.NOTIFICATION_APP_NAME,
        "-u",
        urgency,
        "-i",
        icon,
        "-t",
        str(timeout_ms),
        title,
        message,
    ]

    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=3)
        if res.returncode == 0:
            log.info(f"Desktop notification sent -> {title}")
            return True
        else:
            log.warning(f"notify-send returned an error: {res.stderr.strip()}")
            return False
    except Exception as exc:
        log.warning(f"Failed to send desktop notification: {exc}")
        return False


class QuotaNotifier:
    """
    State tracker that monitors quota status and emits controlled desktop
    notifications on critical drops and quota refreshes.
    """

    def __init__(self) -> None:
        self.last_alert_times: dict[str, float] = {}
        self.last_known_pcts: dict[str, int] = {}
        self.exhausted_notified: set[str] = set()

    def check_and_notify(self, report: QuotaReport, is_leader: bool = True) -> list[str]:
        """
        Analyzes the incoming quota report and sends desktop notifications if needed.
        Triggers only when `is_leader=True` and `ENABLE_DESKTOP_NOTIFICATIONS=True`.
        """
        if not is_leader or not config.ENABLE_DESKTOP_NOTIFICATIONS:
            return []

        if not report.ok or not report.groups:
            return []

        sent_alerts: list[str] = []
        now = time.time()
        cooldown_sec = config.NOTIFICATION_COOLDOWN_MINUTES * 60.0
        threshold_pct = config.NOTIFICATION_CRITICAL_THRESHOLD_PCT

        for group in report.groups:
            g_name = group.display_name or "Model"
            weekly_exhausted = any(
                b.window == "weekly" and b.remaining_percent == 0 for b in group.buckets
            )
            for bucket in group.buckets:
                b_id = bucket.bucket_id or f"{g_name}_{bucket.window}"
                pct = bucket.remaining_percent

                prev_pct = self.last_known_pcts.get(b_id)
                self.last_known_pcts[b_id] = pct

                if pct > 0:
                    self.exhausted_notified.discard(b_id)

                # 1. Quota Refresh Check (Reset Notification)
                if config.ENABLE_RESET_NOTIFICATION and prev_pct is not None:
                    # Quota was <= 50% in the previous check and is now >= 90% (refreshed)
                    if prev_pct <= 50 and pct >= 90:
                        title = f"🔄 AI Quota Refreshed: {g_name} ({bucket.window})"
                        msg = f"Quota refreshed ({pct}%)! Full capacity restored."
                        if send_desktop_notification(title, msg, urgency="normal", icon="emblem-default"):
                            sent_alerts.append(title)
                        # Reset alert cooldown so future drops can still trigger an alert
                        self.last_alert_times.pop(b_id, None)
                        continue

                # 2. Exhausted Quota (0%) — emit once and mute until quota recovers (> 0%)
                if pct == 0:
                    if weekly_exhausted and bucket.window != "weekly":
                        continue
                    if b_id not in self.exhausted_notified:
                        title = f"🛑 AI Quota Exhausted: {g_name} ({bucket.window})"
                        msg = (
                            f"Remaining Quota: 0%\n"
                            f"{bucket.description or 'Quota exhausted; waiting for reset.'}"
                        )
                        if send_desktop_notification(title, msg, urgency="normal", icon="dialog-information"):
                            sent_alerts.append(title)
                            self.exhausted_notified.add(b_id)
                            self.last_alert_times[b_id] = now
                    continue

                # 3. Critical Quota Drop Alert (1% .. threshold_pct, rate-limited by cooldown)
                if pct <= threshold_pct:
                    last_alert = self.last_alert_times.get(b_id, 0.0)
                    if (now - last_alert) >= cooldown_sec:
                        title = f"⚠️ Critical AI Quota Alert: {g_name} ({bucket.window})"
                        msg = (
                            f"Remaining Quota: {pct}%\n"
                            f"{bucket.description or 'Your quota is running low!'}\n"
                            f"Consider switching models or waiting for the quota reset."
                        )
                        if send_desktop_notification(title, msg, urgency="critical", icon="dialog-warning"):
                            sent_alerts.append(title)
                            self.last_alert_times[b_id] = now

        return sent_alerts
