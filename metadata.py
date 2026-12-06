#!/usr/bin/env python3
"""
metadata.py — Optional online lookups to upgrade a daily-show file to S##E##.

Daily shows (Dateline, etc.) carry an air date but no episode number. Online
databases store each episode's air date, so given the show name + a date we can
find the real season/episode. Best-effort: with no API key every function
degrades to "no suggestion" and the rest of the app keeps working.

Two providers are supported; pick one with the ``METADATA_PROVIDER`` env var:

  * ``tmdb``  (default) — The Movie Database. Easiest free key (instant signup,
    a single v3 key). Set ``TMDB_API_KEY``.
    Key: https://www.themoviedb.org/settings/api

  * ``tvdb``  — TheTVDB v4. What Plex uses natively. Set ``TVDB_API_KEY`` (and
    ``TVDB_PIN`` if your key is a user-subscription key). More setup, but its
    season/episode numbering is the one Plex's TVDB agent will agree with.
    Key: https://thetvdb.com/dashboard/account/apikey

If ``METADATA_PROVIDER`` is unset, whichever provider has a key configured is
used (TMDB wins if both are set). Pure stdlib HTTP so Flask stays the only dep.
"""

from __future__ import annotations

import http.client
import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache

# ---------------------------------------------------------------------------
# Provider selection
# ---------------------------------------------------------------------------

def _provider() -> str:
    choice = os.environ.get("METADATA_PROVIDER", "").strip().lower()
    if choice in ("tmdb", "tvdb"):
        return choice
    if os.environ.get("TMDB_API_KEY"):
        return "tmdb"
    if os.environ.get("TVDB_API_KEY"):
        return "tvdb"
    return "tmdb"  # default; have_key() will report False


def have_key() -> bool:
    p = _provider()
    return bool(os.environ.get("TMDB_API_KEY" if p == "tmdb" else "TVDB_API_KEY"))


def provider_name() -> str:
    return _provider()


def lookup_by_airdate(show_name: str, airdate: str) -> dict | None:
    """Find the season/episode whose air date matches ``airdate`` (YYYY-MM-DD).

    Returns {"season": s, "episode": e, "provider": ...} or None.
    """
    if _provider() == "tvdb":
        return _tvdb_lookup_by_airdate(show_name, airdate)
    return _tmdb_lookup_by_airdate(show_name, airdate)


def lookup_by_absolute(show_name: str, absolute: int) -> dict | None:
    """Map an ABSOLUTE episode number (e.g. DVD "episode 61") to its real
    season/episode. Returns {"season": s, "episode": e, "provider": ...} or None.
    """
    if _provider() == "tvdb":
        return _tvdb_lookup_by_absolute(show_name, absolute)
    return _tmdb_lookup_by_absolute(show_name, absolute)


def validate_episode(show_name: str, season: int, episode: int) -> dict | None:
    """Validate a provisional season/episode against the provider, correcting it
    when possible. Returns None if it can't be validated (no key / show not
    found / nothing matches). Otherwise:
      {"season", "episode", "corrected": bool, "exists": bool, "provider"}
    - exists=True, corrected=False  -> the proposal is a real episode (confirmed)
    - corrected=True                -> S##E## didn't exist; resolved the number as
                                       an ABSOLUTE position to the real episode
    """
    if _provider() == "tvdb":
        return _tvdb_validate(show_name, season, episode)
    return _tmdb_validate(show_name, season, episode)


# ---------------------------------------------------------------------------
# Shared HTTP helpers
# ---------------------------------------------------------------------------

def _ipv4_connection(address: tuple[str, int], timeout, source_address=None) -> socket.socket:
    """Connect over IPv4 only. On this PC, IPv6 connections to TMDB's servers are
    reset about half the time while IPv4 never fails, so lookups stick to IPv4.
    A host with no IPv4 address falls back to the normal (dual-stack) connect."""
    host, port = address
    try:
        infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        return socket.create_connection(address, timeout, source_address)
    err: OSError = OSError(f"No IPv4 address for {host}")
    for *_, sockaddr in infos:
        try:
            return socket.create_connection(sockaddr[:2], timeout, source_address)
        except OSError as e:
            err = e
    raise err


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        # Looked up at connect time, so tests can swap _ipv4_connection.
        self._create_connection = lambda *args: _ipv4_connection(*args)


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_IPv4HTTPSConnection, req, context=self._context)


