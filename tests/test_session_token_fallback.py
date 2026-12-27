"""Token sources for reloaded and multiple windows, where one value may be empty or stale (#28)."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from src import discovery, quota_client
from src.detect.tokens import _extract_tokens_from_cdp

QUOTA_JS = Path(__file__).resolve().parent.parent / "src" / "ui" / "js" / "03_quota.js"


def _window_js(config, stored, url_hash) -> str:
    getter = (
        "() => { throw new Error('SecurityError'); }"
        if stored == "throw"
        else f"(k) => k === 'agy_session_csrf_token' ? {json.dumps(stored)} : null"
    )
    return (
        f"const window = {{ __APP_CONFIG__: {json.dumps(config)}, "
        f"localStorage: {{ getItem: {getter} }}, location: {{ hash: {json.dumps(url_hash)} }} }};\n"
    )


def _node(script: str) -> str:
    proc = subprocess.run(
        ["node", "-"], input=script, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.rstrip("\r\n")


@unittest.skipUnless(shutil.which("node"), "node is required to run the JS expressions")
class TestCdpTokenCandidates(unittest.TestCase):
    def _collect(self, *windows, page_urls=(), ls_ports=()) -> list[str]:
        """Runs the real JS expression once per fake window."""

        def fake_evaluate(url, expr):
            script = _window_js(*windows[int(url)]) + f"process.stdout.write({expr});"
            return {"result": {"result": {"value": _node(script)}}}

        pages = [{"webSocketDebuggerUrl": str(i)} for i in range(len(windows))]
        for page, url in zip(pages, page_urls):
            page["url"] = url
        with patch("src.cdp_client.cdp_evaluate", fake_evaluate):
            return _extract_tokens_from_cdp(lambda: pages, ls_ports)

    def test_single_window_order(self) -> None:
        self.assertEqual(
            self._collect(({"csrfToken": "app"}, "stored", "#t=boot")), ["app", "stored", "boot"]
        )
        self.assertEqual(self._collect(({"csrfToken": ""}, "stored", "")), ["stored"])
        self.assertEqual(self._collect(({}, "throw", "#t=boot")), ["boot"])

    def test_fresh_window_token_wins_over_earlier_stale_storage(self) -> None:
        self.assertEqual(
            self._collect(({"csrfToken": ""}, "stale", ""), ({"csrfToken": "fresh"}, "stale", "")),
            ["fresh", "stale"],
        )

    def test_own_language_server_window_goes_first(self) -> None:
        windows = (({"csrfToken": "ssh-app"}, "ssh-stored", ""), ({"csrfToken": ""}, "local", ""))
        urls = ("http://127.0.0.1:6000/", "http://127.0.0.1:5000/")
        self.assertEqual(
            self._collect(*windows, page_urls=urls, ls_ports=[5000, 5001]), ["local", "ssh-app", "ssh-stored"]
        )
        # No window on a known port (or an unreadable URL): the usual order, nothing dropped.
        for bad_urls in (urls, ("http://127.0.0.1:x/", "")):
            self.assertEqual(
                self._collect(*windows, page_urls=bad_urls, ls_ports=[7000]), ["ssh-app", "ssh-stored", "local"]
            )

    def test_blank_values_are_skipped(self) -> None:
        self.assertEqual(self._collect(({"csrfToken": "   "}, " stored ", "")), ["stored"])
        self.assertEqual(self._collect(({"csrfToken": " "}, "  ", "")), [])


class TestRejectedCandidate(unittest.TestCase):
    def test_next_candidate_is_tried_and_cached(self) -> None:
        processes = [(7, "language_server --read_host_bridge_token_from_stdin")]
        sent: list[str] = []

        def fake_rpc(_port, _scheme, token, **_kwargs):
            sent.append(token)
            return {"response": {"groups": []}} if token == "good" else None

        with patch.object(
            discovery, "_discover_server_processes_and_ports", return_value=(processes, {7: [5000]})
        ), patch.object(
            discovery, "_extract_tokens_from_cdp", return_value=["stale", "good"]
        ), patch.object(quota_client, "_call_rpc_single", fake_rpc), patch.object(
            quota_client, "_CACHED_ENDPOINT", None
        ):
            quota_client.fetch_live_quota()
            self.assertEqual(quota_client._CACHED_ENDPOINT, (7, 5000, "http", "good"))
        self.assertEqual(sent, ["stale", "good"])


@unittest.skipUnless(shutil.which("node"), "node is required to run the badge code")
class TestBadgeTokenHeader(unittest.TestCase):
    def test_header_sent_by_the_real_fetch_function(self) -> None:
        source = QUOTA_JS.read_text(encoding="utf-8")
        function = source[source.index("async function fetchQuotaFromLocalServer") :]
        cases = [
            (({"csrfToken": "app"}, "stored", ""), "app"),
            (({"csrfToken": ""}, "stored", ""), "stored"),
            (({"csrfToken": "  "}, " stored ", ""), "stored"),
            # The single-use `#t=` bootstrap token is never sent by the badge.
            (({}, None, "#t=boot"), ""),
            (({}, "throw", ""), ""),
        ]
        for window, expected in cases:
            with self.subTest(window=window):
                script = (
                    _window_js(*window)
                    + "const state = {};\n"
                    + "const fetch = async (_path, opts) => {\n"
                    + "  process.stdout.write(opts.headers['X-Codeium-Csrf-Token']);\n"
                    + "  return { ok: true, json: async () => ({ response: {} }) };\n};\n"
                    + function
                    + "\nfetchQuotaFromLocalServer();\n"
                )
                self.assertEqual(_node(script), expected)


if __name__ == "__main__":
    unittest.main()
