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


# How the primary's items look to the backup matcher, and the backup's tables.
IDENT = {
    "11": {"type": "movie", "guids": ["imdb://tt1"], "title": "The Great Pumpkin", "year": 1966},
    "12": {"type": "movie", "guids": ["tmdb://500"], "title": "Hocus Pocus", "year": 1993},
    "13": {"type": "movie", "guids": [], "title": "Cars", "year": 2006},
    "21": {"type": "movie", "guids": [], "title": "Halloween", "year": 1978},
    "e1": {"type": "episode", "show_guids": ["tmdb://800"], "show_title": "Bluey",
           "show_year": 2018, "season": 2, "episode": 37, "title": "Bluey — Bin Night"},
}
BINDEX = {
    "movie_guid": {"imdb://tt1": "b11", "tmdb://500": "b12"},
    "movie_title": {("cars", 2006): "b13", ("halloween", 2018): "b99", ("twin", 2000): None},
    "show_guid": {"tmdb://800": "bs1"},
    "show_title": {("bluey", 2018): "bs1", ("dup", 2001): None},
    "episode": {("bs1", 2, 37): "be1"},
}


@pytest.fixture
def fake(monkeypatch):
    state = {"iter_calls": [], "playlists": {}, "added": [], "removed": [], "deleted": [],
             "bplaylists": {}, "badded": [], "bremoved": [], "backup_on": False,
             "backup_down": False, "ident_calls": []}
    pc = playlists.plex_client
    monkeypatch.setattr(pc, "libraries", lambda: LIBS)
    monkeypatch.setattr(pc, "count", lambda key, libtype: len(ITEMS.get((key, libtype), [])))

    def iter_items(key, libtype, page_size=500):
        state["iter_calls"].append((key, libtype))
        yield from ITEMS.get((key, libtype), [])

    monkeypatch.setattr(pc, "iter_items", iter_items)
    def book(server):
        if server == "backup" and state["backup_down"]:
            raise PlexError("backup unreachable")
        return state["playlists"] if server == "primary" else state["bplaylists"]

    monkeypatch.setattr(pc, "playlist_state",
                        lambda name, server="primary": book(server).get(name, (None, set())))
    monkeypatch.setattr(pc, "playlist_items",
                        lambda name, server="primary":
                        sorted(book(server).get(name, (None, set()))[1]))

    def add(name, keys, server="primary"):
        b = book(server)
        pid, members = b.get(name, (None, set()))
        created = pid is None
        pid = pid or f"{'b' if server == 'backup' else ''}pl{len(b) + 1}"
        b[name] = (pid, members | set(keys))
        state["added" if server == "primary" else "badded"].append((name, list(keys)))
        return pid, created

    monkeypatch.setattr(pc, "add_to_playlist", add)

    def remove(pid, keys, server="primary"):
        b = book(server)
        state["removed" if server == "primary" else "bremoved"].append((pid, list(keys)))
        for name, (p, members) in list(b.items()):
            if p == pid:
                b[name] = (p, members - set(keys))

    def delete_if_empty(pid, server="primary"):
        b = book(server)
        for name, (p, members) in list(b.items()):
            if p == pid and not members:
                del b[name]
                state["deleted"].append(pid)
                return True
        return False

    monkeypatch.setattr(pc, "remove_from_playlist", remove)
    monkeypatch.setattr(pc, "delete_playlist_if_empty", delete_if_empty)
    monkeypatch.setattr(pc, "backup_configured", lambda: state["backup_on"])

    def identities(keys):
        state["ident_calls"].append(list(keys))
        return {k: IDENT[k] for k in keys if k in IDENT}

    def backup_index(movies, shows):
        if state["backup_down"]:
            raise PlexError("backup unreachable")
        state["index_calls"].append((movies, shows))
        return {**BINDEX, "episode": {}}  # like the real one: episodes come separately

    def backup_episodes(show_keys):
        state["episode_calls"].append(list(show_keys))
        return {k: v for k, v in BINDEX["episode"].items() if k[0] in show_keys}

    state["index_calls"], state["episode_calls"] = [], []
    monkeypatch.setattr(pc, "identities", identities)
    monkeypatch.setattr(pc, "backup_index", backup_index)
    monkeypatch.setattr(pc, "backup_episodes", backup_episodes)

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


