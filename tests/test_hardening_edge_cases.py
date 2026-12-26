"""
Hardening & edge-case regression tests for scratch cleaner symlink safety,
CDP WebSocket deadline / HTTP 101 validation, and defensive quota parsing.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src import cdp_client, discovery, quota_client, scratch_cleaner


def _build_server_text_frame(text: str) -> bytes:
    payload = text.encode("utf-8")
    length = len(payload)
    header = bytearray([0x81])
    if length <= 125:
        header.append(length)
    elif length <= 65535:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload


class TestScratchCleanerSymlinkSafety(unittest.TestCase):
    def test_clean_scratch_deletes_real_files_and_skips_symlinked_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            brain = tmp_path / "brain"
            session = brain / "conv-1"
            scratch = session / "scratch"
            nested = scratch / "sub"
            nested.mkdir(parents=True)
            real_file = nested / "temp.txt"
            real_file.write_text("hello", encoding="utf-8")

            outside = tmp_path / "outside_secret.txt"
            outside.write_text("keep me", encoding="utf-8")

            # Also create a fake symlinked file path and patch Path.is_symlink for it
            # so this test verifies symlink skipping even on Windows without SeCreateSymbolicLinkPrivilege.
            guarded_file = scratch / "linked_secret.txt"
            guarded_file.write_text("do not delete", encoding="utf-8")
            orig_is_symlink = Path.is_symlink

            def fake_is_symlink(p: Path) -> bool:
                if p == guarded_file:
                    return True
                return orig_is_symlink(p)

            with patch.object(Path, "is_symlink", fake_is_symlink):
                res = scratch_cleaner.clean_scratch_cache(brain_dir=brain, older_than_hours=0.0, dry_run=False)

            self.assertTrue(res["ok"], res)
            self.assertEqual(res["deleted_files_count"], 1)
            self.assertFalse(real_file.exists())
            self.assertFalse(nested.exists())
            self.assertTrue(guarded_file.exists())
            self.assertTrue(outside.exists())

    @unittest.skipUnless(sys.platform == "win32", "NTFS directory junctions are Windows-only")
    def test_clean_scratch_never_follows_windows_ntfs_junction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            outside = tmp_path / "outside_project"
            outside.mkdir()
            secret = outside / "important.txt"
            secret.write_text("keep safe", encoding="utf-8")

            brain = tmp_path / "brain"
            scratch = brain / "conv-junc" / "scratch"
            scratch.mkdir(parents=True)
            real_tmp = scratch / "tmp.log"
            real_tmp.write_text("bye", encoding="utf-8")

            junction = scratch / "linked_project"
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
                check=True,
                capture_output=True,
            )
            try:
                res = scratch_cleaner.clean_scratch_cache(brain_dir=brain, older_than_hours=0.0, dry_run=False)
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["deleted_files_count"], 1)
                self.assertFalse(real_tmp.exists())
                self.assertTrue(secret.exists(), "NTFS junction target file must never be deleted!")
            finally:
                subprocess.run(["cmd", "/c", "rmdir", str(junction)], capture_output=True)


class TestCdpClientHardening(unittest.TestCase):
    def test_cdp_evaluate_rejects_non_101_status_containing_101_in_reason(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)

        def handle() -> None:
            try:
                conn, _ = srv.accept()
                with conn:
                    conn.recv(4096)
                    conn.sendall(
                        b"HTTP/1.1 200 OK 101\r\n"
                        b"Sec-WebSocket-Accept: dummy\r\n\r\n"
                    )
            finally:
                srv.close()

        t = threading.Thread(target=handle, daemon=True)
        t.start()
        try:
            with self.assertRaises(ConnectionError):
                cdp_client.cdp_evaluate(f"ws://127.0.0.1:{port}/devtools/page/1", "1+1")
        finally:
            t.join(timeout=3)

    def test_cdp_evaluate_enforces_total_deadline_under_event_flood(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(1)
        stop = threading.Event()

        def handle() -> None:
            try:
                conn, _ = srv.accept()
                with conn:
                    req = conn.recv(4096).decode("iso-8859-1", errors="ignore")
                    ws_key = ""
                    for line in req.split("\r\n"):
                        if line.lower().startswith("sec-websocket-key:"):
                            ws_key = line.split(":", 1)[1].strip()
                    accept = cdp_client._compute_ws_accept(ws_key)
                    conn.sendall(
                        (
                            "HTTP/1.1 101 Switching Protocols\r\n"
                            "Upgrade: websocket\r\n"
                            "Connection: Upgrade\r\n"
                            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                        ).encode("ascii")
                    )
                    conn.recv(4096)
                    event_frame = _build_server_text_frame(json.dumps({"method": "Runtime.consoleAPICalled"}))
                    while not stop.is_set():
                        try:
                            conn.sendall(event_frame)
                        except OSError:
                            break
                        time.sleep(0.05)
            finally:
                srv.close()

        t = threading.Thread(target=handle, daemon=True)
        t.start()
        try:
            with patch.object(config, "NETWORK_TIMEOUT_SEC", 0.2):
                start = time.monotonic()
                with self.assertRaises((TimeoutError, socket.timeout)):
                    cdp_client.cdp_evaluate(f"ws://127.0.0.1:{port}/devtools/page/1", "1+1")
                elapsed = time.monotonic() - start
            self.assertLess(elapsed, 4.0)
        finally:
            stop.set()
            t.join(timeout=3)


class TestQuotaParserDefensiveness(unittest.TestCase):
    def test_parse_quota_response_handles_nulls_nan_and_out_of_range(self) -> None:
        raw = {
            "response": {
                "groups": [
                    None,
                    {
                        "displayName": "Gemini Models",
                        "description": None,
                        "buckets": [
                            None,
                            {"bucketId": "g-w", "window": "weekly", "remainingFraction": None},
                            {"bucketId": "g-5h", "window": "5h", "remainingFraction": -0.25},
                        ],
                    },
                    {
                        "displayName": "Claude and GPT models",
                        "buckets": [
                            {"bucketId": "c-w", "window": "weekly", "remainingFraction": float("nan")},
                            {"bucketId": "c-5h", "window": "5h", "remainingFraction": 1.75},
                        ],
                    },
                    {
                        "displayName": "Malformed",
                        "buckets": None,
                    },
                ]
            }
        }
        report = quota_client._parse_quota_response(raw)
        self.assertTrue(report.ok)
        self.assertEqual(report.gemini_weekly_pct, 100)
        self.assertEqual(report.gemini_5h_pct, 0)
        self.assertEqual(report.claude_weekly_pct, 100)
        self.assertEqual(report.claude_5h_pct, 100)

    def test_parse_quota_response_handles_non_dict_response(self) -> None:
        report = quota_client._parse_quota_response({"response": None})
        self.assertTrue(report.ok)
        self.assertEqual(report.groups, [])

    def test_parse_quota_response_normalizes_null_bucket_strings_to_empty(self) -> None:
        raw = {
            "response": {
                "groups": [
                    {
                        "displayName": "Gemini Models",
                        "buckets": [
                            {
                                "bucketId": None,
                                "displayName": None,
                                "window": "5h",
                                "remainingFraction": 0.5,
                                "resetTime": None,
                                "description": None,
                            }
                        ],
                    }
                ]
            }
        }
        report = quota_client._parse_quota_response(raw)
        bucket = report.groups[0].buckets[0]
        self.assertEqual(bucket.bucket_id, "")
        self.assertEqual(bucket.display_name, "")
        self.assertEqual(bucket.reset_time, "")
        self.assertEqual(bucket.description, "")


class TestTokenUnavailableWithoutWindow(unittest.TestCase):
    def test_masked_log_token_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "main.log").write_text(
                "Loading Hub window URL: https://127.0.0.1:42002/#t=REDACTED\n", encoding="utf-8"
            )
            self.assertEqual(discovery._extract_from_logs(Path(tmp)), ([42002], ""))

    def test_closed_window_is_explained_and_keeps_cached_endpoint(self) -> None:
        cached = (1234, 51234, "https", "tok")
        for running, text, kept in ((True, "Open an Antigravity Desktop window", cached),
                                    (False, "No running Antigravity", None)):
            with self.subTest(running=running), \
                    patch.object(quota_client, "_CACHED_ENDPOINT", cached), \
                    patch.object(quota_client, "_call_rpc_single", return_value=None), \
                    patch.object(quota_client, "discover_language_servers", return_value=[]), \
                    patch.object(quota_client, "is_language_server_running", return_value=running):
                report = quota_client.fetch_live_quota()
                self.assertFalse(report.ok)
                self.assertIn(text, report.error)
                self.assertEqual(quota_client._CACHED_ENDPOINT, kept)

    def test_is_language_server_running_reuses_recent_discovery_scan(self) -> None:
        from src import discovery
        with patch.object(
            discovery,
            "_discover_server_processes_and_ports",
            return_value=([(4321, "language_server --read_host_bridge_token_from_stdin")], {}),
        ) as scan_mock, \
                patch.object(discovery, "_extract_tokens_from_cdp", return_value=[]), \
                patch.object(discovery, "_extract_from_logs", return_value=([], "")):
            self.assertEqual(discovery.discover_language_servers(), [])
            self.assertTrue(discovery.is_language_server_running())
            self.assertEqual(scan_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
