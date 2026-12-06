"""Web-layer tests — exercise the Flask endpoints through the test client,
including the streamed /api/apply progress protocol. Undo writes are redirected
to a temp dir so the real undo_logs/ is never touched."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as appmod  # noqa: E402
import apply as apply_mod  # noqa: E402
import dedupe  # noqa: E402
import quarantine  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(apply_mod, "UNDO_DIR", str(tmp_path / "undo"))
    appmod.app.config["TESTING"] = True
    return appmod.app.test_client()


@pytest.fixture
def library(tmp_path):
    """A small show with three rename-needing files + one already-correct."""
    d = tmp_path / "lib" / "MyShow" / "Season 1"
    d.mkdir(parents=True)
    for name in ["MyShow.1x01.mkv", "MyShow.1x02.mkv", "MyShow.1x03.mkv",
                 "MyShow S01E04.mkv", "Gag Reel.mkv"]:
        (d / name).write_text("")
    return str(tmp_path / "lib")


def _stream_lines(resp):
    return [json.loads(x) for x in resp.get_data(as_text=True).splitlines() if x.strip()]


# ---- scan -----------------------------------------------------------------

def test_scan_returns_rows_and_summary(client, library):
    r = client.post("/api/scan", json={"directory": library})
    assert r.status_code == 200
    data = r.get_json()
    assert data["summary"]["high"] == 3          # three 1x0N files
    assert data["summary"]["extra"] == 1          # Gag Reel
    assert any(row["new_name"] and "S01E01" in row["new_name"] for row in data["rows"])


def test_scan_rejects_missing_directory(client):
    r = client.post("/api/scan", json={"directory": "Z:/definitely/not/here"})
    assert r.status_code == 400
    assert "Not a directory" in r.get_json()["error"]


def test_scan_rejects_empty(client):
    r = client.post("/api/scan", json={"directory": "  \n ; "})
    assert r.status_code == 400


def test_scan_accepts_multiple_dirs(client, tmp_path, library):
    other = tmp_path / "lib2" / "OtherShow" / "Season 2"
    other.mkdir(parents=True)
    (other / "OtherShow.2x05.mkv").write_text("")
    raw = f"{library}\n{tmp_path / 'lib2'}"
    r = client.post("/api/scan", json={"directory": raw})
    data = r.get_json()
    shows = {row["show"] for row in data["rows"]}
    assert {"MyShow", "OtherShow"} <= shows


# ---- apply (streamed) + undo ----------------------------------------------

def test_apply_streams_progress_then_done(client, library):
    rows = client.post("/api/scan", json={"directory": library}).get_json()["rows"]
    items = [{"path": r["path"], "new_name": r["new_name"]} for r in rows if r["changed"]]
    resp = client.post("/api/apply", json={"items": items})
    assert resp.mimetype == "application/x-ndjson"
    events = _stream_lines(resp)
    progress = [e for e in events if not e.get("done")]
    final = [e for e in events if e.get("done")][0]
    # one progress event per file, counting up to the total
    assert [e["i"] for e in progress] == list(range(1, len(items) + 1))
    assert all(e["total"] == len(items) for e in progress)
    assert final["applied"] == len(items)
    assert final["undo_log"]
    # files actually renamed on disk
    season = os.path.join(library, "MyShow", "Season 1")
    assert any(n.endswith("S01E01.mkv") for n in os.listdir(season))


def test_apply_then_undo_restores(client, library):
    rows = client.post("/api/scan", json={"directory": library}).get_json()["rows"]
    items = [{"path": r["path"], "new_name": r["new_name"]} for r in rows if r["changed"]]
    # consume the streamed response so the generator actually runs the renames
    client.post("/api/apply", json={"items": items}).get_data()
    u = client.post("/api/undo", json={})
    assert u.status_code == 200
    assert u.get_json()["reverted"] == len(items)
    season = os.path.join(library, "MyShow", "Season 1")
    assert "MyShow.1x01.mkv" in os.listdir(season)  # original name back


def test_undo_with_nothing_to_undo(client):
    r = client.post("/api/undo", json={})
    assert r.status_code == 400


# ---- lookup ---------------------------------------------------------------

def test_lookup_without_key_returns_400(client, monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("TVDB_API_KEY", raising=False)
    r = client.post("/api/lookup", json={"show": "Dateline", "airdate": "2016-09-09"})
    assert r.status_code == 400


def test_lookup_success_returns_episode_name(client, monkeypatch):
    monkeypatch.setattr(appmod.metadata, "have_key", lambda: True)
    monkeypatch.setattr(appmod.metadata, "lookup_by_airdate",
                        lambda show, airdate: {"season": 25, "episode": 7, "provider": "tvdb"})
    r = client.post("/api/lookup", json={
        "show": "Dateline NBC", "airdate": "2016-11-04",
        "path": "P:/TV/Dateline NBC/Dateline.NBC.2016.11.04.The.Good.Husband.mkv"})
    data = r.get_json()
    assert data["found"] is True
    assert (data["season"], data["episode"]) == (25, 7)
    assert "S25E07" in data["new_name"]


def test_lookup_validate_corrects_high_episode_number(client, monkeypatch):
    monkeypatch.setattr(appmod.metadata, "have_key", lambda: True)
    monkeypatch.setattr(appmod.metadata, "validate_episode",
                        lambda show, s, e: {"season": 3, "episode": 17, "corrected": True,
                                            "exists": True, "provider": "tvdb"})
    r = client.post("/api/lookup", json={
        "show": "Lois and Clark", "season": 3, "episode": 61,
        "path": "P:/TV/Lois and Clark/Season 3/lois.and.clark.e61.seconds.mkv"})
    data = r.get_json()
    assert data["found"] is True and data["corrected"] is True
    assert (data["season"], data["episode"]) == (3, 17)
    assert "S03E17" in data["new_name"]


def test_lookup_validate_flags_not_found(client, monkeypatch):
    monkeypatch.setattr(appmod.metadata, "have_key", lambda: True)
    monkeypatch.setattr(appmod.metadata, "validate_episode",
                        lambda show, s, e: {"season": s, "episode": e, "corrected": False,
                                            "exists": False, "provider": "tvdb"})
    r = client.post("/api/lookup", json={"show": "X", "season": 9, "episode": 99, "path": "x.mkv"})
    data = r.get_json()
    assert data["found"] is True and data["exists"] is False and data["corrected"] is False


def test_lookup_by_absolute_returns_episode_name(client, monkeypatch):
    monkeypatch.setattr(appmod.metadata, "have_key", lambda: True)
    called = {}

    def fake_abs(show, absolute):
        called["absolute"] = absolute
        return {"season": 2, "episode": 11, "provider": "tvdb"}

    monkeypatch.setattr(appmod.metadata, "lookup_by_absolute", fake_abs)
    r = client.post("/api/lookup", json={
        "show": "Garfield and Friends", "absolute": 61,
        "path": "P:/TV/Garfield and Friends/garfield.vol3.episode_61.avi"})
    data = r.get_json()
    assert called["absolute"] == 61          # routed to absolute, not air-date
    assert (data["season"], data["episode"]) == (2, 11)
    assert "S02E11" in data["new_name"]


# ---- page render ----------------------------------------------------------

TABS = [("renamer", "Renamer", "/renamer"), ("dedupe", "Video dupes", "/dedupe"),
        ("music", "Music dupes", "/music"), ("playlists", "Playlists", "/playlists"),
        ("logs", "Activity log", "/logs")]


def test_home_is_tabbed_shell(client):
    html = client.get("/").get_data(as_text=True)
    assert "<title>Home Media Management</title>" in html
    for tab, label, url in TABS:
        assert f'data-tab="{tab}"' in html and label in html and f'data-src="{url}"' in html
    assert "home.js" in html


def test_renamer_moved(client):
    html = client.get("/renamer").get_data(as_text=True)
    assert "window.PROVIDER" in html and "Home Media Management — Renamer" in html


@pytest.mark.parametrize("url", ["/renamer", "/dedupe", "/music", "/playlists", "/logs"])
def test_tool_pages_embed_and_link_home(client, url):
    html = client.get(url).get_data(as_text=True)
    assert "embed.js" in html and 'href="/"' in html
    assert "Plex Renamer" not in html


def test_dedupe_page_renders(client):
    html = client.get("/dedupe").get_data(as_text=True)
    assert "Duplicate Cleanup" in html
    assert "window.QUARANTINE" in html


def test_music_page_renders(client):
    html = client.get("/music").get_data(as_text=True)
    assert "Music Duplicates" in html
    assert "window.QUARANTINE" in html


def test_music_page_folder_is_blank_without_music_dir(client, monkeypatch):
    monkeypatch.delenv("MUSIC_DIR", raising=False)
    html = client.get("/music").get_data(as_text=True)
    assert 'id="dir" value=""' in html


def test_music_page_prefills_folder_from_music_dir(client, monkeypatch):
    monkeypatch.setenv("MUSIC_DIR", r"D:\My Music")
    html = client.get("/music").get_data(as_text=True)
    assert r'id="dir" value="D:\My Music"' in html


def test_music_scan_streams_progress_then_groups(client, tmp_path, monkeypatch):
    import music
    d = tmp_path / "Music" / "Artist" / "Album"
    d.mkdir(parents=True)
    (d / "song.m4a").write_bytes(b"x" * 20)
    (d / "song.mp3").write_bytes(b"x" * 10)

    def fake_read(path, root):
        fmt = os.path.splitext(path)[1].lstrip(".")
        return music.Record("artist", "song",
                            "Artist", "Song",
                            music.SongCopy(path, os.path.basename(path), "Artist/Album",
                                           fmt, 256 if fmt == "m4a" else 128, 20, 200.0))

    monkeypatch.setattr(music, "read_record", fake_read)
    resp = client.post("/api/music/scan", json={"directory": str(tmp_path / "Music")})
    assert resp.mimetype == "application/x-ndjson"
    events = [json.loads(x) for x in resp.get_data(as_text=True).splitlines() if x.strip()]
    final = [e for e in events if e.get("done")][0]
    assert final["summary"]["groups"] == 1
    g = final["groups"][0]
    assert g["copies"][g["suggested_keep"]]["fmt"] == "m4a"      # m4a preferred


def test_music_scan_rejects_bad_dir(client):
    r = client.post("/api/music/scan", json={"directory": "Z:/nope/nope"})
    assert r.status_code == 400


# ---- dedupe scan + remove -------------------------------------------------

def _two_drive_dup(tmp_path):
    p = tmp_path / "P" / "TV Shows" / "Show" / "Season 1"
    q = tmp_path / "Q" / "TV Shows" / "Show" / "Season 1"
    p.mkdir(parents=True)
    q.mkdir(parents=True)
    (p / "Show S01E01 1080p.mkv").write_text("xxxx")          # 4 bytes
    (q / "Show S01E01 2160p.mkv").write_text("xxxxxxxx")      # 8 bytes, higher res
    raw = f"{tmp_path / 'P' / 'TV Shows'}\n{tmp_path / 'Q' / 'TV Shows'}"
    return raw


def test_dedupe_drives_lists_libraries(client, monkeypatch):
    monkeypatch.setattr(dedupe, "list_drive_libraries", lambda: [
        {"drive": "P", "root": "P:\\",
         "libraries": [{"name": "TV Shows", "path": "P:\\TV Shows"},
                       {"name": "Movies", "path": "P:\\Movies"}]},
        {"drive": "C", "root": "C:\\", "libraries": []},
    ])
    data = client.get("/api/dedupe/drives").get_json()
    assert [d["drive"] for d in data["drives"]] == ["P", "C"]
    assert data["drives"][0]["libraries"][0]["path"] == "P:\\TV Shows"


def test_dedupe_scan_finds_cross_drive_group(client, tmp_path, monkeypatch):
    raw = _two_drive_dup(tmp_path)
    monkeypatch.setattr(dedupe, "_drive_of",
                        lambda path: "P" if f"{os.sep}P{os.sep}" in path else "Q")
    data = client.post("/api/dedupe/scan", json={"directory": raw}).get_json()
    assert data["summary"]["groups"] == 1
    g = data["groups"][0]
    assert g["se"] == "S01E01"
    assert g["copies"][g["suggested_keep"]]["resolution"] == 2160   # keep the 2160p


def test_dedupe_scan_same_drive_toggle(client, tmp_path, monkeypatch):
    season = tmp_path / "P" / "TV Shows" / "Show" / "Season 1"
    season.mkdir(parents=True)
    (season / "Show S01E01 1080p.mkv").write_text("xxxx")
    (season / "Show.S01E01.720p.mkv").write_text("xx")     # same episode, same drive
    raw = str(tmp_path / "P" / "TV Shows")
    monkeypatch.setattr(dedupe, "_drive_of", lambda path: "P")
    # default (no flag) finds the same-drive duplicate
    d = client.post("/api/dedupe/scan", json={"directory": raw}).get_json()
    assert d["summary"]["groups"] == 1
    # cross-drive-only hides it (only one drive involved)
    d2 = client.post("/api/dedupe/scan",
                     json={"directory": raw, "cross_drive_only": True}).get_json()
    assert d2["summary"]["groups"] == 0


def test_dedupe_remove_streams_and_trashes(client, tmp_path, monkeypatch):
    raw = _two_drive_dup(tmp_path)
    monkeypatch.setattr(dedupe, "_drive_of",
                        lambda path: "P" if f"{os.sep}P{os.sep}" in path else "Q")
    g = client.post("/api/dedupe/scan", json={"directory": raw}).get_json()["groups"][0]
    keep = g["suggested_keep"]
    items = [{"path": c["path"], "size": c["size"]}
             for i, c in enumerate(g["copies"]) if i != keep]

    monkeypatch.setattr(quarantine, "UNDO_DIR", str(tmp_path / "undo"))
    monkeypatch.setattr(quarantine, "_quarantine_root", lambda path: str(tmp_path / "_q"))

    resp = client.post("/api/dedupe/remove", json={"items": items})
    events = _stream_lines(resp)
    final = [e for e in events if e.get("done")][0]
    assert final["removed"] == 1
    assert final["moved_bytes"] == items[0]["size"]
    # the removed copy is moved out of place (now in quarantine)
    assert not os.path.exists(items[0]["path"])

    # in-app undo restores it
    u = client.post("/api/dedupe/undo", json={})
    assert u.status_code == 200
    assert u.get_json()["restored"] == 1
    assert os.path.exists(items[0]["path"])


def test_dedupe_empty_streams_progress(client, tmp_path, monkeypatch):
    monkeypatch.setattr(quarantine, "UNDO_DIR", str(tmp_path / "undo"))
    monkeypatch.setattr(quarantine, "_quarantine_root", lambda path: str(tmp_path / "_q"))
    src = tmp_path / "show" / "dup.mkv"
    src.parent.mkdir(parents=True)
    src.write_text("xxxx")
    quarantine.quarantine_files([{"path": str(src), "size": 4}])

    resp = client.post("/api/dedupe/empty", json={})
    assert resp.mimetype == "application/x-ndjson"
    events = _stream_lines(resp)
    final = [e for e in events if e.get("done")][0]
    assert final["removed"] == 1 and final["freed_bytes"] == 4
    assert final["quarantine"]["files"] == 0
    assert [e["i"] for e in events if not e.get("done")] == [1]


# --- Themed playlists ---------------------------------------------------------

import playlists as playlists_mod  # noqa: E402
import plex_client  # noqa: E402
import themes as themes_mod  # noqa: E402


def _ndjson(resp):
    return [json.loads(line) for line in resp.get_data(as_text=True).splitlines() if line.strip()]


def test_playlists_page_renders_without_secrets(client, monkeypatch):
    monkeypatch.setenv("PLEX_URL", "http://127.0.0.1:32400")
    monkeypatch.setenv("PLEX_TOKEN", "sekrit")
    html = client.get("/playlists").get_data(as_text=True)
    assert "Themed Playlists" in html
    assert "sekrit" not in html
    assert "32400" not in html


def test_playlists_page_says_whether_backup_is_set_up(client, monkeypatch):
    monkeypatch.setenv("PLEX_TOKEN", "sekrit")
    monkeypatch.setenv("PLEX_BACKUP_TOKEN", "bk-sekrit")
    monkeypatch.setenv("PLEX_BACKUP_URL", "http://10.9.9.9:32400")
    html = client.get("/playlists").get_data(as_text=True)
    assert 'data-backup="1"' in html
    assert "bk-sekrit" not in html and "10.9.9.9" not in html
    monkeypatch.delenv("PLEX_BACKUP_URL")
    assert 'data-backup="0"' in client.get("/playlists").get_data(as_text=True)


def test_playlists_libraries_503_when_unconfigured(client, monkeypatch):
    monkeypatch.delenv("PLEX_URL", raising=False)
    monkeypatch.delenv("PLEX_TOKEN", raising=False)
    r = client.get("/api/playlists/libraries")
    assert r.status_code == 503
    assert "PLEX_URL" in r.get_json()["error"]


def test_playlists_libraries_ok(client, monkeypatch):
    monkeypatch.setattr(plex_client, "configured", lambda: True)
    monkeypatch.setattr(plex_client, "libraries",
                        lambda: [{"key": "1", "title": "Movies", "type": "movie"}])
    assert client.get("/api/playlists/libraries").get_json() == {
        "libraries": [{"key": "1", "title": "Movies", "type": "movie"}]}


def test_playlists_libraries_plex_error_is_503(client, monkeypatch):
    monkeypatch.setattr(plex_client, "configured", lambda: True)

    def boom():
        raise plex_client.PlexError("Unauthorized")

    monkeypatch.setattr(plex_client, "libraries", boom)
    r = client.get("/api/playlists/libraries")
    assert (r.status_code, r.get_json()) == (503, {"error": "Unauthorized"})


def test_playlists_theme_save_and_reject(client, tmp_path, monkeypatch):
    monkeypatch.setattr(themes_mod, "USER_FILE", str(tmp_path / "themes.user.json"))
    names = [t["name"] for t in client.get("/api/playlists/themes").get_json()["themes"]]
    assert "Halloween" in names

    r = client.post("/api/playlists/themes", json={
        "name": "Super Bowl", "words": ["super bowl"], "tmdb_keywords": [], "exclude_words": [],
        "hint_words": ["february"]})
    assert r.get_json() == {"ok": True}
    assert themes_mod.get_theme("super bowl").words == ["super bowl"]
    assert themes_mod.get_theme("super bowl").hint_words == ["february"]

    r = client.post("/api/playlists/themes", json={"name": "Empty", "words": []})
    assert r.status_code == 400 and "at least one" in r.get_json()["error"]

    assert client.delete("/api/playlists/themes/Super Bowl").get_json() == {"deleted": True}
    assert client.delete("/api/playlists/themes/Super Bowl").get_json() == {"deleted": False}


def test_playlists_scan_streams(client, monkeypatch):
    monkeypatch.setattr(playlists_mod, "scan_stream",
                        lambda theme, keys: iter([{"i": 1, "total": 1},
                                                  {"done": True, "theme": theme, "keys": keys}]))
    r = client.post("/api/playlists/scan", json={"theme": "Halloween", "libraries": ["1"]})
    assert r.mimetype == "application/x-ndjson"
    events = _ndjson(r)
    assert events[-1] == {"done": True, "theme": "Halloween", "keys": ["1"]}


def test_playlists_scan_400_unknown_theme(client):
    r = client.post("/api/playlists/scan", json={"theme": "Arbor Day", "libraries": ["1"]})
    assert r.status_code == 400 and "Unknown theme" in r.get_json()["error"]


def test_playlists_scan_400_no_libraries(client):
    r = client.post("/api/playlists/scan", json={"theme": "Halloween", "libraries": []})
    assert r.status_code == 400 and "library" in r.get_json()["error"]


def test_playlists_apply_streams_and_undo(client, monkeypatch):
    seen = {}

    def fake_apply(reqs):
        seen["reqs"] = reqs
        yield {"done": True, "added": 1, "playlists": [], "log": "playlist-0001.json"}

    monkeypatch.setattr(playlists_mod, "apply_stream", fake_apply)
    body = {"playlists": [{"name": "P", "keys": ["1"], "titles": {"1": "A"}}]}
    assert _ndjson(client.post("/api/playlists/apply", json=body))[-1]["added"] == 1
    assert seen["reqs"] == body["playlists"]

    monkeypatch.setattr(playlists_mod, "undo_last", lambda: None)
    r = client.post("/api/playlists/undo")
    assert (r.status_code, r.get_json()) == (400, {"error": "Nothing to undo."})

    monkeypatch.setattr(playlists_mod, "undo_last",
                        lambda: {"removed": 1, "deleted_playlists": [], "log": "x"})
    assert client.post("/api/playlists/undo").get_json()["removed"] == 1


def test_playlists_undo_plex_error_is_502(client, monkeypatch):
    def boom():
        raise plex_client.PlexError("Plex went away")

    monkeypatch.setattr(playlists_mod, "undo_last", boom)
    r = client.post("/api/playlists/undo")
    assert (r.status_code, r.get_json()) == (502, {"error": "Plex went away"})


def test_run_options_debug_is_opt_in(monkeypatch):
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    assert appmod.run_options() == {"host": "127.0.0.1", "port": 5055, "debug": False}
    monkeypatch.setenv("FLASK_DEBUG", "1")
    assert appmod.run_options()["debug"] is True


@pytest.mark.parametrize("url", ["/", "/renamer", "/dedupe", "/music", "/playlists", "/logs"])
def test_every_page_has_favicon(client, url):
    html = client.get(url).get_data(as_text=True)
    assert 'rel="icon"' in html and "favicon.ico" in html


def test_favicon_is_served(client):
    r = client.get("/static/favicon.ico")
    assert r.status_code == 200 and r.data[:4] == b"\x00\x00\x01\x00"  # ICO header
    r.close()


@pytest.mark.parametrize("url", ["/", "/renamer", "/dedupe", "/music", "/playlists", "/logs"])
def test_every_page_offers_svg_favicon_first(client, url):
    # Like windesktopmgr: a sharp SVG for modern browsers, the .ico as fallback.
    html = client.get(url).get_data(as_text=True)
    svg = html.find('type="image/svg+xml" href="/static/favicon.svg"')
    assert svg != -1 and svg < html.find("favicon.ico")


def test_svg_favicon_is_served(client):
    r = client.get("/static/favicon.svg")
    assert r.status_code == 200 and r.mimetype == "image/svg+xml"
    assert b"<svg" in r.data
    r.close()
