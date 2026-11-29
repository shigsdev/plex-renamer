#!/usr/bin/env python3
"""
playlists.py — Themed Plex playlists: scan libraries for a theme, then
create/update the playlists the owner approved (logged + undoable).

Read-only until ``apply_stream``. Every Plex call goes through plex_client;
TMDB tag lookups go through metadata. Generators yield NDJSON-ready dicts,
the same protocol as /api/music/scan and /api/apply.
"""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterator

import matching
import metadata
import plex_client
import themes
from plex_client import PlexError

UNDO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "undo_logs")
_PROGRESS_EVERY = 200


def default_name(theme: str, kind: str, library_titles: list[str]) -> str:
    return f"{theme} – {kind} ({', '.join(library_titles)})"


def _tmdb_sets(theme: themes.Theme) -> tuple[str, set[int], set[int], list[str]]:
    """(status, movie ids, tv ids, unresolved tag names) for the theme's TMDB tags."""
    if not os.environ.get("TMDB_API_KEY"):
        return "no key", set(), set(), []
    if not theme.tmdb_keywords:
        return "ok", set(), set(), []
    kids, unresolved = metadata.tmdb_keyword_ids(theme.tmdb_keywords)
    if not kids:
        return "ok", set(), set(), unresolved
    movie_ids = metadata.tmdb_ids_with_keywords(kids, "movie")
    tv_ids = metadata.tmdb_ids_with_keywords(kids, "tv")
    if movie_ids is None or tv_ids is None:
        return "unavailable", movie_ids or set(), tv_ids or set(), unresolved
    return "ok", movie_ids, tv_ids, unresolved


def _group(name: str, cands: list[matching.Candidate]) -> dict:
    pid, members = plex_client.playlist_state(name)
    already = 0
    for c in cands:
        if c.key in members:
            c.in_playlist, c.ticked = True, False
            already += 1
    return {"name": name, "exists": pid is not None, "already": already,
            "items": [c.to_dict() for c in cands]}


def scan_stream(theme_name: str, library_keys: list[str]) -> Iterator[dict]:
    theme = themes.get_theme(theme_name)
    if theme is None:
        yield {"error": f"Unknown theme: {theme_name}"}
        return
    try:
        known = {lib["key"]: lib for lib in plex_client.libraries()}
        chosen = []
        for key in library_keys:
            if str(key) not in known:
                yield {"error": f"Unknown library: {key}"}
                return
            chosen.append(known[str(key)])
        movie_libs = [lib for lib in chosen if lib["type"] == "movie"]
        show_libs = [lib for lib in chosen if lib["type"] == "show"]

        tmdb, movie_ids, tv_ids, unresolved = _tmdb_sets(theme)
        fill_ids = tmdb == "ok" and bool(movie_ids or tv_ids)
        no_tmdb_id = 0

        def with_tmdb_id(item: dict, media: str) -> dict:
            nonlocal no_tmdb_id
            if item.get("tmdb_id") is None and fill_ids:
                item["tmdb_id"] = metadata.tmdb_id_from_guids(item.get("guids") or [], media)
            if item.get("tmdb_id") is None and tmdb == "ok":
                no_tmdb_id += 1
            return item

        total = (sum(plex_client.count(lib["key"], "movie") for lib in movie_libs)
                 + sum(plex_client.count(lib["key"], "episode") for lib in show_libs))
        seen = 0

        def tick():
            nonlocal seen
            seen += 1
            return seen % _PROGRESS_EVERY == 0

        movies: list[matching.Candidate] = []
        for lib in movie_libs:
            for m in plex_client.iter_items(lib["key"], "movie"):
                c = matching.match_movie(with_tmdb_id(m, "movie"), theme, movie_ids)
                if c:
                    movies.append(c)
                if tick():
                    yield {"i": seen, "total": total}

        episodes: list[matching.Candidate] = []
        for lib in show_libs:
            shows = {s["key"]: with_tmdb_id(s, "tv")
                     for s in plex_client.iter_items(lib["key"], "show")}
            by_show: dict[str, list[dict]] = defaultdict(list)
            for e in plex_client.iter_items(lib["key"], "episode"):
                by_show[e["show_key"]].append(e)
                if tick():
                    yield {"i": seen, "total": total}
            for show_key, eps in by_show.items():
                show = shows.get(show_key)
                if show:
                    episodes += matching.match_show(show, eps, theme, tv_ids)
        yield {"i": seen, "total": total}

        movie_group = tv_group = None
        if movie_libs:
            movie_group = _group(default_name(theme.name, "Movies",
                                              [lib["title"] for lib in movie_libs]),
                                 matching.order_movies(movies))
        if show_libs:
            tv_group = _group(default_name(theme.name, "TV", [lib["title"] for lib in show_libs]),
                              matching.order_episodes(episodes))
    except PlexError as e:
        yield {"error": str(e)}
        return

    yield {"done": True, "movies": movie_group, "tv": tv_group, "summary": {
        "theme": theme.name, "scanned": seen, "matches": len(movies) + len(episodes),
        "tmdb": tmdb, "unresolved_tags": unresolved, "no_tmdb_id": no_tmdb_id,
    }}
