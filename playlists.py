#!/usr/bin/env python3
"""
playlists.py — Themed Plex playlists: scan libraries for a theme, then
create/update the playlists the owner approved (logged + undoable).

Read-only until ``apply_stream``. Every Plex call goes through plex_client;
TMDB tag lookups go through metadata. Generators yield NDJSON-ready dicts,
the same protocol as /api/music/scan and /api/apply.
"""

from __future__ import annotations

import json
import os
import threading
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime

import matching
import metadata
import plex_client
import themes
from plex_client import PlexError

UNDO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "undo_logs")
_PROGRESS_EVERY = 200
_undo_lock = threading.Lock()  # two quick Undo clicks must not race on one log


def default_name(theme: str, kind: str, library_titles: list[str]) -> str:
    return f"{theme} – {kind} ({', '.join(library_titles)})"


def _tmdb_sets(theme: themes.Theme) -> tuple[str, set[int], set[int], list[str]]:
    """(status, movie ids, tv ids, unresolved tag names) for the theme's TMDB tags."""
    if not os.environ.get("TMDB_API_KEY"):
        return "no key", set(), set(), []
    if not theme.tmdb_keywords:
        return "ok", set(), set(), []
    kids, unresolved, available = metadata.tmdb_keyword_ids(theme.tmdb_keywords)
    status = "ok" if available else "unavailable"
    if not kids:
        return status, set(), set(), unresolved
    movie_ids = metadata.tmdb_ids_with_keywords(kids, "movie")
    tv_ids = metadata.tmdb_ids_with_keywords(kids, "tv")
    if movie_ids is None or tv_ids is None:
        status = "unavailable"
    return status, movie_ids or set(), tv_ids or set(), unresolved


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

        # TMDB tag lookups can take a while for broad tags; say so before they start.
        yield {"status": "Looking up TMDB tags…" if os.environ.get("TMDB_API_KEY")
               else "Starting…"}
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
                 + sum(plex_client.count(lib["key"], "show") for lib in show_libs)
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
            shows: dict[str, dict] = {}
            for s in plex_client.iter_items(lib["key"], "show"):
                shows[s["key"]] = with_tmdb_id(s, "tv")
                if tick():
                    yield {"i": seen, "total": total}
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
    except Exception as e:  # noqa: BLE001 — never end the stream without saying why
        yield {"error": plex_client.scrub(str(e)) or type(e).__name__}
        return

    yield {"done": True, "movies": movie_group, "tv": tv_group, "summary": {
        "theme": theme.name, "scanned": seen, "matches": len(movies) + len(episodes),
        "tmdb": tmdb, "unresolved_tags": unresolved, "no_tmdb_id": no_tmdb_id,
    }}


# ---------------------------------------------------------------------------
# Apply (create / update) + undo
# ---------------------------------------------------------------------------

def _log_paths(suffix: str = ".json") -> list[str]:
    if not os.path.isdir(UNDO_DIR):
        return []
    return sorted((os.path.join(UNDO_DIR, f) for f in os.listdir(UNDO_DIR)
                   if f.startswith("playlist-") and f.endswith(suffix)), reverse=True)


def _write_log(entries: list[dict]) -> str | None:
    if not entries:
        return None
    os.makedirs(UNDO_DIR, exist_ok=True)
    n = 1 + len([f for f in os.listdir(UNDO_DIR) if f.startswith("playlist-")])
    name = f"playlist-{n:04d}.json"
    with open(os.path.join(UNDO_DIR, name), "w", encoding="utf-8") as fh:
        json.dump(entries, fh, indent=2, ensure_ascii=False)
    return name


def apply_stream(requests: list[dict]) -> Iterator[dict]:
    """Add each request's keys to its playlist (creating it if needed), skipping
    anything already there. One call = one ``playlist-NNNN.json`` undo batch."""
    entries: list[dict] = []
    summary: list[dict] = []
    total = len(requests)
    try:
        for i, req in enumerate(requests, 1):
            name = (req.get("name") or "").strip()
            titles = req.get("titles") or {}
            _, members = plex_client.playlist_state(name)
            keys: list[str] = []
            for k in req.get("keys") or []:
                k = str(k)
                if k not in members and k not in keys:
                    keys.append(k)
            added, created = 0, False
            if name and keys:
                pid, created = plex_client.add_to_playlist(name, keys)
                ts = datetime.now(UTC).isoformat()
                for k in keys:
                    entries.append({"playlist": name, "playlist_key": pid, "created": created,
                                    "key": k, "title": titles.get(k, ""), "ts": ts})
                added = len(keys)
            summary.append({"name": name, "added": added, "created": created})
            yield {"i": i, "total": total, "name": name}
    except Exception as e:  # noqa: BLE001 — PlexError or anything else mid-apply
        # Whatever already landed stays undoable.
        msg = str(e) if isinstance(e, PlexError) else plex_client.scrub(str(e))
        yield {"error": msg or type(e).__name__, "log": _write_log(entries)}
        return
    yield {"done": True, "added": len(entries), "playlists": summary,
           "log": _write_log(entries)}


def undo_last() -> dict | None:
    """Reverse the newest active playlist batch: remove exactly what it added,
    and delete a playlist only if this batch created it and it's now empty."""
    with _undo_lock:
        return _undo_newest()


def _undo_newest() -> dict | None:
    logs = _log_paths()
    if not logs:
        return None
    path = logs[0]
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    by_playlist: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_playlist[e["playlist_key"]].append(e)
    deleted: list[str] = []
    for pid, items in by_playlist.items():
        plex_client.remove_from_playlist(pid, [e["key"] for e in items])
        if any(e.get("created") for e in items) and plex_client.delete_playlist_if_empty(pid):
            deleted.append(items[0]["playlist"])
    os.rename(path, path + ".undone")
    return {"removed": len(entries), "deleted_playlists": deleted,
            "log": os.path.basename(path)}
