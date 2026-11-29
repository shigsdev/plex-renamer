#!/usr/bin/env python3
"""scripts/build_icon.py — regenerate static/favicon.ico (16/32/48 px) from
appicon.create_icon, the same drawing the tray icon uses. The .ico is checked
in; re-run only after changing appicon.py.

    python scripts/build_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from appicon import create_icon  # noqa: E402

OUT = ROOT / "static" / "favicon.ico"
SIZES = [(16, 16), (32, 32), (48, 48)]

if __name__ == "__main__":
    create_icon(256).save(OUT, format="ICO", sizes=SIZES)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size} bytes)")
