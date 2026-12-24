"""Dual-mode desktop app window + web server launcher with zero-orphan Win32 Job Object cleanup."""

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


class _Win32ProcessJob:
    """Win32 Job Object with KILL_ON_JOB_CLOSE so closing the app terminates all child browser processes."""

    def __init__(self) -> None:
        self._handle: Any = None
        if os.name != "nt":
            return
        try:
            k32 = ctypes.windll.kernel32
            k32.CreateJobObjectW.restype = ctypes.c_void_p
            handle = k32.CreateJobObjectW(None, None)
            if not handle:
                return

            class _IO_COUNTERS(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
                )]

            class _BASIC_LIMIT(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", ctypes.c_uint32),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", ctypes.c_uint32),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", ctypes.c_uint32),
                    ("SchedulingClass", ctypes.c_uint32),
                ]

            class _EXTENDED_LIMIT(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _BASIC_LIMIT),
                    ("IoInfo", _IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = _EXTENDED_LIMIT()
            # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000) | JOB_OBJECT_LIMIT_BREAKAWAY_OK (0x0800)
            info.BasicLimitInformation.LimitFlags = 0x2000
            JobObjectExtendedLimitInformation = 9
            k32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
            ok = k32.SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if ok:
                self._handle = handle
            else:
                k32.CloseHandle(handle)
        except Exception:
            self._handle = None

    def assign(self, pid: int) -> bool:
        if os.name != "nt" or not self._handle:
            return False
        try:
            k32 = ctypes.windll.kernel32
            PROCESS_SET_QUOTA = 0x0100
            PROCESS_TERMINATE = 0x0001
            k32.OpenProcess.restype = ctypes.c_void_p
            proc_handle = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, int(pid))
            if not proc_handle:
                return False
            try:
                k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                return bool(k32.AssignProcessToJobObject(self._handle, proc_handle))
            finally:
                k32.CloseHandle(proc_handle)
        except Exception:
            return False

    def terminate_and_close(self) -> None:
        if os.name != "nt" or not self._handle:
            return
        try:
            k32 = ctypes.windll.kernel32
            k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            k32.TerminateJobObject(self._handle, 0)
            k32.CloseHandle(self._handle)
        except Exception:
            pass
        self._handle = None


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
    enable_heartbeat_shutdown: bool = True,
) -> None:
    """Start local FastAPI app, open sleek desktop window, and guarantee zero-orphan cleanup on exit."""
    from .paths import find_browser_app_binary

    actual_port = port or find_free_port(host)
    base_url = f"http://{host}:{actual_port}"
    launch_url = f"{base_url}{initial_path if initial_path.startswith('/') else '/' + initial_path}"
    health_url = f"{base_url}/api/health"

    shutdown_event = threading.Event()
    lifecycle_state: dict[str, Any] = {
        "ever_connected": False,
        "last_ping": 0.0,
        "closing_at": None,
    }
    app.state.shutdown_event = shutdown_event
    app.state.lifecycle = lifecycle_state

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

    if "/api/lifecycle/ping" not in existing_paths:
        @app.post("/api/lifecycle/ping")
        def _lifecycle_ping() -> dict[str, Any]:
            now = time.monotonic()
            lifecycle_state["ever_connected"] = True
            lifecycle_state["last_ping"] = now
            lifecycle_state["closing_at"] = None
            return {"ok": True}

    if "/api/lifecycle/closing" not in existing_paths:
        @app.post("/api/lifecycle/closing")
        def _lifecycle_closing() -> dict[str, Any]:
            lifecycle_state["closing_at"] = time.monotonic()
            return {"ok": True}

    # Guard stdout/stderr in PyInstaller --windowed (GUI) EXEs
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
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    if not _wait_for_server(health_url, timeout=15.0):
        print(f"[Hata] {title} sunucusu başlatılamadı.", file=sys.stderr, flush=True)
        server.should_exit = True
        return

    double_clicked = is_launched_by_double_click()
    if (not double_clicked) or (not open_browser):
        print(f"\n  {title} çalışıyor: {launch_url}", flush=True)
        print("  Durdurmak için pencereyi kapatın veya Ctrl+C basın.\n", flush=True)

    edge_proc: Optional[subprocess.Popen[Any]] = None
    temp_profile: Optional[str] = None
    job = _Win32ProcessJob()

    def _should_exit_by_heartbeat() -> bool:
        if not enable_heartbeat_shutdown or not open_browser:
            return False
        now = time.monotonic()
        closing_at = lifecycle_state.get("closing_at")
        if closing_at is not None and (now - closing_at) >= 1.2:
            # Window sent pagehide/beforeunload and did NOT reload within 1.2s
            return True
        if lifecycle_state.get("ever_connected") and (now - lifecycle_state["last_ping"]) >= 5.0:
            # Browser tab/window disappeared without sending beacon (e.g. killed)
            return True
        return False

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
                    "--disable-background-mode",
                    "--disable-background-networking",
                    "--no-service-autorun",
                    "--disable-sync",
                    "--disable-features=msEdgeStartupBoost,HardwareMediaKeyHandling",
                ]
                if double_clicked and hide_console_on_double_click:
                    hide_console_window()
                start_t = time.monotonic()
                edge_proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                job.assign(edge_proc.pid)

                while not shutdown_event.is_set() and server_thread.is_alive():
                    if _should_exit_by_heartbeat():
                        break
                    if edge_proc is not None and edge_proc.poll() is not None:
                        elapsed = time.monotonic() - start_t
                        if elapsed >= 2.0:
                            # Main Edge app window closed cleanly by user
                            break
                        # Fast handoff edge-case: rely on heartbeat/closing beacon (or max 20s startup timeout)
                        edge_proc = None
                    if edge_proc is None and not lifecycle_state.get("ever_connected"):
                        if (time.monotonic() - start_t) > 25.0:
                            break
                    time.sleep(0.2)
            else:
                webbrowser.open(launch_url)
                while not shutdown_event.is_set() and server_thread.is_alive():
                    if _should_exit_by_heartbeat():
                        break
                    time.sleep(0.25)
        else:
            while not shutdown_event.is_set() and server_thread.is_alive():
                time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        # 1. Stop FastAPI / Uvicorn cleanly (triggers app lifespan cleanup!)
        server.should_exit = True
        server_thread.join(timeout=3.0)

        # 2. Terminate entire Edge child process tree (renderer, GPU, crashpad) without touching user's other Edge windows
        if edge_proc and edge_proc.poll() is None:
            try:
                edge_proc.terminate()
                edge_proc.wait(timeout=1.5)
            except Exception:
                try:
                    edge_proc.kill()
                except Exception:
                    pass
        job.terminate_and_close()

        # 3. Clean up temporary Edge profile (retry briefly after child processes exit)
        if temp_profile:
            for _ in range(5):
                try:
                    shutil.rmtree(temp_profile, ignore_errors=False)
                    break
                except Exception:
                    time.sleep(0.15)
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
