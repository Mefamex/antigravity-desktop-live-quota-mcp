"""Repository integrity tests: version sync, Markdown links, and README parity."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import config

REPO_ROOT = Path(__file__).resolve().parent.parent


def _strip_fenced_code_blocks(text: str) -> str:
    """Remove fenced code blocks (``` or ~~~) so example links inside code are ignored."""
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in text.splitlines():
        stripped = line.lstrip()
        if fence_char is None:
            m = re.match(r"^(`{3,}|~{3,})", stripped)
            if m:
                fence_char = m.group(1)[0]
                fence_len = len(m.group(1))
                continue
            out.append(line)
        else:
            if re.match(rf"^{re.escape(fence_char)}{{{fence_len},}}\s*$", stripped):
                fence_char = None
                fence_len = 0
    return "\n".join(out)


def _strip_inline_code_spans(text: str) -> str:
    """Remove inline backtick code spans so documented link syntax is not linted."""
    return re.sub(r"(`+)(?:(?!\1).)+?\1", "", text)


def _github_heading_slug(heading: str) -> str:
    """Approximate GitHub Flavored Markdown heading slug generation."""
    s = re.sub(r"<[^>]+>", "", heading)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"\s", "-", s)
    return s


def _collect_heading_anchors(text: str) -> set[str]:
    """Collect heading anchor slugs from Markdown text (ignoring fenced code blocks)."""
    seen: dict[str, int] = {}
    anchors: set[str] = set()
    for line in _strip_fenced_code_blocks(text).splitlines():
        match = re.match(r"^#{1,6}\s+(.*)$", line)
        if not match:
            continue
        base = _github_heading_slug(match.group(1))
        count = seen.get(base, 0)
        seen[base] = count + 1
        anchors.add(base if count == 0 else f"{base}-{count}")
    return anchors


def _parse_link_target(raw_target: str) -> str:
    """Extract the URL/path portion from a Markdown link or HTML src attribute."""
    s = raw_target.strip()
    if not s:
        return ""
    if s.startswith("<"):
        end = s.find(">")
        if end != -1:
            return s[1:end].strip()
    parts = s.split()
    return parts[0] if parts else ""


def _iter_repo_markdown_files() -> list[Path]:
    """Return repository Markdown files excluding gitignored *.local.md files."""
    files = list(REPO_ROOT.glob("*.md"))
    docs_dir = REPO_ROOT / "docs"
    if docs_dir.is_dir():
        files.extend(docs_dir.rglob("*.md"))
    return sorted(p for p in files if not p.name.endswith(".local.md"))


