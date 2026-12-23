"""
Unit tests for Antigravity Desktop v2.43.0 model selector compatibility:
1. `Extra` and `Extra High` thinking-level suffix stripping in `normalizeModelLabel`.
2. Localized `aria-label` matching via colon (`:` / full-width `\uFF1A`) extraction and
   `btn.innerText` fallback in `detectActiveModelGroup`.
3. Backward compatibility with English labels, `Claude Sonnet 5.5`, `Gemini Argon`,
   and legacy Node DOM mocks.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from src.ui_payload import build_injection_js


@unittest.skipUnless(shutil.which("node"), "Node.js is required for JS payload tests")
class TestV243ModelSelector(unittest.TestCase):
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
        self.assertEqual(
            proc.returncode,
            0,
            f"Node failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def _run_detection_cases(self, cases: list[dict], groups: list[dict] | None = None) -> list[str]:
        payload = build_injection_js()
        quota_groups = groups or [
            {
                "displayName": "Gemini Models",
                "description": "Includes: Gemini Quartz, Gemini Neon, Gemini Helium, Gemini Hydrogen",
                "buckets": [{"window": "weekly", "remainingFraction": 0.9}],
            },
            {
                "displayName": "Claude and GPT models",
                "description": "Includes: Claude Sonnet 5.5, Claude Opus 5.5",
                "buckets": [{"window": "weekly", "remainingFraction": 0.8}],
            },
            {
                "displayName": "Gemini Argon",
                "description": "Includes: Gemini Argon",
                "buckets": [{"window": "weekly", "remainingFraction": 0.7}],
            },
        ]
        cases_json = json.dumps(cases, ensure_ascii=False)
        groups_json = json.dumps(quota_groups, ensure_ascii=False)

        script = f"""
const elementsById = new Map();
const titleBar = {{
  children: [],
  appendChild(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  insertBefore(el) {{ el.parentElement = this; this.children.push(el); if (el.id) elementsById.set(el.id, el); }},
  querySelector() {{ return null; }},
  getBoundingClientRect() {{ return {{ left: 0, top: 4, right: 1200, bottom: 46, width: 1200, height: 42 }}; }}
}};

let activeCase = null;

function makeTriggerButton(c) {{
  if (c.noGetAttribute) {{
    return {{ innerText: c.innerText || '' }};
  }}
  return {{
    getAttribute(k) {{
      if (k === 'aria-label') return c.ariaLabel ?? null;
      return null;
    }},
    innerText: c.innerText || ''
  }};
}}

global.window = {{
  innerWidth: 1400,
  innerHeight: 900,
  __APP_CONFIG__: {{ csrfToken: 'tok' }},
  addEventListener() {{}},
  removeEventListener() {{}}
}};

global.document = {{
  head: {{ appendChild() {{}} }},
  body: {{ appendChild(el) {{ if (el.id) elementsById.set(el.id, el); }} }},
  getElementById: (id) => elementsById.get(id) || null,
  createElement: (tag) => ({{
    tagName: tag.toUpperCase(),
    id: '',
    style: {{}},
    innerHTML: '',
    tabIndex: 0,
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    remove() {{ if (this.id) elementsById.delete(this.id); }},
    getBoundingClientRect() {{ return {{ left: 100, top: 10, right: 320, bottom: 32, width: 220, height: 22 }}; }}
  }}),
  querySelector: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return titleBar;
    if (sel.includes('model-selector-trigger')) {{
      return activeCase && activeCase.hasTrigger !== false ? makeTriggerButton(activeCase) : null;
    }}
    return null;
  }},
  querySelectorAll: (sel) => {{
    if (sel === '[class*="@container/titlebar"]') return [titleBar];
    if (sel === 'button') {{
      const list = (activeCase && activeCase.fallbackButtons) || [];
      return list.map((text) => ({{ innerText: text }}));
    }}
    return [];
  }},
  addEventListener() {{}},
  removeEventListener() {{}}
}};

global.MutationObserver = class {{ observe() {{}} disconnect() {{}} }};
global.ResizeObserver = class {{ observe() {{}} disconnect() {{}} }};
global.requestAnimationFrame = (fn) => {{ fn(); return 1; }};
global.cancelAnimationFrame = () => {{}};
global.setInterval = () => 1;
global.clearInterval = () => {{}};
global.setTimeout = () => 1;
global.clearTimeout = () => {{}};

const groups = {groups_json};
global.fetch = async () => ({{
  ok: true,
  status: 200,
  json: async () => ({{ response: {{ groups }} }})
}});

function runPayload() {{
  {payload};
}}