_OPENER = urllib.request.build_opener(_IPv4HTTPSHandler)


def _http_json(url: str, *, headers: dict | None = None,
               data: bytes | None = None) -> dict | None:
    if not url.startswith("https://"):
        return None  # only the TMDB/TVDB https APIs; never file:// or plain http
    req = urllib.request.Request(url, data=data, headers=headers or {})
    if data is not None and "Content-Type" not in (headers or {}):
        req.add_header("Content-Type", "application/json")
    try:
        # bandit B310 (url scheme) is safe here: https-only is checked above.
        with _OPENER.open(req, timeout=12) as resp:  # nosec B310
            return json.load(resp)
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError, ValueError):
        return None


# ---------------------------------------------------------------------------
# TMDB (The Movie Database) — v3 API key
# ---------------------------------------------------------------------------

_TMDB = "https://api.themoviedb.org/3"


def _tmdb_get(path: str, **params) -> dict | None:
    key = os.environ.get("TMDB_API_KEY")
    if not key:
        return None
    params["api_key"] = key
    return _http_json(f"{_TMDB}{path}?{urllib.parse.urlencode(params)}")


@lru_cache(maxsize=512)
def _tmdb_show_id(name: str) -> int | None:
    data = _tmdb_get("/search/tv", query=name)
    if not data or not data.get("results"):
        return None
    return data["results"][0]["id"]


@lru_cache(maxsize=64)
def _tmdb_num_seasons(show_id: int) -> int:
    data = _tmdb_get(f"/tv/{show_id}")
    return data.get("number_of_seasons", 0) if data else 0


@lru_cache(maxsize=256)
def _tmdb_season(show_id: int, season: int) -> tuple[tuple[str, int, int], ...]:
    data = _tmdb_get(f"/tv/{show_id}/season/{season}")
    if not data:
        return ()
    return tuple((ep["air_date"], ep["season_number"], ep["episode_number"])
                 for ep in data.get("episodes", []) if ep.get("air_date"))


def _tmdb_lookup_by_airdate(show_name: str, airdate: str) -> dict | None:
    show_id = _tmdb_show_id(show_name)
    if not show_id:
        return None
    for season in range(1, _tmdb_num_seasons(show_id) + 1):
        for ad, s, e in _tmdb_season(show_id, season):
            if ad == airdate:
                return {"season": s, "episode": e, "provider": "tmdb"}
    return None


def _tmdb_ordered(show_id: int) -> list[tuple[int, int]]:
    """All (season, episode) flattened in season/episode order (best-effort
    absolute order, since TMDB has no absolute numbers)."""
    out: list[tuple[int, int]] = []
    for season in range(1, _tmdb_num_seasons(show_id) + 1):
        for _ad, s, e in sorted(_tmdb_season(show_id, season), key=lambda t: (t[1], t[2])):
            out.append((s, e))
    return out


def _tmdb_lookup_by_absolute(show_name: str, absolute: int) -> dict | None:
    show_id = _tmdb_show_id(show_name)
    if not show_id:
        return None
    ordered = _tmdb_ordered(show_id)
    if 1 <= absolute <= len(ordered):
        s, e = ordered[absolute - 1]
        return {"season": s, "episode": e, "provider": "tmdb"}
    return None


def _tmdb_validate(show_name: str, season: int, episode: int) -> dict | None:
    show_id = _tmdb_show_id(show_name)
    if not show_id:
        return None
    ordered = _tmdb_ordered(show_id)
    if not ordered:
        return None
    exists = set(ordered)
    if (season, episode) in exists:
        return {"season": season, "episode": episode, "corrected": False,
                "exists": True, "provider": "tmdb"}
    if 1 <= episode <= len(ordered) and ordered[episode - 1] in exists:
        s, e = ordered[episode - 1]
        return {"season": s, "episode": e, "corrected": True, "exists": True,
                "provider": "tmdb"}
    return {"season": season, "episode": episode, "corrected": False,
            "exists": False, "provider": "tmdb"}


# ---------------------------------------------------------------------------
# TMDB keyword tags — used by the Themed Playlists page
# ---------------------------------------------------------------------------

