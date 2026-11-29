#!/usr/bin/env python3
"""
appicon.py — Draws the Home Media Management icon: a white play symbol on a
rounded blue square (the app's accent colour). Used for the system-tray icon
(tray.py) and the browser favicon (scripts/build_icon.py).
"""

from __future__ import annotations

from PIL import Image, ImageDraw

ACCENT = (79, 140, 255, 255)   # --accent in static/style.css (#4f8cff)
WHITE = (255, 255, 255, 255)


def create_icon(size: int = 64) -> Image.Image:
    """The app icon as an RGBA image of ``size`` x ``size`` pixels."""
    # Draw large and scale down for smooth edges at 16/32 px.
    big = size * 4
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = big // 16
    draw.rounded_rectangle([pad, pad, big - pad - 1, big - pad - 1],
                           radius=big // 5, fill=ACCENT)
    # Play triangle, nudged right so it looks centred.
    left, right = big * 0.38, big * 0.72
    top, bottom = big * 0.28, big * 0.72
    draw.polygon([(left, top), (left, bottom), (right, big / 2)], fill=WHITE)
    return img.resize((size, size), Image.LANCZOS)
