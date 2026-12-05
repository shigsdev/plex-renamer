#!/usr/bin/env python3
"""
playlists.py — Themed Plex playlists: scan libraries for a theme, then
create/update the playlists the owner approved (logged + undoable).

Read-only until ``apply_stream``, which also mirrors each playlist to the
backup Plex server when one is set up. Every Plex call goes through plex_client;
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


def _dump_atomic(path: str, entries: list[dict]) -> None:
    """Write via a temp file + os.replace, so a crash never leaves half a log."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _write_log(entries: list[dict], name: str | None = None) -> str | None:
    """Write ``entries`` to a new ``playlist-NNNN.json`` (or rewrite ``name``)."""
    if not entries:
        return name
    os.makedirs(UNDO_DIR, exist_ok=True)
    if name is None:
        n = 1 + len([f for f in os.listdir(UNDO_DIR)
                     if f.startswith("playlist-") and not f.endswith(".tmp")])
        name = f"playlist-{n:04d}.json"
    _dump_atomic(os.path.join(UNDO_DIR, name), entries)
    return name


def match_backup(ident: dict, index: dict) -> str | None:
    """The backup server's key for a primary item, or None. Matches on a shared
    TMDB/IMDb/TVDB ID, else on exact title (any case) + year; never guesses."""
    if ident["type"] == "movie":
        return _find(ident["guids"], ident["title"], ident["year"],
                     index["movie_guid"], index["movie_title"])
    show = _backup_show(ident, index)
    if show is None or ident["season"] is None or ident["episode"] is None:
        return None
    return index["episode"].get((show, ident["season"], ident["episode"]))


def _find(guids, title, year, by_guid, by_title) -> str | None:
    for g in guids:
        if g in by_guid:
            return by_guid[g]
    if not title or year is None:  # title alone is a guess
        return None
    return by_title.get((title.casefold(), year))


def _backup_show(ident: dict, index: dict) -> str | None:
    """The backup's key for an episode's show, or None."""
    return _find(ident["show_guids"], ident["show_title"], ident["show_year"],
                 index["show_guid"], index["show_title"])


def _mirror_to_backup(requests: list[dict], entries: list[dict], save) -> dict:
    """Make each requested playlist on the backup hold what the primary's holds:
    everything in it, not just this click's additions, so a backup that was down
    or set up later catches up. Appends undo entries (``server: "backup"``) to
    ``entries`` and calls ``save()`` after each add. A failure returns what landed
    so far plus ``error``; the primary is never affected."""
    out: dict = {"added": 0, "playlists": [], "missing": []}
    try:
        wanted = []
        seen: set[str] = set()
        for req in requests:
            name = (req.get("name") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            keys = plex_client.playlist_items(name)
            if keys:
                wanted.append((name, req.get("titles") or {}, keys))
        if not wanted:
            return out
        ident = plex_client.identities([k for _, _, keys in wanted for k in keys])
        kinds = {i["type"] for i in ident.values()}
        index = plex_client.backup_index(movies="movie" in kinds, shows="episode" in kinds)
        shows = {s for i in ident.values() if i["type"] == "episode"
                 if (s := _backup_show(i, index)) is not None}
        if shows:  # episodes of just these shows, not the whole library
            index = {**index, "episode": plex_client.backup_episodes(sorted(shows))}
        for name, titles, keys in wanted:
            _, members = plex_client.playlist_state(name, server="backup")
            mapped: dict[str, str] = {}  # backup key -> primary key
            for k in keys:
                bk = match_backup(ident[k], index) if k in ident else None
                if bk is None:
                    out["missing"].append(titles.get(k) or ident.get(k, {}).get("title") or k)
                elif bk not in members and bk not in mapped:
                    mapped[bk] = k
            created = False
            if mapped:
                pid, created = plex_client.add_to_playlist(name, list(mapped), server="backup")
                ts = datetime.now(UTC).isoformat()
                for bk, k in mapped.items():
                    entries.append({"server": "backup", "playlist": name, "playlist_key": pid,
                                    "created": created, "key": bk,
                                    "title": titles.get(k) or ident[k].get("title", ""),
                                    "ts": ts})
                save()
            out["playlists"].append({"name": name, "added": len(mapped), "created": created})
            out["added"] += len(mapped)
    except Exception as e:  # noqa: BLE001 — the backup must never sink the primary
        msg = str(e) if isinstance(e, PlexError) else plex_client.scrub(str(e))
        return {"error": msg or type(e).__name__, **out}
    return out


def apply_stream(requests: list[dict]) -> Iterator[dict]:
    """Add each request's keys to its playlist (creating it if needed), skipping
    anything already there, then mirror to the backup server if one is set up.
    One call = one ``playlist-NNNN.json`` undo batch covering both servers."""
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
    added = len(entries)
    log = _write_log(entries)  # the primary's changes are undoable before the backup starts
    backup = None
    if plex_client.backup_configured():
        yield {"status": "Copying to the backup Plex server…"}

        def save():
            nonlocal log
            log = _write_log(entries, log)

        backup = _mirror_to_backup(requests, entries, save)
    yield {"done": True, "added": added, "playlists": summary, "backup": backup, "log": log}


def undo_last() -> dict | None:
    """Reverse the newest active playlist batch on both servers: remove exactly
    what it added, and delete a playlist only if this batch created it and it's
    now empty. If the backup can't be reached, the primary is still undone and
    the backup's entries stay in the log for the next Undo."""
    with _undo_lock:
        return _undo_newest()


def _undo_newest() -> dict | None:
    logs = _log_paths()
    if not logs:
        return None
    path = logs[0]
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    todo = [e for e in entries if not e.get("undone")]  # a retry skips what's done
    # Logs from before the backup existed have no "server": they're primary.
    primary = [e for e in todo if e.get("server", "primary") == "primary"]
    backup = [e for e in todo if e.get("server") == "backup"]
    deleted: list[str] = []
    _undo_entries(primary, "primary", deleted)  # a primary failure propagates, as before
    for e in primary:
        e["undone"] = True
    out: dict = {"removed": len(primary), "deleted_playlists": deleted,
                 "log": os.path.basename(path)}
    if backup and not plex_client.backup_configured():
        # PLEX_BACKUP_URL was removed: the backup is gone, so its part is set
        # aside rather than blocking every older Undo.
        out["backup_skipped"] = len(backup)
    elif backup:
        try:
            _undo_entries(backup, "backup", deleted, suffix=" (backup)")
        except Exception as e:  # noqa: BLE001 — keep the backup's part for a retry
            _dump_atomic(path, entries)
            msg = str(e) if isinstance(e, PlexError) else plex_client.scrub(str(e))
            return {**out, "backup_error": msg or type(e).__name__, "pending": len(backup)}
        for e in backup:
            e["undone"] = True
        out["removed"] += len(backup)
    if any(e.get("undone") for e in entries) and len(todo) != len(entries):
        _dump_atomic(path, entries)  # a retried batch: keep the marks in the record
    os.rename(path, path + ".undone")
    return out


def _undo_entries(entries: list[dict], server: str, deleted: list[str],
                  suffix: str = "") -> None:
    by_playlist: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_playlist[e["playlist_key"]].append(e)
    for pid, items in by_playlist.items():
        plex_client.remove_from_playlist(pid, [e["key"] for e in items], server=server)
        if any(e.get("created") for e in items) and plex_client.delete_playlist_if_empty(
                pid, server=server):
            deleted.append(items[0]["playlist"] + suffix)