TMDB_FIND_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "cache", "tmdb_find.json")
_find_cache: dict | None = None
_DISCOVER_MAX_PAGES = 500  # TMDB's own ceiling for discover


class _TmdbUnavailable(Exception):
    """Raised inside cached helpers so a TMDB outage is never cached."""


@lru_cache(maxsize=256)
def _tmdb_keyword_id(name: str) -> int | None:
    data = _tmdb_get("/search/keyword", query=name)
    if data is None:
        raise _TmdbUnavailable(name)
    for r in data.get("results") or []:
        if (r.get("name") or "").strip().lower() == name.strip().lower():
            return r.get("id")
    return None


def tmdb_keyword_ids(names: list[str]) -> tuple[list[int], list[str], bool]:
    """Resolve TMDB keyword names to IDs (exact name match only).
    Returns (ids, names that didn't resolve, whether TMDB answered every lookup)."""
    ids: list[int] = []
    unresolved: list[str] = []
    available = True
    for name in names:
        try:
            kid = _tmdb_keyword_id(name)
        except _TmdbUnavailable:
            kid, available = None, False
        if kid is None:
            unresolved.append(name)
        elif kid not in ids:
            ids.append(kid)
    return ids, unresolved, available


def tmdb_ids_with_keywords(keyword_ids: list[int], media: str) -> set[int] | None:
    """Every TMDB movie/tv ID tagged with ANY of ``keyword_ids``.
    None means TMDB didn't answer (on any page), so callers can tell "down" from
    "no matches" and never report a partial set as complete."""
    if not keyword_ids:
        return set()
    found: set[int] = set()
    page, total = 1, 1
    while page <= min(total, _DISCOVER_MAX_PAGES):
        data = _tmdb_get(f"/discover/{media}", with_keywords="|".join(map(str, keyword_ids)),
                         page=page)
        if data is None:
            return None
        found.update(r["id"] for r in data.get("results") or [] if r.get("id") is not None)
        total = data.get("total_pages") or 1
        page += 1
    return found


def _load_find_cache() -> dict:
    global _find_cache
    if _find_cache is None:
        try:
            with open(TMDB_FIND_CACHE, encoding="utf-8") as fh:
                _find_cache = json.load(fh)
        except (OSError, json.JSONDecodeError):
            _find_cache = {}
    return _find_cache


def _save_find_cache() -> None:
    os.makedirs(os.path.dirname(TMDB_FIND_CACHE), exist_ok=True)
    with open(TMDB_FIND_CACHE, "w", encoding="utf-8") as fh:
        json.dump(_find_cache, fh)


def tmdb_id_from_guids(guids: list[str], media: str) -> int | None:
    """TMDB ID for a Plex item from its GUIDs (``tmdb://``, else via TMDB /find on
    ``imdb://`` or ``tvdb://``). Answers, including misses, are cached on disk."""
    by_scheme = {}
    for g in guids or []:
        scheme, _, value = g.partition("://")
        if value:
            by_scheme.setdefault(scheme, value)
    if "tmdb" in by_scheme:
        try:
            return int(by_scheme["tmdb"])
        except ValueError:
            pass
    for scheme, source in (("imdb", "imdb_id"), ("tvdb", "tvdb_id")):
        if scheme not in by_scheme:
            continue
        value = by_scheme[scheme]
        cache = _load_find_cache()
        ckey = f"{media}:{scheme}:{value}"
        if ckey in cache:
            return cache[ckey]
        data = _tmdb_get(f"/find/{value}", external_source=source)
        if data is None:
            return None  # TMDB down: don't cache, try again next run
        results = data.get("tv_results" if media == "tv" else "movie_results") or []
        cache[ckey] = results[0].get("id") if results else None
        _save_find_cache()
        return cache[ckey]
    return None


# ---------------------------------------------------------------------------
# TheTVDB — v4 API (login -> bearer token -> paged episodes)
# ---------------------------------------------------------------------------

_TVDB = "https://api4.thetvdb.com/v4"
_tvdb_token: str | None = None


