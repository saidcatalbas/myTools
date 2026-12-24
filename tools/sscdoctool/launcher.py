"""PyInstaller standalone executable entry point for sscDocTool (supports windowless GUI & CLI)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Guard stdout/stderr for --windowed (GUI subsystem) builds so no print/logging ever crashes
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

_ROOT = Path(__file__).resolve().parents[2]
for _p in (_ROOT / "shared", _ROOT / "tools" / "sscdoctool" / "src"):
    if _p.exists() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from sscdoctool.cli import main

if __name__ == "__main__":
    main()
