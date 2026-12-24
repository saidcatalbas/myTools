# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller dual-target spec for sscDocTool:
  1. sscDocTool.exe     (Windows GUI subsystem — ZERO console window, custom icon!)
  2. sscDocTool-cli.exe (Windows Console subsystem — full terminal CLI sharing the same _internal!)
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).resolve().parents[1]
SRC_DIR = ROOT / "tools" / "sscdoctool" / "src"
STATIC_DIR = SRC_DIR / "sscdoctool" / "static"
ICON_PATH = STATIC_DIR / "favicon.ico"

ocr_datas, ocr_binaries, ocr_hidden = collect_all("rapidocr_onnxruntime")
p7z_datas, p7z_binaries, p7z_hidden = collect_all("py7zr")
cert_datas = collect_data_files("certifi")

datas = [
    (str(STATIC_DIR), "sscdoctool/static"),
] + ocr_datas + p7z_datas + cert_datas

binaries = ocr_binaries + p7z_binaries

hiddenimports = [
    "pillow_heif",
    "docx",
    "openpyxl",
    "yaml",
    "markdown",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "tkinter",
    "tkinter.filedialog",
] + ocr_hidden + p7z_hidden

a = Analysis(
    [str(ROOT / "tools" / "sscdoctool" / "launcher.py")],
    pathex=[str(ROOT / "shared"), str(SRC_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

# 1. Pure Windows GUI executable — ZERO command window on double-click or Open-With!
exe_gui = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sscDocTool",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
)

# 2. Companion Console CLI executable sharing the exact same _internal folder (~4 MB overhead)
exe_cli = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="sscDocTool-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
)

coll = COLLECT(
    exe_gui,
    exe_cli,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="sscdoctool",
)