# --- backup server ------------------------------------------------------------

def test_match_backup_movie_by_guid_then_title_year():
    assert playlists.match_backup(IDENT["11"], BINDEX) == "b11"
    assert playlists.match_backup(IDENT["13"], BINDEX) == "b13"  # no IDs: title + year
    assert playlists.match_backup({"type": "movie", "guids": [], "title": "CARS",
                                   "year": 2006}, BINDEX) == "b13"  # case-insensitive


def test_match_backup_no_guess_on_title_only():
    assert playlists.match_backup(IDENT["21"], BINDEX) is None  # same title, other year
    assert playlists.match_backup({"type": "movie", "guids": [], "title": "Twin",
                                   "year": 2000}, BINDEX) is None  # ambiguous on backup


def test_match_backup_episode_via_show():
    assert playlists.match_backup(IDENT["e1"], BINDEX) == "be1"
    by_title = dict(IDENT["e1"], show_guids=[])
    assert playlists.match_backup(by_title, BINDEX) == "be1"
    assert playlists.match_backup(dict(IDENT["e1"], episode=99), BINDEX) is None
    assert playlists.match_backup(dict(IDENT["e1"], show_guids=[], show_title="Dup",
                                       show_year=2001), BINDEX) is None


MOVIES = {"name": "M", "keys": ["11", "12", "21"],
          "titles": {"11": "The Great Pumpkin", "12": "Hocus Pocus", "21": "Halloween"}}
TV = {"name": "T", "keys": ["e1"], "titles": {"e1": "Bin Night"}}


def test_apply_mirrors_to_backup_with_mapped_keys_and_logs_server(fake, undo_dir):
    fake["backup_on"] = True
    done = apply([MOVIES, TV])[-1]
    assert fake["added"] == [("M", ["11", "12", "21"]), ("T", ["e1"])]
    assert fake["badded"] == [("M", ["b11", "b12"]), ("T", ["be1"])]
    assert done["added"] == 4  # primary count, as before
    assert done["backup"] == {"added": 3, "missing": ["Halloween"], "playlists": [
        {"name": "M", "added": 2, "created": True}, {"name": "T", "added": 1, "created": True}]}
    entries = json.loads((undo_dir / done["log"]).read_text(encoding="utf-8"))
    backup = [e for e in entries if e.get("server") == "backup"]
    assert [(e["playlist"], e["key"], e["title"], e["created"]) for e in backup] == [
        ("M", "b11", "The Great Pumpkin", True), ("M", "b12", "Hocus Pocus", True),
        ("T", "be1", "Bin Night", True)]
    assert len(entries) == 7 and all("server" not in e for e in entries[:4])


def test_apply_backup_reads_episodes_only_for_shows_in_the_playlist(fake, undo_dir):
    fake["backup_on"] = True
    unmatched = {"e9": dict(IDENT["e1"], show_guids=[], show_title="Nope")}
    IDENT.update(unmatched)
    try:
        apply([dict(TV, keys=["e1", "e9"])])
    finally:
        del IDENT["e9"]
    assert fake["index_calls"] == [(False, True)]  # shows, not movies
    assert fake["episode_calls"] == [["bs1"]]  # just Bluey's, never the whole library
    assert fake["badded"] == [("T", ["be1"])]


def test_apply_backup_movies_only_reads_no_episodes(fake, undo_dir):
    fake["backup_on"] = True
    apply([MOVIES])
    assert fake["index_calls"] == [(True, False)] and fake["episode_calls"] == []


def test_apply_backup_skips_items_already_there(fake, undo_dir):
    fake["backup_on"] = True
    fake["bplaylists"]["M"] = ("bpl9", {"b11"})
    done = apply([{"name": "M", "keys": ["11", "12"]}])[-1]
    assert fake["badded"] == [("M", ["b12"])]
    assert done["backup"]["playlists"] == [{"name": "M", "added": 1, "created": False}]


