from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src import update_check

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


if __name__ == "__main__":
    unittest.main()
