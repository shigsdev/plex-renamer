"""Provider-dispatch + air-date matching tests. HTTP is mocked — no network."""

import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import metadata  # noqa: E402


def _clear_caches():
    for fn in (metadata._tmdb_show_id, metadata._tmdb_num_seasons, metadata._tmdb_season,
               metadata._tvdb_show_id, metadata._tvdb_episode_index):
        fn.cache_clear()
    metadata._tvdb_token = None


def test_no_key_means_no_lookup(monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("TVDB_API_KEY", raising=False)
    monkeypatch.delenv("METADATA_PROVIDER", raising=False)
    assert metadata.have_key() is False
    assert metadata.lookup_by_airdate("Dateline NBC", "2016-09-09") is None


def test_provider_selection(monkeypatch):
    monkeypatch.delenv("METADATA_PROVIDER", raising=False)
    monkeypatch.setenv("TVDB_API_KEY", "x")
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    assert metadata.provider_name() == "tvdb"
    monkeypatch.setenv("TMDB_API_KEY", "y")  # TMDB wins when both present
    assert metadata.provider_name() == "tmdb"
    monkeypatch.setenv("METADATA_PROVIDER", "tvdb")  # explicit override
    assert metadata.provider_name() == "tvdb"


def test_tmdb_airdate_match(monkeypatch):
    _clear_caches()
    monkeypatch.setenv("METADATA_PROVIDER", "tmdb")
    monkeypatch.setenv("TMDB_API_KEY", "x")

    def fake_get(path, **params):
        if path == "/search/tv":
            return {"results": [{"id": 42}]}
        if path == "/tv/42":
            return {"number_of_seasons": 2}
        if path == "/tv/42/season/1":
            return {"episodes": [{"air_date": "2016-01-01", "season_number": 1, "episode_number": 1}]}
        if path == "/tv/42/season/2":
            return {"episodes": [{"air_date": "2016-09-09", "season_number": 2, "episode_number": 7}]}
        return None

    monkeypatch.setattr(metadata, "_tmdb_get", fake_get)
    hit = metadata.lookup_by_airdate("Dateline NBC", "2016-09-09")
    assert hit == {"season": 2, "episode": 7, "provider": "tmdb"}


def test_tvdb_airdate_match_with_pagination(monkeypatch):
    _clear_caches()
    monkeypatch.setenv("METADATA_PROVIDER", "tvdb")
    monkeypatch.setenv("TVDB_API_KEY", "x")
    metadata._tvdb_token = "tok"  # skip login

    pages = {
        "/series/99/episodes/default?page=0": {
            "data": {"episodes": [{"aired": "2016-01-01", "seasonNumber": 1, "number": 1}]},
            "links": {"next": "/series/99/episodes/default?page=1"},
        },
        "/series/99/episodes/default?page=1": {
            "data": {"episodes": [{"aired": "2016-09-09", "seasonNumber": 21, "number": 57}]},
            "links": {"next": None},
        },
    }

    def fake_get(path):
        if path.startswith("/search"):
            return {"data": [{"tvdb_id": 99}]}
        return pages.get(path)

    monkeypatch.setattr(metadata, "_tvdb_get", fake_get)
    hit = metadata.lookup_by_airdate("Dateline NBC", "2016-09-09")
    assert hit == {"season": 21, "episode": 57, "provider": "tvdb"}


def test_tvdb_validate_confirms_corrects_and_flags(monkeypatch):
    _clear_caches()
    monkeypatch.setenv("METADATA_PROVIDER", "tvdb")
    monkeypatch.setenv("TVDB_API_KEY", "x")
    metadata._tvdb_token = "tok"

    # a small 2-season show: S1E1..E3, S2E1..E3 (6 episodes, no absolute field)
    eps = [{"seasonNumber": s, "number": e} for s in (1, 2) for e in (1, 2, 3)]
    pages = {"/series/5/episodes/default?page=0": {
        "data": {"episodes": eps}, "links": {"next": None}}}

    def fake_get(path):
        if path.startswith("/search"):
            return {"data": [{"tvdb_id": 5}]}
        return pages.get(path)

    monkeypatch.setattr(metadata, "_tvdb_get", fake_get)
    # real episode -> confirmed
    assert metadata.validate_episode("X", 2, 3) == \
        {"season": 2, "episode": 3, "corrected": False, "exists": True, "provider": "tvdb"}
    # S1E5 doesn't exist; absolute 5 (ordered) -> S2E2 -> corrected
    assert metadata.validate_episode("X", 1, 5) == \
        {"season": 2, "episode": 2, "corrected": True, "exists": True, "provider": "tvdb"}
    # nothing matches (episode 99) -> flagged, not corrected
    out = metadata.validate_episode("X", 9, 99)
    assert out["exists"] is False and out["corrected"] is False


def test_tvdb_absolute_match(monkeypatch):
    _clear_caches()
    monkeypatch.setenv("METADATA_PROVIDER", "tvdb")
    monkeypatch.setenv("TVDB_API_KEY", "x")
    metadata._tvdb_token = "tok"

    pages = {
        "/series/77/episodes/default?page=0": {
            "data": {"episodes": [
                {"absoluteNumber": 25, "seasonNumber": 1, "number": 18},
                {"absoluteNumber": 61, "seasonNumber": 2, "number": 11},
            ]},
            "links": {"next": None},
        },
    }

    def fake_get(path):
        if path.startswith("/search"):
            return {"data": [{"tvdb_id": 77}]}
        return pages.get(path)

    monkeypatch.setattr(metadata, "_tvdb_get", fake_get)
    assert metadata.lookup_by_absolute("Garfield and Friends", 61) == \
        {"season": 2, "episode": 11, "provider": "tvdb"}
    assert metadata.lookup_by_absolute("Garfield and Friends", 99) is None


# --- TMDB keyword tags (themed playlists) -----------------------------------

def test_keyword_ids_exact_match_only(monkeypatch):
    metadata._tmdb_keyword_id.cache_clear()
    results = {
        "halloween": [{"id": 3335, "name": "Halloween"}, {"id": 9, "name": "halloween party"}],
        "spooky stuff": [{"id": 8, "name": "spooky"}],
    }
    monkeypatch.setattr(metadata, "_tmdb_get",
                        lambda path, **p: {"results": results.get(p["query"], [])})
    ids, unresolved, available = metadata.tmdb_keyword_ids(["halloween", "spooky stuff"])
    assert ids == [3335]
    assert unresolved == ["spooky stuff"]
    assert available is True


def test_keyword_ids_reports_tmdb_down(monkeypatch):
    metadata._tmdb_keyword_id.cache_clear()
    monkeypatch.setattr(metadata, "_tmdb_get", lambda path, **p: None)
    assert metadata.tmdb_keyword_ids(["halloween"]) == ([], ["halloween"], False)


def test_ids_with_keywords_partial_failure_is_none(monkeypatch):
    def fake_get(path, **p):
        return {"total_pages": 3, "results": [{"id": 1}]} if p["page"] == 1 else None

    monkeypatch.setattr(metadata, "_tmdb_get", fake_get)
    assert metadata.tmdb_ids_with_keywords([1], "movie") is None


def test_ids_with_keywords_pages_and_ors(monkeypatch):
    calls = []

    def fake_get(path, **p):
        calls.append((path, p))
        page = p["page"]
        return {"total_pages": 2, "results": [{"id": 10 * page}, {"id": 10 * page + 1}]}

    monkeypatch.setattr(metadata, "_tmdb_get", fake_get)
    assert metadata.tmdb_ids_with_keywords([1, 2], "movie") == {10, 11, 20, 21}
    assert [c[0] for c in calls] == ["/discover/movie", "/discover/movie"]
    assert calls[0][1]["with_keywords"] == "1|2"


def test_ids_with_keywords_none_when_tmdb_down(monkeypatch):
    monkeypatch.setattr(metadata, "_tmdb_get", lambda path, **p: None)
    assert metadata.tmdb_ids_with_keywords([1], "tv") is None


def test_ids_with_keywords_empty_list_is_empty_set(monkeypatch):
    monkeypatch.setattr(metadata, "_tmdb_get", lambda path, **p: 1 / 0)
    assert metadata.tmdb_ids_with_keywords([], "movie") == set()


def test_tmdb_id_from_guids_direct_and_find_cached(tmp_path, monkeypatch):
    cache = tmp_path / "cache" / "tmdb_find.json"
    monkeypatch.setattr(metadata, "TMDB_FIND_CACHE", str(cache))
    monkeypatch.setattr(metadata, "_find_cache", None)
    calls = []

    def fake_get(path, **p):
        calls.append((path, p))
        return {"movie_results": [{"id": 77}], "tv_results": []}

    monkeypatch.setattr(metadata, "_tmdb_get", fake_get)
    assert metadata.tmdb_id_from_guids(["tmdb://42", "imdb://tt1"], "movie") == 42
    assert calls == []
    assert metadata.tmdb_id_from_guids(["imdb://tt1"], "movie") == 77
    assert calls == [("/find/tt1", {"external_source": "imdb_id"})]

    monkeypatch.setattr(metadata, "_find_cache", None)  # force a reload from disk
    assert metadata.tmdb_id_from_guids(["imdb://tt1"], "movie") == 77
    assert len(calls) == 1
    assert cache.exists()


def test_tmdb_id_from_guids_tvdb_and_misses_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(metadata, "TMDB_FIND_CACHE", str(tmp_path / "f.json"))
    monkeypatch.setattr(metadata, "_find_cache", None)
    calls = []

    def fake_get(path, **p):
        calls.append(path)
        return {"movie_results": [], "tv_results": []}

    monkeypatch.setattr(metadata, "_tmdb_get", fake_get)
    assert metadata.tmdb_id_from_guids(["tvdb://555"], "tv") is None
    assert metadata.tmdb_id_from_guids(["tvdb://555"], "tv") is None
    assert calls == ["/find/555"]
    assert metadata.tmdb_id_from_guids([], "tv") is None


def test_tmdb_id_from_guids_tmdb_down_not_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(metadata, "TMDB_FIND_CACHE", str(tmp_path / "f.json"))
    monkeypatch.setattr(metadata, "_find_cache", None)
    monkeypatch.setattr(metadata, "_tmdb_get", lambda path, **p: None)
    assert metadata.tmdb_id_from_guids(["imdb://tt9"], "movie") is None
    assert not (tmp_path / "f.json").exists()


@pytest.mark.parametrize("url", ["file:///C:/Windows/win.ini", "ftp://x/y",
                                 "http://api.themoviedb.org/3/x"])
def test_http_json_only_opens_https(monkeypatch, url):
    opened = []

    class Opener:
        def open(self, *a, **k):
            opened.append(a)

    monkeypatch.setattr(metadata, "_OPENER", Opener())
    assert metadata._http_json(url) is None
    assert opened == []


# --- IPv4-only connections (this PC's IPv6 route to TMDB resets connections) ---

def _info(ip):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))


