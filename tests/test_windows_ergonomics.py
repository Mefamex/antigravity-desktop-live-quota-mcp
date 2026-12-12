"""
Regression & feature tests for Windows ergonomics, CDP fast-path diagnostics,
AGY_LOG_FILE / pythonw safety, and one-command Windows installation (Issue #9).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src import discovery, logger as agy_logger, self_update, windows_setup


class TestCdpDiagnoseFastPath(unittest.TestCase):
    def test_diagnose_cdp_status_fast_path_skips_process_scan_when_pages_live(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            port_file = Path(tmp) / "DevToolsActivePort"
            port_file.write_text("51304\n/devtools/browser/abc\n", encoding="utf-8")
            fake_pages = [{"id": "p1", "type": "page", "title": "Antigravity", "webSocketDebuggerUrl": "ws://127.0.0.1:51304/devtools/page/1"}]
            with patch.object(config, "DEVTOOLS_PORT_FILE", port_file), \
                    patch.dict(os.environ, {"AGY_BROWSER_ACTIVE_PORT_FILE": ""}, clear=False), \
                    patch.object(discovery, "_fetch_cdp_targets_on_port", return_value=fake_pages) as mock_fetch, \
                    patch.object(discovery, "get_antigravity_desktop_process_info") as mock_proc:
                diag = discovery.diagnose_cdp_status()

            mock_fetch.assert_called_once_with(51304)
            mock_proc.assert_not_called()
            self.assertTrue(diag["cdp_available"])
            self.assertEqual(diag["reason"], "ok")
            self.assertEqual(diag["cdp_port"], 51304)
            self.assertEqual(diag["targets_count"], 1)
            self.assertTrue(diag["antigravity_running"])
            self.assertTrue(diag["has_remote_debugging_flag"])

    def test_diagnose_cdp_status_falls_back_to_process_scan_when_port_dead(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            port_file = Path(tmp) / "DevToolsActivePort"
            port_file.write_text("51304\n", encoding="utf-8")
            fake_proc = {
                "running": True,
                "pid": 9999,
                "has_remote_debugging_flag": True,
                "explicit_debug_port": None,
            }
            with patch.object(config, "DEVTOOLS_PORT_FILE", port_file), \
                    patch.dict(os.environ, {"AGY_BROWSER_ACTIVE_PORT_FILE": "", "AGY_BROWSER_WS_URL": ""}, clear=False), \
                    patch.object(discovery, "_fetch_cdp_targets_on_port", return_value=[]), \
                    patch.object(discovery, "get_antigravity_desktop_process_info", return_value=fake_proc) as mock_proc:
                diag = discovery.diagnose_cdp_status()

            mock_proc.assert_called_once()
            self.assertFalse(diag["cdp_available"])
            self.assertEqual(diag["reason"], "cdp_unreachable_or_no_pages")
            self.assertEqual(diag["antigravity_pid"], 9999)


class TestLoggerWindowsSafety(unittest.TestCase):
    def test_logger_supports_agy_log_file_when_stderr_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "watcher.log"
            logger_name = "test_pythonw_file_logger"
            existing = logging.getLogger(logger_name)
            existing.handlers.clear()
            try:
                with patch.object(agy_logger.sys, "stderr", None), \
                        patch.dict(os.environ, {"AGY_LOG_FILE": str(log_path)}, clear=False):
                    log = agy_logger.get_logger(logger_name)
                    log.info("pythonw test message — UTF8")
                    for h in list(log.handlers):
                        h.flush()
                        h.close()
                content = log_path.read_text(encoding="utf-8")
                self.assertIn("pythonw test message — UTF8", content)
            finally:
                for h in list(existing.handlers):
                    h.close()
                existing.handlers.clear()

    def test_log_file_handler_is_shared_and_survives_failed_rollover(self) -> None:
        names = ("test_shared_file_a", "test_shared_file_b")
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "shared.log"
            handler = None
            try:
                with patch.object(agy_logger.sys, "stderr", None), \
                        patch.dict(os.environ, {"AGY_LOG_FILE": str(log_path)}, clear=False):
                    log_a, log_b = (agy_logger.get_logger(n) for n in names)
                self.assertEqual(len(log_a.handlers), 1)
                handler = log_a.handlers[0]
                self.assertIs(handler, log_b.handlers[0])

                handler.maxBytes = 10  # every record now asks for a rollover
                log_a.warning("first")
                # Windows: renaming a file another process has open raises PermissionError
                with patch("logging.handlers.os.rename", side_effect=PermissionError("in use")):
                    log_a.warning("second")
                    log_b.warning("third")
                handler.flush()
                content = log_path.read_text(encoding="utf-8")
                for word in ("first", "second", "third"):
                    self.assertIn(word, content)
            finally:
                for n in names:
                    logging.getLogger(n).handlers.clear()
                if handler is not None:
                    handler.close()
                    agy_logger._FILE_HANDLERS.clear()

    def test_logger_uses_null_handler_when_stderr_none_and_no_log_file(self) -> None:
        logger_name = "test_pythonw_null_logger"
        existing = logging.getLogger(logger_name)
        existing.handlers.clear()
        try:
            with patch.object(agy_logger.sys, "stderr", None), \
                    patch.object(config, "LOG_FILE", ""), \
                    patch.dict(os.environ, {"AGY_LOG_FILE": ""}, clear=False):
                log = agy_logger.get_logger(logger_name)
                self.assertEqual(len(log.handlers), 1)
                self.assertIsInstance(log.handlers[0], logging.NullHandler)
                log.warning("should not raise")
        finally:
            existing.handlers.clear()


class TestWindowsInstallerAndConfig(unittest.TestCase):
    def test_register_mcp_config_preserves_siblings_env_and_migrates_legacy_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "mcp_config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "context7": {"url": "https://mcp.context7.com/mcp"},
                            "antigravity-quota": {
                                "command": "python",
                                "args": ["old.py"],
                                "env": {"AGY_LOG_LEVEL": "DEBUG"},
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            res = windows_setup.register_mcp_config(
                repo_dir=ROOT,
                mcp_config_path=cfg_path,
                python_exe=r"C:\Python313\python.exe",
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["preserved_env"])
            self.assertTrue(Path(res["backup_path"]).is_file())

            saved = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertIn("context7", saved["mcpServers"])
            self.assertNotIn("antigravity-quota", saved["mcpServers"])
            entry = saved["mcpServers"][config.SERVER_NAME]
            self.assertEqual(entry["command"], r"C:\Python313\python.exe")
            self.assertEqual(entry["args"], ["-B", str((ROOT / "main.py").resolve())])
            self.assertEqual(entry["env"], {"AGY_LOG_LEVEL": "DEBUG"})

    def test_register_mcp_config_refuses_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "mcp_config.json"
            cfg_path.write_text("{not valid json", encoding="utf-8")
            res = windows_setup.register_mcp_config(repo_dir=ROOT, mcp_config_path=cfg_path)
            self.assertFalse(res["ok"])
            self.assertEqual(cfg_path.read_text(encoding="utf-8"), "{not valid json")

    def test_register_mcp_config_accepts_bom_and_refuses_non_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "mcp_config.json"
            cfg_path.write_text('{"mcpServers": {"other": {"command": "x"}}}', encoding="utf-8-sig")
            res = windows_setup.register_mcp_config(repo_dir=ROOT, mcp_config_path=cfg_path)
            self.assertTrue(res["ok"], res)
            self.assertIn("other", json.loads(cfg_path.read_text(encoding="utf-8"))["mcpServers"])

            legacy = '{"mcpServers": {"ş": {}}}'.encode("cp1254")
            cfg_path.write_bytes(legacy)
            res = windows_setup.register_mcp_config(repo_dir=ROOT, mcp_config_path=cfg_path)
            self.assertFalse(res["ok"])
            self.assertEqual(cfg_path.read_bytes(), legacy)

    def test_install_windows_rejects_non_win32(self) -> None:
        with patch.object(windows_setup.sys, "platform", "linux"):
            res = windows_setup.install_windows()
        self.assertFalse(res["ok"])
        self.assertIn("only supported on Windows", res["error"])

    def test_install_windows_orchestrates_mcp_cdp_and_startup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "mcp_config.json"
            ok_proc = MagicMock(returncode=0, stdout="[SUCCESS] Created", stderr="")
            with patch.object(windows_setup.sys, "platform", "win32"), \
                    patch.object(windows_setup, "enable_cdp_windows", return_value={"ok": True, "patched": ["a.lnk"]}) as mock_cdp, \
                    patch.object(windows_setup.subprocess, "run", return_value=ok_proc) as mock_run:
                res = windows_setup.install_windows(
                    repo_dir=ROOT,
                    mcp_config_path=cfg_path,
                    enable_cdp=True,
                    install_startup=True,
                )
            self.assertTrue(res["ok"], res)
            mock_cdp.assert_called_once()
            mock_run.assert_called_once()
            self.assertTrue(cfg_path.is_file())


class TestStartupLauncherAndSelfUpdate(unittest.TestCase):
    def test_install_windows_startup_cmd_resolves_pythonw_and_skips_windowsapps(self) -> None:
        cmd_text = (ROOT / "scripts" / "install-windows-startup.cmd").read_text(encoding="utf-8")
        self.assertIn("PYTHONW_PATH", cmd_text)
        self.assertIn("WindowsApps", cmd_text)
        self.assertIn("--watch-only", cmd_text)

    def test_refresh_startup_launcher_passes_pythonw_path_when_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            appdata = tmp_path / "AppData"
            startup = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            startup.mkdir(parents=True)
            (startup / "antigravity-live-quota-mcp.vbs").write_text("old", encoding="utf-8")
            repo = tmp_path / "repo"
            (repo / "scripts").mkdir(parents=True)
            (repo / "scripts" / "install-windows-startup.cmd").write_text("@echo off", encoding="utf-8")
            fake_py_dir = tmp_path / "py"
            fake_py_dir.mkdir()
            fake_pythonw = fake_py_dir / "pythonw.exe"
            fake_pythonw.write_bytes(b"")

            ok = MagicMock(returncode=0, stdout="", stderr="")
            with patch.object(self_update.sys, "platform", "win32"), \
                    patch.object(self_update, "_resolve_pythonw_path", return_value=str(fake_pythonw)), \
                    patch.dict(os.environ, {"APPDATA": str(appdata)}), \
                    patch.object(self_update.subprocess, "run", return_value=ok) as run:
                self.assertTrue(self_update._refresh_windows_startup_launcher(repo))

            _, kwargs = run.call_args
            self.assertEqual(kwargs["env"]["PYTHONW_PATH"], str(fake_pythonw))


if __name__ == "__main__":
    unittest.main()