def _tvdb_login() -> str | None:
    global _tvdb_token
    if _tvdb_token:
        return _tvdb_token
    key = os.environ.get("TVDB_API_KEY")
    if not key:
        return None
    body = {"apikey": key}
    if os.environ.get("TVDB_PIN"):
        body["pin"] = os.environ["TVDB_PIN"]
    data = _http_json(f"{_TVDB}/login", data=json.dumps(body).encode())
    if data and data.get("data", {}).get("token"):
        _tvdb_token = data["data"]["token"]
    return _tvdb_token


def _tvdb_get(path: str) -> dict | None:
    token = _tvdb_login()
    if not token:
        return None
    url = path if path.startswith("http") else f"{_TVDB}{path}"
    return _http_json(url, headers={"Authorization": f"Bearer {token}"})


@lru_cache(maxsize=512)
def _tvdb_show_id(name: str) -> int | None:
    data = _tvdb_get(f"/search?{urllib.parse.urlencode({'query': name, 'type': 'series'})}")
    if not data or not data.get("data"):
        return None
    first = data["data"][0]
    raw = first.get("tvdb_id") or first.get("id")
    try:
        return int(str(raw).split("-")[-1])
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=32)
def _tvdb_episode_index(show_id: int) -> dict:
    """Page a series' episodes ONCE and build indexes so lookups are O(1):
      air     {airdate: (s, e)}
      abs     {absoluteNumber: (s, e)}  (TVDB's explicit field; may be sparse)
      ordered [(s, e), ...] sorted by (season, number), excluding specials —
              used as a computed absolute position when ``abs`` is missing
      exists  frozenset of (s, e) — for validating a proposed episode
    """
    by_air: dict[str, tuple[int, int]] = {}
    by_abs: dict[int, tuple[int, int]] = {}
    all_eps: list[tuple[int, int]] = []
    url = f"/series/{show_id}/episodes/default?page=0"
    for _ in range(50):  # hard page cap
        data = _tvdb_get(url)
        if not data:
            break
        for ep in data.get("data", {}).get("episodes", []):
            se = (ep.get("seasonNumber"), ep.get("number"))
            if None in se:
                continue
            all_eps.append(se)
            if ep.get("aired"):
                by_air.setdefault(ep["aired"], se)
            if ep.get("absoluteNumber") is not None:
                by_abs.setdefault(ep["absoluteNumber"], se)
        nxt = data.get("links", {}).get("next")
        if not nxt:
            break
        url = nxt
    ordered = tuple(se for se in sorted(set(all_eps)) if se[0] and se[0] > 0)
    return {"air": by_air, "abs": by_abs, "ordered": ordered, "exists": frozenset(all_eps)}


def _abs_from_index(idx: dict, absolute: int) -> tuple[int, int] | None:
    """Explicit absolute number, else the Nth episode in season/number order."""
    if absolute in idx["abs"]:
        return idx["abs"][absolute]
    if 1 <= absolute <= len(idx["ordered"]):
        return idx["ordered"][absolute - 1]
    return None


def _tvdb_lookup_by_airdate(show_name: str, airdate: str) -> dict | None:
    show_id = _tvdb_show_id(show_name)
    if not show_id:
        return None
    se = _tvdb_episode_index(show_id)["air"].get(airdate)
    return {"season": se[0], "episode": se[1], "provider": "tvdb"} if se else None


def _tvdb_lookup_by_absolute(show_name: str, absolute: int) -> dict | None:
    show_id = _tvdb_show_id(show_name)
    if not show_id:
        return None
    se = _abs_from_index(_tvdb_episode_index(show_id), absolute)
    return {"season": se[0], "episode": se[1], "provider": "tvdb"} if se else None


def _tvdb_validate(show_name: str, season: int, episode: int) -> dict | None:
    show_id = _tvdb_show_id(show_name)
    if not show_id:
        return None
    idx = _tvdb_episode_index(show_id)
    if not idx["exists"]:
        return None
    if (season, episode) in idx["exists"]:
        return {"season": season, "episode": episode, "corrected": False,
                "exists": True, "provider": "tvdb"}
    # S##E## isn't real — the number may be an absolute position; resolve it.
    se = _abs_from_index(idx, episode)
    if se and se in idx["exists"]:
        return {"season": se[0], "episode": se[1], "corrected": True,
                "exists": True, "provider": "tvdb"}
    return {"season": season, "episode": episode, "corrected": False,
            "exists": False, "provider": "tvdb"}