const cases = {cases_json};
(async () => {{
  const results = [];
  for (const c of cases) {{
    activeCase = c;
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
        return out["results"]

    def test_extra_and_extra_high_thinking_levels(self) -> None:
        cases = [
            {"ariaLabel": "Select model, current: Gemini Neon Extra. Applies to /btw"},
            {"ariaLabel": "Select model, current: Gemini Helium (Extra). Applies to /btw"},
            {"ariaLabel": "Select model, current: Gemini Hydrogen Extra High"},
            {"ariaLabel": "Select model, current: Gemini Neon (Extra High). Applies to /btw"},
            # Verify suffix stripping via dynamic description candidate ('gemini quartz')
            # which is not in the hardcoded fallback keywords:
            {"ariaLabel": "Select model, current: Quartz (Extra)"},
            {"ariaLabel": "Select model, current: Quartz (Extra High)"},
            {"ariaLabel": "Select model, current: Quartz Extra"},
            {"ariaLabel": "Select model, current: Quartz Extra High"},
            # Standalone effort labels should normalize to empty and not false-match:
            {"ariaLabel": "Select model, current: Extra", "innerText": ""},
            {"ariaLabel": "Select model, current: Extra High", "innerText": ""},
            # Standalone effort aria-label should fall back to innerText when present:
            {"ariaLabel": "Select model, current: Extra High", "innerText": "Gemini Neon Extra"},
            # Fallback button scan with Extra / Extra High suffixes:
            {"hasTrigger": False, "fallbackButtons": ["Gemini Hydrogen Extra High"]},
        ]
        results = self._run_detection_cases(cases)
        self.assertEqual(
            results,
            [
                "gemini",
                "gemini",
                "gemini",
                "gemini",
                "gemini",
                "gemini",
                "gemini",
                "gemini",
                "",
                "",
                "gemini",
                "gemini",
            ],
        )

    def test_localized_aria_label_colon_extraction(self) -> None:
        cases = [
            # Turkish localized prefix with ASCII colon (dynamic description match requires stripping prefix):
            {"ariaLabel": "Model seç, mevcut: Quartz (Extra High)"},
            {"ariaLabel": "Model seç, mevcut: Gemini Neon (Extra High)"},
            # Japanese localized prefix with full-width colon (U+FF1A):
            {"ariaLabel": "モデルを選択、現在：Quartz (Extra)"},
            {"ariaLabel": "モデルを選択、現在：Gemini Helium (Extra)"},
            # French localized prefix with spaced colon:
            {"ariaLabel": "Sélectionner un modèle, actuel : Quartz Extra High"},
            {"ariaLabel": "Sélectionner un modèle, actuel : Claude Sonnet 5.5 (Extra High)"},
        ]
        results = self._run_detection_cases(cases)
        self.assertEqual(
            results,
            ["gemini", "gemini", "gemini", "gemini", "gemini", "claude"],
        )

    def test_localized_aria_label_falls_back_to_inner_text_and_button_scan(self) -> None:
        cases = [
            # Localized aria-label without colon -> falls back to btn.innerText:
            {"ariaLabel": "Modeli değiştir", "innerText": "Gemini Neon Extra"},
            {"ariaLabel": "モデルを変更", "innerText": "Claude Sonnet 5.5"},
            {"ariaLabel": "Changer de modèle", "innerText": "Gemini Argon"},
            # Localized aria-label with colon but unrecognized value -> falls back to btn.innerText:
            {"ariaLabel": "モデルを選択、現在：不明", "innerText": "Gemini Hydrogen Extra High"},
            {"ariaLabel": "Model seç, mevcut: Bilinmeyen", "innerText": "Quartz (Extra High)"},
            # Unrecognized aria-label and empty innerText -> falls back to scanning all buttons:
            {
                "ariaLabel": "Modeli değiştir",
                "innerText": "",
                "fallbackButtons": ["Settings", "Claude Sonnet 5.5"],
            },
        ]
        results = self._run_detection_cases(cases)
        self.assertEqual(
            results,
            ["gemini", "claude", "argon", "gemini", "gemini", "claude"],
        )

    def test_backward_compatibility_english_claude_argon_and_legacy_mock(self) -> None:
        cases = [
            {"ariaLabel": "Select model, current: Gemini Neon (High). Applies to /btw"},
            {"ariaLabel": "Select model, current: Claude Sonnet 5.5 (XHigh). Applies to /btw"},
            {"ariaLabel": "Select model, current: Gemini Argon (Low)"},
            {"hasTrigger": False, "fallbackButtons": ["Claude Sonnet 5.5"]},
            {"hasTrigger": False, "fallbackButtons": ["Gemini Argon"]},
            # Legacy mock where trigger button omits getAttribute():
            {"noGetAttribute": True, "innerText": "Gemini Neon (Extra High)"},
        ]
        results = self._run_detection_cases(cases)
        self.assertEqual(
            results,
            ["gemini", "claude", "argon", "claude", "argon", "gemini"],
        )

    def test_trailing_sentence_and_prefix_isolation_regressions(self) -> None:
        cases = [
            # Trailing sentence containing a colon + keyword must be stripped BEFORE lastColon slicing:
            {
                "ariaLabel": "Select model, current: UnknownModel (Extra High). Note: Pro tip",
                "innerText": "",
            },
            # Localized labels with trailing ASCII or CJK sentence containing a second colon:
            {
                "ariaLabel": "Model seç, mevcut: Quartz (Extra High). Not: /btw",
                "innerText": "",
            },
            {
                "ariaLabel": "モデルを選択、現在：Quartz (Extra High)。補足：/btw",
                "innerText": "",
            },
            # Prefix containing a model keyword ('Pro') must NOT override innerText when afterColon is unrecognized:
            {
                "ariaLabel": "Pro model seç, mevcut: Bilinmeyen",
                "innerText": "Claude Sonnet 5.5",
            },
            # Standard English label still matches cleanly via afterColon:
            {
                "ariaLabel": "Select model, current: Gemini Neon (Extra)",
                "innerText": "",
            },
            # Non-string aria-label mock return must not throw on .lastIndexOf():
            {
                "ariaLabel": 12345,
                "innerText": "Gemini Neon (Extra High)",
            },
            # When trigger button has non-empty unrecognized innerText, do NOT scan unrelated page buttons:
            {
                "ariaLabel": "Modeli değiştir",
                "innerText": "UnknownModel",
                "fallbackButtons": ["Upgrade to Pro"],
            },
            # When trigger button has whitespace-only innerText, page button scan still works:
            {
                "ariaLabel": "Modeli değiştir",
                "innerText": "   ",
                "fallbackButtons": ["Settings", "Claude Sonnet 5.5"],
            },
        ]
        results = self._run_detection_cases(cases)
        self.assertEqual(
            results,
            ["", "gemini", "gemini", "claude", "gemini", "gemini", "", "claude"],
        )


if __name__ == "__main__":
    unittest.main()
