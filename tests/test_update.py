from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("AGY_UPDATE_CHECK", "0")  # never hit the network from tests

import config
from src import mcp_stdio, self_update, ui_payload, ui_watcher, update_check

NOTIFY_COPY = 'Live Quota v9.0.0 is available. Ask your AI agent: "update live-quota".'


def _fake_response(payload: bytes) -> MagicMock:
    resp = MagicMock()
    resp.read.return_value = payload
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class _StateDirMixin:
    def setUp(self) -> None:  # noqa: D401
        self._tmp = tempfile.TemporaryDirectory()
        self.state_path = Path(self._tmp.name) / "update.json"
        self._patches = [
            patch.object(config, "UPDATE_STATE_PATH", self.state_path),
            patch.object(config, "UPDATE_CHECK_ENABLED", True),
            patch.object(config, "UPDATE_CHECK_INTERVAL_SEC", 86400),
            patch.object(config, "SERVER_VERSION", "1.7.0"),
            patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", True),
        ]
        for p in self._patches:
            p.start()
        getattr(update_check, "_MEM_STATE", {}).clear()

    def tearDown(self) -> None:
        for p in self._patches:
            p.stop()
        self._tmp.cleanup()


class TestUpdateCheck(_StateDirMixin, unittest.TestCase):
    def test_parse_and_compare_versions(self) -> None:
        self.assertEqual(update_check.parse_version("v1.7.1"), (1, 7, 1))
        self.assertEqual(update_check.parse_version("1.7.0"), (1, 7, 0))
        self.assertIsNone(update_check.parse_version("garbage"))
        self.assertIsNone(update_check.parse_version("v1.8.0-beta"))
        self.assertTrue(update_check.is_newer("v1.7.1", "1.7.0"))
        self.assertTrue(update_check.is_newer("v1.10.0", "1.9.9"))
        self.assertFalse(update_check.is_newer("1.7.0", "1.7.0"))
        self.assertFalse(update_check.is_newer("v1.6.9", "1.7.0"))
        self.assertFalse(update_check.is_newer("v1.8.0-beta", "1.7.0"))

    def test_check_throttles_and_persists(self) -> None:
        payload = json.dumps({"tag_name": "v9.0.0"}).encode()
        with patch("urllib.request.urlopen", return_value=_fake_response(payload)) as op:
            state = update_check.check_for_update(now=1000.0)
            self.assertTrue(state["update_available"])
            self.assertEqual(state["latest_version"], "9.0.0")
            again = update_check.check_for_update(now=2000.0)
            self.assertEqual(op.call_count, 1)
            self.assertTrue(again["update_available"])
            update_check.check_for_update(now=1000.0 + 86400 + 1)
            self.assertEqual(op.call_count, 2)
            req = op.call_args_list[0].args[0]
            self.assertEqual(req.full_url, config.RELEASES_API_URL)
            self.assertEqual(req.get_header("User-agent"), "antigravity-desktop-live-quota-mcp/1.7.0")
        self.assertTrue(self.state_path.exists())
        self.assertEqual(update_check.get_update_state()["latest_version"], "9.0.0")

    def test_check_failure_is_silent(self) -> None:
        bad = [
            urllib.error.URLError("offline"),
            _fake_response(b"not json"),
            _fake_response(b"{}"),
            _fake_response(json.dumps({"tag_name": "v1.8.0-beta"}).encode()),
        ]
        for i, side in enumerate(bad):
            kwargs = {"side_effect": side} if isinstance(side, Exception) else {"return_value": side}
            with patch("urllib.request.urlopen", **kwargs):
                state = update_check.check_for_update(now=1000.0 + i, force=True)
            self.assertFalse(state["update_available"])

    def test_failed_check_keeps_known_update(self) -> None:
        payload = json.dumps({"tag_name": "v9.0.0"}).encode()
        with patch("urllib.request.urlopen", return_value=_fake_response(payload)):
            update_check.check_for_update(now=10.0)
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            state = update_check.check_for_update(now=20.0, force=True)
        self.assertTrue(state["update_available"])
        self.assertEqual(state["latest_version"], "9.0.0")

    def test_corrupt_state_file_recovers(self) -> None:
        self.state_path.write_text("{broken", encoding="utf-8")
        self.assertFalse(update_check.get_update_state()["update_available"])
        payload = json.dumps({"tag_name": "v9.0.0"}).encode()
        with patch("urllib.request.urlopen", return_value=_fake_response(payload)):
            state = update_check.check_for_update(now=5.0)
        self.assertTrue(state["update_available"])

    def test_unwritable_state_does_not_crash(self) -> None:
        payload = json.dumps({"tag_name": "v9.0.0"}).encode()
        with patch.object(config, "UPDATE_STATE_PATH", Path(self._tmp.name) / "missing-dir" / "x" / "u.json"), \
                patch("os.replace", side_effect=OSError("read-only")), \
                patch("urllib.request.urlopen", return_value=_fake_response(payload)):
            state = update_check.check_for_update(now=5.0)
        self.assertTrue(state["update_available"])

    def test_unwritable_state_throttles_and_notifies_once_in_memory(self) -> None:
        payload = json.dumps({"tag_name": "v9.0.0"}).encode()
        with patch("os.replace", side_effect=OSError("locked")), \
                patch("urllib.request.urlopen", return_value=_fake_response(payload)) as op, \
                patch.object(update_check, "send_desktop_notification", return_value=True) as send:
            s1 = update_check.check_for_update(now=100.0)
            update_check.maybe_notify_update(s1)
            s2 = update_check.check_for_update(now=120.0)
            update_check.maybe_notify_update(s2)
        self.assertEqual(op.call_count, 1)
        self.assertEqual(send.call_count, 1)

    def test_disabled_makes_no_request(self) -> None:
        with patch.object(config, "UPDATE_CHECK_ENABLED", False), \
                patch("urllib.request.urlopen") as op:
            state = update_check.check_for_update(now=5.0, force=True)
        op.assert_not_called()
        self.assertFalse(state["update_available"])

    def test_notify_once_per_version(self) -> None:
        with patch.object(update_check, "send_desktop_notification", return_value=True) as send:
            state = {"latest_version": "9.0.0", "update_available": True}
            self.assertTrue(update_check.maybe_notify_update(state))
            self.assertFalse(update_check.maybe_notify_update(state))
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.args[1], NOTIFY_COPY)
            self.assertTrue(update_check.maybe_notify_update({"latest_version": "9.1.0", "update_available": True}))
            self.assertEqual(send.call_count, 2)
            self.assertFalse(update_check.maybe_notify_update({"latest_version": None, "update_available": False}))
            with patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", False):
                self.assertFalse(update_check.maybe_notify_update({"latest_version": "9.2.0", "update_available": True}))
            self.assertEqual(send.call_count, 2)

    def test_update_notice_text(self) -> None:
        self.assertEqual(
            update_check.update_notice_text({"latest_version": "9.0.0", "update_available": True}),
            'Update available: v9.0.0 (ask your agent: "update live-quota")',
        )
        self.assertEqual(update_check.update_notice_text({"latest_version": None, "update_available": False}), "")


