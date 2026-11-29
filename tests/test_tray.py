"""Tray launcher — icon, single-instance check, menu. No real tray, browser or
server: pystray is faked and webbrowser/threads are monkeypatched."""

import io
import os
import socket
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import appicon  # noqa: E402
import tray  # noqa: E402


def test_icon_is_rgba_with_transparent_corner_and_solid_centre():
    img = appicon.create_icon(48)
    assert img.mode == "RGBA" and img.size == (48, 48)
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((24, 24))[3] == 255


def test_tab_url():
    assert tray.URL == "http://127.0.0.1:5055/"
    assert tray.tab_url() == tray.URL
    assert tray.tab_url("logs") == tray.URL + "#logs"


def test_tabs_match_home_page():
    assert [t for t, _ in tray.TABS] == ["renamer", "dedupe", "music", "playlists", "logs"]


def test_server_running_detects_listener():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    assert tray.server_running(port=port) is True
    s.close()
    assert tray.server_running(port=port) is False


def test_ensure_streams_replaces_missing_streams(tmp_path, monkeypatch):
    log = tmp_path / "home-media.log"
    monkeypatch.setattr(sys, "stdout", None)
    real_err = io.StringIO()
    monkeypatch.setattr(sys, "stderr", real_err)
    tray.ensure_streams(log)
    assert sys.stdout is not None
    assert sys.stderr is real_err
    print("hello")
    sys.stdout.flush()
    assert "hello" in log.read_text(encoding="utf-8")


def _no_server_start(monkeypatch):
    started = []
    monkeypatch.setattr(tray, "start_server", lambda: started.append(1))
    return started


def test_second_launch_only_opens_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(tray, "server_running", lambda *a, **k: True)
    monkeypatch.setattr(tray.webbrowser, "open", lambda url: opened.append(url))
    started = _no_server_start(monkeypatch)
    assert tray.main(["--open"]) == 0
    assert opened == [tray.URL] and started == []


def test_second_launch_without_open_does_nothing(monkeypatch):
    opened = []
    monkeypatch.setattr(tray, "server_running", lambda *a, **k: True)
    monkeypatch.setattr(tray.webbrowser, "open", lambda url: opened.append(url))
    started = _no_server_start(monkeypatch)
    assert tray.main([]) == 0
    assert opened == [] and started == []


class FakeItem:
    def __init__(self, text, action=None, default=False):
        self.text, self.action, self.default = text, action, default


class FakeMenu:
    SEPARATOR = FakeItem("-")

    def __init__(self, *items):
        self.items = items


FAKE_PYSTRAY = NS(Menu=FakeMenu, MenuItem=FakeItem)


def test_menu_labels_and_actions():
    opened, quit_calls = [], []
    menu = tray.build_menu(FAKE_PYSTRAY, opened.append, lambda icon, item: quit_calls.append(1))
    labels = [i.text for i in menu.items]
    assert labels == ["Open Home Media Management", "Open tab", "-", "Quit"]
    default = menu.items[0]
    assert default.default is True
    default.action(None, None)
    assert opened == [tray.URL]
    sub = menu.items[1].action
    assert [i.text for i in sub.items] == ["Renamer", "Video dupes", "Music dupes",
                                           "Playlists", "Activity log"]
    sub.items[4].action(None, None)
    assert opened[-1] == tray.URL + "#logs"
    menu.items[3].action(None, None)
    assert quit_calls == [1]
