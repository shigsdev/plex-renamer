#!/usr/bin/env python3
"""
appicon.py — Draws the Home Media Management icon: a white play symbol on a
rounded blue square (the app's accent colour). Used for the system-tray icon
(tray.py) and the browser-tab icons, static/favicon.ico and favicon.svg
(written by scripts/build_icon.py).
"""

from __future__ import annotations

from PIL import Image, ImageDraw

ACCENT = (79, 140, 255, 255)   # --accent in static/style.css (#4f8cff)
WHITE = (255, 255, 255, 255)

# The design, as fractions of the icon's width, shared by both drawings.
PAD = 1 / 16                    # margin around the square
RADIUS = 1 / 5                  # corner radius
# Play triangle, nudged right so it looks centred.
TRIANGLE = [(0.38, 0.28), (0.38, 0.72), (0.72, 0.5)]


def _hex(rgba: tuple[int, int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgba[:3])


def create_icon(size: int = 64) -> Image.Image:
    """The app icon as an RGBA image of ``size`` x ``size`` pixels."""
    # Draw large and scale down for smooth edges at 16/32 px.
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = round(big * PAD)
    draw.rounded_rectangle([pad, pad, big - pad - 1, big - pad - 1],
                           radius=round(big * RADIUS), fill=ACCENT)
    draw.polygon([(x * big, y * big) for x, y in TRIANGLE], fill=WHITE)
    return img.resize((size, size), Image.LANCZOS)


def icon_svg(view: int = 32) -> str:
    """The same icon as an SVG document (a sharp browser-tab icon)."""
    def n(v: float) -> str:
        return f"{v * view:g}"

    side = 1 - 2 * PAD
    points = " ".join(f"{n(x)},{n(y)}" for x, y in TRIANGLE)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {view} {view}" width="{view}" height="{view}">\n'
        f'  <rect x="{n(PAD)}" y="{n(PAD)}" width="{n(side)}" height="{n(side)}" '
        f'rx="{n(RADIUS)}" fill="{_hex(ACCENT)}"/>\n'
        f'  <polygon points="{points}" fill="{_hex(WHITE)}"/>\n'
        "</svg>\n"
    )
