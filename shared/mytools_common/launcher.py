"""Dual-mode desktop app window + web server launcher and native file dialogs."""

from __future__ import annotations

import ctypes
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Optional

import uvicorn


def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def is_launched_by_double_click() -> bool:
    """Detect whether a Windows console EXE was double-clicked from Explorer."""
    if os.name != "nt":
        return False
    try:
        arr = (ctypes.c_uint32 * 4)()
        count = ctypes.windll.kernel32.GetConsoleProcessList(arr, 4)
        return count == 1
    except Exception:
        return False


def hide_console_window() -> None:
    """Hide the attached Windows console window cleanly when opening desktop UI."""
    if os.name != "nt":
        return
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass


def _wait_for_server(url: str, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.5) as resp:
                if resp.status < 500:
                    return True
        except Exception:
            time.sleep(0.1)
    return False


def launch_desktop_app(
    app: Any,
    *,
    title: str,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    use_app_window: bool = True,
    width: int = 1380,
    height: int = 880,
    hide_console_on_double_click: bool = True,
    initial_path: str = "/",
) -> None:
    """Start local FastAPI app and open a sleek desktop app window (or browser tab)."""
    from .paths import find_browser_app_binary

    actual_port = port or find_free_port(host)
    base_url = f"http://{host}:{actual_port}"
    launch_url = f"{base_url}{initial_path if initial_path.startswith('/') else '/' + initial_path}"
    health_url = f"{base_url}/api/health"

    shutdown_event = threading.Event()
    app.state.shutdown_event = shutdown_event

    # Expose a clean shutdown endpoint if not already registered
    existing_paths = {getattr(r, "path", None) for r in getattr(app, "routes", [])}
    if "/api/shutdown" not in existing_paths:
        @app.post("/api/shutdown")
        def _shutdown() -> dict[str, Any]:
            shutdown_event.set()
            return {"ok": True}

    if "/api/health" not in existing_paths:
        @app.get("/api/health")
        def _health() -> dict[str, Any]:
            return {"status": "ok", "app": title}

    # In PyInstaller --windowed (GUI) EXEs, sys.stdout/sys.stderr are None, which crashes uvicorn's default TTY log formatter
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    config = uvicorn.Config(
        app,
        host=host,
        port=actual_port,
        log_level="warning",
        access_log=False,
        log_config=None,
    )
    server = uvicorn.Server(config)
    # Prevent uvicorn from hijacking signals when we manage lifecycle
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    if not _wait_for_server(health_url, timeout=15.0):
        print(f"[Hata] {title} sunucusu başlatılamadı.", file=sys.stderr)
        server.should_exit = True
        return

    double_clicked = is_launched_by_double_click()
    if (not double_clicked) or (not open_browser):
        print(f"\n  {title} çalışıyor: {launch_url}", flush=True)
        print("  Durdurmak için pencereyi kapatın veya Ctrl+C basın.\n", flush=True)

    edge_proc: Optional[subprocess.Popen[Any]] = None
    temp_profile: Optional[str] = None

    try:
        if open_browser:
            browser_bin = find_browser_app_binary() if use_app_window else None
            if browser_bin:
                temp_profile = tempfile.mkdtemp(prefix="mytools_ui_")
                cmd = [
                    browser_bin,
                    f"--app={launch_url}",
                    f"--user-data-dir={temp_profile}",
                    f"--window-size={width},{height}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-extensions",
                ]
                if double_clicked and hide_console_on_double_click:
                    hide_console_window()
                start_t = time.monotonic()
                edge_proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                # Poll until app window closes, shutdown requested, or Ctrl+C
                while not shutdown_event.is_set() and server_thread.is_alive():
                    if edge_proc.poll() is not None:
                        elapsed = time.monotonic() - start_t
                        if elapsed >= 2.0:
                            # User closed the desktop window normally
                            break
                        else:
                            # Browser handed off to an existing process; wait on shutdown_event
                            edge_proc = None
                            break
                    time.sleep(0.25)

                if edge_proc is None:
                    while not shutdown_event.is_set() and server_thread.is_alive():
                        time.sleep(0.3)
            else:
                webbrowser.open(launch_url)
                while not shutdown_event.is_set() and server_thread.is_alive():
                    time.sleep(0.3)
        else:
            while not shutdown_event.is_set() and server_thread.is_alive():
                time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)
        if edge_proc and edge_proc.poll() is None:
            try:
                edge_proc.terminate()
            except Exception:
                pass
        if temp_profile:
            shutil.rmtree(temp_profile, ignore_errors=True)


def pick_folder_dialog(title: str = "Klasör Seçin", initial_dir: Optional[str] = None) -> Optional[str]:
    """Open native OS folder picker dialog safely from a worker thread."""
    result: list[Optional[str]] = [None]

    def _run() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            selected = filedialog.askdirectory(
                title=title,
                initialdir=initial_dir or str(Path.home()),
            )
            root.destroy()
            result[0] = selected or None
        except Exception:
            result[0] = None

    t = threading.Thread(target=_run)
    t.start()
    t.join()
    return result[0]


def pick_files_dialog(
    title: str = "Dosya Seçin",
    multiple: bool = True,
    filetypes: Optional[list[tuple[str, str]]] = None,
    initial_dir: Optional[str] = None,
) -> list[str]:
    """Open native OS file picker dialog safely from a worker thread."""
    result: list[str] = []

    def _run() -> None:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            ft = filetypes or [("Tüm Dosyalar", "*.*")]
            if multiple:
                selected = filedialog.askopenfilenames(
                    title=title,
                    filetypes=ft,
                    initialdir=initial_dir or str(Path.home()),
                )
                result.extend(list(selected))
            else:
                selected = filedialog.askopenfilename(
                    title=title,
                    filetypes=ft,
                    initialdir=initial_dir or str(Path.home()),
                )
                if selected:
                    result.append(selected)
            root.destroy()
        except Exception:
            pass

    t = threading.Thread(target=_run)
    t.start()
    t.join()
    return result
