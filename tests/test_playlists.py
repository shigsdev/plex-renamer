"""Themed playlists orchestration — plex_client, themes and TMDB are faked."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import playlists  # noqa: E402
from plex_client import PlexError  # noqa: E402
from themes import Theme  # noqa: E402

THEME = Theme(name="Halloween", words=["halloween", "pumpkin"], tmdb_keywords=["halloween"])

LIBS = [
    {"key": "1", "title": "Movies Matteo", "type": "movie"},
    {"key": "2", "title": "Movies", "type": "movie"},
    {"key": "3", "title": "TV Shows Matteo", "type": "show"},
]

ITEMS = {
    ("1", "movie"): [
        {"key": "11", "title": "The Great Pumpkin", "year": 1966, "summary": "", "genres": [],
         "tmdb_id": None, "guids": ["imdb://tt1"]},
        {"key": "12", "title": "Hocus Pocus", "year": 1993, "summary": "", "genres": [],
         "tmdb_id": 500, "guids": ["tmdb://500"]},
        {"key": "13", "title": "Cars", "year": 2006, "summary": "", "genres": [],
         "tmdb_id": 600, "guids": ["tmdb://600"]},
    ],
    ("2", "movie"): [
        {"key": "21", "title": "Halloween", "year": 1978, "summary": "", "genres": [],
         "tmdb_id": 700, "guids": []},
    ],
    ("3", "show"): [
        {"key": "s1", "title": "Bluey", "year": 2018, "summary": "", "genres": [],
         "tmdb_id": 800, "guids": []},
    ],
    ("3", "episode"): [
        {"key": "e1", "title": "Bin Night", "summary": "A Halloween night.", "season": 2,
         "episode": 37, "show_key": "s1"},
        {"key": "e2", "title": "Keepy Uppy", "summary": "", "season": 1, "episode": 4,
         "show_key": "s1"},
    ],
}


@pytest.fixture
def fake(monkeypatch):
    state = {"iter_calls": [], "playlists": {}, "added": [], "removed": [], "deleted": []}
    pc = playlists.plex_client
    monkeypatch.setattr(pc, "libraries", lambda: LIBS)
    monkeypatch.setattr(pc, "count", lambda key, libtype: len(ITEMS.get((key, libtype), [])))

    def iter_items(key, libtype, page_size=500):
        state["iter_calls"].append((key, libtype))
        yield from ITEMS.get((key, libtype), [])

    monkeypatch.setattr(pc, "iter_items", iter_items)
    monkeypatch.setattr(pc, "playlist_state",
                        lambda name: state["playlists"].get(name, (None, set())))

    def add(name, keys):
        pid, members = state["playlists"].get(name, (None, set()))
        created = pid is None
        pid = pid or f"pl{len(state['playlists']) + 1}"
        state["playlists"][name] = (pid, members | set(keys))
        state["added"].append((name, list(keys)))
        return pid, created

    monkeypatch.setattr(pc, "add_to_playlist", add)

    def remove(pid, keys):
        state["removed"].append((pid, list(keys)))
        for name, (p, members) in list(state["playlists"].items()):
            if p == pid:
                state["playlists"][name] = (p, members - set(keys))

    def delete_if_empty(pid):
        for name, (p, members) in list(state["playlists"].items()):
            if p == pid and not members:
                del state["playlists"][name]
                state["deleted"].append(pid)
                return True
        return False

    monkeypatch.setattr(pc, "remove_from_playlist", remove)
    monkeypatch.setattr(pc, "delete_playlist_if_empty", delete_if_empty)

    monkeypatch.setattr(playlists.themes, "get_theme",
                        lambda n: THEME if n.lower() == "halloween" else None)
    monkeypatch.setenv("TMDB_API_KEY", "k")
    md = playlists.metadata
    state["tmdb_calls"] = []
    monkeypatch.setattr(md, "tmdb_keyword_ids", lambda names: ([3335], [], True))

    def ids_with(kids, media):
        state["tmdb_calls"].append(media)
        return {500} if media == "movie" else {800}

    monkeypatch.setattr(md, "tmdb_ids_with_keywords", ids_with)
    monkeypatch.setattr(md, "tmdb_id_from_guids", lambda guids, media: None)
    monkeypatch.setattr(playlists, "UNDO_DIR", None)  # set per-test where needed
    return state


def run(theme, keys):
    return list(playlists.scan_stream(theme, keys))


def test_default_name():
    assert playlists.default_name("Halloween", "Movies", ["Movies Matteo"]) == \
        "Halloween – Movies (Movies Matteo)"
    assert playlists.default_name("Christmas", "TV", ["A", "B"]) == "Christmas – TV (A, B)"


def test_scan_only_reads_chosen_libraries(fake):
    events = run("Halloween", ["1"])
    assert {k for k, _ in fake["iter_calls"]} == {"1"}
    done = events[-1]
    assert done["done"] is True
    assert [i["key"] for i in done["movies"]["items"]] == ["11", "12"]  # by year
    assert done["tv"] is None


def test_scan_rejects_unknown_library(fake):
    events = run("Halloween", ["1", "99"])
    assert events == [{"error": "Unknown library: 99"}]
    assert fake["iter_calls"] == []


def test_scan_rejects_unknown_theme(fake):
    assert run("Arbor Day", ["1"]) == [{"error": "Unknown theme: Arbor Day"}]


def test_scan_groups_movies_and_tv_separately(fake):
    done = run("Halloween", ["1", "3"])[-1]
    assert done["movies"]["name"] == "Halloween – Movies (Movies Matteo)"
    assert done["tv"]["name"] == "Halloween – TV (TV Shows Matteo)"
    tv = {i["key"]: i for i in done["tv"]["items"]}
    assert tv["e1"]["ticked"] is True and tv["e1"]["tier"] == "episode"
    assert tv["e2"]["ticked"] is False and tv["e2"]["tier"] == "show"  # show TMDB tag fan-out
    assert [i["key"] for i in done["tv"]["items"]] == ["e2", "e1"]  # S01E04 before S02E37
    s = done["summary"]
    assert (s["theme"], s["scanned"], s["matches"], s["tmdb"]) == ("Halloween", 6, 4, "ok")


def test_scan_progress_events(fake):
    events = run("Halloween", ["1", "3"])
    progress = [e for e in events if "i" in e]
    assert progress and progress[-1] == {"i": 6, "total": 6}  # 3 movies + 1 show + 2 episodes


def test_scan_marks_existing_playlist_items(fake):
    fake["playlists"]["Halloween – Movies (Movies Matteo)"] = ("pl9", {"12"})
    group = run("Halloween", ["1"])[-1]["movies"]
    assert group["exists"] is True and group["already"] == 1
    item = next(i for i in group["items"] if i["key"] == "12")
    assert item["in_playlist"] is True and item["ticked"] is False


def test_scan_reports_plex_error(fake, monkeypatch):
    def broken(key, libtype, page_size=500):
        raise PlexError("Plex unreachable")
        yield  # pragma: no cover

    monkeypatch.setattr(playlists.plex_client, "iter_items", broken)
    assert run("Halloween", ["1"])[-1] == {"error": "Plex unreachable"}


def test_scan_reports_plex_error_listing_libraries(fake, monkeypatch):
    def broken():
        raise PlexError("Unauthorized")

    monkeypatch.setattr(playlists.plex_client, "libraries", broken)
    assert run("Halloween", ["1"]) == [{"error": "Unauthorized"}]


def test_scan_survives_tmdb_failure(fake, monkeypatch):
    monkeypatch.setattr(playlists.metadata, "tmdb_ids_with_keywords", lambda kids, media: None)
    done = run("Halloween", ["1"])[-1]
    assert done["summary"]["tmdb"] == "unavailable"
    assert [i["key"] for i in done["movies"]["items"]] == ["11"]  # title match still found


def test_scan_no_tmdb_key(fake, monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY")
    done = run("Halloween", ["1"])[-1]
    assert done["summary"]["tmdb"] == "no key"
    assert fake["tmdb_calls"] == []


def test_scan_fills_missing_tmdb_ids_and_counts_gaps(fake, monkeypatch):
    seen = []

    def from_guids(guids, media):
        seen.append((tuple(guids), media))
        return 500 if guids == ["imdb://tt1"] else None

    monkeypatch.setattr(playlists.metadata, "tmdb_id_from_guids", from_guids)
    done = run("Halloween", ["1", "2"])[-1]
    assert (("imdb://tt1",), "movie") in seen
    assert done["summary"]["no_tmdb_id"] == 0
    item = next(i for i in done["movies"]["items"] if i["key"] == "11")
    assert "TMDB: halloween" in item["reasons"]


# --- apply / undo -------------------------------------------------------------

@pytest.fixture
def undo_dir(tmp_path, monkeypatch):
    d = tmp_path / "undo"
    monkeypatch.setattr(playlists, "UNDO_DIR", str(d))
    return d


def apply(reqs):
    return list(playlists.apply_stream(reqs))


def test_apply_creates_and_logs(fake, undo_dir):
    events = apply([
        {"name": "Halloween – Movies (M)", "keys": ["11", "12"],
         "titles": {"11": "The Great Pumpkin", "12": "Hocus Pocus"}},
        {"name": "Halloween – TV (T)", "keys": ["e1"], "titles": {"e1": "Bin Night"}},
    ])
    done = events[-1]
    assert done["done"] is True and done["added"] == 3
    assert done["playlists"] == [
        {"name": "Halloween – Movies (M)", "added": 2, "created": True},
        {"name": "Halloween – TV (T)", "added": 1, "created": True},
    ]
    assert done["log"] == "playlist-0001.json"
    entries = json.loads((undo_dir / "playlist-0001.json").read_text(encoding="utf-8"))
    assert [(e["playlist"], e["key"], e["title"], e["created"]) for e in entries] == [
        ("Halloween – Movies (M)", "11", "The Great Pumpkin", True),
        ("Halloween – Movies (M)", "12", "Hocus Pocus", True),
        ("Halloween – TV (T)", "e1", "Bin Night", True),
    ]
    assert all(e["playlist_key"] and e["ts"] for e in entries)
    assert [e for e in events if "i" in e] == [
        {"i": 1, "total": 2, "name": "Halloween – Movies (M)"},
        {"i": 2, "total": 2, "name": "Halloween – TV (T)"},
    ]


def test_apply_skips_items_already_present(fake, undo_dir):
    fake["playlists"]["P"] = ("pl7", {"k1"})
    done = apply([{"name": "P", "keys": ["k1", "k2", "k2"]}])[-1]
    assert fake["added"] == [("P", ["k2"])]
    assert done["added"] == 1
    assert done["playlists"] == [{"name": "P", "added": 1, "created": False}]


def test_apply_keeps_request_order(fake, undo_dir):
    apply([{"name": "P", "keys": ["c", "a", "b"]}])
    assert fake["added"] == [("P", ["c", "a", "b"])]


def test_apply_nothing_new_writes_no_log(fake, undo_dir):
    fake["playlists"]["P"] = ("pl7", {"k1"})
    done = apply([{"name": "P", "keys": ["k1"]}, {"name": "Q", "keys": []}])[-1]
    assert done["added"] == 0 and done["log"] is None
    assert fake["added"] == []
    assert not undo_dir.exists() or not list(undo_dir.iterdir())


def test_apply_reports_plex_error(fake, undo_dir, monkeypatch):
    def broken(name, keys):
        raise PlexError("Plex unreachable")

    monkeypatch.setattr(playlists.plex_client, "add_to_playlist", broken)
    assert apply([{"name": "P", "keys": ["k"]}])[-1] == {"error": "Plex unreachable", "log": None}


def test_apply_error_after_partial_success_still_logs(fake, undo_dir, monkeypatch):
    real_add = playlists.plex_client.add_to_playlist
    calls = []

    def flaky(name, keys):
        calls.append(name)
        if name == "Q":
            raise PlexError("Plex went away")
        return real_add(name, keys)

    monkeypatch.setattr(playlists.plex_client, "add_to_playlist", flaky)
    events = apply([{"name": "P", "keys": ["k1"]}, {"name": "Q", "keys": ["k2"]}])
    assert events[-1]["error"] == "Plex went away"
    assert events[-1]["log"] == "playlist-0001.json"
    assert json.loads((undo_dir / "playlist-0001.json").read_text(encoding="utf-8"))[0]["key"] == "k1"


def test_undo_removes_added_and_deletes_created_empty_playlist(fake, undo_dir):
    fake["playlists"]["Old"] = ("pl50", {"x"})
    apply([{"name": "New", "keys": ["a", "b"]}, {"name": "Old", "keys": ["c"]}])
    out = playlists.undo_last()
    assert out == {"removed": 3, "deleted_playlists": ["New"], "log": "playlist-0001.json"}
    assert "New" not in fake["playlists"]
    assert fake["playlists"]["Old"] == ("pl50", {"x"})  # pre-existing: items removed, kept
    assert (undo_dir / "playlist-0001.json.undone").exists()
    assert playlists.undo_last() is None


def test_undo_last_none_when_nothing(fake, undo_dir):
    assert playlists.undo_last() is None


def test_undo_uses_newest_batch(fake, undo_dir):
    apply([{"name": "P", "keys": ["a"]}])
    apply([{"name": "P", "keys": ["b"]}])
    out = playlists.undo_last()
    assert out["log"] == "playlist-0002.json"
    assert fake["playlists"]["P"][1] == {"a"}


def test_scan_tmdb_keyword_lookup_down_is_unavailable(fake, monkeypatch):
    monkeypatch.setattr(playlists.metadata, "tmdb_keyword_ids",
                        lambda names: ([], list(names), False))
    done = run("Halloween", ["1"])[-1]
    assert done["summary"]["tmdb"] == "unavailable"
    assert fake["tmdb_calls"] == []


def test_scan_sends_status_before_tmdb(fake):
    events = run("Halloween", ["1"])
    assert "status" in events[0]


def test_scan_unexpected_error_is_reported(fake, monkeypatch):
    monkeypatch.setenv("PLEX_TOKEN", "sekrit")

    def broken(key, libtype, page_size=500):
        raise ConnectionResetError("reset by peer, token=sekrit")
        yield  # pragma: no cover

    monkeypatch.setattr(playlists.plex_client, "iter_items", broken)
    last = run("Halloween", ["1"])[-1]
    assert "reset by peer" in last["error"] and "sekrit" not in last["error"]


def test_apply_unexpected_error_still_logs(fake, undo_dir, monkeypatch):
    real_add = playlists.plex_client.add_to_playlist

    def flaky(name, keys):
        if name == "Q":
            raise OSError("socket closed")
        return real_add(name, keys)

    monkeypatch.setattr(playlists.plex_client, "add_to_playlist", flaky)
    last = apply([{"name": "P", "keys": ["k1"]}, {"name": "Q", "keys": ["k2"]}])[-1]
    assert last == {"error": "socket closed", "log": "playlist-0001.json"}