def test_apply_backup_gets_items_primary_already_had(fake, undo_dir):
    fake["backup_on"] = True
    fake["playlists"]["M"] = ("pl7", {"11"})
    done = apply([{"name": "M", "keys": ["11"], "titles": {"11": "The Great Pumpkin"}}])[-1]
    assert fake["added"] == [] and fake["badded"] == [("M", ["b11"])]
    assert done["added"] == 0 and done["backup"]["added"] == 1
    entries = json.loads((undo_dir / done["log"]).read_text(encoding="utf-8"))
    assert [(e["server"], e["key"]) for e in entries] == [("backup", "b11")]


def test_apply_reports_missing_on_backup(fake, undo_dir):
    fake["backup_on"] = True
    done = apply([{"name": "M", "keys": ["21", "404"], "titles": {"21": "Halloween"}}])[-1]
    assert fake["badded"] == []
    assert done["backup"] == {"added": 0, "missing": ["Halloween", "404"],
                              "playlists": [{"name": "M", "added": 0, "created": False}]}


def test_apply_backup_not_configured_is_none(fake, undo_dir):
    done = apply([MOVIES])[-1]
    assert done["backup"] is None and fake["ident_calls"] == [] and fake["badded"] == []


def test_apply_backup_unreachable_keeps_primary(fake, undo_dir):
    fake["backup_on"] = fake["backup_down"] = True
    done = apply([MOVIES])[-1]
    assert done["done"] is True and done["added"] == 3
    assert done["backup"] == {"error": "backup unreachable", "added": 0, "missing": [],
                              "playlists": []}
    assert fake["playlists"]["M"][1] == {"11", "12", "21"}
    entries = json.loads((undo_dir / done["log"]).read_text(encoding="utf-8"))
    assert len(entries) == 3 and all("server" not in e for e in entries)


def test_undo_reverses_both_servers(fake, undo_dir):
    fake["backup_on"] = True
    apply([MOVIES, TV])
    out = playlists.undo_last()
    assert out == {"removed": 7, "deleted_playlists": ["M", "T", "M (backup)", "T (backup)"],
                   "log": "playlist-0001.json"}
    assert fake["playlists"] == {} and fake["bplaylists"] == {}
    assert (undo_dir / "playlist-0001.json.undone").exists()


def test_undo_backup_down_keeps_backup_entries_for_retry(fake, undo_dir):
    fake["backup_on"] = True
    apply([MOVIES, TV])
    fake["backup_down"] = True
    out = playlists.undo_last()
    assert out["removed"] == 4 and out["deleted_playlists"] == ["M", "T"]
    assert out["backup_error"] == "backup unreachable" and out["pending"] == 3
    assert fake["playlists"] == {}
    left = json.loads((undo_dir / "playlist-0001.json").read_text(encoding="utf-8"))
    assert len(left) == 7  # nothing dropped: the Activity log keeps the full record
    assert [e.get("server", "primary") for e in left if not e.get("undone")] == ["backup"] * 3

    fake["backup_down"] = False
    out = playlists.undo_last()
    assert out == {"removed": 3, "deleted_playlists": ["M (backup)", "T (backup)"],
                   "log": "playlist-0001.json"}
    assert fake["bplaylists"] == {} and fake["removed"] == [("pl1", ["11", "12", "21"]),
                                                            ("pl2", ["e1"])]
    assert (undo_dir / "playlist-0001.json.undone").exists()


def test_undo_old_log_without_server_field_is_primary(fake, undo_dir):
    fake["playlists"]["Old"] = ("pl5", {"x"})
    undo_dir.mkdir()
    (undo_dir / "playlist-0001.json").write_text(json.dumps([
        {"playlist": "Old", "playlist_key": "pl5", "created": True, "key": "x", "title": "X",
         "ts": "t"}]), encoding="utf-8")
    out = playlists.undo_last()
    assert out == {"removed": 1, "deleted_playlists": ["Old"], "log": "playlist-0001.json"}
    assert fake["removed"] == [("pl5", ["x"])] and fake["bremoved"] == []


# --- review fixes ---------------------------------------------------------------

def test_match_backup_title_fallback_needs_a_year():
    assert playlists.match_backup({"type": "movie", "guids": [], "title": "Home Movie",
                                   "year": None},
                                  dict(BINDEX, movie_title={("home movie", None): "b5"})) is None


