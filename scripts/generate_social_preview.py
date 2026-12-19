#!/usr/bin/env python3
"""
Reusable GitHub Social Preview generator (1280x640) for antigravity-desktop-live-quota-mcp.

Combines the live title-bar screenshot (assets/preview.png) and the hover card screenshot
(assets/hover-card.png) into a crisp dark-mode banner suitable for GitHub Social Preview.

Optional developer dependency: Pillow (`pip install pillow` or system `python-pillow`).
Not required at runtime by the zero-dependency MCP server.

Usage:
    python3 scripts/generate_social_preview.py
    python3 scripts/generate_social_preview.py --output assets/social-preview.png
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:
    print(
        "Error: Pillow (PIL) is required to run this asset generator.\n"
        "Install it with your package manager (e.g. pacman -S python-pillow) or `pip install pillow`.",
        file=sys.stderr,
    )
    sys.exit(1)

REPO_ROOT = Path(__file__).resolve().parent.parent
WIDTH = 1280
HEIGHT = 640

BG_TOP = (11, 15, 23)
BG_BOTTOM = (15, 21, 32)
TEXT_PRIMARY = (243, 244, 246)
TEXT_SECONDARY = (156, 163, 175)
TEXT_MUTED = (107, 114, 128)
ACCENT_GREEN = (74, 222, 128)
ACCENT_BLUE = (96, 165, 250)


def _find_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path_str in candidates:
        p = Path(path_str)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _load_fonts() -> dict[str, ImageFont.FreeTypeFont | ImageFont.ImageFont]:
    sans_bold = [
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    sans_reg = [
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/noto/NotoSans-Regular.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    mono_reg = [
        "/usr/share/fonts/TTF/JetBrainsMonoNerdFont-Regular.ttf",
        "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ]
    return {
        "title": _find_font(sans_bold, 54),
        "subtitle": _find_font(sans_reg, 29),
        "body": _find_font(sans_reg, 22),
        "mono": _find_font(mono_reg, 18),
        "footer": _find_font(mono_reg, 17),
    }


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (size[0] - 1, size[1] - 1)], radius=radius, fill=255)
    return mask


def _make_background() -> Image.Image:
    base = Image.new("RGBA", (WIDTH, HEIGHT), BG_TOP + (255,))
    draw = ImageDraw.Draw(base)
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        r = int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t)
        g = int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t)
        b = int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b, 255))

    # Subtle ambient glow behind the title bar & hover card area
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse([(680, 40), (1260, 560)], fill=(59, 130, 246, 26))
    gdraw.ellipse([(80, 20), (1180, 190)], fill=(34, 197, 94, 18))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=60))
    return Image.alpha_composite(base, glow)


def _paste_framed(
    canvas: Image.Image,
    img: Image.Image,
    pos: tuple[int, int],
    *,
    radius: int = 12,
    border_color: tuple[int, int, int, int] = (255, 255, 255, 42),
    glow_color: tuple[int, int, int, int] = (0, 0, 0, 140),
    glow_radius: int = 18,
    shadow_offset: tuple[int, int] = (0, 8),
) -> Image.Image:
    x, y = pos
    w, h = img.size

    # Drop shadow / glow layer
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    sx, sy = x + shadow_offset[0], y + shadow_offset[1]
    sdraw.rounded_rectangle([(sx, sy), (sx + w, sy + h)], radius=radius + 2, fill=glow_color)
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=glow_radius))
    canvas = Image.alpha_composite(canvas, shadow_layer)

    # Clipped screenshot
    rgba = img.convert("RGBA")
    mask = _rounded_mask((w, h), radius)
    clipped = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    clipped.paste(rgba, (0, 0), mask)
    canvas.alpha_composite(clipped, dest=(x, y))

    # Crisp 1px border
    border_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(border_layer)
    bdraw.rounded_rectangle([(x, y), (x + w - 1, y + h - 1)], radius=radius, outline=border_color, width=1)
    return Image.alpha_composite(canvas, border_layer)


def _prepare_bar_image(preview_path: Path, target_width: int) -> Image.Image:
    im = Image.open(preview_path).convert("RGBA")
    # Preserve full title-bar legibility; trim a small strip of empty left/middle padding
    # only if needed, otherwise scale cleanly with LANCZOS.
    w, h = im.size
    scale = target_width / w
    target_h = max(44, round(h * scale))
    return im.resize((target_width, target_h), Image.Resampling.LANCZOS)


def _detect_card_bbox(im: Image.Image) -> tuple[int, int, int, int]:
    """Detects the inner #1f2023 hover card rectangle to strip surrounding chat-background text."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    target = (31, 32, 35)

    def _is_card_bg(px: tuple[int, int, int]) -> bool:
        return all(abs(px[i] - target[i]) <= 12 for i in range(3))

    mid_y = h // 2
    left = next((x for x in range(w) if _is_card_bg(rgb.getpixel((x, mid_y)))), 0)
    right = next((x for x in range(w - 1, -1, -1) if _is_card_bg(rgb.getpixel((x, mid_y)))), w - 1)
    if right - left < w // 2:
        return (0, int(h * 0.105), w, h)
    mid_x = (left + right) // 2
    start_y = max(0, int(h * 0.08))
    top = next((y for y in range(start_y, h) if _is_card_bg(rgb.getpixel((mid_x, y)))), start_y)
    bottom = next((y for y in range(h - 1, start_y, -1) if _is_card_bg(rgb.getpixel((mid_x, y)))), h - 1)
    # Inset 1px so outer screenshot artifacts never bleed into the rounded border
    return (min(left + 1, w - 1), min(top + 1, h - 1), max(left + 2, right), max(top + 2, bottom))


