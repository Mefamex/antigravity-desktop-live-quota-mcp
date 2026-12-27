from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("AGY_UPDATE_CHECK", "0")  # never hit the network from tests

import config
from src import (
    cdp_client,
    discovery,
    lock,
    mcp_stdio,
    models,
    notifier,
    quota_client,
    scratch_cleaner,
    ui_payload,
    ui_watcher,
    windows_setup,
)


class TestWindowsConfig(unittest.TestCase):
    def test_win32_user_data_dir_prefers_existing_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            roaming = Path(tmp)
            lower_dir = roaming / "antigravity"
            lower_dir.mkdir()
            with patch.object(config.sys, "platform", "win32"), patch.dict(
                config.os.environ, {"APPDATA": str(roaming)}, clear=False
            ):
                resolved = config._default_antigravity_user_data_dir()
            if (roaming / "Antigravity").exists():
                self.assertEqual(resolved, roaming / "Antigravity")
            else:
                self.assertEqual(resolved, lower_dir)

    def test_win32_user_data_dir_defaults_capitalized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(config.sys, "platform", "win32"), patch.dict(
                config.os.environ, {"APPDATA": tmp}, clear=False
            ):
                resolved = config._default_antigravity_user_data_dir()
                self.assertEqual(resolved, Path(tmp) / "Antigravity")


class TestLeaderLockWindowsFallback(unittest.TestCase):
    def test_msvcrt_acquire_and_release_seeks_to_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "test.lock"
            fake_msvcrt = SimpleNamespace(
                LK_NBLCK=1,
                LK_UNLCK=0,
                locking=MagicMock(),
            )
            with patch.object(lock, "fcntl", None), patch.object(lock, "msvcrt", fake_msvcrt):
                mgr = lock.LeaderLock(lock_path=lock_path)
                self.assertTrue(mgr.try_acquire())
                self.assertTrue(mgr.is_leader)
                fd = mgr._fp.fileno()
                fake_msvcrt.locking.assert_any_call(fd, 1, 1)
                mgr.release()
                self.assertFalse(mgr.is_leader)
                fake_msvcrt.locking.assert_any_call(fd, 0, 1)

    def test_msvcrt_contention_returns_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "test.lock"
            fake_msvcrt = SimpleNamespace(
                LK_NBLCK=1,
                LK_UNLCK=0,
                locking=MagicMock(side_effect=OSError("locked")),
            )
            with patch.object(lock, "fcntl", None), patch.object(lock, "msvcrt", fake_msvcrt):
                mgr = lock.LeaderLock(lock_path=lock_path)
                self.assertFalse(mgr.try_acquire())
                self.assertFalse(mgr.is_leader)
                mgr.release()

    def test_read_holder_pid_filters_dead_pid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "test.lock"
            lock_path.write_text("99999999\n", encoding="utf-8")
            mgr = lock.LeaderLock(lock_path=lock_path)
            with patch.object(lock.LeaderLock, "_is_pid_alive", return_value=False):
                self.assertIsNone(mgr.read_holder_pid())
            with patch.object(lock.LeaderLock, "_is_pid_alive", return_value=True):
                self.assertEqual(mgr.read_holder_pid(), 99999999)


class TestWindowsAndV234Discovery(unittest.TestCase):
    def test_parse_netstat_listening_ports(self) -> None:
        sample = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    127.0.0.1:50647        0.0.0.0:0              LISTENING       26740
  TCP    [::1]:50650            [::]:0                 DINLEME         26740
  TCP    127.0.0.1:50647        127.0.0.1:59001        ESTABLISHED     26740
