"""
Tests for Antigravity Desktop v2.43.0 automatic Light / Dark theme adaptation
for the injected live quota badge, hover card, and update bubble.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from src import ui_payload


def _run_node(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "-"],
        input=script,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=15,
    )


@unittest.skipUnless(shutil.which("node"), "node is required for headless DOM tests")
class TestV243ThemeAdaptation(unittest.TestCase):
    def test_legacy_minimal_mock_defaults_to_dark_theme(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

const nodes = {};
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 36, left: 0, width: 1200, height: 36 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
// Deliberately omit documentElement, className, and window.getComputedStyle
const document = {
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    return {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 280, offsetHeight: 160,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 6, bottom: 28, left: 200, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? barEl : null; },
  querySelectorAll() { return []; },
};

const sandbox = {
  window: { innerWidth: 1200, innerHeight: 800, __APP_CONFIG__: { csrfToken: "t" } },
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
              { window: "weekly", remainingFraction: 0.85 },
              { window: "5h", remainingFraction: 0.35 },
            ],
          },
          {
            displayName: "Claude and GPT models",
            buckets: [
              { window: "weekly", remainingFraction: 0.10 },
            ],
          },
        ],
      },
    }),
  }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error, RegExp,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();

  const st = sandbox.window.__AGY_QUOTA_STATE__;
  assert.equal(st.isLightTheme, false);

  const badge = nodes["agy-live-quota-pill"];
  assert.ok(badge);
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.07)");
  assert.equal(badge.style.color, "#d1d5db");
  assert.ok(badge.innerHTML.includes("#4ade80"), badge.innerHTML);
  assert.ok(badge.innerHTML.includes("#fbbf24"), badge.innerHTML);
  assert.ok(badge.innerHTML.includes("#f87171"), badge.innerHTML);

  badge.onmouseenter();
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.13)");
  const card = nodes["agy-live-quota-pill-card"];
  assert.ok(card);
  assert.equal(card.style.background, "#1f2023");
  assert.equal(card.style.color, "#d1d5db");
  badge.onmouseleave();
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.07)");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_light_theme_detection_via_class_attribute_and_computed_style(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

async function runScenario(opts) {
  const nodes = {};
  const barEl = {
    children: [],
    parentElement: null,
    getBoundingClientRect() { return { top: 0, bottom: 36, left: 0, width: 1200, height: 36 }; },
    appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
    insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
  };
  const docEl = {
    className: opts.docClass || "",
    style: { colorScheme: opts.docColorScheme || "" },
    attrs: Object.assign({}, opts.docAttrs || {}),
    getAttribute(k) { return this.attrs[k] || null; },
  };
  const bodyEl = {
    className: opts.bodyClass || "",
    style: { colorScheme: opts.bodyColorScheme || "" },
    attrs: Object.assign({}, opts.bodyAttrs || {}),
    getAttribute(k) { return this.attrs[k] || null; },
    appendChild(el) { nodes[el.id] = el; },
  };
  barEl.parentElement = bodyEl;
  const document = {
    documentElement: docEl,
    head: { appendChild() {} },
    body: bodyEl,
    getElementById(id) { return nodes[id] || null; },
    createElement(tag) {
      return {
        tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
        offsetWidth: 280, offsetHeight: 160,
        setAttribute(k, v) { this.attrs[k] = v; },
        getAttribute(k) { return this.attrs[k] || null; },
        getBoundingClientRect() { return { top: 6, bottom: 28, left: 200, width: 200, height: 22 }; },
        remove() { delete nodes[this.id]; },
      };
    },
    querySelector(sel) {
      if (sel === '[data-testid="title-menu-bar"]') return barEl;
      if (sel && sel.includes('model-selector-trigger')) {
        return { textContent: "Gemini 3 Pro", innerText: "Gemini 3 Pro", getAttribute() { return "Gemini 3 Pro"; } };
      }
      return null;
    },
    querySelectorAll() { return []; },
  };
  const win = {
    innerWidth: 1200,
    innerHeight: 800,
    __APP_CONFIG__: { csrfToken: "t" },
    __AGY_UPDATE_INFO__: { available: true, version: "1.11.0" },
  };
  if (opts.computedBgMap) {
    win.getComputedStyle = (el) => {
      if (el === barEl) return { backgroundColor: opts.computedBgMap.bar || "rgba(0, 0, 0, 0)" };
      if (el === bodyEl) return { backgroundColor: opts.computedBgMap.body || "rgba(0, 0, 0, 0)" };
      if (el === docEl) return { backgroundColor: opts.computedBgMap.doc || "rgba(0, 0, 0, 0)" };
      return { backgroundColor: "rgba(0, 0, 0, 0)" };
    };
  }
  const sandbox = {
    window: win,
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
                { window: "weekly", remainingFraction: 0.90 },
                { window: "5h", remainingFraction: 0.40 },
              ],
            },
            {
              displayName: "Claude and GPT models",
              buckets: [
                { window: "weekly", remainingFraction: 0.15 },
              ],
            },
          ],
        },
      }),
    }),
    Array, String, Math, Boolean, JSON, Promise, Number, Object, Error, RegExp,
  };
  const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();
  return { sandbox, nodes };
}

(async () => {
  // 1. theme-light class on documentElement
  const s1 = await runScenario({ docClass: "antigravity theme-light" });
  assert.equal(s1.sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, true);
  assert.equal(s1.sandbox.window.__AGY_QUOTA_STATE__.activeGroup, "gemini");
  const b1 = s1.nodes["agy-live-quota-pill"];
  assert.equal(b1.style.background, "rgba(0, 0, 0, 0.06)");
  assert.equal(b1.style.color, "#1f2937");
  assert.ok(b1.innerHTML.includes("#1d4ed8"), b1.innerHTML);
  assert.ok(b1.innerHTML.includes("rgba(29,78,216,0.12)"), b1.innerHTML);
  assert.ok(!b1.innerHTML.includes("text-shadow"), b1.innerHTML);
  // Light-mode WCAG-friendly percentage colors
  assert.ok(b1.innerHTML.includes("#15803d"), b1.innerHTML);
  assert.ok(b1.innerHTML.includes("#a16207"), b1.innerHTML);
  assert.ok(b1.innerHTML.includes("#dc2626"), b1.innerHTML);
  // Update bubble uses light palette
  const bubble1 = s1.nodes["agy-live-quota-pill-bubble"];
  assert.ok(bubble1);
  assert.ok(bubble1.style.cssText.includes("background: #ffffff"), bubble1.style.cssText);
  assert.ok(bubble1.style.cssText.includes("color: #1e3a8a"), bubble1.style.cssText);
  assert.ok(bubble1.style.cssText.includes("rgba(37, 99, 235, 0.35)"), bubble1.style.cssText);
  // Card uses light palette
  b1.onmouseenter();
  assert.equal(b1.style.background, "rgba(0, 0, 0, 0.11)");
  const c1 = s1.nodes["agy-live-quota-pill-card"];
  assert.ok(c1);
  assert.equal(c1.style.background, "#ffffff");
  assert.equal(c1.style.color, "#1f2937");
  assert.ok(c1.innerHTML.includes("#111827"), c1.innerHTML);
  assert.ok(c1.innerHTML.includes("#1d4ed8"), c1.innerHTML);
  assert.ok(c1.innerHTML.includes(">active<"), c1.innerHTML);
  assert.ok(c1.innerHTML.includes("rgba(29, 78, 216, 0.12)"), c1.innerHTML);

  // 2. data-theme="light" on documentElement
  const s2 = await runScenario({ docAttrs: { "data-theme": "light" } });
  assert.equal(s2.sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, true);

  // 3. getComputedStyle light rgb(250, 250, 250) on body when bar is transparent
  const s3 = await runScenario({
    computedBgMap: { bar: "rgba(0, 0, 0, 0)", body: "rgb(250, 250, 250)" },
  });
  assert.equal(s3.sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, true);

  // 4. getComputedStyle dark rgb(24, 24, 27) stays dark
  const s4 = await runScenario({
    computedBgMap: { bar: "rgb(24, 24, 27)" },
  });
  assert.equal(s4.sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, false);

  // 5. Explicit dark class overrides light computed background
  const s5 = await runScenario({
    docClass: "theme-dark",
    computedBgMap: { bar: "rgb(250, 250, 250)" },
  });
  assert.equal(s5.sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, false);
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_live_theme_switch_dark_to_light_to_dark_updates_existing_badge_and_card(self) -> None:
        js_code = ui_payload.build_injection_js()
        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

const nodes = {};
const intervalCallbacks = [];
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 36, left: 0, width: 1200, height: 36 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
const docEl = {
  className: "theme-dark",
  style: {},
  attrs: {},
  getAttribute(k) { return this.attrs[k] || null; },
};
const document = {
  documentElement: docEl,
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    return {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 280, offsetHeight: 160,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 6, bottom: 28, left: 200, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? barEl : null; },
  querySelectorAll() { return []; },
};

const sandbox = {
  window: { innerWidth: 1200, innerHeight: 800, __APP_CONFIG__: { csrfToken: "t" } },
  document, Date, console,
  MutationObserver: class { observe() {} disconnect() {} },
  ResizeObserver: class { observe() {} disconnect() {} },
  requestAnimationFrame(fn) { fn(); return 1; },
  cancelAnimationFrame() {},
  setInterval(fn, ms) { intervalCallbacks.push({ fn, ms }); return intervalCallbacks.length; },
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
              { window: "weekly", remainingFraction: 0.80 },
              { window: "5h", remainingFraction: 0.45 },
            ],
          },
        ],
      },
    }),
  }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error, RegExp,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();

  const renderTick = intervalCallbacks.find(cb => cb.ms === 5000);
  assert.ok(renderTick, "5s local render loop should be registered");

  const badge = nodes["agy-live-quota-pill"];
  assert.ok(badge);
  // Start in dark theme
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, false);
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.07)");
  assert.equal(badge.style.color, "#d1d5db");
  assert.ok(badge.innerHTML.includes("#4ade80"));

  // Open hover card while dark
  badge.onmouseenter();
  const card = nodes["agy-live-quota-pill-card"];
  assert.ok(card);
  assert.equal(card.style.background, "#1f2023");
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.13)");

  // Switch live to light theme via /theme (no reinjection)
  docEl.className = "theme-light";
  renderTick.fn();

  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, true);
  // Same badge element updated in place (hovered state preserved with light hover bg)
  assert.equal(nodes["agy-live-quota-pill"], badge);
  assert.equal(badge.style.background, "rgba(0, 0, 0, 0.11)");
  assert.equal(badge.style.color, "#1f2937");
  assert.ok(badge.innerHTML.includes("#15803d"), badge.innerHTML);
  // Open card updated in place
  assert.equal(nodes["agy-live-quota-pill-card"], card);
  assert.equal(card.style.background, "#ffffff");
  assert.equal(card.style.color, "#1f2937");
  assert.ok(card.innerHTML.includes("#15803d"), card.innerHTML);

  // Mouse leave uses light base bg
  badge.onmouseleave();
  assert.equal(badge.style.background, "rgba(0, 0, 0, 0.06)");

  // Switch back to dark theme
  docEl.className = "theme-dark";
  renderTick.fn();

  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, false);
  assert.equal(badge.style.background, "rgba(255, 255, 255, 0.07)");
  assert.equal(badge.style.color, "#d1d5db");
  assert.ok(badge.innerHTML.includes("#4ade80"), badge.innerHTML);
  assert.equal(card.style.background, "#1f2023");
  assert.equal(card.style.color, "#d1d5db");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_custom_user_colors_are_preserved_in_light_mode(self) -> None:
        with (
            mock.patch.object(config, "COLOR_HIGH", "#11aa22"),
            mock.patch.object(config, "COLOR_MEDIUM", "#bb8800"),
            mock.patch.object(config, "COLOR_LOW", "#cc1122"),
        ):
            js_code = ui_payload.build_injection_js()

        harness = f"const JS_CODE = {json.dumps(js_code)};\n" + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

const nodes = {};
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 36, left: 0, width: 1200, height: 36 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
const document = {
  documentElement: { className: "theme-light", style: {}, getAttribute() { return null; } },
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    return {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 280, offsetHeight: 160,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 6, bottom: 28, left: 200, width: 200, height: 22 }; },
      remove() { delete nodes[this.id]; },
    };
  },
  querySelector(sel) { return sel === '[data-testid="title-menu-bar"]' ? barEl : null; },
  querySelectorAll() { return []; },
};
const sandbox = {
  window: { innerWidth: 1200, innerHeight: 800, __APP_CONFIG__: { csrfToken: "t" } },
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
              { window: "weekly", remainingFraction: 0.90 },
              { window: "5h", remainingFraction: 0.40 },
            ],
          },
          {
            displayName: "Claude and GPT models",
            buckets: [
              { window: "weekly", remainingFraction: 0.10 },
            ],
          },
        ],
      },
    }),
  }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error, RegExp,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();

  const badge = nodes["agy-live-quota-pill"];
  assert.equal(sandbox.window.__AGY_QUOTA_STATE__.isLightTheme, true);
  assert.ok(badge.innerHTML.includes("#11aa22"), badge.innerHTML);
  assert.ok(badge.innerHTML.includes("#bb8800"), badge.innerHTML);
  assert.ok(badge.innerHTML.includes("#cc1122"), badge.innerHTML);
})().catch((e) => { console.error(e); process.exit(1); });
"""
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
