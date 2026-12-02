#!/usr/bin/env python3
"""Regenerate the application icons from the painter in zerotiertray.icons."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from zerotiertray import icons  # noqa: E402

SIZES = (48, 64, 128, 256, 512)
NAME = "zerotier-tray"

def main() -> int:
    QGuiApplication([])
    for size in SIZES:
        pm = icons.logo_pixmap(size, True)
        out = HERE / f"{NAME}-{size}.png"
        pm.save(str(out), "PNG")
        print(f"wrote {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