"""
        parsed = discovery._parse_netstat_listening_ports(sample)
        self.assertEqual(parsed, {26740: [50647, 50650]})

    def test_discover_win32_legacy_and_v234_cdp_fallback(self) -> None:
        cim_rows = [
            {
                "ProcessId": 1001,
                "CommandLine": "language_server.exe --standalone --subclient_type hub --read_host_bridge_token_from_stdin --host_bridge_url=http://127.0.0.1:51234",
            },
            {
                "ProcessId": 1002,
                "CommandLine": "language_server.exe --csrf_token=deadbeef-1234",
            },
        ]
        netstat_out = (
            "  TCP    127.0.0.1:51234        0.0.0.0:0              LISTENING       1001\n"
            "  TCP    127.0.0.1:52000        0.0.0.0:0              LISTENING       1002\n"
        )
        with patch.object(discovery.sys, "platform", "win32"), patch.object(
            discovery, "_run_win32_powershell_json", return_value=cim_rows
        ), patch.object(
            discovery.subprocess, "check_output", return_value=netstat_out.encode("utf-8")
        ), patch.object(
            discovery, "_extract_tokens_from_cdp", return_value=["cdp-token-999"]
        ):
            eps = discovery.discover_language_servers()

        self.assertEqual(len(eps), 2)
        self.assertEqual(eps[0].pid, 1001)
        self.assertEqual(eps[0].csrf_token, "cdp-token-999")
        self.assertEqual(eps[0].ports, [51234])
        self.assertEqual(eps[1].pid, 1002)
        self.assertEqual(eps[1].csrf_token, "deadbeef-1234")
        self.assertEqual(eps[1].ports, [52000])

    def test_discover_v234_log_fallback_when_cdp_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs_dir = Path(tmp) / "logs" / "20261123T120000"
            logs_dir.mkdir(parents=True)
            (logs_dir / "main.log").write_text(
                "[AuthBootstrap] Loading Hub window URL: https://127.0.0.1:54321/#t=log-token-abc\n",
                encoding="utf-8",
            )
            processes = [
                (
                    777,
                    "/opt/Antigravity/language_server --standalone --subclient_type hub --read_host_bridge_token_from_stdin",
                )
            ]
            with patch.object(
                discovery, "_discover_server_processes_and_ports", return_value=(processes, {})
            ), patch.object(
                discovery, "_extract_tokens_from_cdp", return_value=[]
            ), patch.object(
                config, "ANTIGRAVITY_LOGS_DIR", Path(tmp) / "logs"
            ):
                eps = discovery.discover_language_servers()

        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0].pid, 777)
        self.assertEqual(eps[0].csrf_token, "log-token-abc")
        self.assertEqual(eps[0].ports, [54321])

    def test_win32_desktop_process_info_and_diagnose_hint(self) -> None:
        rows = [
            {
                "ProcessId": 4242,
                "Name": "Antigravity.exe",
                "CommandLine": '"C:\\Program Files\\Antigravity\\Antigravity.exe"',
            }
        ]
        with patch.object(discovery.sys, "platform", "win32"), patch.object(
            discovery, "_run_win32_powershell_json", return_value=rows
        ), patch.object(
            discovery, "_resolve_cdp_port_and_file", return_value=(None, Path("C:/x/DevToolsActivePort"), False)
        ), patch.object(
            discovery, "discover_cdp_page_targets", return_value=[]
        ):
            diag = discovery.diagnose_cdp_status()

        self.assertEqual(diag["reason"], "cdp_disabled_in_antigravity_2_33")
        self.assertEqual(diag["antigravity_pid"], 4242)
        self.assertIn("--enable-cdp-windows", diag["fix_hint"])


class TestWindowsSetup(unittest.TestCase):
    def test_enable_cdp_windows_rejects_non_win32(self) -> None:
        with patch.object(windows_setup.sys, "platform", "linux"):
            res = windows_setup.enable_cdp_windows()
        self.assertFalse(res["ok"])

    def test_enable_cdp_windows_parses_powershell_json(self) -> None:
        payload = json.dumps({"ok": True, "patched": ["Desktop\\Antigravity.lnk"], "already_enabled": [], "errors": []})
        with patch.object(windows_setup.sys, "platform", "win32"), patch.object(
            windows_setup.subprocess, "check_output", return_value=payload.encode("utf-8")
        ):
            res = windows_setup.enable_cdp_windows()
        self.assertTrue(res["ok"])
        self.assertEqual(res["patched"], ["Desktop\\Antigravity.lnk"])


class TestArgonStability(unittest.TestCase):
    def test_quota_client_preserves_argon_group_within_ttl(self) -> None:
        with patch.object(quota_client, "_CACHED_ARGON", None):
            three_groups = {
                "response": {
                    "groups": [
                        {"displayName": "Gemini Models", "buckets": [{"window": "weekly", "remainingFraction": 0.89}]},
                        {"displayName": "Claude and GPT models", "buckets": [{"window": "weekly", "remainingFraction": 0.50}]},
                        {"displayName": "Gemini 4 Argon", "buckets": [{"window": "weekly", "remainingFraction": 0.95}]},
                    ]
                }
            }
            r1 = quota_client._parse_quota_response(three_groups)
            self.assertEqual(r1.argon_weekly_pct, 95)

            two_groups = {
                "response": {
                    "groups": [
                        {"displayName": "Gemini Models", "buckets": [{"window": "weekly", "remainingFraction": 0.99}]},
                        {"displayName": "Claude and GPT models", "buckets": [{"window": "weekly", "remainingFraction": 0.50}]},
                    ]
                }
            }
            r2 = quota_client._parse_quota_response(two_groups)
            self.assertEqual(r2.argon_weekly_pct, 95)
            self.assertTrue(any("Argon" in g.display_name for g in r2.groups))

            merged_groups = {
                "response": {
                    "groups": [
                        {
                            "displayName": "Gemini Models",
                            "description": "Models within this group: Gemini 4 Neon, Gemini 4 Argon",
                            "buckets": [{"window": "weekly", "remainingFraction": 0.44}],
                        },
                        {"displayName": "Claude and GPT models", "buckets": [{"window": "weekly", "remainingFraction": 1.0}]},
                    ]
                }
            }
            r3 = quota_client._parse_quota_response(merged_groups)
            self.assertIsNone(r3.argon_weekly_pct)
            self.assertNotIn("Argon", r3.format_compact())

    def test_ui_payload_renders_with_argon_ttl_merge(self) -> None:
        js = ui_payload.build_injection_js()
        self.assertIn("lastArgonGroup", js)
        self.assertIn("ARGON_TTL_MS", js)
        self.assertIn("argonMergedIntoGemini", js)


class TestWindowsNotifications(unittest.TestCase):
    def test_win32_notification_backend_availability(self) -> None:
        with patch.object(notifier.sys, "platform", "win32"):
            with patch.object(notifier, "_resolve_windows_powershell", return_value="C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"):
                self.assertTrue(notifier.is_notification_backend_available())
            with patch.object(notifier, "_resolve_windows_powershell", return_value=None):
                self.assertFalse(notifier.is_notification_backend_available())

    def test_win32_send_desktop_notification_uses_powershell_env_and_no_window(self) -> None:
        fake_res = SimpleNamespace(returncode=0, stderr="")
        special_title = '⚠️ Quota <10%> & "$(calc)"'
        special_msg = "Line 1\nLine 2 'quoted'"
        with patch.object(notifier.sys, "platform", "win32"), patch.object(
            notifier, "_resolve_windows_powershell", return_value="powershell.exe"
        ), patch.object(notifier.subprocess, "run", return_value=fake_res) as run_mock:
            ok = notifier.send_desktop_notification(
                title=special_title,
                message=special_msg,
                urgency="critical",
                timeout_ms=7000,
            )
            self.assertTrue(ok)
            run_mock.assert_called_once()
            args, kwargs = run_mock.call_args
            cmd = args[0]
            self.assertEqual(cmd[0], "powershell.exe")
            self.assertEqual(kwargs["creationflags"], notifier._WIN_CREATE_NO_WINDOW)
            self.assertEqual(kwargs["env"]["AGY_NOTIFY_TITLE"], special_title)
            self.assertEqual(kwargs["env"]["AGY_NOTIFY_MESSAGE"], special_msg)
            self.assertEqual(kwargs["env"]["AGY_NOTIFY_URGENCY"], "critical")
            self.assertEqual(kwargs["env"]["AGY_NOTIFY_TIMEOUT_MS"], "7000")
            # Ensure untrusted title/message are never interpolated into the PS command string
            self.assertNotIn("$(calc)", cmd[-1])
            self.assertNotIn("Line 2", cmd[-1])
            # Script is passed as Base64 UTF-16LE via -EncodedCommand (no quoting pitfalls)
            self.assertEqual(cmd[-2], "-EncodedCommand")
            decoded = base64.b64decode(cmd[-1]).decode("utf-16-le")
            self.assertEqual(decoded, notifier._WINDOWS_TOAST_PS_SCRIPT)
            self.assertNotIn(special_title, decoded)

    def test_win32_send_desktop_notification_returns_false_on_error(self) -> None:
        fake_res = SimpleNamespace(returncode=1, stderr="toast failed")
        with patch.object(notifier.sys, "platform", "win32"), patch.object(
            notifier, "_resolve_windows_powershell", return_value="powershell.exe"
        ), patch.object(notifier.subprocess, "run", return_value=fake_res):
            self.assertFalse(notifier.send_desktop_notification("T", "M"))


class TestDecoupledWatcherAndGuards(unittest.TestCase):
    def test_watcher_runs_notifications_when_ui_injection_disabled(self) -> None:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = True
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)

        # Stop after the first loop iteration
        def stop_on_wait(timeout: float = 0.0) -> bool:
            watcher._stop_event.set()
            return True

        fake_report = models.QuotaReport(
            ok=True,
            gemini_weekly_pct=80,
            gemini_5h_pct=90,
            claude_weekly_pct=100,
            claude_5h_pct=100,
        )
        with patch.object(config, "UI_Injection_Enabled", False), patch.object(
            config, "ENABLE_DESKTOP_NOTIFICATIONS", True
        ), patch.object(config, "WATCHER_NOTIFY_INTERVAL_SEC", 0), patch.object(
            ui_watcher, "inject_into_all_windows"
        ) as inject_mock, patch.object(
            ui_watcher, "fetch_live_quota", return_value=fake_report
        ) as fetch_mock, patch.object(
            watcher._notifier, "check_and_notify", return_value=[]
        ) as notify_mock, patch.object(
            watcher._stop_event, "wait", side_effect=stop_on_wait
        ):
            watcher.run()

        inject_mock.assert_not_called()
        fetch_mock.assert_called_once_with(force_refresh=True)
        notify_mock.assert_called_once_with(fake_report, is_leader=True)

    def test_watcher_exits_immediately_when_both_disabled(self) -> None:
        fake_lock = MagicMock()
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)
        with patch.object(config, "UI_Injection_Enabled", False), patch.object(
            config, "ENABLE_DESKTOP_NOTIFICATIONS", False
        ):
            watcher.run()
        fake_lock.try_acquire.assert_not_called()

    def test_force_refresh_cooldown_suppresses_rapid_cloud_calls(self) -> None:
        sample_resp = {
            "response": {
                "groups": [
                    {"displayName": "Gemini Models", "buckets": [{"window": "weekly", "remainingFraction": 0.9}]}
                ]
            }
        }
        with patch.object(quota_client, "_CACHED_ENDPOINT", (1234, 51234, "http", "tok")), patch.object(
            quota_client, "_LAST_FORCE_REFRESH_TS", 0.0
        ), patch.object(config, "FORCE_REFRESH_COOLDOWN_SEC", 5.0), patch.object(
            quota_client, "_call_rpc_single", return_value=sample_resp
        ) as rpc_mock:
            r1 = quota_client.fetch_live_quota(force_refresh=True)
            r2 = quota_client.fetch_live_quota(force_refresh=True)

        self.assertTrue(r1.ok and r2.ok)
        self.assertEqual(rpc_mock.call_count, 2)
        self.assertIs(rpc_mock.call_args_list[0].kwargs["force_refresh"], True)
        self.assertIs(rpc_mock.call_args_list[1].kwargs["force_refresh"], False)

    def test_ui_payload_includes_click_cooldown_guard(self) -> None:
        js = ui_payload.build_injection_js()
        self.assertIn("CLICK_COOLDOWN_MS", js)
        self.assertIn("lastForceRefreshAt", js)

    def test_ui_payload_includes_target_bar_fallbacks_and_safe_selector_escaping(self) -> None:
        with patch.object(config, "TARGET_BAR_SELECTOR", "[data-testid='custom-title-bar']"):
            js = ui_payload.build_injection_js()
        self.assertIn("FALLBACK_BAR_SELECTORS", js)
        self.assertIn('[class*="@container/titlebar"]', js)
        self.assertIn('[data-testid="side-panel-drag-spacer"]', js)
        self.assertIn(':scope > [data-testid="pane-titlebar-toolbar"]', js)
        self.assertIn("function attachBadgeToBar(", js)
        self.assertIn("insertBefore", js)
        self.assertIn("function findTargetBar()", js)
        self.assertIn("barMissing", js)
        self.assertIn('"[data-testid=\'custom-title-bar\']"', js)

    def test_mcp_tool_schemas_safe_defaults_and_annotations(self) -> None:
        by_name = {t["name"]: t for t in mcp_stdio.TOOLS_SCHEMA}
        self.assertTrue(by_name["get_quota_status"]["annotations"]["readOnlyHint"])
        self.assertTrue(by_name["get_instance_status"]["annotations"]["readOnlyHint"])
        self.assertTrue(by_name["clean_scratch_cache"]["annotations"]["destructiveHint"])
        self.assertIs(by_name["clean_scratch_cache"]["inputSchema"]["properties"]["dry_run"]["default"], True)
        self.assertEqual(by_name["clean_scratch_cache"]["inputSchema"]["properties"]["older_than_hours"]["default"], 24)

        fake_lock = MagicMock()
        fake_lock.is_leader = True
        fake_lock.read_holder_pid.return_value = 1234
        with patch.object(mcp_stdio, "clean_scratch_cache", return_value={"ok": True}) as clean_mock:
            is_err, _ = mcp_stdio._handle_tool_call("clean_scratch_cache", {}, fake_lock)
        self.assertFalse(is_err)
        clean_mock.assert_called_once_with(older_than_hours=24.0, dry_run=True)

        with patch.object(mcp_stdio, "diagnose_cdp_status", return_value={"cdp_available": False}), patch.object(
            mcp_stdio, "probe_badge_status", return_value=[{"badge_mounted": False, "bar_missing": True}]
        ), patch.object(config, "UI_Injection_Enabled", True):
            is_err, status = mcp_stdio._handle_tool_call("get_instance_status", {}, fake_lock)
        self.assertFalse(is_err)
        self.assertIn("desktop_notifications_enabled", status)
        self.assertEqual(status["ui_badge_status"], [{"badge_mounted": False, "bar_missing": True}])


class TestProtocolHardening(unittest.TestCase):
    def test_mcp_protocol_version_negotiation(self) -> None:
        fake_lock = MagicMock()
        r_supported = mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            fake_lock,
        )
        self.assertEqual(r_supported["result"]["protocolVersion"], "2024-11-05")

        r_unknown = mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}},
            fake_lock,
        )
        self.assertEqual(r_unknown["result"]["protocolVersion"], config.PROTOCOL_VERSION)

    def test_mcp_invalid_requests_and_params_never_crash(self) -> None:
        fake_lock = MagicMock()
        r_non_dict = mcp_stdio._dispatch_jsonrpc_message(["not", "a", "dict"], fake_lock)
        self.assertEqual(r_non_dict["error"]["code"], -32600)

        r_bad_params = mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": ["bad"]},
            fake_lock,
        )
        self.assertEqual(r_bad_params["error"]["code"], -32602)

        r_bad_args = mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "clean_scratch_cache", "arguments": {"older_than_hours": "not-a-number"}}},
            fake_lock,
        )
        # MCP 2025-11-25 (SEP-1303): input validation errors are tool execution errors
        self.assertNotIn("error", r_bad_args)
        self.assertTrue(r_bad_args["result"]["isError"])
        self.assertIn("older_than_hours", r_bad_args["result"]["content"][0]["text"])

        r_unknown_tool = mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "does_not_exist", "arguments": {}}},
            fake_lock,
        )
        self.assertEqual(r_unknown_tool["error"]["code"], -32602)

        with patch.object(mcp_stdio, "fetch_live_quota", side_effect=RuntimeError("boom")):
            r_crash = mcp_stdio._dispatch_jsonrpc_message(
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "get_quota_status", "arguments": {}}},
                fake_lock,
            )
        self.assertTrue(r_crash["result"]["isError"])
        self.assertIn("boom", r_crash["result"]["content"][0]["text"])

    def test_cdp_compute_ws_accept_and_leftover_buffer_draining(self) -> None:
        # RFC-6455 Section 1.3 canonical test vector
        self.assertEqual(
            cdp_client._compute_ws_accept("dGhlIHNhbXBsZSBub25jZQ=="),
            "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=",
        )
        # Trailing WS frame bytes buffered after HTTP 101 must be decoded without socket read
        payload = b'{"id":1,"result":{"value":"ok"}}'
        frame = bytearray([0x81, len(payload)]) + payload
        fake_sock = MagicMock()
        fake_sock.recv.side_effect = AssertionError("Should not read socket when buffer has full frame")
        decoded = cdp_client._recv_ws_text_frame(fake_sock, buffer=frame)
        self.assertEqual(decoded, '{"id":1,"result":{"value":"ok"}}')
        self.assertEqual(len(frame), 0)

    def test_cdp_rejects_oversized_frame(self) -> None:
        # Unmasked 64-bit length frame claiming 64 MiB
        oversized = bytearray([0x81, 127]) + (64 * 1024 * 1024).to_bytes(8, "big")
        fake_sock = MagicMock()
        with self.assertRaises(ConnectionError):
            cdp_client._recv_ws_text_frame(fake_sock, buffer=oversized)


class TestReviewHardening(unittest.TestCase):
    """Regression tests for the post-v1.5.0 self-review findings."""

    def _call(self, name: str, arguments: dict) -> dict:
        return mcp_stdio._dispatch_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
            MagicMock(),
        )

    def test_mcp_rejects_non_boolean_flags_instead_of_truthy_coercion(self) -> None:
        # Non-boolean inputs (e.g. "", 0, "false", "true") must be rejected instead of
        # silently coerced via bool() (where bool("")/bool(0) is False and bool("false") is True)
        with patch.object(mcp_stdio, "clean_scratch_cache", return_value={"ok": True}) as clean_mock:
            resp_str = self._call("clean_scratch_cache", {"dry_run": "false"})
            resp_empty = self._call("clean_scratch_cache", {"dry_run": ""})
            resp_zero = self._call("clean_scratch_cache", {"dry_run": 0})
        clean_mock.assert_not_called()
        for resp in (resp_str, resp_empty, resp_zero):
            self.assertTrue(resp["result"]["isError"])
            self.assertIn("dry_run", resp["result"]["content"][0]["text"])

        with patch.object(mcp_stdio, "fetch_live_quota") as fetch_mock:
            resp = self._call("get_quota_status", {"force_refresh": "false"})
        fetch_mock.assert_not_called()
        self.assertTrue(resp["result"]["isError"])

    def test_mcp_rejects_unknown_arguments_and_non_finite_hours(self) -> None:
        with patch.object(mcp_stdio, "clean_scratch_cache", return_value={"ok": True}) as clean_mock:
            r_unknown = self._call("clean_scratch_cache", {"dryrun": False})
            r_nan = self._call("clean_scratch_cache", {"older_than_hours": float("nan")})
            r_bool = self._call("clean_scratch_cache", {"older_than_hours": True})
            r_neg = self._call("clean_scratch_cache", {"older_than_hours": -1})
            r_ok = self._call("clean_scratch_cache", {"older_than_hours": 24})
        for resp in (r_unknown, r_nan, r_bool, r_neg):
            self.assertTrue(resp["result"]["isError"], resp)
        self.assertFalse(r_ok["result"]["isError"])
        clean_mock.assert_called_once_with(older_than_hours=24.0, dry_run=True)

    def test_force_refresh_cooldown_applies_even_when_first_attempt_fails(self) -> None:
        with patch.object(quota_client, "_CACHED_ENDPOINT", None), patch.object(
            quota_client, "_LAST_FORCE_REFRESH_TS", 0.0
        ), patch.object(config, "FORCE_REFRESH_COOLDOWN_SEC", 5.0), patch.object(
            quota_client, "discover_language_servers", return_value=[]
        ), patch.object(
            quota_client, "is_language_server_running", return_value=False
        ), patch.object(
            quota_client.time, "monotonic", side_effect=[100.0, 101.0]
        ):
            quota_client.fetch_live_quota(force_refresh=True)
            first_ts = quota_client._LAST_FORCE_REFRESH_TS
            self.assertEqual(first_ts, 100.0)
            quota_client.fetch_live_quota(force_refresh=True)
            self.assertEqual(quota_client._LAST_FORCE_REFRESH_TS, first_ts)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_find_target_bar_fallbacks_and_click_cooldown_behaviour(self) -> None:
        with patch.object(config, "TARGET_BAR_SELECTOR", '[data-testid="missing-bar"]'), patch.object(
            config, "FORCE_REFRESH_COOLDOWN_SEC", 5.0
        ):
            js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");
let now = 1_000_000;
class FakeDate extends Date { static now() { return now; } }
const mk = (name, rect) => ({
  name, children: [], style: {},
  appendChild(c) { this.children.push(c); },
  getBoundingClientRect() { return rect; }
});
const hiddenBar = mk("hidden", { top: 0, height: 0 });
const tallHeader = mk("tall", { top: 0, height: 400 });
const titleBar = mk("title", { top: 0, height: 32 });
const elements = {
  '[data-testid*="title-menu"]': hiddenBar,
  '[data-testid*="title-bar"]': tallHeader,
  '[role="banner"]': titleBar,
};
let badge = null;
let fetchCount = 0;
let failFetch = true;
const document = {
  head: { appendChild() {} },
  getElementById(id) { return id === "agy-live-quota-pill" ? badge : null; },
  createElement(tag) { const el = { tagName: tag, style: {}, innerHTML: "", title: "" }; return el; },
  querySelector(sel) { return elements[sel] || null; },
  querySelectorAll() { return []; },
};
const sandbox = {
  window: {}, document, Date: FakeDate, console,
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
  setInterval() { return 1; }, clearInterval() {}, setTimeout() { return 1; },
  fetch: async () => { fetchCount++; if (failFetch) throw new Error("net"); return { ok: true, json: async () => ({ response: { groups: [] } }) }; },
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
(async () => {
  const origAppend = titleBar.appendChild.bind(titleBar);
  titleBar.appendChild = (c) => { badge = c; origAppend(c); };
  assert.equal(vm.runInNewContext(JS_CODE, sandbox), "OK");
  for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
  assert.equal(hiddenBar.children.length, 0, "hidden (0px) fallback must be skipped");
  assert.equal(tallHeader.children.length, 0, "tall header must be skipped");
  assert.equal(titleBar.children.length, 1, "badge must attach to the thin top bar");
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.barMissing, false);
  const base = fetchCount;
  await badge.onclick();          // fails (network) but must still start cooldown
  await badge.onclick();          // within cooldown -> ignored
  assert.equal(fetchCount - base, 1, "failed click must still be rate-limited");
  now += 5001;
  failFetch = false;
  await badge.onclick();
  assert.equal(fetchCount - base, 2, "click allowed after cooldown");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = subprocess.run(
            ["node", "-"], input=harness, text=True, encoding="utf-8", capture_output=True, timeout=15
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


class TestInstallerCdpControls(unittest.TestCase):
    """Verifies install.sh consent/non-interactive safety, --disable-cdp, and Windows disable_cdp."""

    @unittest.skipIf(sys.platform == "win32", "install.sh is a POSIX bash script")
    def test_install_sh_non_interactive_with_cdp_and_disable_cdp(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        install_sh = repo_root / "install.sh"

        # 1. Syntax check
        syntax = subprocess.run(["bash", "-n", str(install_sh)], capture_output=True, text=True, timeout=5)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        # 2. Conflicting flags fail with exit code 2
        conflict = subprocess.run(
            ["bash", str(install_sh), "--with-cdp", "--no-cdp"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertEqual(conflict.returncode, 2)

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_sys_bin = Path(tmp) / "sysbin"
            fake_home.mkdir()
            fake_sys_bin.mkdir()
            fake_bin = fake_sys_bin / "antigravity"
            fake_bin.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            fake_bin.chmod(0o755)

            env = {
                "HOME": str(fake_home),
                "PATH": f"{fake_sys_bin}:/usr/bin:/bin",
            }
            user_bin = fake_home / ".local" / "bin" / "antigravity"
            mcp_cfg = fake_home / ".gemini" / "config" / "mcp_config.json"

            # 3. Non-interactive default skips CDP overrides, registers MCP, and sets AGY_UI_INJECTION_ENABLED=false
            r_non_int = subprocess.run(
                ["bash", str(install_sh)],
                stdin=subprocess.DEVNULL,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(r_non_int.returncode, 0, r_non_int.stderr + r_non_int.stdout)
            self.assertTrue(mcp_cfg.is_file())
            self.assertFalse(user_bin.exists())
            cfg_after_skip = json.loads(mcp_cfg.read_text(encoding="utf-8"))
            entry = cfg_after_skip["mcpServers"]["antigravity-desktop-live-quota-mcp"]
            self.assertEqual(entry.get("env", {}).get("AGY_UI_INJECTION_ENABLED"), "false")

            # Add a custom user env var to verify it is preserved across enable/disable
            entry["env"]["AGY_LOG_LEVEL"] = "DEBUG"
            mcp_cfg.write_text(json.dumps(cfg_after_skip, indent=2), encoding="utf-8")

            # 4. --cdp-only installs managed CLI wrapper and clears AGY_UI_INJECTION_ENABLED=false
            r_enable = subprocess.run(
                ["bash", str(install_sh), "--cdp-only"],
                stdin=subprocess.DEVNULL,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(r_enable.returncode, 0, r_enable.stderr + r_enable.stdout)
            self.assertTrue(user_bin.is_file())
            self.assertIn("managed-by: antigravity-desktop-live-quota-mcp", user_bin.read_text(encoding="utf-8"))
            cfg_after_enable = json.loads(mcp_cfg.read_text(encoding="utf-8"))
            en_env = cfg_after_enable["mcpServers"]["antigravity-desktop-live-quota-mcp"].get("env", {})
            self.assertNotIn("AGY_UI_INJECTION_ENABLED", en_env)
            self.assertEqual(en_env.get("AGY_LOG_LEVEL"), "DEBUG")

            # 5. --disable-cdp removes managed wrapper, preserves MCP & custom env, and sets AGY_UI_INJECTION_ENABLED=false
            r_disable = subprocess.run(
                ["bash", str(install_sh), "--disable-cdp"],
                stdin=subprocess.DEVNULL,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(r_disable.returncode, 0, r_disable.stderr + r_disable.stdout)
            self.assertFalse(user_bin.exists())
            self.assertTrue(mcp_cfg.is_file())
            cfg_data = json.loads(mcp_cfg.read_text(encoding="utf-8"))
            dis_env = cfg_data["mcpServers"]["antigravity-desktop-live-quota-mcp"].get("env", {})
            self.assertEqual(dis_env.get("AGY_UI_INJECTION_ENABLED"), "false")
            self.assertEqual(dis_env.get("AGY_LOG_LEVEL"), "DEBUG")

    @unittest.skipUnless(sys.platform.startswith("linux"), "XDG desktop entries are Linux-only")
    def test_install_sh_follows_renamed_desktop_entry(self) -> None:
        install_sh = Path(__file__).resolve().parent.parent / "install.sh"
        marker = "managed-by: antigravity-desktop-live-quota-mcp"
        entry = "[Desktop Entry]\nName=Antigravity\nType=Application\nExec=/usr/bin/antigravity %U\n"

        with tempfile.TemporaryDirectory() as tmp:
            home, sys_apps, sys_bin = (Path(tmp) / n for n in ("home", "sysapps", "sysbin"))
            user_apps = home / ".local" / "share" / "applications"
            for d in (user_apps, sys_apps, sys_bin):
                d.mkdir(parents=True)
            (sys_bin / "antigravity").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
            (sys_bin / "antigravity").chmod(0o755)
            # Keep the real desktop database / KDE cache tools out of the test
            for tool in ("update-desktop-database", "kbuildsycoca6"):
                (sys_bin / tool).write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
                (sys_bin / tool).chmod(0o755)
            (sys_apps / "antigravity-app.desktop").write_text(entry, encoding="utf-8")
            legacy = user_apps / "antigravity.desktop"
            # The old entry points at a binary path that no longer exists
            old_entry = entry.replace("/usr/bin/antigravity", "/opt/Antigravity/antigravity")
            legacy.write_text(f"# {marker}\n{old_entry}", encoding="utf-8")
            env = {"HOME": str(home), "PATH": f"{sys_bin}:/usr/bin:/bin", "AGY_SYSTEM_APP_DIR": str(sys_apps),
                   "AGY_LOCAL_APP_DIR": str(sys_apps.parent / "local-apps")}

            def run(flag: str) -> None:
                res = subprocess.run(
                    ["bash", str(install_sh), flag], stdin=subprocess.DEVNULL, env=env,
                    capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            run("--cdp-only")
            run("--cdp-only")  # idempotent
            new_entry = user_apps / "antigravity-app.desktop"
            self.assertIn(
                "Exec=/usr/bin/antigravity --remote-debugging-port=0 %U", new_entry.read_text(encoding="utf-8")
            )
            self.assertEqual(legacy.read_text(encoding="utf-8").count("NoDisplay=true"), 1)
            self.assertIn("Exec=/usr/bin/antigravity --remote-debugging-port=0", legacy.read_text(encoding="utf-8"))

            # Package downgrade: the old name is back, so the new override is the outdated one
            (sys_apps / "antigravity-app.desktop").rename(sys_apps / "antigravity.desktop")
            run("--cdp-only")
            self.assertNotIn("NoDisplay=true", legacy.read_text(encoding="utf-8"))
            self.assertIn("NoDisplay=true", new_entry.read_text(encoding="utf-8"))

            run("--disable-cdp")
            self.assertFalse(new_entry.exists())
            self.assertFalse(legacy.exists())

            # Only `antigravity-app` on PATH (no `antigravity` symlink next to it)
            (sys_bin / "antigravity").rename(sys_bin / "antigravity-app")
            run("--cdp-only")
            wrapper = home / ".local" / "bin" / "antigravity"
            self.assertIn(str(sys_bin / "antigravity-app"), wrapper.read_text(encoding="utf-8"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "XDG desktop entries are Linux-only")
    def test_install_sh_covers_manual_installs(self) -> None:
        install_sh = Path(__file__).resolve().parent.parent / "install.sh"
        entry = "[Desktop Entry]\nName=Antigravity\nType=Application\nExec=/opt/x/antigravity %U\n"
        patched = "Exec=/opt/x/antigravity --remote-debugging-port=0 %U"

        for where in ("local", "user"):
            with self.subTest(entry_in=where), tempfile.TemporaryDirectory() as tmp:
                home, sys_apps, local_apps, sys_bin = (Path(tmp) / n for n in ("home", "sys", "local", "bin"))
                user_apps = home / ".local" / "share" / "applications"
                for d in (user_apps, sys_apps, local_apps, sys_bin):
                    d.mkdir(parents=True)
                for tool in ("update-desktop-database", "kbuildsycoca6"):
                    (sys_bin / tool).write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
                    (sys_bin / tool).chmod(0o755)
                source = (local_apps if where == "local" else user_apps) / "antigravity.desktop"
                source.write_text(entry, encoding="utf-8")
                env = {"HOME": str(home), "PATH": f"{sys_bin}:/usr/bin:/bin",
                       "AGY_SYSTEM_APP_DIR": str(sys_apps), "AGY_LOCAL_APP_DIR": str(local_apps)}

                def run(flag: str) -> None:
                    res = subprocess.run(
                        ["bash", str(install_sh), flag], stdin=subprocess.DEVNULL, env=env,
                        capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

                override = user_apps / "antigravity.desktop"
                run("--cdp-only")
                first = override.read_text(encoding="utf-8")
                self.assertIn(patched, first)
                run("--cdp-only")
                self.assertEqual(override.read_text(encoding="utf-8"), first)

                run("--disable-cdp")
                if where == "user":
                    self.assertEqual(override.read_text(encoding="utf-8"), entry)
                else:
                    self.assertFalse(override.exists())
                    self.assertEqual(source.read_text(encoding="utf-8"), entry)

    @unittest.skipUnless(sys.platform.startswith("linux"), "XDG desktop entries are Linux-only")
    def test_install_sh_ignores_its_own_leftover_entry(self) -> None:
        install_sh = Path(__file__).resolve().parent.parent / "install.sh"
        leftover = (
            "# managed-by: antigravity-desktop-live-quota-mcp\n[Desktop Entry]\nNoDisplay=true\n"
            "Exec=/gone/antigravity %U\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            user_apps = Path(tmp) / ".local" / "share" / "applications"
            user_apps.mkdir(parents=True)
            (user_apps / "antigravity.desktop").write_text(leftover, encoding="utf-8")
            env = {"HOME": tmp, "PATH": "/usr/bin:/bin",
                   "AGY_SYSTEM_APP_DIR": f"{tmp}/sys", "AGY_LOCAL_APP_DIR": f"{tmp}/local"}
            res = subprocess.run(
                ["bash", str(install_sh), "--cdp-only"], stdin=subprocess.DEVNULL, env=env,
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
            self.assertIn("No Antigravity desktop file found", res.stdout)
            self.assertEqual((user_apps / "antigravity.desktop").read_text(encoding="utf-8"), leftover)

    @unittest.skipUnless(sys.platform.startswith("linux"), "XDG desktop entries are Linux-only")
    def test_install_sh_never_writes_through_a_linked_entry(self) -> None:
        install_sh = Path(__file__).resolve().parent.parent / "install.sh"
        entry = "[Desktop Entry]\nName=Antigravity\nExec=/opt/x/antigravity %U\n"

        with tempfile.TemporaryDirectory() as tmp:
            user_apps = Path(tmp) / ".local" / "share" / "applications"
            user_apps.mkdir(parents=True)
            target = Path(tmp) / "antigravity.desktop"
            target.write_text(entry, encoding="utf-8")
            target.chmod(0o444)
            link = user_apps / "antigravity.desktop"
            link.symlink_to(target)
            env = {"HOME": tmp, "PATH": "/usr/bin:/bin",
                   "AGY_SYSTEM_APP_DIR": f"{tmp}/sys", "AGY_LOCAL_APP_DIR": f"{tmp}/local"}

            for flag in ("--cdp-only", "--cdp-only", "--disable-cdp"):
                res = subprocess.run(
                    ["bash", str(install_sh), flag], stdin=subprocess.DEVNULL, env=env,
                    capture_output=True, text=True, timeout=15,
                )
                self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
                self.assertEqual(target.read_text(encoding="utf-8"), entry)
                if flag == "--cdp-only":
                    self.assertFalse(link.is_symlink())
                    self.assertIn("--remote-debugging-port=0", link.read_text(encoding="utf-8"))
            self.assertTrue(link.is_symlink())

    def test_windows_process_query_leaves_out_the_ide(self) -> None:
        from src.detect import processes

        queries: list[str] = []
        processes._get_win32_antigravity_desktop_process_info(ps_json_fn=lambda q: queries.append(q) or [])
        self.assertIn("'Antigravity.exe'", queries[0])
        self.assertNotIn("Antigravity IDE.exe", queries[0])

    @unittest.skipUnless(sys.platform.startswith("linux"), "/proc process scan is Linux-only")
    def test_linux_process_scan_recognizes_antigravity_app_binary(self) -> None:
        from src.detect import processes

        cases = {
            "/opt/Antigravity/antigravity-app": True,
            "/opt/Antigravity/antigravity": True,
            "/opt/antigravity-ide/antigravity": False,
            "/usr/bin/antigravity-ide": False,
        }
        for exe, expected in cases.items():
            with self.subTest(exe=exe), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "4242").mkdir()
                (Path(tmp) / "4242" / "cmdline").write_bytes(f"{exe}\0".encode())
                with patch.object(processes, "Path", lambda p, root=tmp: Path(root if p == "/proc" else p)):
                    info = processes.get_antigravity_desktop_process_info()
                self.assertEqual(info["running"], expected)

    def test_disable_cdp_windows_invokes_ps_script(self) -> None:
        with patch.object(windows_setup.sys, "platform", "linux"):
            res_linux = windows_setup.disable_cdp_windows()
        self.assertFalse(res_linux["ok"])
        self.assertIn("--disable-cdp-windows", res_linux["error"])

        fake_out = json.dumps({"ok": True, "cleaned": ["Antigravity.lnk"], "unchanged": [], "errors": []}).encode("utf-8")
        with patch.object(windows_setup.sys, "platform", "win32"), patch.object(
            windows_setup.subprocess, "check_output", return_value=fake_out
        ) as check_mock:
            res_win = windows_setup.disable_cdp_windows()
        self.assertTrue(res_win["ok"])
        self.assertEqual(res_win["cleaned"], ["Antigravity.lnk"])
        cmd = check_mock.call_args.args[0]
        self.assertTrue(cmd[-1].endswith("disable-cdp.ps1"))


class TestExhaustedQuotaUX(unittest.TestCase):
    """Covers scenarios A1-A8 (pulse + dimmed compact display) and B1-B5 (one-shot exhausted alerts)."""

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_pulse_active_group_and_weekly_exhausted_display_scenarios(self) -> None:
        with patch.object(config, "ENABLE_PULSE_ALERT", True), patch.object(
            config, "PULSE_ALERT_THRESHOLD_PCT", 20
        ):
            js_code = ui_payload.build_injection_js()

        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let now = Date.parse("2026-12-03T00:00:00Z");
class FakeDate extends Date {
  constructor(...a) { super(a.length ? a[0] : now); }
  static now() { return now; }
}

let modelAria = "Select model, current: Gemini 3 Pro";
let hasModelBtn = true;
let quotaResp = null;
let badge = null;
const intervals = [];

const barEl = { appendChild(c) { badge = c; }, getBoundingClientRect() { return { top: 0, height: 32 }; } };
const document = {
  head: { appendChild() {} },
  getElementById(id) { return id === "agy-live-quota-pill" ? badge : null; },
  createElement(tag) { return { tagName: tag, style: {}, innerHTML: "", title: "" }; },
  querySelector(sel) {
    if (sel === '[data-testid="title-menu-bar"]') return barEl;
    if (sel.includes("model-selector-trigger") && hasModelBtn) {
      return { getAttribute(n) { return n === "aria-label" ? modelAria : null; }, innerText: "" };
    }
    return null;
  },
  querySelectorAll() { return []; },
};
const sandbox = {
  window: { __APP_CONFIG__: { csrfToken: "t" } }, document, Date: FakeDate, console,
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {}, setTimeout() { return 1; },
  fetch: async () => ({ ok: true, json: async () => ({ response: quotaResp }) }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};

const mkQuota = (gw, g5, cw, c5) => ({
  groups: [
    {
      displayName: "Gemini Models",
      description: "Gemini 3 Pro",
      buckets: [
        { window: "weekly", remainingFraction: gw / 100, resetTime: "2026-12-06T00:00:00Z", description: "G weekly" },
        { window: "5h", remainingFraction: g5 / 100, resetTime: "2026-12-03T03:00:00Z", description: "G 5h" },
      ],
    },
    {
      displayName: "Claude and GPT models",
      description: "Claude Opus",
      buckets: [
        { window: "weekly", remainingFraction: cw / 100, resetTime: "2026-12-07T05:00:00Z", description: "C weekly" },
        { window: "5h", remainingFraction: c5 / 100, resetTime: "2026-12-03T02:00:00Z", description: "C 5h" },
      ],
    },
  ],
});

const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  // A1: Active Gemini 85/64, Claude weekly 0/0 -> NO pulse, Claude dimmed & compact (5h hidden)
  quotaResp = mkQuota(85, 64, 0, 0);
  assert.equal(vm.runInNewContext(JS_CODE, sandbox), "OK");
  await flush();
  assert.equal(badge.style.animation, "none", "A1: passive exhausted Claude must not pulse");
  assert.equal(badge.style.borderColor, "rgba(255, 255, 255, 0.12)");
  assert.ok(badge.innerHTML.includes("opacity:0.45;"), "A1: weekly-exhausted Claude must be dimmed");
  assert.ok(!badge.innerHTML.includes("2:00h"), "A1: 5h part must be hidden when weekly is 0%");

  const fetchCycle = intervals[0].fn;

  // A2: Active Gemini 85/64, Claude 50/0 -> NO pulse, Claude NOT dimmed and 5h still visible
  quotaResp = mkQuota(85, 64, 50, 0);
  await fetchCycle(); await flush();
  assert.equal(badge.style.animation, "none", "A2: passive Claude 5h=0 must not pulse");
  assert.ok(!badge.innerHTML.includes("opacity:0.45;"), "A2: Claude weekly>0 must not be dimmed");
  assert.ok(badge.innerHTML.includes("2:00h"), "A2: Claude 5h must remain visible when weekly>0");

  // A3: Active Gemini 85/15, Claude 0/0 -> PULSE ON
  quotaResp = mkQuota(85, 15, 0, 0);
  await fetchCycle(); await flush();
  assert.ok(badge.style.animation.includes("agy-quota-pulse"), "A3: active Gemini 15% must pulse");

  // A4: Active Gemini 85/0, Claude 50/50 -> NO pulse, steady red border
  quotaResp = mkQuota(85, 0, 50, 50);
  await fetchCycle(); await flush();
  assert.equal(badge.style.animation, "none", "A4: exhausted 0% must not blink");
  assert.equal(badge.style.borderColor, "rgba(248, 113, 113, 0.55)", "A4: steady red border for active 0%");

  // A5: Active Claude 12/12 -> PULSE ON
  modelAria = "Select model, current: Claude Opus";
  quotaResp = mkQuota(85, 64, 12, 12);
  await fetchCycle(); await flush();
  assert.ok(badge.style.animation.includes("agy-quota-pulse"), "A5: active Claude 12% must pulse");

  // A6: Active Claude 0/0 -> NO pulse, dimmed & compact, steady red border
  quotaResp = mkQuota(85, 64, 0, 0);
  await fetchCycle(); await flush();
  assert.equal(badge.style.animation, "none", "A6: active Claude 0% must not blink");
  assert.equal(badge.style.borderColor, "rgba(248, 113, 113, 0.55)");
  assert.ok(badge.innerHTML.includes("opacity:0.45;"));

  // A7: Unknown activeGroup, Gemini 85/64, Claude 0/0 -> NO pulse
  hasModelBtn = false;
  quotaResp = mkQuota(85, 64, 0, 0);
  await fetchCycle(); await flush();
  assert.equal(badge.style.animation, "none", "A7: unknown activeGroup ignores weekly-exhausted Claude");

  // A8: Unknown activeGroup, Gemini 85/12, Claude 0/0 -> PULSE ON
  quotaResp = mkQuota(85, 12, 0, 0);
  await fetchCycle(); await flush();
  assert.ok(badge.style.animation.includes("agy-quota-pulse"), "A8: unknown activeGroup pulses on Gemini 12%");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = subprocess.run(
            ["node", "-"], input=harness, text=True, encoding="utf-8", capture_output=True, timeout=15
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_notifier_exhausted_one_shot_dedup_and_reset(self) -> None:
        qn = notifier.QuotaNotifier()
        fake_now = [10_000.0]

        def make_report(cw: int, c5: int) -> models.QuotaReport:
            return models.QuotaReport(
                ok=True,
                gemini_weekly_pct=85,
                gemini_5h_pct=64,
                claude_weekly_pct=cw,
                claude_5h_pct=c5,
                argon_weekly_pct=None,
                groups=[
                    models.GroupQuota(
                        display_name="Claude and GPT models",
                        description="Claude Opus",
                        buckets=[
                            models.BucketQuota("c-w", "Weekly", "weekly", cw / 100.0, cw, "", "Weekly limit"),
                            models.BucketQuota("c-5h", "5h", "5h", c5 / 100.0, c5, "", "5h limit"),
                        ],
                    )
                ],
            )

        with patch.object(notifier.time, "time", side_effect=lambda: fake_now[0]), patch.object(
            notifier, "send_desktop_notification", return_value=True
        ), patch.object(config, "ENABLE_DESKTOP_NOTIFICATIONS", True), patch.object(
            config, "ENABLE_RESET_NOTIFICATION", True
        ), patch.object(config, "NOTIFICATION_COOLDOWN_MINUTES", 30):
            # B1 & B3: First 0% with both weekly=0 and 5h=0 emits a single weekly exhausted alert
            a1 = qn.check_and_notify(make_report(0, 0), is_leader=True)
            self.assertEqual(len(a1), 1)
            self.assertIn("🛑 AI Quota Exhausted:", a1[0])
            self.assertIn("(weekly)", a1[0])

            # B2: Even well past cooldown (2 hours later), still 0% -> zero spam
            fake_now[0] += 7200.0
            a2 = qn.check_and_notify(make_report(0, 0), is_leader=True)
            self.assertEqual(a2, [])

            # B4: Quota resets to 100% -> refresh notification fires and exhausted lock clears
            fake_now[0] += 60.0
            a3 = qn.check_and_notify(make_report(100, 100), is_leader=True)
            self.assertTrue(any("🔄 AI Quota Refreshed:" in t for t in a3), a3)
            self.assertEqual(len(qn.exhausted_notified), 0)

            # B5: Critical (10%) still emits standard critical alert
            fake_now[0] += 60.0
            a4 = qn.check_and_notify(make_report(10, 80), is_leader=True)
            self.assertEqual(len(a4), 1)
            self.assertIn("⚠️ Critical AI Quota Alert:", a4[0])


class TestWindowsV161Regressions(unittest.TestCase):
    """Regression tests for Issue #5 (Windows cp1254 MCP encoding & mandatory lock PID sidecar)."""

    def test_mcp_write_jsonrpc_safe_on_cp1254_stream_and_reconfigures_utf8(self) -> None:
        raw_buf = io.BytesIO()
        cp1254_stream = io.TextIOWrapper(raw_buf, encoding="cp1254", errors="strict", newline="\r\n")
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "tools": mcp_stdio.TOOLS_SCHEMA,
                "emoji": "⚡G 95% 🛑",
            },
        }
        with patch.object(sys, "stdout", cp1254_stream):
            mcp_stdio._write_jsonrpc(payload)
            cp1254_stream.flush()
        raw_bytes = raw_buf.getvalue()
        # Must be pure ASCII / valid UTF-8 with no cp1254 0x97 byte for em-dash
        self.assertNotIn(b"\x97", raw_bytes)
        decoded = json.loads(raw_bytes.decode("utf-8"))
        self.assertEqual(decoded["result"]["emoji"], "⚡G 95% 🛑")
        self.assertTrue(any("—" in t["description"] for t in decoded["result"]["tools"]))

        # Verify configure_utf8_stdio() reconfigures TextIOWrapper streams to UTF-8
        in_stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1254")
        out_stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1254")
        err_stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1254")
        with patch.object(sys, "stdin", in_stream), patch.object(sys, "stdout", out_stream), patch.object(
            sys, "stderr", err_stream
        ):
            mcp_stdio.configure_utf8_stdio()
        self.assertEqual(in_stream.encoding.lower(), "utf-8")
        self.assertEqual(out_stream.encoding.lower(), "utf-8")
        self.assertEqual(err_stream.encoding.lower(), "utf-8")

    def test_lock_read_holder_pid_falls_back_to_pid_sidecar_when_lock_file_is_mandatory_locked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "test.lock"
            leader = lock.LeaderLock(lock_path=lock_path)
            self.assertTrue(leader.try_acquire())
            try:
                self.assertTrue(leader.pid_path.exists())
                standby = lock.LeaderLock(lock_path=lock_path)
                orig_read_text = Path.read_text

                def _fail_on_lock_file(p: Path, *args: object, **kwargs: object) -> str:
                    if p == lock_path:
                        raise PermissionError(13, "WinError 33 mandatory byte-range lock")
                    return orig_read_text(p, *args, **kwargs)  # type: ignore[arg-type]

                with patch.object(Path, "read_text", autospec=True, side_effect=_fail_on_lock_file):
                    self.assertEqual(standby.read_holder_pid(), os.getpid())
            finally:
                leader.release()
                self.assertFalse(leader.pid_path.exists())


