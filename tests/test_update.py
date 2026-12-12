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

    def _run_one_loop(self, is_leader: bool) -> tuple[MagicMock, MagicMock, MagicMock]:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = is_leader
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)

        def stop_on_wait(timeout: float = 0.0) -> bool:
            watcher._stop_event.set()
            return True

        state = {"latest_version": "9.0.0", "update_available": True, "last_check_ts": 1.0}
        with patch.object(config, "UI_Injection_Enabled", True), \
                patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", False), \
                patch.object(ui_watcher, "inject_into_all_windows", return_value={"ok": True}) as inject, \
                patch.object(ui_watcher, "check_for_update", return_value=state) as check, \
                patch.object(ui_watcher, "maybe_notify_update", return_value=False) as notify, \
                patch.object(watcher._stop_event, "wait", side_effect=stop_on_wait):
            watcher.run()
        return inject, check, notify

    def test_watcher_runs_update_check_as_leader(self) -> None:
        inject, check, notify = self._run_one_loop(is_leader=True)
        check.assert_called_once_with()
        notify.assert_called_once()
        self.assertEqual(
            inject.call_args.kwargs.get("update_notice"),
            'Update available: v9.0.0 (ask your agent: "update live-quota")',
        )

    def test_watcher_standby_skips_update_check(self) -> None:
        inject, check, notify = self._run_one_loop(is_leader=False)
        check.assert_not_called()
        notify.assert_not_called()
        inject.assert_not_called()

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
                patch.object(ui_watcher, "maybe_notify_update", return_value=False), \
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


