"""
Regression tests for v1.9.1 hover card lifecycle, mid-fetch re-injection guard,
viewport clamping, JS remainingFraction clamping, and blur/keyboard accessibility.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import ui_payload


def _run_node(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "-"],
        input=script,
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=15,
    )


@unittest.skipUnless(shutil.which("node"), "node is required for headless DOM tests")
class TestUiCardLifecycle(unittest.TestCase):
    def test_reinjection_mid_fetch_does_not_spawn_zombie_interval(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let nodes = {};
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 40, left: 0, width: 1200, height: 40 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
const document = {
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    const el = {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 300, offsetHeight: 180,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 10, bottom: 32, left: 400, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
    return el;
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? barEl : null; },
  querySelectorAll() { return []; },
};

const pendingResolvers = [];
let intervalCount = 0;
let clearedIntervals = 0;
const sandbox = {
  window: { innerWidth: 1200, innerHeight: 800, __APP_CONFIG__: { csrfToken: "t" } },
  document, Date, console,
  MutationObserver: class { observe() {} disconnect() {} },
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame(fn) { fn(); return 1; },
  cancelAnimationFrame() {},
  setInterval() { return ++intervalCount; },
  clearInterval() { clearedIntervals++; },
  setTimeout() { return 1; },
  clearTimeout() {},
  fetch() {
    return new Promise((resolve) => {
      pendingResolvers.push(() => resolve({
        ok: true,
        json: async () => ({
          response: {
            groups: [
              { displayName: "Gemini Models", buckets: [{ window: "weekly", remainingFraction: 0.5 }] }
            ],
          },
        }),
      }));
    });
  },
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  vm.runInNewContext(JS_CODE, sandbox);
  // Complete initial fetch so badge is mounted
  while (pendingResolvers.length > 0) pendingResolvers.shift()();
  await flush();
  const firstState = sandbox.window.__AGY_QUOTA_STATE__;
  const firstBadge = nodes["agy-live-quota-pill"];
  assert.ok(firstBadge);

  // Trigger manual click refresh (its fetch stays pending), then re-inject mid-fetch
  const clickPromise = firstBadge.onclick();
  assert.equal(pendingResolvers.length, 1);

  vm.runInNewContext(JS_CODE, sandbox);
  assert.equal(firstState.active, false);
  const intervalsAfterReinject = intervalCount;

  // Resolve the old click fetch from the deactivated first injection
  pendingResolvers.shift()();
  await clickPromise;
  await flush();

  // No zombie setInterval should have been created by the old onclick closure
  assert.equal(intervalCount, intervalsAfterReinject);
  assert.ok(clearedIntervals >= 2);
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_card_clamps_nan_fractions_viewport_and_hides_on_blur_and_escape(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

let nodes = {};
const listeners = {};
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 30, left: 0, width: 1000, height: 30 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
const document = {
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    return {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 320, offsetHeight: 200,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      // Simulate badge placed near bottom of a short 260px window
      getBoundingClientRect() { return { top: 230, bottom: 252, left: 300, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? barEl : null; },
  querySelectorAll() { return []; },
};

const sandbox = {
  window: {
    innerWidth: 500,
    innerHeight: 260,
    __APP_CONFIG__: { csrfToken: "t" },
    addEventListener(ev, fn) { listeners[ev] = fn; },
    removeEventListener(ev, fn) { if (listeners[ev] === fn) delete listeners[ev]; },
  },
  document, Date, console,
  MutationObserver: class { observe() {} disconnect() {} },
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame(fn) { fn(); return 1; },
  cancelAnimationFrame() {},
  setInterval() { return 1; },
  clearInterval() {},
  setTimeout() { return 1; },
  clearTimeout() {},
  fetch: async () => ({
    ok: true,
    json: async () => ({
      response: {
        groups: [
          {
            displayName: "Gemini Models",
            buckets: [
              { window: "weekly", remainingFraction: "not-a-number" },
              { window: "5h", remainingFraction: -0.5 },
            ],
          },
          {
            displayName: "Claude and GPT models",
            buckets: [
              { window: "weekly", remainingFraction: 1.9 },
            ],
          },
        ],
      },
    }),
  }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();

  const badge = nodes["agy-live-quota-pill"];
  assert.equal(badge.attrs["role"], "button");
  assert.equal(badge.tabIndex, 0);
  assert.ok(badge.attrs["aria-label"].includes("Gemini 100% weekly / 0% 5h"), badge.attrs["aria-label"]);
  assert.ok(!badge.innerHTML.includes("NaN"), badge.innerHTML);

  badge.onmouseenter();
  const card = nodes["agy-live-quota-pill-card"];
  assert.ok(card, "card should mount on mouseenter");
  assert.ok(!card.innerHTML.includes("NaN"), card.innerHTML);
  // 252 + 6 + 200 > 260 - 8, so card should flip above badge (230 - 200 - 6 = 24px)
  assert.equal(card.style.top, "24px");

  // Escape closes card
  badge.onkeydown({ key: "Escape" });
  assert.equal(nodes["agy-live-quota-pill-card"], undefined);

  // Focus opens card, window blur closes it
  badge.onfocus();
  assert.ok(nodes["agy-live-quota-pill-card"]);
  listeners["blur"]();
  assert.equal(nodes["agy-live-quota-pill-card"], undefined);

  // Focus that did not come from the keyboard (e.g. restored after Alt+Tab) keeps it closed
  badge.matches = (sel) => sel !== ":focus-visible";
  badge.onfocus();
  assert.equal(nodes["agy-live-quota-pill-card"], undefined);
  badge.matches = () => true;
  badge.onfocus();
  assert.ok(nodes["agy-live-quota-pill-card"]);
  badge.onblur();

  // A mouse press does not take focus away from the chat box
  let prevented = false;
  badge.onmousedown({ preventDefault() { prevented = true; } });
  assert.ok(prevented);
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
