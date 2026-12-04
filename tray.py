#!/usr/bin/env python3
"""
tray.py — Run Home Media Management from a system-tray icon (no console).

    .venv\\Scripts\\pythonw.exe tray.py          # tray only (used at login)
    .venv\\Scripts\\pythonw.exe tray.py --open   # tray + open the browser (start.bat)
    .venv/bin/python tray.py --open              # macOS: menu-bar icon (start.command)

The Flask app runs in a background thread on 127.0.0.1:5055. Click the icon
to open the app; right-click for a menu with each tab and Quit. If the app is
already running, a second launch just opens the browser (with --open) and
exits, so there is never a second server. setup-startup.ps1 (Windows) and
setup-startup.sh (macOS LaunchAgent) register this to start at login. Mirrors shigsdev/windesktopmgr's tray mode.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser

HOST, PORT = "127.0.0.1", 5055
URL = f"http://{HOST}:{PORT}/"
APP_NAME = "Home Media Management"
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "home-media.log")

# Same ids/labels as the tabs in templates/home.html.
TABS = [("renamer", "Renamer"), ("dedupe", "Video dupes"), ("music", "Music dupes"),
        ("playlists", "Playlists"), ("logs", "Activity log")]


def tab_url(tab: str | None = None) -> str:
    return URL + (f"#{tab}" if tab else "")


def server_running(host: str = HOST, port: int = PORT, timeout: float = 0.5) -> bool:
    """True if something is already listening on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


_instance_handle = None  # keeps the mutex alive for the life of the process


def acquire_single_instance(name: str = r"Local\HomeMediaManagement") -> bool:
    """Claim the one-tray-per-user lock. A port check alone isn't enough: two
    launches a second apart (logon task + start.bat) both see a free port, and
    on Windows werkzeug's SO_REUSEADDR lets both bind 5055. A named mutex is
    atomic. Returns False if another tray already holds it."""
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    handle = k32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(handle)
        return False
    global _instance_handle
    _instance_handle = handle
    return True


def wait_until_running(timeout: float = 15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server_running():
            return True
        time.sleep(0.2)
    return False


def ensure_streams(log_path=LOG_PATH) -> None:
    """Under pythonw there is no console: sys.stdout/stderr are None and the
    first write (Flask's banner, a traceback) would kill the thread. Send them
    to the log file instead."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 — lives for the process
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log


def hide_dock_icon(platform: str = sys.platform) -> bool:
    """On macOS, run as a menu-bar-only app: without this the Python process
    also shows a rocket icon in the Dock for as long as the tray runs. Returns
    True if the policy was set. A no-op everywhere else."""
    if platform != "darwin":
        return False
    try:
        import AppKit  # pyobjc, installed with pystray on macOS
    except ImportError:
        return False
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)
    return True


def start_server() -> threading.Thread:
    """Start the Flask app in a daemon thread (it dies with the tray)."""
    from app import app  # imported here so tests of the helpers don't load Flask

    t = threading.Thread(
        target=lambda: app.run(host=HOST, port=PORT, debug=False,
                               use_reloader=False, threaded=True),
        name="FlaskServer", daemon=True)
    t.start()
    return t


def build_menu(pystray_mod, open_url, quit_app):
    """The right-click menu. ``open_url(url)`` opens a page; ``quit_app`` is a
    pystray callback (icon, item)."""
    item, menu = pystray_mod.MenuItem, pystray_mod.Menu

    def opener(url):
        return lambda icon, it: open_url(url)

    tabs = menu(*[item(label, opener(tab_url(tab))) for tab, label in TABS])
    return menu(
        item(f"Open {APP_NAME}", opener(URL), default=True),
        item("Open tab", tabs),
        menu.SEPARATOR,
        item("Quit", quit_app),
    )


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    open_browser = "--open" in argv

    if not acquire_single_instance():
        # Another tray owns the app (maybe still starting): just show it.
        if open_browser and wait_until_running():
            webbrowser.open(URL)
        return 0

    ensure_streams()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    if server_running():
        # Port held by something that isn't our tray (e.g. `python app.py`).
        print(f"[{stamp}] {URL} is already in use; opening it instead of starting")
        if open_browser:
            webbrowser.open(URL)
        return 0

    print(f"[{stamp}] starting {APP_NAME} on {URL}")
    start_server()
    if not wait_until_running():
        # The server thread died (bind failure, import error): don't leave a
        # tray icon that can't connect. A non-zero exit lets the logon task
        # retry (RestartCount in setup-startup.ps1, KeepAlive in setup-startup.sh).
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] server did not start; "
              "see the error above. Exiting.")
        return 1
    if open_browser:
        webbrowser.open(URL)

    import pystray  # lazy: needs a desktop session

    from appicon import create_icon

    def quit_app(icon, item):
        icon.stop()

    hide_dock_icon()
    icon =pystray.Icon("HomeMediaManagement", create_icon(64), APP_NAME,
                        menu=build_menu(pystray, webbrowser.open, quit_app))
    icon.run()  # blocks until Quit; the daemon server thread ends with us
    return 0


if __name__ == "__main__":
    sys.exit(main())
