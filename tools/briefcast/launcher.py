"""PyInstaller standalone executable entry point for BriefCast."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (_ROOT / "shared", _ROOT / "tools" / "briefcast" / "src", _ROOT / "tools" / "mindvault" / "src"):
    if _p.exists() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from briefcast.cli import main

if __name__ == "__main__":
    main()
