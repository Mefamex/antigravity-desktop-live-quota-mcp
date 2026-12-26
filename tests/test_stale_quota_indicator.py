"""Old numbers must not look live, and a refused request must say so without the token."""

import io
import json
import shutil
import subprocess
import unittest
import urllib.error
from unittest.mock import patch

from src import quota_client, ui_payload
from src.models import LanguageServerEndpoint


class TestRefusedRequest(unittest.TestCase):
    def _fetch(self, urlopen):
        eps = [LanguageServerEndpoint(pid=1, csrf_token="secret-token", ports=[1])]
        with patch.object(quota_client, "_CACHED_ENDPOINT", None), patch.object(
            quota_client, "discover_language_servers", return_value=eps
        ), patch.object(quota_client.urllib.request, "urlopen", urlopen):
            return quota_client.fetch_live_quota()

    def test_403_is_reported_as_refused_without_the_token(self) -> None:
        def refuse(req, **_kw):
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"{}"))

        report = self._fetch(refuse)
        self.assertFalse(report.ok)
        self.assertIn("401/403", report.error)
        self.assertNotIn("secret-token", report.error)

    def test_silent_port_keeps_the_no_response_message(self) -> None:
        def hang(req, **_kw):
            raise TimeoutError()

        self.assertIn("No response", self._fetch(hang).error)


HARNESS = r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");
let offset = 0;
class FakeDate extends Date { static now() { return Date.now() + offset; } }
let nodes = {};
const bar = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 40, left: 0, width: 1200, height: 40 }; },
  appendChild(el) { el.parentElement = bar; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = bar; nodes[el.id] = el; },
};
const document = {
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement() {
    return {
      id: "", style: {}, innerHTML: "", attrs: {}, offsetWidth: 300, offsetHeight: 180,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 10, bottom: 32, left: 400, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? bar : null; },
  querySelectorAll() { return []; },
};
let online = true;
const intervals = [];
const observers = [];
let fetches = 0;
const sandbox = {
  window: { innerWidth: 1200, innerHeight: 800, __APP_CONFIG__: { csrfToken: "t" } },
  document, Date: FakeDate, console,
  MutationObserver: class { constructor(cb) { observers.push(cb); } observe() {} disconnect() {} },
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame(fn) { fn(); return 1; },
  cancelAnimationFrame() {},
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {},
  setTimeout() { return 1; },
  clearTimeout() {},
  async fetch() {
    fetches++;
    if (!online) throw new Error("offline");
    return { ok: true, json: async () => ({ response: { groups: [
      { displayName: "Gemini Models", buckets: [{ window: "weekly", remainingFraction: 0.5 }] } ] } }) };
  },
};
const settle = () => new Promise((r) => setImmediate(r));
const badge = () => Object.values(nodes).find((n) => n.attrs && n.attrs.role === "button");
const stale = () => badge().innerHTML.includes("data-agy-stale");
const poll = async () => { intervals.find((i) => i.ms >= 60000).fn(); await settle(); };
const tick = () => intervals.find((i) => i.ms === 5000).fn();
const inject = async () => { vm.runInNewContext(JS_CODE, sandbox); await settle(); };
const click = async () => { offset += 10000; await badge().onclick({ preventDefault() {}, stopPropagation() {} }); await settle(); };
(async () => {
SCENARIO
})().catch((e) => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "node is required for headless DOM tests")
class TestStaleBadge(unittest.TestCase):
    def _run(self, scenario: str) -> None:
        script = f"const JS_CODE = {json.dumps(ui_payload.build_injection_js())};\n" + HARNESS.replace(
            "SCENARIO", scenario
        )
        proc = subprocess.run(
            ["node", "-"], input=script, text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=15
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_one_failed_poll_is_tolerated_but_old_numbers_are_marked(self) -> None:
        self._run("""
  await inject(); assert.equal(stale(), false);
  online = false; offset += 60000; await poll(); assert.equal(stale(), false);
  offset += 120000; tick(); assert.equal(stale(), true);
  assert.match(badge().attrs["aria-label"], /out of date/);
  assert.match(badge().innerHTML, /50%/);
  badge().onfocus(); assert.match(nodes["agy-quota-card"]?.innerHTML || Object.values(nodes).map((n) => n.innerHTML).join(""), /Last updated .* ago/);
  online = true; await poll(); assert.equal(stale(), false);
""")

    def test_failed_click_marks_at_once_and_survives_reinjection(self) -> None:
        self._run("""
  await inject(); online = false; await click(); assert.equal(stale(), true);
  await inject(); assert.equal(stale(), true);
  online = true; await click(); assert.equal(stale(), false);
""")

    def test_returning_title_bar_refreshes_old_numbers_at_once(self) -> None:
        self._run("""
  await inject(); const before = fetches;
  offset += 200000; delete nodes[badge().id]; observers.at(-1)(); await settle();
  assert.equal(fetches, before + 1); assert.equal(stale(), false);
""")

    def test_never_loaded_badge_stops_saying_loading(self) -> None:
        self._run("""
  online = false; await inject(); assert.match(badge().innerHTML, /Loading/);
  offset += 200000; await poll(); assert.match(badge().innerHTML, /Unavailable/);
""")


if __name__ == "__main__":
    unittest.main()