class TestUpdateSurfacing(_StateDirMixin, unittest.TestCase):
    def test_check_js_sets_update_notice_global(self) -> None:
        notice = 'Update available: v9.0.0 (ask your agent: "update live-quota")'
        js = ui_payload.build_check_badge_js(notice)
        self.assertIn("window.__AGY_UPDATE_NOTICE__ = " + json.dumps(notice), js)
        self.assertIn("window.__AGY_QUOTA_STATE__", js)
        self.assertIn('window.__AGY_UPDATE_NOTICE__ = ""', ui_payload.build_check_badge_js())

    def test_injection_js_reads_update_notice(self) -> None:
        js = ui_payload.build_injection_js()
        self.assertIn("window.__AGY_UPDATE_NOTICE__", js)
        self.assertIn("escapeHtml(window.__AGY_UPDATE_NOTICE__)", js)

    def _run_one_loop(self, is_leader: bool, inject_result: dict | None = None) -> tuple[MagicMock, MagicMock]:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = is_leader
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)

        def stop_on_wait(timeout: float = 0.0) -> bool:
            watcher._stop_event.set()
            return True

        state = {"latest_version": "9.0.0", "update_available": True, "last_check_ts": 1.0}
        with patch.object(config, "UI_Injection_Enabled", True), \
                patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", False), \
                patch.object(ui_watcher, "inject_into_all_windows", return_value=inject_result or {"ok": True}) as inject, \
                patch.object(ui_watcher, "check_for_update", return_value=state) as check, \
                patch.object(watcher._stop_event, "wait", side_effect=stop_on_wait):
            watcher.run()
        return inject, check

    def test_watcher_runs_update_check_as_leader(self) -> None:
        inject, check = self._run_one_loop(is_leader=True)
        check.assert_called_once_with()
        self.assertEqual(
            inject.call_args.kwargs.get("update_notice"),
            'Update available: v9.0.0 (ask your agent: "update live-quota")',
        )
        self.assertEqual(
            inject.call_args.kwargs.get("update_info"),
            {"available": True, "version": "9.0.0"},
        )

    def test_watcher_standby_skips_update_check(self) -> None:
        inject, check = self._run_one_loop(is_leader=False)
        check.assert_not_called()
        inject.assert_not_called()

    def test_watcher_triggers_shared_update_core_on_ui_signal_and_baselines_failover(self) -> None:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = True
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)

        # First sight (e.g. after watcher restart/failover) with pre-existing seq=2 must NOT trigger
        self.assertFalse(watcher._detect_new_update_request({"win-a": 2, "win-b": 0}))
        # Window B clicking (0 -> 1) MUST trigger even though Window A is at 2
        self.assertTrue(watcher._detect_new_update_request({"win-a": 2, "win-b": 1}))
        # Repeating same seqs must NOT re-trigger
        self.assertFalse(watcher._detect_new_update_request({"win-a": 2, "win-b": 1}))

    def _capture_wait_timeout(self, inject_result: dict) -> float:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = True
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)
        waits: list[float] = []

        def stop_on_wait(timeout: float = 0.0) -> bool:
            waits.append(timeout)
            watcher._stop_event.set()
            return True

        state = {"latest_version": None, "update_available": False, "last_check_ts": 1.0}
        with patch.object(config, "UI_Injection_Enabled", True), \
                patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", False), \
                patch.object(config, "WATCHER_CHECK_INTERVAL_SEC", 5), \
                patch.object(ui_watcher, "inject_into_all_windows", return_value=inject_result), \
                patch.object(ui_watcher, "check_for_update", return_value=state), \
                patch.object(watcher._stop_event, "wait", side_effect=stop_on_wait):
            watcher.run()
        return waits[0]

    def test_watcher_fast_retries_when_cdp_not_ready_yet(self) -> None:
        timeout = self._capture_wait_timeout({"ok": False, "diagnostics": {"reason": "no_targets"}})
        self.assertEqual(timeout, 2.0)

    def test_watcher_uses_normal_interval_when_cdp_active_or_disabled(self) -> None:
        self.assertEqual(self._capture_wait_timeout({"ok": True}), 5.0)
        self.assertEqual(
            self._capture_wait_timeout(
                {"ok": False, "diagnostics": {"reason": "cdp_disabled_in_antigravity_2_33"}}
            ),
            5.0,
        )

    def test_reinject_badge_keeps_update_notice(self) -> None:
        self.state_path.write_text(json.dumps({"latest_version": "9.0.0", "last_check_ts": 5.0}), encoding="utf-8")
        with patch.object(mcp_stdio, "inject_into_all_windows", return_value={"ok": True}) as inject:
            mcp_stdio._handle_tool_call("reinject_badge", {}, MagicMock())
        self.assertEqual(
            inject.call_args.kwargs.get("update_notice"),
            'Update available: v9.0.0 (ask your agent: "update live-quota")',
        )

    def test_instance_status_reports_update_fields(self) -> None:
        self.state_path.write_text(json.dumps({"latest_version": "9.0.0", "last_check_ts": 5.0}), encoding="utf-8")
        fake_lock = MagicMock()
        fake_lock.is_leader = True
        fake_lock.read_holder_pid.return_value = 1
        with patch.object(mcp_stdio, "diagnose_cdp_status", return_value={}), \
                patch.object(mcp_stdio, "probe_badge_status", return_value=[]):
            is_error, status = mcp_stdio._handle_tool_call("get_instance_status", {}, fake_lock)
        self.assertFalse(is_error)
        self.assertEqual(status["latest_version"], "9.0.0")
        self.assertTrue(status["update_available"])
        self.assertTrue(status["update_check_enabled"])