def _git(cwd: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


def _write_version(repo: Path, version: str) -> None:
    (repo / "config.py").write_text(f'SERVER_VERSION: str = "{version}"\n', encoding="utf-8")


@unittest.skipIf(shutil.which("git") is None, "git not installed")
class TestSelfUpdate(_StateDirMixin, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        base = Path(self._tmp.name)
        self.origin = base / "origin.git"
        seed = base / "seed"
        self.clone = base / "clone"
        _git(base, "init", "-q", "--bare", "-b", "main", str(self.origin))
        seed.mkdir()
        _git(seed, "init", "-q", "-b", "main")
        _write_version(seed, "1.0.0")
        _git(seed, "add", "config.py")
        _git(seed, "commit", "-q", "-m", "v1.0.0")
        _git(seed, "remote", "add", "origin", str(self.origin))
        _git(seed, "push", "-q", "origin", "main")
        _git(base, "clone", "-q", str(self.origin), str(self.clone))
        self.seed = seed

    def _publish(self, version: str) -> None:
        _write_version(self.seed, version)
        _git(self.seed, "commit", "-q", "-am", f"v{version}")
        _git(self.seed, "push", "-q", "origin", "main")

    def test_refuses_without_git_dir(self) -> None:
        plain = Path(self._tmp.name) / "zip-download"
        plain.mkdir()
        _write_version(plain, "1.0.0")
        result = self_update.run_self_update(repo_dir=plain)
        self.assertEqual(result["status"], "refused")
        self.assertFalse(result["ok"])
        self.assertIn("git", result["message"].lower())

    def test_refuses_with_tracked_local_changes(self) -> None:
        self._publish("1.1.0")
        _write_version(self.clone, "1.0.0-local")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertEqual(result["status"], "refused")
        self.assertIn("config.py", result["message"])
        self.assertIn("1.0.0-local", (self.clone / "config.py").read_text(encoding="utf-8"))

    def test_refuses_on_non_main_branch(self) -> None:
        _git(self.clone, "checkout", "-q", "-b", "feature")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertEqual(result["status"], "refused")
        self.assertIn("main", result["message"])

    def test_fast_forward_update_reports_versions(self) -> None:
        self._publish("1.1.0")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "updated")
        self.assertEqual(result["old_version"], "1.0.0")
        self.assertEqual(result["new_version"], "1.1.0")
        self.assertIn("v1.1.0", result["commits"])
        self.assertIn("restart Antigravity Desktop", result["message"])

    def test_up_to_date(self) -> None:
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "up_to_date")

    def test_diverged_history_returns_error(self) -> None:
        self._publish("1.1.0")
        (self.clone / "local.txt").write_text("x", encoding="utf-8")
        _git(self.clone, "add", "local.txt")
        _git(self.clone, "commit", "-q", "-m", "local work")
        head_before = _git(self.clone, "rev-parse", "HEAD")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "diverged")
        self.assertIn("git reset --hard origin/main", result["message"])
        self.assertEqual(_git(self.clone, "rev-parse", "HEAD"), head_before)

    def test_unreachable_origin_is_not_reported_as_diverged(self) -> None:
        _git(self.clone, "remote", "set-url", "origin", str(self.origin) + "-missing")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertEqual(result["status"], "error")
        self.assertNotIn("reset --hard", result["message"])

    def test_unreachable_origin_with_stale_fetch_head_is_not_reported_as_diverged(self) -> None:
        # Populate FETCH_HEAD first, then add a local commit so FETCH_HEAD..HEAD > 0,
        # then break origin: an offline fetch failure must report "error", not "diverged".
        _git(self.clone, "fetch", "origin", "main")
        (self.clone / "local.txt").write_text("ahead of stale FETCH_HEAD\n", encoding="utf-8")
        _git(self.clone, "add", "local.txt")
        _git(self.clone, "commit", "-q", "-m", "local ahead")
        _git(self.clone, "remote", "set-url", "origin", str(self.origin) + "-missing")
        result = self_update.run_self_update(repo_dir=self.clone)
        self.assertEqual(result["status"], "error")
        self.assertNotIn("reset --hard", result["message"])

    def test_check_only_changes_nothing(self) -> None:
        self._publish("1.1.0")
        head_before = _git(self.clone, "rev-parse", "HEAD")
        with patch.object(self_update, "check_for_update",
                          return_value={"latest_version": "1.1.0", "update_available": True, "last_check_ts": 1.0}):
            result = self_update.run_self_update(repo_dir=self.clone, check_only=True)
        self.assertEqual(result["status"], "check_only")
        self.assertEqual(result["new_version"], "1.1.0")
        self.assertEqual(_git(self.clone, "rev-parse", "HEAD"), head_before)

    def test_refresh_windows_startup_launcher_runs_updated_installer(self) -> None:
        appdata = Path(self._tmp.name) / "AppData"
        startup = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        startup.mkdir(parents=True)
        (startup / "antigravity-live-quota-mcp.vbs").write_text("old", encoding="utf-8")
        (self.clone / "scripts").mkdir()
        (self.clone / "scripts" / "install-windows-startup.cmd").write_text("@echo off", encoding="utf-8")
        ok = MagicMock(returncode=0, stdout="", stderr="")
        with patch.object(self_update.sys, "platform", "win32"), \
                patch.dict(os.environ, {"APPDATA": str(appdata)}), \
                patch.object(self_update.subprocess, "run", return_value=ok) as run:
            self.assertTrue(self_update._refresh_windows_startup_launcher(self.clone))
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["cmd", "/c", str(self.clone / "scripts" / "install-windows-startup.cmd")])
        self.assertIs(kwargs.get("stdin"), subprocess.DEVNULL)
        with patch.object(self_update.sys, "platform", "linux"), \
                patch.object(self_update.subprocess, "run") as run2:
            self.assertFalse(self_update._refresh_windows_startup_launcher(self.clone))
        run2.assert_not_called()

    def test_git_never_reads_mcp_stdin_or_prompts(self) -> None:
        ok = MagicMock(returncode=0, stdout="main\n", stderr="")
        with patch.object(self_update.subprocess, "run", return_value=ok) as run, \
                patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GIT_SSH_COMMAND", None)
            self_update._git(self.clone, "rev-parse", "--abbrev-ref", "HEAD")
        kwargs = run.call_args.kwargs
        self.assertIs(kwargs.get("stdin"), subprocess.DEVNULL)
        self.assertEqual(kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertIn("BatchMode=yes", kwargs["env"]["GIT_SSH_COMMAND"])
        self.assertEqual(kwargs["env"]["GCM_INTERACTIVE"], "never")

    def test_mcp_update_server_schema_and_dispatch(self) -> None:
        tool = next(t for t in mcp_stdio.TOOLS_SCHEMA if t["name"] == "update_server")
        self.assertIn("live-quota güncelle", tool["description"])
        self.assertIn("Only call when the user explicitly asks", tool["description"])
        self.assertEqual(tool["inputSchema"]["properties"]["check_only"]["default"], False)
        self.assertFalse(tool["annotations"]["readOnlyHint"])
        with patch.object(mcp_stdio, "run_self_update",
                          return_value={"ok": True, "status": "up_to_date", "message": "m"}) as run:
            is_error, result = mcp_stdio._handle_tool_call("update_server", {"check_only": True}, MagicMock())
        run.assert_called_once_with(check_only=True)
        self.assertFalse(is_error)
        with self.assertRaises(mcp_stdio.ToolInputError):
            mcp_stdio._handle_tool_call("update_server", {"check_only": "yes"}, MagicMock())


if __name__ == "__main__":
    unittest.main()
