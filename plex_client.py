#!/usr/bin/env python3
"""
plex_client.py — The only module that talks to the Plex server.

A thin wrapper over PlexAPI that returns plain dicts, so the rest of the app
(and its tests) never touch PlexAPI objects. Every failure surfaces as
``PlexError`` with the token scrubbed from the message.

Config (from .env): ``PLEX_URL`` (e.g. http://127.0.0.1:32400) and ``PLEX_TOKEN``.
The token is never logged, returned, or sent to the browser.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Iterator

from plexapi.exceptions import NotFound

_cached_server = None
_FETCH_CHUNK = 200


class PlexError(Exception):
    """Any Plex failure, with a short message that never contains the token."""


def configured() -> bool:
    return bool(os.environ.get("PLEX_URL") and os.environ.get("PLEX_TOKEN"))


def _scrub(msg: str) -> str:
    token = os.environ.get("PLEX_TOKEN")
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
            raise PlexError(_scrub(str(e)) or type(e).__name__) from None
    return inner


def _server():
    global _cached_server
    if _cached_server is None:
        if not configured():
            raise PlexError("Plex isn't set up: add PLEX_URL and PLEX_TOKEN to .env.")
        from plexapi.server import PlexServer
        _cached_server = PlexServer(os.environ["PLEX_URL"], os.environ["PLEX_TOKEN"], timeout=20)
    return _cached_server


def _section(library_key: str):
    for s in _server().library.sections():
        if str(s.key) == str(library_key):
            return s
    raise PlexError(f"Unknown library: {library_key}")


@_wrap
def libraries() -> list[dict]:
    return [{"key": str(s.key), "title": s.title, "type": s.type}
            for s in _server().library.sections() if s.type in ("movie", "show")]


@_wrap
def count(library_key: str, libtype: str) -> int:
    return int(_section(library_key).totalViewSize(libtype=libtype))


def _guids(item) -> list[str]:
    return [g.id for g in (getattr(item, "guids", None) or [])]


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


def iter_items(library_key: str, libtype: str, page_size: int = 500) -> Iterator[dict]:
    """Every movie/show/episode in a library, fetched a page at a time."""
    section = _wrap(_section)(library_key)
    search = _wrap(section.search)
    start = 0
    while True:
        page = search(libtype=libtype, container_start=start, container_size=page_size,
                      maxresults=page_size)
        for item in page:
            yield _to_dict(item, libtype)
        if len(page) < page_size:
            return
        start += page_size


def _playlist(name: str):
    try:
        return _server().playlist(name)
    except NotFound:
        return None


def _fetch(keys: list[str]) -> list:
    out = []
    for i in range(0, len(keys), _FETCH_CHUNK):
        chunk = keys[i:i + _FETCH_CHUNK]
        out += _server().fetchItems("/library/metadata/" + ",".join(chunk))
    return out


@_wrap
def playlist_state(name: str) -> tuple[str | None, set[str]]:
    pl = _playlist(name)
    if pl is None:
        return None, set()
    return str(pl.ratingKey), {str(i.ratingKey) for i in pl.items()}


@_wrap
def add_to_playlist(name: str, keys: list[str]) -> tuple[str, bool]:
    items = _fetch(keys)
    pl = _playlist(name)
    if pl is None:
        pl = _server().createPlaylist(name, items=items)
        return str(pl.ratingKey), True
    if items:
        pl.addItems(items)
    return str(pl.ratingKey), False


@_wrap
def remove_from_playlist(playlist_key: str, keys: list[str]) -> None:
    pl = _server().fetchItem(int(playlist_key))
    wanted = {str(k) for k in keys}
    items = [i for i in pl.items() if str(i.ratingKey) in wanted]
    if items:
        pl.removeItems(items)


@_wrap
def delete_playlist_if_empty(playlist_key: str) -> bool:
    try:
        pl = _server().fetchItem(int(playlist_key))
    except NotFound:
        return False
    if pl.items():
        return False
    pl.delete()
    return True
