"""Path resolution, resource discovery, and binary lookup helpers."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_base_data_dir() -> Path:
    """Return root persistent data directory for myTools."""
    override = os.environ.get("MYTOOLS_DATA_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        base = Path(local_app) / "myTools" if local_app else Path.home() / ".mytools"
    else:
        base = Path.home() / ".local" / "share" / "myTools"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_app_data_dir(app_name: str) -> Path:
    """Return app-specific persistent data directory."""
    path = get_base_data_dir() / app_name
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_models_dir() -> Path:
    """Return shared cache directory for local AI/Whisper/OCR models."""
    path = get_base_data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_vault_db_path() -> Path:
    """Return canonical MindVault SQLite database path (shared for BriefCast integration)."""
    override = os.environ.get("MINDVAULT_DB")
    if override:
        p = Path(override)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    return get_app_data_dir("mindvault") / "vault.db"


def get_resource_path(relative_path: str, module_file: str) -> Path:
    """Resolve static/template asset path for both source runs and PyInstaller builds."""
    if is_frozen():
        meipass = Path(getattr(sys, "_MEIPASS"))
        candidate = meipass / relative_path
        if candidate.exists():
            return candidate
    module_dir = Path(module_file).resolve().parent
    candidate = module_dir / relative_path
    if candidate.exists():
        return candidate
    # Fallback walking up one level
    parent_candidate = module_dir.parent / relative_path
    if parent_candidate.exists():
        return parent_candidate
    return candidate


def _find_winget_binary(exe_name: str) -> Optional[str]:
    if os.name != "nt":
        return None
    local_app = os.environ.get("LOCALAPPDATA")
    if not local_app:
        return None
    winget_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
    if not winget_root.exists():
        return None
    for match in winget_root.rglob(exe_name):
        if match.is_file():
            return str(match)
    return None


def find_ffmpeg() -> Optional[str]:
    """Locate ffmpeg executable on PATH or common Windows locations."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    if os.name == "nt":
        candidates = [
            Path("C:/ffmpeg/bin/ffmpeg.exe"),
            Path("C:/Program Files/ffmpeg/bin/ffmpeg.exe"),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Links/ffmpeg.exe",
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        return _find_winget_binary("ffmpeg.exe")
    return None


def find_ffprobe() -> Optional[str]:
    """Locate ffprobe executable alongside ffmpeg or on PATH."""
    found = shutil.which("ffprobe")
    if found:
        return found
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        sibling = Path(ffmpeg).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if sibling.is_file():
            return str(sibling)
    return _find_winget_binary("ffprobe.exe")


def find_browser_app_binary() -> Optional[str]:
    """Find Microsoft Edge, Chrome, or Brave for clean --app desktop window mode."""
    if os.name != "nt":
        for name in ("microsoft-edge", "google-chrome", "chromium", "brave-browser"):
            found = shutil.which(name)
            if found:
                return found
        return None

    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")

    candidates = [
        Path(pf86) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Microsoft/Edge/Application/msedge.exe",
        Path(pf) / "Google/Chrome/Application/chrome.exe",
        Path(pf86) / "Google/Chrome/Application/chrome.exe",
        Path(local) / "Google/Chrome/Application/chrome.exe",
        Path(pf) / "BraveSoftware/Brave-Browser/Application/brave.exe",
        Path(local) / "BraveSoftware/Brave-Browser/Application/brave.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None