def _prepare_card_image(card_path: Path, target_width: int) -> Image.Image:
    im = Image.open(card_path).convert("RGBA")
    bbox = _detect_card_bbox(im)
    card_only = im.crop(bbox)
    cw, ch = card_only.size
    scale = target_width / cw
    return card_only.resize((target_width, round(ch * scale)), Image.Resampling.LANCZOS)


def generate_social_preview(
    preview_path: Path,
    card_path: Path,
    output_path: Path,
) -> Path:
    fonts = _load_fonts()
    canvas = _make_background()

    # 1. Top live title bar spanning the banner
    bar_margin_x = 56
    bar_y = 54
    bar_img = _prepare_bar_image(preview_path, WIDTH - bar_margin_x * 2)
    canvas = _paste_framed(
        canvas,
        bar_img,
        (bar_margin_x, bar_y),
        radius=12,
        border_color=(148, 163, 184, 58),
        glow_color=(34, 197, 94, 52),
        glow_radius=16,
        shadow_offset=(0, 4),
    )

    # 2. Hover card aligned below the badge area on the right side
    card_w = 456
    card_img = _prepare_card_image(card_path, card_w)
    card_x = WIDTH - bar_margin_x - card_w - 16
    card_y = bar_y + bar_img.height + 52
    canvas = _paste_framed(
        canvas,
        card_img,
        (card_x, card_y),
        radius=14,
        border_color=(148, 163, 184, 72),
        glow_color=(0, 0, 0, 185),
        glow_radius=26,
        shadow_offset=(0, 14),
    )

    # 3. Left column typography (vertically balanced with the hover card)
    draw = ImageDraw.Draw(canvas)
    left_x = bar_margin_x + 4
    title_y = card_y + 22

    draw.text((left_x, title_y), "Live AI Quota Badge", font=fonts["title"], fill=TEXT_PRIMARY)
    draw.text(
        (left_x, title_y + 74),
        "for Google Antigravity Desktop",
        font=fonts["subtitle"],
        fill=TEXT_SECONDARY,
    )

    # Feature bullets / summary
    feat_y = title_y + 144
    draw.text(
        (left_x, feat_y),
        "Gemini · Claude · GPT",
        font=fonts["body"],
        fill=TEXT_PRIMARY,
    )
    draw.text(
        (left_x, feat_y + 34),
        "Remaining %, reset countdowns, hover card & burn rate",
        font=fonts["body"],
        fill=TEXT_SECONDARY,
    )

    # Accent tech bar
    tags_y = feat_y + 96
    draw.text(
        (left_x, tags_y),
        "MCP server  ·  zero dependencies  ·  Linux & Windows  ·  MIT",
        font=fonts["mono"],
        fill=ACCENT_GREEN,
    )

    # Footer URL
    footer_y = HEIGHT - 56
    draw.text(
        (left_x, footer_y),
        "github.com/Mefamex/antigravity-desktop-live-quota-mcp",
        font=fonts["footer"],
        fill=TEXT_MUTED,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, format="PNG", optimize=True)
    return output_path


def _read_server_version() -> str:
    cfg = REPO_ROOT / "config.py"
    if cfg.exists():
        m = re.search(r'SERVER_VERSION\s*(?::\s*str)?\s*=\s*"([^"]+)"', cfg.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return "0.0.0"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate 1280x640 GitHub Social Preview banner.")
    parser.add_argument(
        "--preview",
        type=Path,
        default=REPO_ROOT / "assets" / "preview.png",
        help="Path to the full title-bar screenshot (default: assets/preview.png)",
    )
    parser.add_argument(
        "--card",
        type=Path,
        default=REPO_ROOT / "assets" / "hover-card.png",
        help="Path to the hover-card screenshot (default: assets/hover-card.png)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "assets" / "social-preview.png",
        help="Output PNG path (default: assets/social-preview.png)",
    )
    parser.add_argument(
        "--archive",
        action="store_true",
        help="Also save a dated & versioned copy (social-preview-YYYY-MM-DD-vX.Y.Z.png)",
    )
    args = parser.parse_args()
    out = generate_social_preview(args.preview, args.card, args.output)
    print(f"Generated social preview -> {out} ({WIDTH}x{HEIGHT})")
    if args.archive:
        stamp = f"{dt.date.today().isoformat()}-v{_read_server_version()}"
        archive_path = out.with_name(f"{out.stem}-{stamp}{out.suffix}")
        shutil.copy2(out, archive_path)
        print(f"Archived social preview  -> {archive_path}")


if __name__ == "__main__":
    main()
