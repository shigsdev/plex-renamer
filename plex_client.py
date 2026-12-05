#!/usr/bin/env python3
"""
plex_client.py — The only module that talks to the Plex server.

A thin wrapper over PlexAPI that returns plain dicts, so the rest of the app
(and its tests) never touch PlexAPI objects. Every failure surfaces as
``PlexError`` with the token scrubbed from the message.

Config (from .env): ``PLEX_URL`` (e.g. http://127.0.0.1:32400) and ``PLEX_TOKEN``.
Optional backup server: ``PLEX_BACKUP_URL`` and ``PLEX_BACKUP_TOKEN`` (defaults to
``PLEX_TOKEN``, which works when both servers are on the same Plex account).
Functions that write take ``server="primary"|"backup"``. Neither token is ever
logged, returned, or sent to the browser.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Iterator

import plexapi.base
from plexapi.exceptions import NotFound

_cached_servers: dict = {}  # "primary"/"backup" -> PlexServer
_FETCH_CHUNK = 200
_ADD_CHUNK = 200  # rating keys per Plex request (they all go in one URL)

# PlexAPI silently re-fetches a listed item from the server whenever one of its
# attributes is None/[] (common for guids/genres on older-agent libraries). That
# is one HTTP request per item on a big library; we only need what the listing
# returned, so switch it off for the fields read here.
plexapi.base.USER_DONT_RELOAD_FOR_KEYS.update(
    {"guids", "guid", "genres", "summary", "year", "title", "index", "parentIndex",
     "grandparentRatingKey"})

# Older Plex agents only expose a single item.guid like
# "com.plexapp.agents.imdb://tt0111161?lang=en".
_LEGACY_AGENTS = {"imdb": "imdb", "thetvdb": "tvdb", "themoviedb": "tmdb"}


class PlexError(Exception):
    """Any Plex failure, with a short message that never contains the token."""


def configured() -> bool:
    return bool(os.environ.get("PLEX_URL") and os.environ.get("PLEX_TOKEN"))


def backup_configured() -> bool:
    return bool(os.environ.get("PLEX_BACKUP_URL")
                and (os.environ.get("PLEX_BACKUP_TOKEN") or os.environ.get("PLEX_TOKEN")))


def scrub(msg: str) -> str:
    """Remove both Plex tokens (primary and backup) from a message."""
    for var in ("PLEX_TOKEN", "PLEX_BACKUP_TOKEN"):
        token = os.environ.get(var)
        if token:
            msg = msg.replace(token, "***")
    return msg


def _wrap(fn):
    @functools.wraps(fn)
    def inner(*a, **kw):
        try:
            return fn(*a, **kw)
        except PlexError:
            raise
        except Exception as e:  # noqa: BLE001 — every Plex/requests failure becomes PlexError
            raise PlexError(scrub(str(e)) or type(e).__name__) from None
    return inner


def _server(which: str = "primary"):
    srv = _cached_servers.get(which)
    if srv is None:
        if which == "backup":
            if not backup_configured():
                raise PlexError("The backup Plex server isn't set up: "
                                "add PLEX_BACKUP_URL to .env.")
            url = os.environ["PLEX_BACKUP_URL"]
            token = os.environ.get("PLEX_BACKUP_TOKEN") or os.environ["PLEX_TOKEN"]
            timeout = 60  # a backup box can be slow to answer; it never blocks the primary
        else:
            if not configured():
                raise PlexError("Plex isn't set up: add PLEX_URL and PLEX_TOKEN to .env.")
            url, token = os.environ["PLEX_URL"], os.environ["PLEX_TOKEN"]
            timeout = 20
        from plexapi.server import PlexServer
        srv = _cached_servers[which] = PlexServer(url, token, timeout=timeout)
    return srv


def _section(library_key: str, server: str = "primary"):
    for s in _server(server).library.sections():
        if str(s.key) == str(library_key):
            return s
    raise PlexError(f"Unknown library: {library_key}")


@_wrap
def libraries(server: str = "primary") -> list[dict]:
    return [{"key": str(s.key), "title": s.title, "type": s.type}
            for s in _server(server).library.sections() if s.type in ("movie", "show")]


@_wrap
def count(library_key: str, libtype: str) -> int:
    return int(_section(library_key).totalViewSize(libtype=libtype))


def _guids(item) -> list[str]:
    guids = [g.id for g in (getattr(item, "guids", None) or [])]
    if guids:
        return guids
    legacy = getattr(item, "guid", None) or ""
    agent, sep, rest = legacy.partition("://")
    scheme = _LEGACY_AGENTS.get(agent.rsplit(".", 1)[-1]) if sep else None
    value = rest.split("?", 1)[0].split("/", 1)[0]
    return [f"{scheme}://{value}"] if scheme and value else []


def _tmdb_id(guids: list[str]) -> int | None:
    for g in guids:
        if g.startswith("tmdb://"):
            try:
                return int(g[len("tmdb://"):])
            except ValueError:
                return None
    return None


def _to_dict(item, libtype: str) -> dict:
    if libtype == "episode":
        return {"key": str(item.ratingKey), "title": item.title or "",
                "summary": item.summary or "", "season": item.parentIndex,
                "episode": item.index, "show_key": str(item.grandparentRatingKey)}
    guids = _guids(item)
    return {"key": str(item.ratingKey), "title": item.title or "", "year": item.year,
            "summary": item.summary or "", "genres": [g.tag for g in (item.genres or [])],
            "tmdb_id": _tmdb_id(guids), "guids": guids}


def iter_items(library_key: str, libtype: str, page_size: int = 500,
               server: str = "primary") -> Iterator[dict]:
    """Every movie/show/episode in a library, fetched a page at a time."""
    section = _wrap(_section)(library_key, server)
    search = _wrap(section.search)
    to_dict = _wrap(_to_dict)  # attribute reads can still hit the network
    start = 0
    while True:
        page = search(libtype=libtype, container_start=start, container_size=page_size,
                      maxresults=page_size)
        for item in page:
            yield to_dict(item, libtype)
        if len(page) < page_size:
            return
        start += page_size


def _playlist(name: str, server: str = "primary"):
    try:
        return _server(server).playlist(name)
    except NotFound:
        return None


def _fetch(keys: list[str], server: str = "primary") -> list:
    """Items for ``keys``, in the same order as ``keys`` (Plex doesn't promise it)."""
    by_key = {}
    for i in range(0, len(keys), _FETCH_CHUNK):
        chunk = keys[i:i + _FETCH_CHUNK]
        for item in _server(server).fetchItems("/library/metadata/" + ",".join(chunk)):
            by_key[str(item.ratingKey)] = item
    return [by_key[k] for k in keys if k in by_key]


def _playlist_by_key(playlist_key: str, server: str = "primary"):
    return _server(server).fetchItem(f"/playlists/{playlist_key}")


@_wrap
def playlist_state(name: str, server: str = "primary") -> tuple[str | None, set[str]]:
    pl = _playlist(name, server)
    if pl is None:
        return None, set()
    return str(pl.ratingKey), {str(i.ratingKey) for i in pl.items()}


@_wrap
def playlist_items(name: str, server: str = "primary") -> list[str]:
    """The playlist's item keys in playlist order ([] if there's no such playlist)."""
    pl = _playlist(name, server)
    return [] if pl is None else [str(i.ratingKey) for i in pl.items()]


@_wrap
def add_to_playlist(name: str, keys: list[str], server: str = "primary") -> tuple[str, bool]:
    items = _fetch(keys, server)
    chunks = [items[i:i + _ADD_CHUNK] for i in range(0, len(items), _ADD_CHUNK)]
    pl = _playlist(name, server)
    created = pl is None
    if created:
        pl = _server(server).createPlaylist(name, items=chunks.pop(0) if chunks else [])
    for chunk in chunks:
        pl.addItems(chunk)
    return str(pl.ratingKey), created


@_wrap
def remove_from_playlist(playlist_key: str, keys: list[str], server: str = "primary") -> None:
    try:
        pl = _playlist_by_key(playlist_key, server)
    except NotFound:
        return  # deleted in Plex already: nothing of ours left to remove
    wanted = {str(k) for k in keys}
    items = [i for i in pl.items() if str(i.ratingKey) in wanted]
    if items:
        pl.removeItems(items)


@_wrap
def delete_playlist_if_empty(playlist_key: str, server: str = "primary") -> bool:
    try:
        pl = _playlist_by_key(playlist_key, server)
    except NotFound:
        return False
    if pl.items():
        return False
    pl.delete()
    return True


# ---------------------------------------------------------------------------
# Matching items across servers (rating keys differ from server to server)
# ---------------------------------------------------------------------------

@_wrap
def identities(keys: list[str]) -> dict[str, dict]:
    """What identifies each primary item on another server: IDs, title, year;
    for an episode, its show's and its season/episode number. Unknown keys are
    left out."""
    items = _fetch([str(k) for k in keys])
    show_keys = list(dict.fromkeys(str(i.grandparentRatingKey) for i in items
                                   if getattr(i, "type", None) == "episode"))
    shows = {str(s.ratingKey): s for s in _fetch(show_keys)} if show_keys else {}
    out: dict[str, dict] = {}
    for i in items:
        kind = getattr(i, "type", None)
        if kind == "movie":
            out[str(i.ratingKey)] = {"type": "movie", "guids": _guids(i),
                                     "title": i.title or "", "year": i.year}
        elif kind == "episode":
            show = shows.get(str(i.grandparentRatingKey))
            if show is not None:
                out[str(i.ratingKey)] = {
                    "type": "episode", "show_guids": _guids(show),
                    "show_title": show.title or "", "show_year": show.year,
                    "season": i.parentIndex, "episode": i.index,
                    "title": f"{show.title or ''} — {i.title or ''}"}
    return out


def _title_key(title: str, year) -> tuple[str, int | None]:
    return (title or "").casefold(), year


def _put_unique(index: dict, key, value: str) -> None:
    """Map ``key`` to ``value``; two different values make it ambiguous (None)."""
    if key in index and index[key] != value:
        index[key] = None
    else:
        index.setdefault(key, value)


@_wrap
def backup_index(movies: bool, shows: bool) -> dict:
    """Look-up tables for every movie/show library on the backup server, so
    approved primary items can be found there. Reads each library once.
    ``episode`` is left empty: reading every episode is slow (tens of thousands),
    so ``backup_episodes`` fetches them for just the shows that are needed."""
    idx: dict = {"movie_guid": {}, "movie_title": {}, "show_guid": {}, "show_title": {},
                 "episode": {}}
    for lib in libraries(server="backup"):
        if lib["type"] == "movie" and movies:
            for m in iter_items(lib["key"], "movie", server="backup"):
                for g in m["guids"]:
                    idx["movie_guid"].setdefault(g, m["key"])
                _put_unique(idx["movie_title"], _title_key(m["title"], m["year"]), m["key"])
        elif lib["type"] == "show" and shows:
            for s in iter_items(lib["key"], "show", server="backup"):
                for g in s["guids"]:
                    idx["show_guid"].setdefault(g, s["key"])
                _put_unique(idx["show_title"], _title_key(s["title"], s["year"]), s["key"])
    return idx


@_wrap
def backup_episodes(show_keys: list[str]) -> dict:
    """``{(show_key, season, episode): key}`` for the given backup shows, one
    request per show. A number held by two different episodes is ambiguous (None)."""
    srv = _server("backup")
    out: dict = {}
    for sk in dict.fromkeys(str(k) for k in show_keys):
        for e in srv.fetchItems(f"/library/metadata/{sk}/allLeaves"):
            _put_unique(out, (sk, e.parentIndex, e.index), str(e.ratingKey))
    return out