class TestRepoIntegrity(unittest.TestCase):
    def test_server_version_is_synced_across_repo(self) -> None:
        version = config.SERVER_VERSION
        parts = version.split(".")
        self.assertEqual(len(parts), 3, f"Expected semver X.Y.Z, got {version!r}")
        major_minor_x = f"{parts[0]}.{parts[1]}.x"

        # pyproject.toml
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        m_py = re.search(r'^version\s*=\s*"([^"]+)"', pyproject_text, flags=re.MULTILINE)
        self.assertIsNotNone(m_py, "version missing from pyproject.toml")
        self.assertEqual(m_py.group(1), version)

        # .codex-plugin/plugin.json
        plugin_data = json.loads(
            (REPO_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(plugin_data.get("version"), version)

        # SECURITY.md supported version line (e.g. | 1.10.x | :white_check_mark: |)
        security_text = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertRegex(
            security_text,
            rf"\|\s*`?{re.escape(major_minor_x)}`?\s*\|\s*:white_check_mark:\s*\|",
            f"SECURITY.md does not list {major_minor_x} as supported",
        )

        # README.md and README.tr.md status table version
        for readme_name in ("README.md", "README.tr.md"):
            readme_text = (REPO_ROOT / readme_name).read_text(encoding="utf-8")
            self.assertRegex(
                readme_text,
                rf"\|\s*\*\*Status\*\*\s*\|.*v{re.escape(version)}\b",
                f"{readme_name} Status row does not match v{version}",
            )

        # tests/verify_all.py expected server_version assertion
        verify_text = (REPO_ROOT / "tests" / "verify_all.py").read_text(encoding="utf-8")
        self.assertRegex(
            verify_text,
            rf'server_version"\)\s*==\s*"{re.escape(version)}"',
            f"tests/verify_all.py does not assert server_version == {version!r}",
        )

    def test_markdown_local_links_and_images_exist(self) -> None:
        md_files = _iter_repo_markdown_files()
        self.assertGreater(len(md_files), 0)

        anchors_cache: dict[Path, set[str]] = {}

        def get_anchors(path: Path) -> set[str]:
            if path not in anchors_cache:
                anchors_cache[path] = _collect_heading_anchors(path.read_text(encoding="utf-8"))
            return anchors_cache[path]

        broken: list[str] = []
        link_re = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
        img_re = re.compile(r'<img\b[^>]*\ssrc=["\']([^"\']+)["\']', flags=re.IGNORECASE)

        for md_path in md_files:
            text = md_path.read_text(encoding="utf-8")
            cleaned = _strip_inline_code_spans(_strip_fenced_code_blocks(text))
            anchors = get_anchors(md_path.resolve())
            rel_md = md_path.relative_to(REPO_ROOT).as_posix()

            targets = link_re.findall(cleaned) + img_re.findall(cleaned)
            for raw_target in targets:
                target = _parse_link_target(raw_target)
                if not target:
                    continue
                if target.lower().startswith(("http://", "https://", "mailto:", "data:")):
                    continue
                if "\\" in target:
                    broken.append(f"{rel_md}: backslash in link {target!r}")
                    continue
                if target.startswith("#"):
                    fragment = unquote(target[1:])
                    if fragment not in anchors:
                        broken.append(f"{rel_md}: broken anchor {target!r}")
                    continue

                path_part, _, fragment = target.partition("#")
                path_part = unquote(path_part)
                if not path_part:
                    continue
                resolved = (md_path.parent / path_part).resolve()
                if not resolved.is_relative_to(REPO_ROOT):
                    broken.append(f"{rel_md}: link escapes repo root {target!r}")
                    continue
                if not resolved.exists():
                    broken.append(f"{rel_md}: missing target {target!r}")
                    continue
                if fragment and resolved.is_file() and resolved.suffix.lower() == ".md":
                    target_anchors = get_anchors(resolved)
                    if unquote(fragment) not in target_anchors:
                        broken.append(f"{rel_md}: broken cross-file anchor {target!r}")

        self.assertEqual(broken, [], "Broken Markdown links/images:\n" + "\n".join(broken))

    def test_readme_en_and_tr_local_image_parity(self) -> None:
        md_img_re = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
        html_img_re = re.compile(r'<img\b[^>]*\ssrc=["\']([^"\']+)["\']', flags=re.IGNORECASE)

        def extract_local_images(readme_name: str) -> list[str]:
            text = _strip_inline_code_spans(
                _strip_fenced_code_blocks((REPO_ROOT / readme_name).read_text(encoding="utf-8"))
            )
            images: list[str] = []
            # Preserve document order across both Markdown and HTML image tags.
            combined = re.compile(
                rf"{md_img_re.pattern}|{html_img_re.pattern}", flags=re.IGNORECASE
            )
            for m_md, m_html in combined.findall(text):
                src = _parse_link_target(m_md or m_html)
                if src and not src.lower().startswith(("http://", "https://", "data:")):
                    images.append(PurePosixPath(unquote(src)).as_posix())
            return images

        en_images = extract_local_images("README.md")
        tr_images = extract_local_images("README.tr.md")
        self.assertGreater(len(en_images), 0)
        self.assertEqual(en_images, tr_images)


if __name__ == "__main__":
    unittest.main()