class TestAuditFindingsFixes(unittest.TestCase):
    """Regression tests for the 8 audit findings (stdin None, logs, CDP, PS UTF-8, loopback, scratch)."""

    def test_run_stdio_server_handles_stdin_none_cleanly(self) -> None:
        # sys.stdin is None (e.g. headless pythonw.exe without a pipe) must return cleanly without TypeError
        fake_lock = MagicMock(spec=lock.LeaderLock)
        with patch.object(sys, "stdin", None):
            mcp_stdio.run_stdio_server(fake_lock)

    def test_extract_from_logs_prefers_newest_token_and_port(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "main.log"
            log_file.write_text(
                "2026-12-01 started https://127.0.0.1:41001/#t=old-session-token\n"
                "2026-12-06 restarted https://127.0.0.1:42002/#t=newest-session-token\n",
                encoding="utf-8",
            )
            ports, token = discovery._extract_from_logs(Path(tmp))
            self.assertEqual(token, "newest-session-token")
            self.assertEqual(ports, [42002, 41001])

    def test_diagnose_cdp_status_queries_desktop_process_info_only_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_port = Path(tmp) / "DevToolsActivePort"
            fake_proc = {
                "running": False,
                "pid": None,
                "has_remote_debugging_flag": False,
                "explicit_debug_port": None,
            }
            with patch.object(config, "DEVTOOLS_PORT_FILE", missing_port), patch.dict(
                os.environ, {"AGY_BROWSER_WS_URL": "", "AGY_BROWSER_ACTIVE_PORT_FILE": ""}, clear=False
            ), patch.object(
                discovery, "get_antigravity_desktop_process_info", return_value=fake_proc
            ) as mock_proc_info:
                diag = discovery.diagnose_cdp_status()
            self.assertEqual(mock_proc_info.call_count, 1)
            self.assertEqual(diag["reason"], "antigravity_not_running")

    def test_win32_powershell_forces_utf8_encoding(self) -> None:
        turkish_payload = json.dumps(
            {"ProcessId": 123, "CommandLine": r"C:\Users\Çağrı\Masaüstü\Antigravity.exe"},
            ensure_ascii=False,
        ).encode("utf-8")
        with patch.object(discovery.subprocess, "check_output", return_value=turkish_payload) as mock_co:
            rows = discovery._run_win32_powershell_json("Get-CimInstance Win32_Process | ConvertTo-Json")
        self.assertEqual(len(rows), 1)
        self.assertIn("Çağrı", rows[0]["CommandLine"])
        self.assertIn("Masaüstü", rows[0]["CommandLine"])
        ps_arg = mock_co.call_args.args[0][-1]
        self.assertIn("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8", ps_arg)

        for script_name in ("enable-cdp.ps1", "disable-cdp.ps1"):
            ps_text = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
            self.assertIn("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8", ps_text)

    def test_cdp_and_ws_env_reject_non_loopback_hosts(self) -> None:
        with self.assertRaises(ValueError):
            cdp_client.cdp_evaluate("ws://192.168.1.50:9222/devtools/page/1", "1+1")

        with tempfile.TemporaryDirectory() as tmp:
            missing_port = Path(tmp) / "DevToolsActivePort"
            fake_proc = {
                "running": False,
                "pid": None,
                "has_remote_debugging_flag": False,
                "explicit_debug_port": None,
            }
            with patch.object(config, "DEVTOOLS_PORT_FILE", missing_port), patch.object(
                discovery, "get_antigravity_desktop_process_info", return_value=fake_proc
            ):
                with patch.dict(
                    os.environ,
                    {"AGY_BROWSER_ACTIVE_PORT_FILE": "", "AGY_BROWSER_WS_URL": "ws://evil.example:9222/devtools/page/1"},
                ):
                    self.assertEqual(discovery.discover_cdp_page_targets(), [])
                with patch.dict(
                    os.environ,
                    {"AGY_BROWSER_ACTIVE_PORT_FILE": "", "AGY_BROWSER_WS_URL": "ws://127.0.0.1:9222/devtools/page/1"},
                ), patch.object(discovery, "_fetch_cdp_targets_on_port", return_value=[]):
                    targets = discovery.discover_cdp_page_targets()
                    self.assertEqual(len(targets), 1)
                    self.assertEqual(targets[0]["webSocketDebuggerUrl"], "ws://127.0.0.1:9222/devtools/page/1")

    def test_scratch_cleaner_age_filter_and_failed_unlink_accounting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp)
            scratch = brain / "session-1" / "scratch"
            scratch.mkdir(parents=True)
            fresh_file = scratch / "fresh.tmp"
            fresh_file.write_bytes(b"12345")

            # Fresh file excluded by older_than_hours=24 -> cleaned_scratch_dirs must be empty
            res_fresh = scratch_cleaner.clean_scratch_cache(brain_dir=brain, older_than_hours=24.0, dry_run=True)
            self.assertTrue(res_fresh["ok"])
            self.assertEqual(res_fresh["deleted_files_count"], 0)
            self.assertEqual(res_fresh["freed_bytes"], 0)
            self.assertEqual(res_fresh["cleaned_dirs"], [])

            # If unlink raises OSError, failed file must not be counted as deleted/freed
            with patch.object(Path, "unlink", side_effect=PermissionError("locked")):
                res_fail = scratch_cleaner.clean_scratch_cache(brain_dir=brain, older_than_hours=0.0, dry_run=False)
            self.assertTrue(res_fail["ok"])
            self.assertEqual(res_fail["deleted_files_count"], 0)
            self.assertEqual(res_fail["freed_bytes"], 0)
            self.assertEqual(res_fail["cleaned_dirs"], [])
            self.assertTrue(fresh_file.exists())


