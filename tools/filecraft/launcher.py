"""PyInstaller standalone executable entry point for FileCraft."""

from __future__ import annotations

import sys
from pathlib import Path

# Support running directly from source as well as frozen EXE
_ROOT = Path(__file__).resolve().parents[2]
for _p in (_ROOT / "shared", _ROOT / "tools" / "filecraft" / "src"):
    if _p.exists() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from filecraft.cli import main

if __name__ == "__main__":
    main()