def _write_version(repo: Path, version: str) -> None:
    (repo / "config.py").write_text(f'SERVER_VERSION: str = "{version}"\n', encoding="utf-8")


def _make_release_zip(dest: Path, version: str, extra_entries: dict[str, str] | None = None) -> None:
    import zipfile
    prefix = f"Mefamex-antigravity-desktop-live-quota-mcp-abc123/"
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr(prefix + "config.py", f'SERVER_VERSION: str = "{version}"\n')
        zf.writestr(prefix + "main.py", "print('ok')\n")
        zf.writestr(prefix + "src/__init__.py", "")
        zf.writestr(prefix + "src/marker.py", f'RELEASE = "{version}"\n')
        for rel, content in (extra_entries or {}).items():
            zf.writestr(rel, content)


class TestSelfUpdate(_StateDirMixin, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        base = Path(self._tmp.name)
        self.install_dir = base / "install"
        self.install_dir.mkdir()
        _write_version(self.install_dir, "1.0.0")
        (self.install_dir / "main.py").write_text("print('old')\n", encoding="utf-8")
        (self.install_dir / "src").mkdir()
        (self.install_dir / "src" / "__init__.py").write_text("", encoding="utf-8")
        self._orig_lock_path = config.UPDATE_LOCK_PATH
        config.UPDATE_LOCK_PATH = base / "update.lock"
        self_update.set_update_operation_status("idle", "", None)

    def tearDown(self) -> None:
        config.UPDATE_LOCK_PATH = self._orig_lock_path
        self_update.set_update_operation_status("idle", "", None)
        super().tearDown()

    def test_refuses_when_git_repo_present_and_advises_git_pull(self) -> None:
        (self.install_dir / ".git").mkdir()
        result = self_update.run_self_update(repo_dir=self.install_dir, auto_reload=False)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "git_repo")
        self.assertIn("git pull", result["message"].lower())
        self.assertEqual(self_update.read_version_from_disk(self.install_dir), "1.0.0")

    def test_release_update_downloads_applies_and_reloads_ui_only(self) -> None:
        zip_path = Path(self._tmp.name) / "v2.0.0.zip"
        _make_release_zip(zip_path, "2.0.0")

        def fake_download(_url: str, dest: Path) -> None:
            shutil.copy2(zip_path, dest)

        with patch.object(
            self_update,
            "_fetch_latest_release_info",
            return_value=("2.0.0", "https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/zipball/v2.0.0"),
        ), patch.object(self_update, "_download_release_archive", side_effect=fake_download), \
                patch.object(self_update, "reload_service_after_update", return_value={"ui_reinjected": True, "daemon_restarted": False}) as reload_mock:
            result = self_update.run_self_update(repo_dir=self.install_dir, auto_reload=True)

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "updated")
        self.assertEqual(result["old_version"], "1.0.0")
        self.assertEqual(result["new_version"], "2.0.0")
        self.assertTrue(result["reloaded"])
        self.assertEqual(self_update.read_version_from_disk(self.install_dir), "2.0.0")
        self.assertIn("2.0.0", (self.install_dir / "src" / "marker.py").read_text(encoding="utf-8"))
        reload_mock.assert_called_once()

    def test_up_to_date_release_does_not_download(self) -> None:
        with patch.object(
            self_update,
            "_fetch_latest_release_info",
            return_value=("1.0.0", "https://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/zipball/v1.0.0"),
        ), patch.object(self_update, "_download_release_archive") as dl:
            result = self_update.run_self_update(repo_dir=self.install_dir, auto_reload=False)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "up_to_date")
        dl.assert_not_called()

    def test_rejects_untrusted_download_host_zip_slip_and_zip_bomb(self) -> None:
        with self.assertRaises(self_update._UpdateError):
            self_update._validate_download_url("http://api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/zipball/v2.0.0")
        with self.assertRaises(self_update._UpdateError):
            self_update._validate_download_url("https://evil.example/payload.zip")
        with self.assertRaises(self_update._UpdateError):
            self_update._validate_download_url("https://github.com/otheruser/otherrepo/archive/v2.0.0.zip")
        with self.assertRaises(self_update._UpdateError):
            self_update._validate_download_url("https://user:pass@api.github.com/repos/Mefamex/antigravity-desktop-live-quota-mcp/zipball/v2.0.0")

        bad_zip = Path(self._tmp.name) / "evil.zip"
        _make_release_zip(bad_zip, "2.0.0", extra_entries={"Mefamex-antigravity-desktop-live-quota-mcp-abc123/sub/../../escape.txt": "pwned"})
        with tempfile.TemporaryDirectory() as staging:
            with self.assertRaises(self_update._UpdateError):
                self_update._safe_extract_release_zip(bad_zip, Path(staging))

        bomb_zip = Path(self._tmp.name) / "bomb.zip"
        _make_release_zip(bomb_zip, "2.0.0", extra_entries={"Mefamex-antigravity-desktop-live-quota-mcp-abc123/big.bin": "A" * 2048})
        with tempfile.TemporaryDirectory() as staging, patch.object(self_update, "_MAX_EXTRACTED_BYTES", 512):
            with self.assertRaises(self_update._UpdateError):
                self_update._safe_extract_release_zip(bomb_zip, Path(staging))

    def test_apply_rolls_back_on_write_error(self) -> None:
        staged = Path(self._tmp.name) / "staged"
        staged.mkdir()
        _write_version(staged, "2.0.0")
        (staged / "main.py").write_text("print('new')\n", encoding="utf-8")
        (staged / "src").mkdir()
        (staged / "src" / "__init__.py").write_text("# new\n", encoding="utf-8")

        orig_atomic = self_update._atomic_copy_file
        call_count = 0

        def fail_second(src: Path, dst: Path) -> None:
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise PermissionError("simulated lock")
            orig_atomic(src, dst)

        with patch.object(self_update, "_atomic_copy_file", side_effect=fail_second):
            with self.assertRaises(self_update._UpdateError):
                self_update._apply_staged_release(self.install_dir, staged)
        # Original version must be restored cleanly
        self.assertEqual(self_update.read_version_from_disk(self.install_dir), "1.0.0")

    def test_update_state_clears_available_flag_when_disk_version_matches_latest(self) -> None:
        self.state_path.write_text(json.dumps({"latest_version": "2.0.0", "last_check_ts": 5.0}), encoding="utf-8")
        _write_version(self.install_dir, "2.0.0")
        with patch.object(config, "SERVER_VERSION", "1.9.2"), patch.object(config, "REPO_ROOT", self.install_dir):
            st = update_check.get_update_state()
        self.assertFalse(st["update_available"])

    def test_concurrent_update_is_locked(self) -> None:
        self_update._UPDATE_THREAD_LOCK.acquire()
        try:
            result = self_update.run_self_update(repo_dir=self.install_dir, auto_reload=False)
        finally:
            self_update._UPDATE_THREAD_LOCK.release()
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "in_progress")

    def test_check_only_changes_nothing(self) -> None:
        with patch.object(self_update, "check_for_update",
                          return_value={"latest_version": "1.1.0", "update_available": True, "last_check_ts": 1.0}):
            result = self_update.run_self_update(repo_dir=self.install_dir, check_only=True)
        self.assertEqual(result["status"], "check_only")
        self.assertEqual(result["new_version"], "1.1.0")
        self.assertEqual(self_update.read_version_from_disk(self.install_dir), "1.0.0")

    def test_refresh_windows_startup_launcher_runs_updated_installer(self) -> None:
        appdata = Path(self._tmp.name) / "AppData"
        startup = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        startup.mkdir(parents=True)
        (startup / "antigravity-live-quota-mcp.vbs").write_text("old", encoding="utf-8")
        (self.install_dir / "scripts").mkdir()
        (self.install_dir / "scripts" / "install-windows-startup.cmd").write_text("@echo off", encoding="utf-8")
        ok = MagicMock(returncode=0, stdout="", stderr="")
        with patch.object(self_update.sys, "platform", "win32"), \
                patch.dict(os.environ, {"APPDATA": str(appdata)}), \
                patch.object(self_update.subprocess, "run", return_value=ok) as run:
            self.assertTrue(self_update._refresh_windows_startup_launcher(self.install_dir))
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["cmd", "/c", str(self.install_dir / "scripts" / "install-windows-startup.cmd")])
        self.assertIs(kwargs.get("stdin"), subprocess.DEVNULL)
        with patch.object(self_update.sys, "platform", "linux"), \
                patch.object(self_update.subprocess, "run") as run2:
            self.assertFalse(self_update._refresh_windows_startup_launcher(self.install_dir))
        run2.assert_not_called()

    def test_mcp_update_server_schema_and_dispatch(self) -> None:
        tool = next(t for t in mcp_stdio.TOOLS_SCHEMA if t["name"] == "update_server")
        self.assertIn("agy-live-quota'yı güncelle", tool["description"])
        self.assertIn("Only call when the user explicitly asks", tool["description"])
        self.assertEqual(tool["inputSchema"]["properties"]["check_only"]["default"], False)
        self.assertFalse(tool["annotations"]["readOnlyHint"])
        fake_lock = MagicMock()
        with patch.object(mcp_stdio, "run_self_update",
                          return_value={"ok": True, "status": "up_to_date", "message": "m"}) as run:
            is_error, result = mcp_stdio._handle_tool_call("update_server", {"check_only": True}, fake_lock)
        run.assert_called_once_with(check_only=True, lock=fake_lock, watch_only=False, auto_reload=True)
        self.assertFalse(is_error)
        with self.assertRaises(mcp_stdio.ToolInputError):
            mcp_stdio._handle_tool_call("update_server", {"check_only": "yes"}, MagicMock())


if __name__ == "__main__":
    unittest.main()
