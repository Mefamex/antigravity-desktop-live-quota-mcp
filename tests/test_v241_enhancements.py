"""
Unit tests for Antigravity 2.41+ compatibility enhancements:
1. Default TARGET_BAR_SELECTOR (`@container/titlebar`) with split-view priority.
2. Optional `bankedResets` & `overageInfo.enabled` parsing and hover card rendering.
3. `RetrieveUserQuotaSummary` -> `GetUserQuotaSummary` RPC fallback (Python + JS).
4. Dynamic hover card group titles (`formatGroupTitle`).
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import config
from src import quota_client
from src.ui_payload import build_injection_js


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *_args) -> bool:
        return False


class TestQuotaRpcFallbackAndExtras(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_active_path = quota_client._ACTIVE_RPC_PATH
        quota_client._ACTIVE_RPC_PATH = quota_client.PRIMARY_RPC_PATH

    def tearDown(self) -> None:
        quota_client._ACTIVE_RPC_PATH = self._orig_active_path

    def test_rpc_falls_back_on_501_and_remembers_endpoint(self) -> None:
        calls: list[str] = []
        summary_payload = {
            "summary": {
                "response": {
                    "groups": [
                        {
                            "displayName": "Gemini Models",
                            "buckets": [
                                {"window": "weekly", "remainingFraction": 0.8},
                                {"window": "5h", "remainingFraction": 0.9},
                            ],
                        }
                    ],
                    "bankedResets": [
                        {
                            "resetId": "r1",
                            "displayLabel": "Weekly Reset Pass",
                            "expireTime": "2026-12-25T00:00:00Z",
                            "claimable": True,
                            "remainingCount": "2",
                            "bucketIds": ["gemini-weekly", None],
                        }
                    ],
                },
                "overageInfo": {"enabled": True},
            }
        }

        def fake_urlopen(req, timeout=2.0, context=None):
            calls.append(req.full_url)
            if req.full_url.endswith("RetrieveUserQuotaSummary"):
                raise urllib.error.HTTPError(
                    req.full_url,
                    501,
                    "Not Implemented",
                    hdrs=None,
                    fp=io.BytesIO(b'{"code":"unimplemented"}'),
                )
            return _FakeHttpResponse(summary_payload)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            raw = quota_client._call_rpc_single(41000, "http", "tok", force_refresh=False)
            self.assertIsNotNone(raw)
            self.assertEqual(len(calls), 2)
            self.assertTrue(calls[0].endswith("RetrieveUserQuotaSummary"))
            self.assertTrue(calls[1].endswith("GetUserQuotaSummary"))
            self.assertEqual(quota_client._ACTIVE_RPC_PATH, quota_client.FALLBACK_RPC_PATH)

            # Second call should go directly to the remembered fallback endpoint.
            raw2 = quota_client._call_rpc_single(41000, "http", "tok", force_refresh=False)
            self.assertIsNotNone(raw2)
            self.assertEqual(len(calls), 3)
            self.assertTrue(calls[2].endswith("GetUserQuotaSummary"))

        report = quota_client._parse_quota_response(raw)
        self.assertTrue(report.ok)
        self.assertEqual(report.gemini_weekly_pct, 80)
        self.assertEqual(report.gemini_5h_pct, 90)
        self.assertTrue(report.overage_enabled)
        self.assertEqual(len(report.banked_resets), 1)
        self.assertEqual(report.banked_resets[0].remaining_count, 2)
        self.assertTrue(report.banked_resets[0].claimable)
        self.assertEqual(report.banked_resets[0].bucket_ids, ["gemini-weekly"])
        compact = report.format_compact()
        self.assertIn("Banked resets: 2", compact)
        self.assertIn("Overage: ON", compact)

    def test_rpc_does_not_fallback_on_connection_error_or_500(self) -> None:
        calls: list[str] = []

        def fake_conn_refused(req, timeout=2.0, context=None):
            calls.append(req.full_url)
            raise urllib.error.URLError("connection refused")

        with mock.patch("urllib.request.urlopen", side_effect=fake_conn_refused):
            self.assertIsNone(quota_client._call_rpc_single(41000, "http", "tok"))
        self.assertEqual(len(calls), 1)

        calls.clear()

        def fake_500(req, timeout=2.0, context=None):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(
                req.full_url,
                500,
                "Internal Server Error",
                hdrs=None,
                fp=io.BytesIO(b'{"code":"internal"}'),
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_500):
            self.assertIsNone(quota_client._call_rpc_single(41000, "http", "tok"))
        self.assertEqual(len(calls), 1)

    def test_parse_banked_resets_defensive_types(self) -> None:
        raw = {
            "response": {
                "groups": [],
                "bankedResets": [
                    "not-a-dict",
                    None,
                    {
                        "resetId": None,
                        "displayLabel": None,
                        "remainingCount": True,
                        "claimable": "yes",
                        "bucketIds": "bad",
                    },
                    {
                        "resetId": "r2",
                        "displayLabel": "Bonus",
                        "remainingCount": -5,
                        "claimable": False,
                    },
                ],
            },
            "overageInfo": {"enabled": "true"},
        }
        report = quota_client._parse_quota_response(raw)
        self.assertFalse(report.overage_enabled)
        self.assertEqual(len(report.banked_resets), 2)
        self.assertEqual(report.banked_resets[0].remaining_count, 0)
        self.assertFalse(report.banked_resets[0].claimable)
        self.assertEqual(report.banked_resets[0].bucket_ids, [])
        self.assertEqual(report.banked_resets[1].remaining_count, 0)
        self.assertNotIn("Banked resets", report.format_compact())
        self.assertNotIn("Overage", report.format_compact())


@unittest.skipUnless(shutil.which("node"), "Node.js is required for JS payload tests")
class TestUiV241JsBehavior(unittest.TestCase):
    def _run_node(self, script: str) -> dict:
        proc = subprocess.run(
            ["node"],
            input=script,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Node failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_default_selector_preserves_split_view_priority(self) -> None:
        self.assertEqual(config.DEFAULT_TARGET_BAR_SELECTOR, '[class*="@container/titlebar"]')
        payload = build_injection_js()
        script = f"""
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 420, bottom: 46, width: 420, height: 42 }}; }}
}};
const sidePanelBar = {{
  id: 'side-panel-bar',
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 420, top: 4, right: 1200, bottom: 46, width: 780, height: 42 }}; }}
}};
const sideSpacer = {{
  parentElement: sidePanelBar,
  getBoundingClientRect() {{ return {{ left: 420, top: 4, right: 1200, bottom: 46, width: 780, height: 42 }}; }}
}};
const elementsById = new Map();
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 500, top: 10, right: 800, bottom: 32, width: 300, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
global.window = {{
  innerWidth: 1400,
  innerHeight: 900,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle() {{ return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }}; }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1400 }},
  createElement: makeEl,
  getElementById: (id) => elementsById.get(id) || null,
  querySelector: (sel) => {{
    if (sel === '[data-testid="side-panel-drag-spacer"]') return sideSpacer;
    if (sel === '[class*="@container/titlebar"]') return titleBar;
    return null;
  }},
  querySelectorAll: () => [],
  addEventListener() {{}},
  removeEventListener() {{}}
}};
global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{ observe() {{}} disconnect() {{}} }};
global.setInterval = () => 1;
global.clearInterval = () => {{}};
global.setTimeout = () => 1;
global.clearTimeout = () => {{}};
global.fetch = async () => ({{
  ok: true,
  status: 200,
  json: async () => ({{
    response: {{
      groups: [{{ displayName: 'Gemini Models', buckets: [{{ window: 'weekly', remainingFraction: 0.7 }}] }}]
    }}
  }})
}});
const res = {payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  const pill = elementsById.get('agy-live-quota-pill') || sidePanelBar.children[0] || titleBar.children[0];
  console.log(JSON.stringify({{
    result: res,
    mountedInSidePanel: Boolean(pill && pill.parentElement === sidePanelBar),
    mountedInTitleBar: Boolean(pill && pill.parentElement === titleBar)
  }}));
}});
"""
        out = self._run_node(script)
        self.assertEqual(out["result"], "OK")
        self.assertTrue(out["mountedInSidePanel"])
        self.assertFalse(out["mountedInTitleBar"])

    def test_js_rpc_fallback_and_card_extras_and_dynamic_titles(self) -> None:
        payload = build_injection_js()
        script = f"""
