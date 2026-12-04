"""Tray launcher — icon, single-instance check, menu. No real tray, browser or
server: pystray is faked and webbrowser/threads are monkeypatched."""

import io
import os
import socket
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import appicon  # noqa: E402
import tray  # noqa: E402


def test_icon_is_rgba_with_transparent_corner_and_solid_centre():
    img = appicon.create_icon(48)
    assert img.mode == "RGBA" and img.size == (48, 48)
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((24, 24))[3] == 255


def test_icon_svg_is_the_same_design():
    import xml.etree.ElementTree as ET

    svg = appicon.icon_svg()
    root = ET.fromstring(svg)  # well-formed
    ns = "{http://www.w3.org/2000/svg}"
    assert root.tag == ns + "svg" and root.get("viewBox") == "0 0 32 32"
    rect, tri = root.find(ns + "rect"), root.find(ns + "polygon")
    assert rect.get("fill") == "#4f8cff" and tri.get("fill") == "#ffffff"


def test_checked_in_svg_favicon_matches_appicon():
    # scripts/build_icon.py writes it; re-run that after changing appicon.py.
    path = os.path.join(os.path.dirname(tray.__file__), "static", "favicon.svg")
    with open(path, encoding="utf-8") as f:
        assert f.read() == appicon.icon_svg()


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
    monkeypatch.setattr(tray, "acquire_single_instance", lambda: True)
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


class FakeIcon:
    created = []

    def __init__(self, *a, **k):
        FakeIcon.created.append(self)

    def run(self):
        pass


def _fake_pystray(monkeypatch):
    FakeIcon.created = []
    mod = NS(Menu=FakeMenu, MenuItem=FakeItem, Icon=FakeIcon)
    monkeypatch.setitem(sys.modules, "pystray", mod)


def _first_launch(monkeypatch, *, comes_up=True):
    opened, started = [], []
    monkeypatch.setattr(tray, "acquire_single_instance", lambda: True)
    monkeypatch.setattr(tray, "server_running", lambda *a, **k: False)
    monkeypatch.setattr(tray, "ensure_streams", lambda *a, **k: None)
    monkeypatch.setattr(tray, "start_server", lambda: started.append(1))
    monkeypatch.setattr(tray, "wait_until_running", lambda *a, **k: comes_up)
    monkeypatch.setattr(tray.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(tray, "hide_dock_icon", lambda *a, **k: False)
    _fake_pystray(monkeypatch)
    return opened, started


def test_first_launch_starts_server_then_icon(monkeypatch):
    opened, started = _first_launch(monkeypatch)
    assert tray.main(["--open"]) == 0
    assert started == [1] and opened == [tray.URL] and len(FakeIcon.created) == 1


def test_server_that_never_comes_up_exits_without_icon(monkeypatch):
    opened, started = _first_launch(monkeypatch, comes_up=False)
    assert tray.main(["--open"]) == 1  # non-zero so the logon task can restart it
    assert started == [1] and opened == [] and FakeIcon.created == []


def test_another_tray_starting_only_opens_browser(monkeypatch):
    opened, started = _first_launch(monkeypatch)
    monkeypatch.setattr(tray, "acquire_single_instance", lambda: False)
    assert tray.main(["--open"]) == 0
    assert started == [] and opened == [tray.URL] and FakeIcon.created == []


def test_hide_dock_icon_sets_accessory_policy_on_macos(monkeypatch):
    calls = []
    app = NS(setActivationPolicy_=calls.append)
    fake = NS(NSApplication=NS(sharedApplication=lambda: app),
              NSApplicationActivationPolicyAccessory=1)
    monkeypatch.setitem(sys.modules, "AppKit", fake)
    assert tray.hide_dock_icon("darwin") is True
    assert calls == [1]


def test_hide_dock_icon_is_a_noop_off_macos(monkeypatch):
    monkeypatch.setitem(sys.modules, "AppKit", None)  # any import would fail
    assert tray.hide_dock_icon("win32") is False
    assert tray.hide_dock_icon("linux") is False


def test_hide_dock_icon_without_pyobjc(monkeypatch):
    monkeypatch.setitem(sys.modules, "AppKit", None)  # import raises ImportError
    assert tray.hide_dock_icon("darwin") is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")
def test_single_instance_mutex_refuses_second_holder():
    name = rf"Local\HomeMediaManagementTest{os.getpid()}"
    assert tray.acquire_single_instance(name) is True
    assert tray.acquire_single_instance(name) is False
