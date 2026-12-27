"""A badge that cannot be injected for a long time must leave one warning in the log."""

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import ui_watcher
from src.detect import cdp


def _res(reason, flag=False, ok=False):
    return {"ok": ok, "message": "hint", "diagnostics": {"reason": reason, "has_remote_debugging_flag": flag}}


class TestCdpUnreachableWarning(unittest.TestCase):
    def _run(self, *steps) -> int:
        watcher = ui_watcher.UIWatcherThread(MagicMock())
        with patch.object(ui_watcher.log, "warning") as warning:
            for res, now in steps:
                watcher._warn_if_cdp_stays_unreachable(res, now)
        return warning.call_count

    def test_warns_once_after_the_threshold(self) -> None:
        res = _res("cdp_unreachable_or_no_pages")
        self.assertEqual(self._run((res, 0.0), (res, 59.0)), 0)
        self.assertEqual(self._run((res, 0.0), (res, 61.0), (res, 200.0)), 1)
        self.assertEqual(self._run((_res("port_file_missing", True), 0.0), (_res("port_file_missing", True), 61.0)), 1)

    def test_closed_window_with_debug_flag_is_not_a_warning(self) -> None:
        res = _res("cdp_unreachable_or_no_pages", flag=True)
        self.assertEqual(self._run((res, 0.0), (res, 600.0)), 0)

    def test_recovery_restarts_the_clock_and_allows_a_new_warning(self) -> None:
        res = _res("cdp_unreachable_or_no_pages")
        good = _res("ok", ok=True)
        self.assertEqual(self._run((res, 0.0), (good, 30.0), (res, 61.0), (res, 90.0)), 0)
        self.assertEqual(self._run((res, 0.0), (res, 61.0), (good, 70.0), (res, 80.0), (res, 141.0)), 2)

    def test_watch_loop_passes_each_injection_result_to_the_warning(self) -> None:
        res = _res("cdp_unreachable_or_no_pages")
        lock = MagicMock()
        lock.try_acquire.return_value = True
        watcher = ui_watcher.UIWatcherThread(lock)

        def inject_once(**_kwargs):
            watcher._stop_event.set()
            return res

        with patch.object(ui_watcher.config, "UI_Injection_Enabled", True), patch.object(
            ui_watcher.config, "ENABLE_DESKTOP_NOTIFICATIONS", False
        ), patch.object(ui_watcher, "check_for_update", return_value={}), patch.object(
            ui_watcher, "maybe_notify_update"
        ), patch.object(ui_watcher, "inject_into_all_windows", inject_once), patch.object(
            watcher, "_warn_if_cdp_stays_unreachable"
        ) as warn:
            watcher.run()
        warn.assert_called_once()
        self.assertIs(warn.call_args.args[0], res)

    def test_stale_port_file_hint_names_the_fix(self) -> None:
        proc = {"running": True, "pid": 1, "has_remote_debugging_flag": False, "explicit_debug_port": None}
        diag = cdp.diagnose_cdp_status(
            proc_info_fn=lambda: proc,
            resolve_port_fn=lambda proc_info=None: (45555, Path("/x/DevToolsActivePort"), True),
            discover_pages_fn=lambda proc_info=None: [],
            fetch_targets_fn=lambda port: [],
        )
        self.assertEqual(diag["reason"], "cdp_unreachable_or_no_pages")
        self.assertIn("--remote-debugging-port", diag["fix_hint"])


if __name__ == "__main__":
    unittest.main()
