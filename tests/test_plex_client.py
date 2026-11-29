"""plex_client wrapper — a fake server stands in for PlexAPI; no network."""

import os
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import plex_client  # noqa: E402
from plex_client import PlexError  # noqa: E402

TOKEN = "sekrit-token-123"


def guid(s):
    return NS(id=s)


def genre(s):
    return NS(tag=s)


def mk_movie(key, title, tmdb=None):
    guids = [guid(f"imdb://tt{key}")] + ([guid(f"tmdb://{tmdb}")] if tmdb else [])
    return NS(ratingKey=key, title=title, year=2000, summary="s", genres=[genre("Holiday")],
              guids=guids)


class FakeSection:
    def __init__(self, key, title, type_, items=()):
        self.key, self.title, self.type = key, title, type_
        self.items = list(items)
        self.search_calls = []

    def totalViewSize(self, libtype=None, includeCollections=True):
        return len(self.items)

    def search(self, libtype=None, container_start=None, container_size=None,
               maxresults=None, **kw):
        self.search_calls.append((libtype, container_start, maxresults))
        start = container_start or 0
        return self.items[start:start + (maxresults or len(self.items))]


class FakePlaylist:
    def __init__(self, server, key, title, items):
        self.server, self.ratingKey, self.title, self._items = server, key, title, list(items)
        self.deleted = False

    def items(self):
        return list(self._items)

    def addItems(self, items):
        self._items += items

    def removeItems(self, items):
        keys = {i.ratingKey for i in items}
        self._items = [i for i in self._items if i.ratingKey not in keys]

    def delete(self):
        self.deleted = True
        self.server.playlists_by_title.pop(self.title, None)


class FakeServer:
    def __init__(self, sections, items_by_key=None):
        self.library = NS(sections=lambda: sections)
        self.items_by_key = items_by_key or {}
        self.playlists_by_title = {}

    def fetchItems(self, ekey, **kw):
        keys = ekey.rsplit("/", 1)[-1].split(",")
        return [self.items_by_key[int(k)] for k in keys]

    def fetchItem(self, key, **kw):
        for p in self.playlists_by_title.values():
            if p.ratingKey == int(key):
                return p
        raise plex_client.NotFound("nope")

    def playlist(self, title):
        if title not in self.playlists_by_title:
            raise plex_client.NotFound(title)
        return self.playlists_by_title[title]

    def createPlaylist(self, title, items=None, **kw):
        p = FakePlaylist(self, 900 + len(self.playlists_by_title), title, items or [])
        self.playlists_by_title[title] = p
        return p


@pytest.fixture
def server(monkeypatch):
    movies = FakeSection(1, "Movies Matteo", "movie",
                         [mk_movie(11, "A", tmdb=5), mk_movie(12, "B"), mk_movie(13, "C")])
    shows = FakeSection(2, "TV Shows Matteo", "show")
    music = FakeSection(3, "Music", "artist")
    items = {i.ratingKey: i for i in movies.items}
    srv = FakeServer([movies, shows, music], items)
    monkeypatch.setattr(plex_client, "_server", lambda: srv)
    srv.sections = {"1": movies, "2": shows}
    return srv


def test_configured(monkeypatch):
    monkeypatch.delenv("PLEX_URL", raising=False)
    monkeypatch.delenv("PLEX_TOKEN", raising=False)
    assert plex_client.configured() is False
    monkeypatch.setenv("PLEX_URL", "http://127.0.0.1:32400")
    monkeypatch.setenv("PLEX_TOKEN", TOKEN)
    assert plex_client.configured() is True


def test_libraries_filters_types(server):
    assert plex_client.libraries() == [
        {"key": "1", "title": "Movies Matteo", "type": "movie"},
        {"key": "2", "title": "TV Shows Matteo", "type": "show"},
    ]


def test_count(server):
    assert plex_client.count("1", "movie") == 3


def test_iter_items_maps_movie_fields_and_pages(server):
    got = list(plex_client.iter_items("1", "movie", page_size=2))
    assert [g["key"] for g in got] == ["11", "12", "13"]
    assert server.sections["1"].search_calls == [("movie", 0, 2), ("movie", 2, 2)]
    assert got[0] == {"key": "11", "title": "A", "year": 2000, "summary": "s",
                      "genres": ["Holiday"], "tmdb_id": 5, "guids": ["imdb://tt11", "tmdb://5"]}
    assert got[1]["tmdb_id"] is None


def test_episode_dict_has_show_key(server):
    e = NS(ratingKey=50, title="Bin Night", summary="halloween", parentIndex=2, index=37,
           grandparentRatingKey=40, guids=[])
    server.sections["2"].items = [e]
    got = list(plex_client.iter_items("2", "episode"))
    assert got == [{"key": "50", "title": "Bin Night", "summary": "halloween", "season": 2,
                    "episode": 37, "show_key": "40"}]


def test_unknown_library_is_plex_error(server):
    with pytest.raises(PlexError, match="Unknown library"):
        list(plex_client.iter_items("99", "movie"))


def test_add_to_playlist_creates_then_adds(server):
    assert plex_client.playlist_state("Halloween – Movies") == (None, set())
    key, created = plex_client.add_to_playlist("Halloween – Movies", ["11", "12"])
    assert created is True
    assert plex_client.playlist_state("Halloween – Movies") == (key, {"11", "12"})
    key2, created2 = plex_client.add_to_playlist("Halloween – Movies", ["13"])
    assert (key2, created2) == (key, False)
    assert plex_client.playlist_state("Halloween – Movies")[1] == {"11", "12", "13"}


def test_remove_and_delete_if_empty(server):
    key, _ = plex_client.add_to_playlist("P", ["11", "12"])
    plex_client.remove_from_playlist(key, ["11"])
    assert plex_client.delete_playlist_if_empty(key) is False
    plex_client.remove_from_playlist(key, ["12"])
    assert plex_client.delete_playlist_if_empty(key) is True
    assert plex_client.playlist_state("P") == (None, set())


def test_errors_are_wrapped_without_token(server, monkeypatch):
    monkeypatch.setenv("PLEX_TOKEN", TOKEN)

    def boom():
        raise ConnectionError(f"failed http://x/?X-Plex-Token={TOKEN}")

    server.library = NS(sections=boom)
    with pytest.raises(PlexError) as exc:
        plex_client.libraries()
    assert TOKEN not in str(exc.value)
    assert "failed" in str(exc.value)


def test_unconfigured_server_is_plex_error(monkeypatch):
    monkeypatch.delenv("PLEX_URL", raising=False)
    monkeypatch.delenv("PLEX_TOKEN", raising=False)
    monkeypatch.setattr(plex_client, "_cached_server", None)
    with pytest.raises(PlexError, match="PLEX_URL"):
        plex_client.libraries()