def test_match_backup_episode_without_numbers_is_missing():
    index = dict(BINDEX, episode={("bs1", None, None): "bx"})
    assert playlists.match_backup(dict(IDENT["e1"], season=None, episode=None), index) is None


def test_apply_backup_catches_up_whole_primary_playlist(fake, undo_dir):
    # Made while the backup was down (or before it was set up): nothing new ticked.
    fake["playlists"]["M"] = ("pl7", {"11", "12"})
    fake["backup_on"] = True
    done = apply([{"name": "M", "keys": []}])[-1]
    assert fake["added"] == [] and fake["badded"] == [("M", ["b11", "b12"])]
    entries = json.loads((undo_dir / done["log"]).read_text(encoding="utf-8"))
    assert [(e["key"], e["title"]) for e in entries] == [
        ("b11", "The Great Pumpkin"), ("b12", "Hocus Pocus")]


def test_apply_writes_primary_log_before_mirroring(fake, undo_dir, monkeypatch):
    fake["backup_on"] = True
    seen = {}
    real = playlists.plex_client.identities

    def spy(keys):
        seen["log"] = sorted(os.listdir(undo_dir))
        return real(keys)

    monkeypatch.setattr(playlists.plex_client, "identities", spy)
    events = apply([MOVIES])
    assert seen["log"] == ["playlist-0001.json"]
    assert {"status": "Copying to the backup Plex server…"} in events
    assert events[-1]["log"] == "playlist-0001.json"
    assert len(json.loads((undo_dir / "playlist-0001.json").read_text(encoding="utf-8"))) == 5


def test_apply_backup_partial_failure_reports_what_landed(fake, undo_dir, monkeypatch):
    fake["backup_on"] = True
    real_add = playlists.plex_client.add_to_playlist

    def flaky(name, keys, server="primary"):
        if server == "backup" and name == "T":
            raise PlexError("backup went away")
        return real_add(name, keys, server=server)

    monkeypatch.setattr(playlists.plex_client, "add_to_playlist", flaky)
    done = apply([MOVIES, TV])[-1]
    assert done["backup"] == {"error": "backup went away", "added": 2, "missing": ["Halloween"],
                              "playlists": [{"name": "M", "added": 2, "created": True}]}
    entries = json.loads((undo_dir / done["log"]).read_text(encoding="utf-8"))
    assert [e["key"] for e in entries if e.get("server") == "backup"] == ["b11", "b12"]


def test_apply_scrubs_unexpected_backup_error(fake, undo_dir, monkeypatch):
    monkeypatch.setenv("PLEX_BACKUP_TOKEN", "bk-tok")
    fake["backup_on"] = True

    def boom(movies, shows):
        raise ConnectionError("refused ?X-Plex-Token=bk-tok")

    monkeypatch.setattr(playlists.plex_client, "backup_index", boom)
    done = apply([MOVIES])[-1]
    assert "bk-tok" not in done["backup"]["error"] and "refused" in done["backup"]["error"]


def test_undo_skips_backup_part_when_backup_no_longer_set_up(fake, undo_dir):
    fake["backup_on"] = True
    apply([MOVIES])
    apply([TV])
    fake["backup_on"] = False  # PLEX_BACKUP_URL removed: the backup is gone for good
    out = playlists.undo_last()
    assert out["log"] == "playlist-0002.json" and out["backup_skipped"] == 1
    assert "backup_error" not in out and fake["bremoved"] == []
    assert (undo_dir / "playlist-0002.json.undone").exists()
    assert playlists.undo_last()["log"] == "playlist-0001.json"  # older batches reachable


def test_undo_rewrite_is_atomic(fake, undo_dir, monkeypatch):
    fake["backup_on"] = True
    apply([MOVIES])
    fake["backup_down"] = True
    replaced = []
    real_replace = os.replace
    monkeypatch.setattr(playlists.os, "replace",
                        lambda a, b: (replaced.append(os.path.basename(b)), real_replace(a, b)))
    playlists.undo_last()
    assert replaced == ["playlist-0001.json"]
    assert not [f for f in os.listdir(undo_dir) if f.endswith(".tmp")]
