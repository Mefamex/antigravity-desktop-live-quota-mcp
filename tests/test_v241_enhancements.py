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

    def test_spacer_selection_does_not_oscillate_when_badge_shrinks_spacer(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 410, top: 4, right: 1030, bottom: 46, width: 620, height: 42 }}; }}
}};
const sidePanelBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector(sel) {{
    if (sel === ':scope > [data-testid="side-panel-drag-spacer"]') return sideSpacer;
    return null;
  }},
  getBoundingClientRect() {{ return {{ left: 1030, top: 0, right: 1930, bottom: 46, width: 900, height: 46 }}; }}
}};
const sideSpacer = {{
  parentElement: sidePanelBar,
  getBoundingClientRect() {{
    const pill = elementsById.get('agy-live-quota-pill');
    const shrunk = Boolean(pill && pill.parentElement === sidePanelBar);
    // Empty spacer is 790px (> titleBar 620px); with 340px badge mounted it shrinks to 450px (< 620px).
    const w = shrunk ? 450 : 790;
    return {{ left: shrunk ? 1480 : 1140, top: 4, right: 1930, bottom: 45, width: w, height: 41 }};
  }}
}};
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 1140, top: 14, right: 1468, bottom: 36, width: 328, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
const resizeCallbacks = [];
global.window = {{
  innerWidth: 1930,
  innerHeight: 1080,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle(el) {{
    if (el && el.id === 'agy-live-quota-pill') {{
      return {{ flexGrow: '0', display: 'inline-flex', marginLeft: '12px', marginRight: el.style.marginRight || '0px' }};
    }}
    return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }};
  }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1930 }},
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
global.ResizeObserver = class {{
  constructor(cb) {{ this.cb = cb; resizeCallbacks.push(cb); }}
  observe() {{}}
  disconnect() {{}}
}};
global.requestAnimationFrame = (fn) => {{ fn(); return 1; }};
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
{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  const pill = elementsById.get('agy-live-quota-pill');
  const firstParentIsSide = Boolean(pill && pill.parentElement === sidePanelBar);
  // Trigger multiple ResizeObserver cycles and confirm the badge never bounces to titleBar.
  for (let i = 0; i < 4; i++) {{
    const cb = resizeCallbacks[resizeCallbacks.length - 1];
    if (cb) cb();
  }}
  const afterParentIsSide = Boolean(pill && pill.parentElement === sidePanelBar);
  console.log(JSON.stringify({{
    firstParentIsSide,
    afterParentIsSide,
    marginRight: pill ? pill.style.marginRight : null
  }}));
}});
"""
        out = self._run_node(script)
        self.assertTrue(out["firstParentIsSide"])
        self.assertTrue(out["afterParentIsSide"])
        self.assertEqual(out["marginRight"], "4px")

    def test_hover_card_clamps_left_of_builtin_browser_pane(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 410, top: 4, right: 838, bottom: 46, width: 428, height: 42 }}; }}
}};
const browserPane = {{
  getBoundingClientRect() {{ return {{ left: 838, top: 46, right: 1924, bottom: 1080, width: 1086, height: 1034 }}; }}
}};
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    offsetWidth: 300,
    offsetHeight: 180,
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 720, top: 14, right: 830, bottom: 36, width: 110, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
global.window = {{
  innerWidth: 1932,
  innerHeight: 1088,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle() {{ return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }}; }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1932 }},
  createElement: makeEl,
  getElementById: (id) => elementsById.get(id) || null,
  querySelector: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return titleBar;
    if (sel === '[data-testid="builtin-browser-pane"]') return browserPane;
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
{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const pill = elementsById.get('agy-live-quota-pill');
  pill.onmouseenter();
  const card = elementsById.get('agy-live-quota-pill-card');
  console.log(JSON.stringify({{ cardLeft: card ? card.style.left : null }}));
}});
"""
        out = self._run_node(script)
        # 838 (browserPane.left) - 300 (cardW) - 8 = 530px
        self.assertEqual(out["cardLeft"], "530px")

    def test_cdp_target_filter_rejects_embedded_browser_tabs(self) -> None:
        from src.detect.cdp import _is_antigravity_app_target

        base = {"type": "page", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/1"}
        self.assertTrue(_is_antigravity_app_target({
            **base,
            "title": "Chat - Antigravity",
            "url": "http://127.0.0.1:44053/c/abc?tab=browser__1",
        }))
        self.assertTrue(_is_antigravity_app_target({
            **base,
            "title": "Antigravity",
            "url": "file:///opt/Antigravity/resources/app/index.html",
        }))
        # Embedded external website (even if title contains Antigravity) must be rejected
        self.assertFalse(_is_antigravity_app_target({
            **base,
            "title": "Google",
            "url": "https://www.google.com/",
        }))
        self.assertFalse(_is_antigravity_app_target({
            **base,
            "title": "Antigravity Docs",
            "url": "https://antigravity.google/docs",
        }))
        # Local dev server opened inside built-in browser must be rejected
        self.assertFalse(_is_antigravity_app_target({
            **base,
            "title": "Gramaj Hesap",
            "url": "http://127.0.0.1:4175/",
        }))
        # Splash data: URL must be rejected
        self.assertFalse(_is_antigravity_app_target({
            **base,
            "title": "Antigravity",
            "url": "data:text/html,<html></html>",
        }))
        # Edge cases: malformed URL, None ws_url, IPv6 loopback, uppercase FILE scheme
        self.assertFalse(_is_antigravity_app_target({
            **base,
            "title": "Antigravity",
            "url": "http://[bad/url",
        }))
        self.assertFalse(_is_antigravity_app_target({
            "type": "page",
            "webSocketDebuggerUrl": None,
            "title": "Antigravity",
            "url": "http://127.0.0.1:44053/",
        }))
        self.assertTrue(_is_antigravity_app_target({
            **base,
            "title": "workspace - antigravity",
            "url": "http://[::1]:44053/c/abc",
        }))
        self.assertTrue(_is_antigravity_app_target({
            **base,
            "title": "Antigravity",
            "url": "FILE:///C:/Antigravity/index.html",
        }))

    def test_split_chat_panes_prefers_widest_titlebar(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const narrowChatBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 410, top: 4, right: 650, bottom: 46, width: 240, height: 42 }}; }}
}};
const wideChatBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 650, top: 4, right: 1920, bottom: 46, width: 1270, height: 42 }}; }}
}};
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 700, top: 14, right: 1000, bottom: 36, width: 300, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
global.window = {{
  innerWidth: 1920,
  innerHeight: 1080,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle() {{ return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }}; }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1920 }},
  createElement: makeEl,
  getElementById: (id) => elementsById.get(id) || null,
  querySelector: (sel) => (sel === '[class*="@container/titlebar"]' ? narrowChatBar : null),
  querySelectorAll: (sel) => (sel === '[class*="@container/titlebar"]' ? [narrowChatBar, wideChatBar] : []),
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
{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const pill = elementsById.get('agy-live-quota-pill');
  console.log(JSON.stringify({{
    inWideBar: Boolean(pill && pill.parentElement === wideChatBar),
    inNarrowBar: Boolean(pill && pill.parentElement === narrowChatBar)
  }}));
}});
"""
        out = self._run_node(script)
        self.assertTrue(out["inWideBar"])
        self.assertFalse(out["inNarrowBar"])

    def test_offscreen_titlebar_rejected_and_flex_gap_does_not_oscillate(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const visibleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 620, bottom: 46, width: 620, height: 42 }}; }}
}};
const offscreenBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 1920, top: 4, right: 2820, bottom: 46, width: 900, height: 42 }}; }}
}};
const sidePanelBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector(sel) {{
    if (sel === ':scope > [data-testid="side-panel-drag-spacer"]') return sideSpacer;
    return null;
  }},
  getBoundingClientRect() {{ return {{ left: 620, top: 0, right: 1920, bottom: 46, width: 1300, height: 46 }}; }}
}};
const sideSpacer = {{
  parentElement: sidePanelBar,
  getBoundingClientRect() {{
    const pill = elementsById.get('agy-live-quota-pill');
    const shrunk = Boolean(pill && pill.parentElement === sidePanelBar);
    // Empty spacer 625px (> visibleBar 620px); with 300px badge + 12px margin + 24px flex gap = 289px.
    const w = shrunk ? 289 : 625;
    return {{ left: shrunk ? 1100 : 750, top: 4, right: 1800, bottom: 45, width: w, height: 41 }};
  }}
}};
function makeEl(tag) {{
  return {{
    tagName: tag.toUpperCase(),
    style: {{}},
    children: [],
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(c) {{ this.children.push(c); if (c.id) elementsById.set(c.id, c); return c; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 750, top: 14, right: 1050, bottom: 36, width: 300, height: 22 }}; }},
    querySelector() {{ return null; }}
  }};
}}
const resizeCallbacks = [];
global.window = {{
  innerWidth: 1920,
  innerHeight: 1080,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}},
  getComputedStyle(el) {{
    if (el === sidePanelBar) return {{ display: 'flex', columnGap: '24px', gap: '24px' }};
    if (el && el.id === 'agy-live-quota-pill') {{
      return {{ flexGrow: '0', display: 'inline-flex', marginLeft: '12px', marginRight: el.style.marginRight || '0px' }};
    }}
    return {{ flexGrow: '0', display: 'flex', visibility: 'visible' }};
  }}
}};
global.document = {{
  head: makeEl('head'),
  body: makeEl('body'),
  documentElement: {{ clientWidth: 1920 }},
  createElement: makeEl,
  getElementById: (id) => elementsById.get(id) || null,
  querySelector: (sel) => {{
    if (sel === '[data-testid="side-panel-drag-spacer"]') return sideSpacer;
    if (sel === '[class*="@container/titlebar"]') return visibleBar;
    return null;
  }},
  querySelectorAll: (sel) => (sel === '[class*="@container/titlebar"]' ? [visibleBar, offscreenBar] : []),
  addEventListener() {{}},
  removeEventListener() {{}}
}};
global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{
  constructor(cb) {{ this.cb = cb; resizeCallbacks.push(cb); }}
  observe() {{}}
  disconnect() {{}}
}};
global.requestAnimationFrame = (fn) => {{ fn(); return 1; }};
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
{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const parents = [];
  for (let i = 0; i < 4; i++) {{
    const cb = resizeCallbacks[resizeCallbacks.length - 1];
    if (cb) cb();
    const pill = elementsById.get('agy-live-quota-pill');
    parents.push(pill && pill.parentElement === sidePanelBar ? 'side' : (pill && pill.parentElement === offscreenBar ? 'offscreen' : 'visible'));
  }}
  console.log(JSON.stringify({{ parents }}));
}});
"""
        out = self._run_node(script)
        self.assertEqual(out["parents"], ["side", "side", "side", "side"])

    def test_helium_and_xhigh_active_model_detection(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 1200, bottom: 46, width: 1200, height: 42 }}; }}
}};
let modelBtnMode = 'aria';
const ariaBtn = {{
  getAttribute(k) {{ return k === 'aria-label' ? 'Select model, current: Helium (XHigh). Applies to /btw' : null; }},
  innerText: ''
}};
const fallbackBtn = {{ innerText: 'Helium XHigh' }};
global.window = {{
  innerWidth: 1400, innerHeight: 900,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}}, removeEventListener() {{}}
}};
global.document = {{
  head: {{ appendChild() {{}} }},
  body: {{ appendChild(el) {{ if (el.id) elementsById.set(el.id, el); }} }},
  getElementById: (id) => elementsById.get(id) || null,
  createElement: (tag) => ({{
    tagName: tag.toUpperCase(), id: '', style: {{}}, innerHTML: '', tabIndex: 0,
    setAttribute() {{}}, getAttribute() {{ return null; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 100, top: 10, right: 320, bottom: 32, width: 220, height: 22 }}; }}
  }}),
  querySelector: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return titleBar;
    if (sel.includes('model-selector-trigger')) return modelBtnMode === 'aria' ? ariaBtn : null;
    return null;
  }},
  querySelectorAll: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return [titleBar];
    if (sel === 'button') return modelBtnMode === 'fallback' ? [fallbackBtn] : [];
    return [];
  }},
  addEventListener() {{}}, removeEventListener() {{}}
}};
global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{ observe() {{}} disconnect() {{}} }};
global.requestAnimationFrame = (fn) => {{ fn(); return 1; }};
global.setInterval = () => 1;
global.clearInterval = () => {{}};
global.setTimeout = () => 1;
global.clearTimeout = () => {{}};
global.fetch = async () => ({{
  ok: true,
  status: 200,
  json: async () => ({{
    response: {{
      groups: [
        {{ displayName: 'Gemini Models', description: '', buckets: [{{ window: 'weekly', remainingFraction: 0.9 }}] }},
        {{ displayName: 'Claude and GPT models', description: '', buckets: [{{ window: 'weekly', remainingFraction: 0.8 }}] }}
      ]
    }}
  }})
}});
{payload};
setImmediate(async () => {{
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const ariaGroup = global.window.__AGY_QUOTA_STATE__.activeGroup;
  modelBtnMode = 'fallback';
  {payload};
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const fallbackGroup = global.window.__AGY_QUOTA_STATE__.activeGroup;
  console.log(JSON.stringify({{ ariaGroup, fallbackGroup }}));
}});
"""
        out = self._run_node(script)
        self.assertEqual(out["ariaGroup"], "gemini")
        self.assertEqual(out["fallbackGroup"], "gemini")

    def test_v242_models_active_group_detection(self) -> None:
        payload = build_injection_js()
        script = f"""
