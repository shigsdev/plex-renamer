#!/usr/bin/env python3
"""
tray.py — Run Home Media Management from a system-tray icon (no console).

    .venv\\Scripts\\pythonw.exe tray.py          # tray only (used at login)
    .venv\\Scripts\\pythonw.exe tray.py --open   # tray + open the browser (start.bat)

The Flask app runs in a background thread on 127.0.0.1:5055. Click the icon
to open the app; right-click for a menu with each tab and Quit. If the app is
already running, a second launch just opens the browser (with --open) and
exits, so there is never a second server. setup-startup.ps1 registers this to
start at login. Mirrors shigsdev/windesktopmgr's tray mode.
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

    if server_running():
        if open_browser:
            webbrowser.open(URL)
        return 0

    ensure_streams()
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] starting {APP_NAME} on {URL}")
    start_server()
    if open_browser:
        threading.Thread(target=lambda: wait_until_running() and webbrowser.open(URL),
                         daemon=True).start()

    import pystray  # lazy: needs a desktop session

    from appicon import create_icon

    def quit_app(icon, item):
        icon.stop()

    icon = pystray.Icon("HomeMediaManagement", create_icon(64), APP_NAME,
                        menu=build_menu(pystray, webbrowser.open, quit_app))
    icon.run()  # blocks until Quit; the daemon server thread ends with us
    return 0


if __name__ == "__main__":
    sys.exit(main())
