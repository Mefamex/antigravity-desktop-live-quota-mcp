"""Token fallback for reloaded windows, where `__APP_CONFIG__.csrfToken` is empty (#28)."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from src.detect.tokens import _extract_token_from_cdp

QUOTA_JS = Path(__file__).resolve().parent.parent / "src" / "ui" / "js" / "03_quota.js"

WINDOWS = {
    "fresh": ({"csrfToken": "app"}, "stored", "#t=boot", "app"),
    "reloaded": ({"csrfToken": ""}, "stored", "", "stored"),
    "older app": ({}, None, "#t=boot", "boot"),
    "storage blocked": ({}, "throw", "#t=boot", "boot"),
}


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
        ["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


@unittest.skipUnless(shutil.which("node"), "node is required to run the JS expressions")
class TestSessionTokenFallback(unittest.TestCase):
    def test_cdp_token_expression(self) -> None:
        sent: list[str] = []

        def fake_evaluate(_url, expr):
            sent.append(expr)
            return {}

        with patch("src.cdp_client.cdp_evaluate", fake_evaluate):
            _extract_token_from_cdp(lambda: [{"webSocketDebuggerUrl": "ws://x"}])

        for name, (config, stored, url_hash, expected) in WINDOWS.items():
            with self.subTest(name):
                script = _window_js(config, stored, url_hash) + f"console.log({sent[0]});"
                self.assertEqual(_node(script), expected)

    def test_badge_sends_the_stored_token(self) -> None:
        source = QUOTA_JS.read_text(encoding="utf-8")
        start = source.index("async function fetchQuotaFromLocalServer")
        fn_head = source[start : source.index("const bodyStr", start)]
        # Run only the token lookup at the top of the fetch function.
        lookup = fn_head[fn_head.index("try {") + len("try {") :]
        for name, (config, stored, url_hash, expected) in WINDOWS.items():
            # The badge never sends the single-use `#t=` bootstrap token.
            expected = "" if expected == "boot" else expected
            with self.subTest(name):
                script = _window_js(config, stored, url_hash) + lookup + "\nconsole.log(token);"
                self.assertEqual(_node(script), expected)


if __name__ == "__main__":
    unittest.main()