const elementsById = new Map();
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 1200, bottom: 46, width: 1200, height: 42 }}; }}
}};
let currentMode = 'aria';
let currentLabel = '';
const ariaBtn = {{
  getAttribute(k) {{ return k === 'aria-label' ? currentLabel : null; }},
  innerText: ''
}};
const fallbackBtn = {{
  get innerText() {{ return currentLabel; }}
}};
global.window = {{
  innerWidth: 1400, innerHeight: 900,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}}, removeEventListener() {{}}
}};
global.document = {{
  head: {{ appendChild() {{}} }},
  body: {{ appendChild(el) {{ if (el.id) elementsById.set(el.id, el); }} }},
  getElementById: (id) => elementsById.get(id) || null,
  createElement: (tag) => ({{
    tagName: tag.toUpperCase(), id: '', style: {{}}, innerHTML: '', tabIndex: 0,
    setAttribute() {{}}, getAttribute() {{ return null; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 100, top: 10, right: 320, bottom: 32, width: 220, height: 22 }}; }}
  }}),
  querySelector: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return titleBar;
    if (sel.includes('model-selector-trigger')) return currentMode === 'aria' ? ariaBtn : null;
    return null;
  }},
  querySelectorAll: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return [titleBar];
    if (sel === 'button') return currentMode === 'fallback' ? [fallbackBtn] : [];
    return [];
  }},
  addEventListener() {{}}, removeEventListener() {{}}
}};
global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{ observe() {{}} disconnect() {{}} }};
global.requestAnimationFrame = (fn) => {{ fn(); return 1; }};
global.cancelAnimationFrame = () => {{}};
global.setInterval = () => 1;
global.clearInterval = () => {{}};
global.setTimeout = () => 1;
global.clearTimeout = () => {{}};
global.fetch = async () => ({{
  ok: true,
  status: 200,
  json: async () => ({{
    response: {{
      groups: [
        {{ displayName: 'Gemini Models', description: '', buckets: [{{ window: 'weekly', remainingFraction: 0.9 }}] }},
        {{ displayName: 'Claude and GPT models', description: '', buckets: [{{ window: 'weekly', remainingFraction: 0.8 }}] }}
      ]
    }}
  }})
}});

function runPayload() {{
  {payload};
}}

const cases = [
  ['aria', 'Select model, current: Gemini Hydrogen (High). Applies to /btw'],
  ['aria', 'Select model, current: Orchestrator (Neon). Applies to /btw'],
  ['aria', 'Select model, current: Orchestrator (Carbon)'],
  ['aria', 'Select model, current: Claude Opus 5.5 (XHigh). Applies to /btw'],
  ['fallback', 'Claude Sonnet 5.5'],
  ['fallback', 'Hydrogen XHigh']
];

(async () => {{
  const results = [];
  for (const [mode, label] of cases) {{
    currentMode = mode;
    currentLabel = label;
    runPayload();
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
    results.push(global.window.__AGY_QUOTA_STATE__.activeGroup);
  }}
  console.log(JSON.stringify({{ results }}));
}})().catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        out = self._run_node(script)
        self.assertEqual(
            out["results"],
            ["gemini", "gemini", "gemini", "claude", "claude", "gemini"],
        )


if __name__ == "__main__":
    unittest.main()