def test_ipv4_connection_resolves_ipv4_addresses_only(monkeypatch):
    lookups, connects = [], []
    monkeypatch.setattr(metadata.socket, "getaddrinfo",
                        lambda *a, **k: lookups.append(a) or [_info("3.3.3.3")])
    monkeypatch.setattr(metadata.socket, "create_connection",
                        lambda addr, *a: connects.append(addr) or "sock")
    assert metadata._ipv4_connection(("api.themoviedb.org", 443), 12) == "sock"
    assert lookups == [("api.themoviedb.org", 443, socket.AF_INET, socket.SOCK_STREAM)]
    assert connects == [("3.3.3.3", 443)]


def test_ipv4_connection_tries_the_next_address_when_one_fails(monkeypatch):
    monkeypatch.setattr(metadata.socket, "getaddrinfo",
                        lambda *a, **k: [_info("3.3.3.1"), _info("3.3.3.2")])

    def connect(addr, *a):
        if addr[0] == "3.3.3.1":
            raise ConnectionResetError("reset")
        return f"sock {addr[0]}"

    monkeypatch.setattr(metadata.socket, "create_connection", connect)
    assert metadata._ipv4_connection(("h", 443), 12) == "sock 3.3.3.2"


def test_ipv4_connection_raises_the_last_error_when_every_address_fails(monkeypatch):
    monkeypatch.setattr(metadata.socket, "getaddrinfo", lambda *a, **k: [_info("3.3.3.1")])

    def connect(addr, *a):
        raise ConnectionResetError("reset")

    monkeypatch.setattr(metadata.socket, "create_connection", connect)
    with pytest.raises(ConnectionResetError):
        metadata._ipv4_connection(("h", 443), 12)


def test_ipv4_connection_falls_back_when_the_host_has_no_ipv4_address(monkeypatch):
    def no_ipv4(*a, **k):
        raise socket.gaierror("no IPv4")

    connects = []
    monkeypatch.setattr(metadata.socket, "getaddrinfo", no_ipv4)
    monkeypatch.setattr(metadata.socket, "create_connection",
                        lambda addr, *a: connects.append(addr) or "sock")
    assert metadata._ipv4_connection(("v6only.example", 443), 12) == "sock"
    assert connects == [("v6only.example", 443)]


def test_http_json_connects_over_ipv4(monkeypatch):
    used = []

    def fake(address, *a):
        used.append(address)
        raise ConnectionResetError("stop before any network")

    monkeypatch.setattr(metadata, "_ipv4_connection", fake)
    assert metadata._http_json("https://api.themoviedb.org/3/configuration") is None
    assert used == [("api.themoviedb.org", 443)]