def _run_node(harness: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["node", "-"], input=harness, text=True, encoding="utf-8", capture_output=True, timeout=15
    )


class TestMissingTitleBar(unittest.TestCase):
    """Issue #7: no false-positive "OK", no forced-fetch loop, DOM diagnostics. Issue #6: model label."""

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_missing_bar_reports_no_target_bar_and_skips_fetch_until_bar_mounts(self) -> None:
        js_code = ui_payload.build_injection_js()
        check_js = ui_payload.build_check_badge_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\nconst CHECK_JS = {json.dumps(check_js)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let barMounted = false;
let badge = null;
let fetchCount = 0;
let observerCb = null;
const intervals = [];
const rafs = [];

const barEl = { appendChild(c) { badge = c; }, getBoundingClientRect() { return { top: 0, height: 30 }; } };
const document = {
  head: { appendChild() {} },
  body: {},
  getElementById(id) { return id === "agy-live-quota-pill" ? badge : null; },
  createElement(tag) { return { tagName: tag, style: {}, innerHTML: "", title: "" }; },
  querySelector(sel) {
    if (barMounted && sel === '[data-testid="title-menu-bar"]') return barEl;
    return null;
  },
  querySelectorAll() { return []; },
};
const sandbox = {
  window: { __APP_CONFIG__: { csrfToken: "t" } }, document, Date, console,
  MutationObserver: class { constructor(cb) { observerCb = cb; } observe() {} disconnect() {} },
  requestAnimationFrame(fn) { rafs.push(fn); return rafs.length; }, cancelAnimationFrame() {},
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {}, setTimeout() { return 1; },
  fetch: async () => { fetchCount++; return { ok: true, json: async () => ({ response: { groups: [] } }) }; },
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const ctx = vm.createContext(sandbox);
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  assert.equal(vm.runInContext(CHECK_JS, ctx), "MISSING", "fresh window has no payload");

  assert.equal(vm.runInContext(JS_CODE, ctx), "NO_TARGET_BAR");
  await flush();
  assert.equal(fetchCount, 0, "no forced fetch while the title bar is missing");
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.barMissing, true);
  assert.equal(vm.runInContext(CHECK_JS, ctx), "WAITING_BAR", "watcher must not re-inject");

  // The periodic fetch tick also stays idle while there is no bar
  await intervals[0].fn(); await flush();
  assert.equal(fetchCount, 0, "fetch interval must not hit the endpoint without a bar");

  // Bar mounts later: the observer attaches the badge and fetches immediately
  barMounted = true;
  observerCb();
  rafs.shift()();
  await flush();
  assert.equal(fetchCount, 1, "late-mounted bar triggers one fetch");
  assert.ok(badge, "badge attached after bar mounts");
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.barMissing, false);
  assert.equal(vm.runInContext(CHECK_JS, ctx), "ACTIVE");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_model_label_with_trailing_sentence_resolves_active_group(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let badge = null;
let modelAria = "";
const barEl = { appendChild(c) { badge = c; }, getBoundingClientRect() { return { top: 0, height: 30 }; } };
const document = {
  head: { appendChild() {} },
  body: {},
  getElementById(id) { return id === "agy-live-quota-pill" ? badge : null; },
  createElement(tag) { return { tagName: tag, style: {}, innerHTML: "", title: "" }; },
  querySelector(sel) {
    if (sel === '[data-testid="title-menu-bar"]') return barEl;
    if (sel.includes("model-selector-trigger")) {
      return { getAttribute(n) { return n === "aria-label" ? modelAria : null; }, innerText: "" };
    }
    return null;
  },
  querySelectorAll() { return []; },
};
const quota = {
  groups: [
    { displayName: "Gemini Models", description: "Gemini 4 Neon",
      buckets: [{ window: "weekly", remainingFraction: 0.8, resetTime: "2026-12-12T00:00:00Z" }] },
    { displayName: "Claude and GPT models", description: "Claude Opus 5.5",
      buckets: [{ window: "weekly", remainingFraction: 0.5, resetTime: "2026-12-12T00:00:00Z" }] },
  ],
};
const intervals = [];
const sandbox = {
  window: { __APP_CONFIG__: { csrfToken: "t" } }, document, Date, console,
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {}, setTimeout() { return 1; },
  fetch: async () => ({ ok: true, json: async () => ({ response: quota }) }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  modelAria = "Select model, current: Gemini 4 Neon Medium. Applies to /btw and messages sent after this turn";
  assert.equal(vm.runInNewContext(JS_CODE, sandbox), "OK");
  await flush();
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "gemini");

  // Version dots (no whitespace after the dot) must survive normalization
  modelAria = "Select model, current: Claude Opus 5.5 (High). Applies to messages sent after this turn";
  await intervals[0].fn(); await flush();
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "claude");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def _fake_cdp(self, check_value: Any, inject_value: str = "OK") -> MagicMock:
        check_js = ui_payload.build_check_badge_js()

        def fake_eval(_ws: str, expr: str) -> dict:
            val = check_value if expr == check_js else inject_value
            return {"result": {"result": {"value": val}}}

        return MagicMock(side_effect=fake_eval)

    def test_inject_reports_no_target_bar_as_not_ok(self) -> None:
        fake = self._fake_cdp("MISSING", "NO_TARGET_BAR")
        with patch.object(ui_watcher, "discover_cdp_page_targets", return_value=[{"webSocketDebuggerUrl": "ws://x", "title": "W"}]), \
                patch.object(ui_watcher, "cdp_evaluate", fake):
            res = ui_watcher.inject_into_all_windows(force=False)
        self.assertFalse(res["ok"])
        self.assertEqual(res["injected_count"], 0)
        self.assertEqual(res["waiting_for_bar_count"], 1)
        self.assertEqual(res["errors"], [])
        self.assertIn("title bar not found", res["message"])

    def test_inject_skips_window_already_waiting_for_bar(self) -> None:
        fake = self._fake_cdp("WAITING_BAR")
        with patch.object(ui_watcher, "discover_cdp_page_targets", return_value=[{"webSocketDebuggerUrl": "ws://x", "title": "W"}]), \
                patch.object(ui_watcher, "cdp_evaluate", fake):
            res = ui_watcher.inject_into_all_windows(force=False)
        self.assertEqual(fake.call_count, 1, "only the check expression may run, no re-injection")
        self.assertFalse(res["ok"])
        self.assertEqual(res["waiting_for_bar_count"], 1)

    def test_inject_counts_active_badge(self) -> None:
        fake = self._fake_cdp("ACTIVE")
        with patch.object(ui_watcher, "discover_cdp_page_targets", return_value=[{"webSocketDebuggerUrl": "ws://x", "title": "W"}]), \
                patch.object(ui_watcher, "cdp_evaluate", fake):
            res = ui_watcher.inject_into_all_windows(force=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["already_active_count"], 1)

    def test_watcher_logs_missing_bar_once_and_skips_fast_retry(self) -> None:
        fake_lock = MagicMock()
        fake_lock.try_acquire.return_value = True
        watcher = ui_watcher.UIWatcherThread(lock=fake_lock)
        waits: list[float] = []

        def record_wait(timeout: float = 0.0) -> bool:
            waits.append(timeout)
            if len(waits) >= 2:
                watcher._stop_event.set()
            return True

        res = {"ok": False, "waiting_for_bar_count": 1, "errors": [], "message": ui_watcher.NO_TARGET_BAR_HINT}
        with patch.object(config, "UI_Injection_Enabled", True), patch.object(
            config, "ENABLE_DESKTOP_NOTIFICATIONS", False
        ), patch.object(config, "WATCHER_CHECK_INTERVAL_SEC", 5), patch.object(
            ui_watcher, "inject_into_all_windows", return_value=res
        ), patch.object(ui_watcher.log, "warning") as warn_mock, patch.object(
            watcher._stop_event, "wait", side_effect=record_wait
        ):
            watcher.run()

        self.assertEqual(warn_mock.call_count, 1, "missing-bar warning must be logged once")
        self.assertEqual(waits, [5.0, 5.0], "no 2s fast retry while waiting for a title bar")

    def test_probe_badge_status_collects_per_window_state(self) -> None:
        probe = {"badge_mounted": False, "injected": True, "bar_missing": True, "app_version": "2.39.0"}
        with patch.object(ui_watcher, "discover_cdp_page_targets", return_value=[{"webSocketDebuggerUrl": "ws://x", "title": "W"}]), \
                patch.object(ui_watcher, "cdp_evaluate", return_value={"result": {"result": {"value": probe}}}):
            out = ui_watcher.probe_badge_status()
        self.assertEqual(out, [{"title": "W", **probe}])

    def test_dom_report_is_read_only_text_free_and_omits_window_titles(self) -> None:
        js = ui_payload.build_dom_report_js()
        for forbidden in ("innerText", "textContent", "innerHTML", "document.title"):
            self.assertNotIn(forbidden, js)
        report = {"app_version": "2.39.0", "pane_titlebar_toolbar_count": 1}
        with patch.object(ui_watcher, "discover_cdp_page_targets", return_value=[{"webSocketDebuggerUrl": "ws://x", "title": "Secret chat"}]), \
                patch.object(ui_watcher, "cdp_evaluate", return_value={"result": {"result": {"value": report}}}):
            out = ui_watcher.collect_dom_report()
        self.assertTrue(out["ok"])
        self.assertEqual(out["windows"], [{"window_index": 0, **report}])
        self.assertNotIn("Secret chat", json.dumps(out))

    def test_adaptive_layout_tiers_drop_unused_model_then_time_tags(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node binary not installed")

        js_code = ui_payload.build_injection_js()
        harness = f"""
const vm = require("vm");
let barWidth = 1000;
const toolbarWidth = 100;
const badgeEl = {{
    id: "agy-live-quota-pill",
    style: {{}},
    innerHTML: "",
    title: "",
    parentElement: null,
}};
const toolbarEl = {{ getBoundingClientRect: () => ({{ width: toolbarWidth, height: 28, top: 11 }}) }};
const barEl = {{
    children: [],
    getBoundingClientRect: () => ({{ width: barWidth, height: 42, top: 4 }}),
    querySelector: (sel) => (sel.includes("pane-titlebar-toolbar") ? toolbarEl : null),
    insertBefore: (el) => {{ el.parentElement = barEl; }},
    appendChild: (el) => {{ el.parentElement = barEl; }},
}};
const modelBtn = {{ getAttribute: () => "Select model, current: Gemini 4 Hydrogen Medium." }};
let created = null;
const ctx = {{
    window: {{ innerWidth: 1920, __APP_CONFIG__: {{ csrfToken: "t" }} }},
    document: {{
        body: {{}},
        head: {{ appendChild: () => {{}} }},
        getElementById: (id) => (id === "agy-live-quota-pill" ? created : null),
        createElement: () => {{ created = badgeEl; return badgeEl; }},
        querySelector: (sel) => {{
            if (sel === '[data-testid="title-menu-bar"]') return barEl;
            if (sel.includes("Select model")) return modelBtn;
            return null;
        }},
    }},
    MutationObserver: class {{ observe() {{}} disconnect() {{}} }},
    ResizeObserver: class {{ observe() {{ resizeCb = arguments[0]; }} disconnect() {{}} }},
    requestAnimationFrame: (fn) => {{ fn(); return 1; }},
    cancelAnimationFrame: () => {{}},
    setInterval: () => 1,
    clearInterval: () => {{}},
    setTimeout: () => 1,
    Date: Date,
    Math: Math,
    JSON: JSON,
    fetch: async () => ({{
        ok: true,
        json: async () => ({{
            response: {{
                groups: [
                    {{
                        displayName: "Gemini Models",
                        description: "Models within this group: Gemini 4 Hydrogen",
                        buckets: [
                            {{ window: "weekly", remainingFraction: 0.40, resetTime: "" }},
                            {{ window: "5h", remainingFraction: 0.80, resetTime: "" }},
                        ],
                    }},
                    {{
                        displayName: "Claude and GPT models",
                        description: "Models within this group: Claude Sonnet 5.5",
                        buckets: [
                            {{ window: "weekly", remainingFraction: 0.90, resetTime: "", description: "90% remaining" }},
                            {{ window: "5h", remainingFraction: 1.0, resetTime: "" }},
                        ],
                    }},
                ],
            }},
        }}),
    }}),
}};
let resizeCb = null;
ctx.ResizeObserver = class {{
    constructor(cb) {{ resizeCb = cb; }}
    observe() {{}}
    disconnect() {{}}
}};
vm.runInNewContext({json.dumps(js_code)}, ctx);
(async () => {{
    await new Promise(r => setTimeout(r, 20));
    const fullHtml = created.innerHTML;
    if (!fullHtml.includes("⚡G:") || !fullHtml.includes("C:") || !fullHtml.includes(">w<")) {{
        throw new Error("Expected full tier: " + fullHtml);
    }}
    barWidth = 700; // avail = 600 -> active_only
    resizeCb();
    const activeOnlyHtml = created.innerHTML;
    if (!activeOnlyHtml.includes("⚡G:") || activeOnlyHtml.includes("C:") || !activeOnlyHtml.includes(">w<")) {{
        throw new Error("Expected active_only tier: " + activeOnlyHtml);
    }}
    barWidth = 500; // avail = 400 -> compact
    resizeCb();
    const compactHtml = created.innerHTML;
    if (!compactHtml.includes("⚡G:") || compactHtml.includes("C:") || compactHtml.includes(">w<")) {{
        throw new Error("Expected compact tier: " + compactHtml);
    }}
    const card = ctx.window.__AGY_QUOTA_STATE__.cardHtml;
    if (!card.includes("Claude / GPT") || !card.includes("Gemini")) {{
        throw new Error("Expected hover card to keep all models: " + card);
    }}
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_env_int_clamps_minimum_intervals(self) -> None:
        with patch.dict(os.environ, {"AGY_TEST_MIN_INT": "0"}):
            self.assertEqual(config._env_int("AGY_TEST_MIN_INT", 5, min_value=1), 1)
            self.assertEqual(config._env_int("AGY_TEST_MIN_INT", 5), 0)
        with patch.dict(os.environ, {"AGY_TEST_MIN_INT": "²"}):
            self.assertEqual(config._env_int("AGY_TEST_MIN_INT", 5, min_value=1), 5)

    def test_windows_cdp_scripts_include_common_start_menu(self) -> None:
        for script_name in ("enable-cdp.ps1", "disable-cdp.ps1"):
            ps_text = (ROOT / "scripts" / script_name).read_text(encoding="utf-8")
            self.assertIn("CommonStartMenu", ps_text)
            self.assertIn("StartMenu", ps_text)
            self.assertNotIn("Microsoft\\Windows\\Start Menu\\Programs", ps_text)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_hover_card_shows_aligned_limits_and_cleans_up(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

const byId = new Map();
const PILL = "agy-live-quota-pill", CARD = PILL + "-card";
const rect = { top: 4, bottom: 28, left: 900, right: 1200, height: 24, width: 300 };
const append = (el) => { byId.set(el.id, el); };
const makeEl = () => ({
  id: "", style: {}, innerHTML: "", title: "", offsetWidth: 340,
  getBoundingClientRect: () => rect,
  remove() { if (byId.get(this.id) === this) byId.delete(this.id); },
});
const barEl = { appendChild: append, getBoundingClientRect: () => ({ top: 0, height: 30, width: 1200 }) };
let observerCb = null;
const document = {
  head: { appendChild() {} }, body: { appendChild: append },
  getElementById: (id) => byId.get(id) || null,
  createElement: makeEl,
  querySelector(sel) {
    if (sel === '[data-testid="title-menu-bar"]') return barEl;
    if (sel.includes("model-selector-trigger")) return { getAttribute: () => "Select model, current: Claude Opus 5.5", innerText: "" };
    return null;
  },
  querySelectorAll: () => [],
};
const inMin = (m) => new Date(Date.now() + m * 60000 + 5000).toISOString();
const quota = { groups: [
  { displayName: "Gemini Models", description: "Gemini 4 Neon", buckets: [
    { window: "weekly", remainingFraction: 0, resetTime: inMin(219), description: "You have hit your weekly limit, upgrade" },
    { window: "5h", remainingFraction: 0.41, resetTime: inMin(200), disabled: true },
  ] },
  { displayName: "Claude and GPT models", description: "Claude Opus 5.5", buckets: [
    { window: "weekly", remainingFraction: 0.5, resetTime: inMin(6 * 1440 + 23 * 60) },
    { window: "5h", remainingFraction: 0, resetTime: inMin(292) },
  ] },
  { displayName: "<b>New</b> group", buckets: [{ window: "weekly", remainingFraction: 1 }] },
] };
const now = Date.now();
const window = {
  innerWidth: 1200, __APP_CONFIG__: { csrfToken: "t" },
  __AGY_UPDATE_NOTICE__: "Update <available>",
  // Both 5h buckets were draining fast, but neither may produce a pace warning now
  __AGY_QUOTA_STATE__: { history: { g5h: [{ t: now - 600000, pct: 90 }], c5h: [{ t: now - 600000, pct: 40 }] } },
};
const stalePill = makeEl(); stalePill.id = PILL; append(stalePill);
const staleCard = makeEl(); staleCard.id = CARD; append(staleCard);
const timeouts = new Map();
let nextTimerId = 1;
const sandbox = {
  window, document, Date, console,
  MutationObserver: class { constructor(cb) { observerCb = cb; } observe() {} disconnect() {} },
  requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
  setInterval() { return 1; }, clearInterval() {},
  setTimeout(fn, ms) { const id = nextTimerId++; timeouts.set(id, { fn, ms }); return id; },
  clearTimeout(id) { timeouts.delete(id); },
  fetch: async () => ({ ok: true, json: async () => ({ response: quota }) }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
(async () => {
  assert.equal(vm.runInNewContext(JS_CODE, sandbox), "OK");
  for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r));
  const pill = byId.get(PILL);
  assert.notEqual(pill, stalePill, "re-injection must drop handlers of the previous payload");
  assert.equal(byId.has(CARD), false, "card only exists while hovering");
  assert.ok(pill.innerHTML.includes("3:39h"), "weekly countdown under a day uses hours: " + pill.innerHTML);
  assert.equal(pill.title, "", "native tooltip must not overlap the card");

  pill.onmouseenter();
  const card = byId.get(CARD);
  const html = card.innerHTML;
  assert.ok(html.indexOf("Claude / GPT") < html.indexOf("Gemini"), "active group comes first");
  assert.equal(html.match(/>active</g).length, 1);
  for (const text of ["4h 52m", "6d 23h", "3h 39m", "Update &lt;available&gt;", "&lt;b&gt;New&lt;/b&gt; group"]) {
    assert.ok(html.includes(text), text + " missing in " + html);
  }
  assert.ok(!/upgrade|Runs out|NaN|undefined|<b>/.test(html), html);
  assert.equal(html.match(/opacity:0\.4/g).length, 1, "only the 5h row of the exhausted week is dimmed");
  assert.equal(card.style.left, "852px", "card stays inside the window");
  assert.equal(card.style.pointerEvents, "auto", "card is interactive so text can be selected/copied");
  assert.ok(card.style.cssText.includes("user-select: text"), "card text must be selectable");

  pill.onmouseleave();
  assert.equal(byId.has(CARD), true, "card stays open for 1s after mouseleave");
  const hideEntry = Array.from(timeouts.values()).find(t => t.ms === 1000);
  assert.ok(hideEntry, "hide timer must be 1 second");
  // Re-entering badge cancels hide timer so card stays open
  pill.onmouseenter();
  assert.equal(timeouts.size, 0, "re-entering badge must cancel pending hide timer");
  assert.equal(byId.has(CARD), true);
  // Leaving again and letting the timer expire closes the card
  pill.onmouseleave();
  for (const t of Array.from(timeouts.values())) t.fn();
  assert.equal(byId.has(CARD), false);

  vm.runInNewContext(JS_CODE, sandbox);
  assert.ok(byId.get(PILL).innerHTML.includes("3:39h"), "re-injection must not blank the badge while fetching");

  byId.get(PILL).onmouseenter();
  byId.delete(PILL);
  observerCb();
  assert.equal(byId.has(CARD), false, "card must not outlive the badge");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_fallback_model_detection_ignores_non_model_pro_words(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let badge = null;
let buttons = [{ innerText: "Open Project" }, { innerText: "Approve" }, { innerText: "Profile" }];
const barEl = { appendChild(c) { badge = c; }, getBoundingClientRect() { return { top: 0, height: 30, width: 1200 }; } };
const document = {
  head: { appendChild() {} },
  body: {},
  getElementById(id) { return id === "agy-live-quota-pill" ? badge : null; },
  createElement(tag) { return { tagName: tag, style: {}, innerHTML: "", title: "" }; },
  querySelector(sel) {
    if (sel === '[data-testid="title-menu-bar"]') return barEl;
    return null;
  },
  querySelectorAll(sel) { return sel === "button" ? buttons : []; },
};
const quota = {
  groups: [
    { displayName: "Gemini Models", description: "Gemini 4 Hydrogen",
      buckets: [{ window: "weekly", remainingFraction: 0.8, resetTime: "2026-12-12T00:00:00Z" }] },
    { displayName: "Claude and GPT models", description: "Claude Sonnet 5.5",
      buckets: [{ window: "weekly", remainingFraction: 0.5, resetTime: "2026-12-12T00:00:00Z" }] },
  ],
};
const intervals = [];
const sandbox = {
  window: { __APP_CONFIG__: { csrfToken: "t" } }, document, Date, console,
  MutationObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame() { return 1; }, cancelAnimationFrame() {},
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {}, setTimeout() { return 1; },
  fetch: async () => ({ ok: true, json: async () => ({ response: quota }) }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  assert.equal(vm.runInNewContext(JS_CODE, sandbox), "OK");
  await flush();
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "");

  buttons = [{ innerText: "Gemini 3 Pro" }];
  intervals[1].fn();
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "gemini");

  buttons = [{ innerText: "GPT-OSS 120B" }];
  intervals[1].fn();
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "claude");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_adaptive_layout_accounts_for_left_breadcrumb_and_split_view_siblings(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"""
const vm = require("vm");
let barWidth = 1000;
const breadcrumbWidth = 300;
const toolbarWidth = 164;
const badgeEl = {{
    id: "agy-live-quota-pill",
    style: {{}},
    innerHTML: "",
    title: "",
    parentElement: null,
}};
const leftEl = {{ getAttribute: () => null, getBoundingClientRect: () => ({{ width: breadcrumbWidth, height: 28, top: 11 }}) }};
const toolbarEl = {{ getAttribute: (n) => (n === "data-testid" ? "pane-titlebar-toolbar" : null), getBoundingClientRect: () => ({{ width: toolbarWidth, height: 28, top: 11 }}) }};
const spacerEl = {{ getAttribute: (n) => (n === "data-testid" ? "side-panel-drag-spacer" : null), getBoundingClientRect: () => ({{ width: 500, height: 40, top: 4 }}) }};
const barEl = {{
    children: [leftEl, spacerEl, toolbarEl],
    getBoundingClientRect: () => ({{ width: barWidth, height: 42, top: 4 }}),
    querySelector: (sel) => (sel.includes("pane-titlebar-toolbar") ? toolbarEl : null),
    insertBefore: (el) => {{ el.parentElement = barEl; }},
    appendChild: (el) => {{ el.parentElement = barEl; }},
}};
const modelBtn = {{ getAttribute: () => "Select model, current: Gemini 4 Hydrogen Medium." }};
let created = null;
let resizeCb = null;
const ctx = {{
    window: {{ innerWidth: 1920, __APP_CONFIG__: {{ csrfToken: "t" }} }},
    document: {{
        body: {{}},
        head: {{ appendChild: () => {{}} }},
        getElementById: (id) => (id === "agy-live-quota-pill" ? created : null),
        createElement: () => {{ created = badgeEl; return badgeEl; }},
        querySelector: (sel) => {{
            if (sel === '[data-testid="title-menu-bar"]') return barEl;
            if (sel.includes("Select model")) return modelBtn;
            return null;
        }},
    }},
    MutationObserver: class {{ observe() {{}} disconnect() {{}} }},
    ResizeObserver: class {{ constructor(cb) {{ resizeCb = cb; }} observe() {{}} disconnect() {{}} }},
    requestAnimationFrame: (fn) => {{ fn(); return 1; }},
    cancelAnimationFrame: () => {{}},
    setInterval: () => 1,
    clearInterval: () => {{}},
    setTimeout: () => 1,
    Date, Math, JSON,
    fetch: async () => ({{
        ok: true,
        json: async () => ({{
            response: {{
                groups: [
                    {{ displayName: "Gemini Models", description: "Gemini 4 Hydrogen", buckets: [{{ window: "weekly", remainingFraction: 0.4, resetTime: "" }}] }},
                    {{ displayName: "Claude and GPT models", description: "Claude Sonnet 5.5", buckets: [{{ window: "weekly", remainingFraction: 0.9, resetTime: "" }}] }},
                ],
            }},
        }}),
    }}),
}};
vm.runInNewContext({json.dumps(js_code)}, ctx);
(async () => {{
    await new Promise(r => setTimeout(r, 20));
    if (ctx.window.__AGY_QUOTA_STATE__.layoutTier !== "full") {{
        throw new Error("Expected full when freeSpace=536: " + ctx.window.__AGY_QUOTA_STATE__.layoutTier);
    }}
    barWidth = 800; // freeSpace = 800 - 164 - 300 = 336 -> active_only
    resizeCb();
    if (ctx.window.__AGY_QUOTA_STATE__.layoutTier !== "active_only") {{
        throw new Error("Expected active_only when freeSpace=336: " + ctx.window.__AGY_QUOTA_STATE__.layoutTier);
    }}
    barWidth = 650; // freeSpace = 650 - 164 - 300 = 186 -> compact
    resizeCb();
    if (ctx.window.__AGY_QUOTA_STATE__.layoutTier !== "compact") {{
        throw new Error("Expected compact when freeSpace=186: " + ctx.window.__AGY_QUOTA_STATE__.layoutTier);
    }}
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    @unittest.skipUnless(shutil.which("node"), "node is required for the headless DOM test")
    def test_adaptive_layout_ignores_flex_grow_announcement_slot(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"""
const vm = require("vm");
const badgeEl = {{
    id: "agy-live-quota-pill",
    style: {{}},
    innerHTML: "",
    title: "",
    parentElement: null,
}};
const leftEl = {{ className: "flex items-center", getAttribute: () => null, getBoundingClientRect: () => ({{ width: 8, height: 28, top: 11 }}) }};
const announcementEl = {{ className: "flex-1 min-w-0 py-0.5", getAttribute: (n) => (n === "data-testid" ? "titlebar-service-announcement-slot" : null), getBoundingClientRect: () => ({{ width: 1005, height: 28, top: 11 }}) }};
const genericFlexEl = {{ className: "grow", getAttribute: () => null, getBoundingClientRect: () => ({{ width: 200, height: 28, top: 11 }}) }};
const toolbarEl = {{ className: "shrink-0", getAttribute: (n) => (n === "data-testid" ? "pane-titlebar-toolbar" : null), getBoundingClientRect: () => ({{ width: 136, height: 28, top: 11 }}) }};
const barEl = {{
    children: [leftEl, badgeEl, announcementEl, genericFlexEl, toolbarEl],
    getBoundingClientRect: () => ({{ width: 1482, height: 42, top: 4 }}),
    querySelector: (sel) => (sel.includes("pane-titlebar-toolbar") ? toolbarEl : null),
    insertBefore: (el) => {{ el.parentElement = barEl; }},
    appendChild: (el) => {{ el.parentElement = barEl; }},
}};
let created = null;
const ctx = {{
    window: {{
        innerWidth: 1920,
        __APP_CONFIG__: {{ csrfToken: "t" }},
        getComputedStyle: (el) => ({{ flexGrow: (el === announcementEl || el === genericFlexEl) ? "1" : "0" }}),
    }},
    document: {{
        body: {{}},
        head: {{ appendChild: () => {{}} }},
        getElementById: (id) => (id === "agy-live-quota-pill" ? created : null),
        createElement: () => {{ created = badgeEl; return badgeEl; }},
        querySelector: (sel) => (sel === '[data-testid="title-menu-bar"]' ? barEl : null),
        querySelectorAll: () => [],
    }},
    MutationObserver: class {{ observe() {{}} disconnect() {{}} }},
    ResizeObserver: class {{ observe() {{}} disconnect() {{}} }},
    requestAnimationFrame: (fn) => {{ fn(); return 1; }},
    cancelAnimationFrame: () => {{}},
    setInterval: () => 1,
    clearInterval: () => {{}},
    setTimeout: () => 1,
    Date, Math, JSON,
    fetch: async () => ({{
        ok: true,
        json: async () => ({{
            response: {{
                groups: [
                    {{ displayName: "Gemini Models", description: "Gemini 4 Neon", buckets: [{{ window: "weekly", remainingFraction: 0.8, resetTime: "" }}] }},
                    {{ displayName: "Claude and GPT models", description: "Claude Sonnet 5.5", buckets: [{{ window: "weekly", remainingFraction: 0.9, resetTime: "" }}] }},
                ],
            }},
        }}),
    }}),
}};
vm.runInNewContext({json.dumps(js_code)}, ctx);
(async () => {{
    await new Promise(r => setTimeout(r, 20));
    if (ctx.window.__AGY_QUOTA_STATE__.layoutTier !== "full") {{
        throw new Error("Expected full on 1482px bar with flex-1 announcement slot, got: " + ctx.window.__AGY_QUOTA_STATE__.layoutTier);
    }}
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
