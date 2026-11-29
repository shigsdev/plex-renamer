#!/usr/bin/env python3
"""scripts/build_icon.py — regenerate the browser-tab icons from appicon.py,
the same design the tray icon uses: static/favicon.svg (sharp, preferred by
modern browsers) and static/favicon.ico (16/32/48 px fallback). Both are
checked in; re-run only after changing appicon.py.

    python scripts/build_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from appicon import create_icon, icon_svg  # noqa: E402

OUT = ROOT / "static" / "favicon.ico"
SVG = ROOT / "static" / "favicon.svg"
SIZES = [(16, 16), (32, 32), (48, 48)]

if __name__ == "__main__":
    create_icon(256).save(OUT, format="ICO", sizes=SIZES)
    SVG.write_text(icon_svg(), encoding="utf-8", newline="\n")
    for path in (OUT, SVG):
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")