const bar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 1200, bottom: 46, width: 1200, height: 42 }}; }}
}};
const elementsById = new Map();
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    innerHTML: '',
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 500, top: 10, right: 800, bottom: 32, width: 300, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
global.window = {{
  innerWidth: 1400,
  innerHeight: 900,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle() {{ return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }}; }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1400 }},
  createElement: makeEl,
  getElementById: (id) => elementsById.get(id) || null,
  querySelector: (sel) => (sel === '[class*="@container/titlebar"]' ? bar : null),
  querySelectorAll: () => [],
  addEventListener() {{}},
  removeEventListener() {{}}
}};
global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{ observe() {{}} disconnect() {{}} }};
global.setInterval = () => 1;
global.clearInterval = () => {{}};
global.setTimeout = () => 1;
global.clearTimeout = () => {{}};

const fetchUrls = [];
global.fetch = async (url) => {{
  fetchUrls.push(url);
  if (url.endsWith('RetrieveUserQuotaSummary')) {{
    return {{ ok: false, status: 501, json: async () => ({{ code: 'unimplemented' }}) }};
  }}
  return {{
    ok: true,
    status: 200,
    json: async () => ({{
      summary: {{
        response: {{
          groups: [
            {{
              displayName: 'Gemini Models',
              buckets: [{{ window: 'weekly', remainingFraction: 0.7 }}, {{ window: '5h', remainingFraction: 0.9 }}]
            }},
            {{
              displayName: 'Claude Models',
              buckets: [{{ window: 'weekly', remainingFraction: 0.5 }}]
            }},
            {{
              displayName: 'GPT Models',
              buckets: [{{ window: 'weekly', remainingFraction: 0.8 }}]
            }}
          ],
          bankedResets: [
            {{
              resetId: 'r1',
              displayLabel: '<b>Reset</b> Pass',
              expireTime: new Date(Date.now() + 3600000).toISOString(),
              claimable: true,
              remainingCount: 2
            }}
          ]
        }},
        overageInfo: {{ enabled: true }}
      }}
    }})
  }};
}};

{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const st = window.__AGY_QUOTA_STATE__;
  console.log(JSON.stringify({{
    fetchUrls,
    rpcPath: st.rpcPath,
    cardHtml: st.cardHtml
  }}));
}});
"""
        out = self._run_node(script)
        self.assertEqual(len(out["fetchUrls"]), 2)
        self.assertTrue(out["fetchUrls"][0].endswith("RetrieveUserQuotaSummary"))
        self.assertTrue(out["fetchUrls"][1].endswith("GetUserQuotaSummary"))
        self.assertTrue(out["rpcPath"].endswith("GetUserQuotaSummary"))
        html = out["cardHtml"]
        self.assertIn(">Gemini<", html)
        self.assertIn(">Claude<", html)
        self.assertIn(">GPT<", html)
        self.assertIn("Banked resets", html)
        self.assertIn("&lt;b&gt;Reset&lt;/b&gt; Pass (×2)", html)
        self.assertNotIn("<b>Reset</b>", html)
        self.assertIn("Overage enabled", html)


if __name__ == "__main__":
    unittest.main()
