"""
Headless Node.js UI tests for the one-click update indicator (`↑`),
once-per-session 5s update bubble, hover card `Click to Update` button,
helper text, click locking, and parameterless request signal.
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
class TestOneClickUpdateUI(unittest.TestCase):
    def test_indicator_once_per_session_bubble_and_click_to_update_signal(self) -> None:
        js_code = ui_payload.build_injection_js()
        check_js = ui_payload.build_check_badge_js(
            update_notice="Update available: v2.0.0",
            update_info={"available": True, "version": "2.0.0"},
            update_status={"state": "idle", "message": ""},
        )
        poll_js = ui_payload.build_poll_update_request_js()
        harness = (
            f"const JS_CODE = {json.dumps(js_code)};\n"
            f"const CHECK_JS = {json.dumps(check_js)};\n"
            f"const POLL_JS = {json.dumps(poll_js)};\n"
            + r"""
const vm = require("node:vm");
const assert = require("node:assert/strict");

const nodes = {};
const timers = [];
const intervals = [];
const clearedTimers = new Set();
const barEl = {
  children: [],
  getBoundingClientRect() { return { top: 0, bottom: 32, left: 0, width: 1200, height: 32 }; },
  appendChild(el) { el.parentElement = barEl; nodes[el.id] = el; },
  insertBefore(el) { el.parentElement = barEl; nodes[el.id] = el; },
};
let updateBtn = null;
const document = {
  head: { appendChild() {} },
  body: { appendChild(el) { nodes[el.id] = el; } },
  getElementById(id) { return nodes[id] || null; },
  createElement(tag) {
    const el = {
      tagName: tag, id: "", style: {}, innerHTML: "", title: "", attrs: {},
      offsetWidth: 280, offsetHeight: 160,
      setAttribute(k, v) { this.attrs[k] = v; },
      getAttribute(k) { return this.attrs[k] || null; },
      getBoundingClientRect() { return { top: 8, bottom: 30, left: 500, width: 240, height: 22 }; },
      remove() { delete nodes[this.id]; },
      querySelector(sel) {
        if (sel === "#agy-live-quota-pill-update-btn" && this.innerHTML.includes("agy-live-quota-pill-update-btn")) {
          updateBtn = { onclick: null };
          return updateBtn;
        }
        return null;
      },
    };
    return el;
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
  setInterval(fn, ms) { intervals.push({ fn, ms }); return intervals.length; },
  clearInterval() {},
  setTimeout(fn, ms) { const entry = { id: timers.length + 1, fn, ms }; timers.push(entry); return entry.id; },
  clearTimeout(id) { clearedTimers.add(id); },
  fetch: async () => ({
    ok: true,
    json: async () => ({
      response: {
        groups: [
          { displayName: "Gemini Models", buckets: [{ window: "weekly", remainingFraction: 0.8 }] }
        ],
      },
    }),
  }),
  Array, String, Math, Boolean, JSON, Promise, Number, Object, Error,
};
const flush = async () => { for (let i = 0; i < 6; i++) await new Promise(r => setImmediate(r)); };

(async () => {
  // Publish update_info before injecting
  vm.runInNewContext(CHECK_JS, sandbox);
  vm.runInNewContext(JS_CODE, sandbox);
  await flush();

  const pill = nodes["agy-live-quota-pill"];
  assert.ok(pill.innerHTML.includes('data-agy-update-indicator="1"'), "pill must show ↑ indicator");
  assert.ok(pill.innerHTML.includes("↑"), "pill must contain ↑");

  // Bubble should appear once with a 5000ms timer
  const bubble = nodes["agy-live-quota-pill-bubble"];
  assert.ok(bubble, "update bubble must appear on first detection");
  assert.ok(bubble.innerHTML.includes("2.0.0"), bubble.innerHTML);
  const bubbleTimer = timers.find(t => t.ms === 5000);
  assert.ok(bubbleTimer, "bubble must have a 5s auto-dismiss timer");
  bubbleTimer.fn();
  assert.equal(nodes["agy-live-quota-pill-bubble"], undefined, "bubble must close after 5s");

  // Re-running check/render in the same session must NOT show the bubble again
  vm.runInNewContext(CHECK_JS, sandbox);
  assert.equal(nodes["agy-live-quota-pill-bubble"], undefined, "bubble must not repeat in same session");

  // Hover card shows Click to Update + helper text
  pill.onmouseenter();
  const card = nodes["agy-live-quota-pill-card"];
  assert.ok(card, "card should open on hover");
  assert.equal(card.style.pointerEvents, "auto");
  assert.ok(card.innerHTML.includes("Click to Update"), card.innerHTML);
  assert.ok(card.innerHTML.includes("update live-quota"), card.innerHTML);
  assert.equal(vm.runInNewContext(POLL_JS, sandbox), 0);

  // Clicking Click to Update increments parameterless seq once and locks button
  assert.ok(updateBtn && typeof updateBtn.onclick === "function");
  updateBtn.onclick({ stopPropagation() {} });
  assert.equal(vm.runInNewContext(POLL_JS, sandbox), 1);
  assert.ok(card.innerHTML.includes("Updating..."), card.innerHTML);
  assert.ok(card.innerHTML.includes(" disabled"), card.innerHTML);

  // Double-click must NOT increment seq again while locked
  updateBtn.onclick({ stopPropagation() {} });
  assert.equal(vm.runInNewContext(POLL_JS, sandbox), 1);

  // Short hover bridge delay (~320ms) and cancel on re-entering card or pill
  const beforeLeaveCount = timers.length;
  pill.onmouseleave();
  assert.ok(nodes["agy-live-quota-pill-card"], "card must stay visible briefly for hover bridge");
  const hideTimer = timers.slice(beforeLeaveCount).find(t => t.ms >= 150 && t.ms <= 600);
  assert.ok(hideTimer, "card hover bridge delay must be short (150-600ms)");
  // Hovering the card cancels closing
  card.onmouseenter();
  hideTimer.fn();
  assert.ok(nodes["agy-live-quota-pill-card"], "card must remain open while hovered");
  // Leaving card starts hide timer; a 5s background render tick must NOT cancel it
  const beforeCardLeave = timers.length;
  card.onmouseleave();
  const cardHideTimer = timers.slice(beforeCardLeave).find(t => t.ms >= 150 && t.ms <= 600);
  assert.ok(cardHideTimer);
  const renderInterval = intervals.find(i => i.ms === 5000);
  assert.ok(renderInterval, "expected 5s render loop interval");
  renderInterval.fn();
  assert.ok(!clearedTimers.has(cardHideTimer.id), "background render tick must not cancel pending hide timer");
  cardHideTimer.fn();
  assert.equal(nodes["agy-live-quota-pill-card"], undefined, "card must close after delay when not hovered");
})().catch((e) => { console.error(e); process.exit(1); });
"""
        )
        proc = _run_node(harness)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
