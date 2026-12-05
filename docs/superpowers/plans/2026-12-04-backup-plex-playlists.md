# Backup Plex Playlists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every playlist Create also lands on a backup Plex server, with items matched by ID, and Undo reverses both servers.

**Architecture:**
- `plex_client` learns a second server, selected with an optional `server="primary"|"backup"` argument.
- It gains two reads: one that describes approved primary items (IDs, title, year, show, season, episode), and one that indexes the backup's libraries.
- `playlists.apply_stream` mirrors to the backup after the primary.
- `undo_last` undoes the log entries for each server, and keeps the backup's entries in the log if the backup fails.
- The JS banners report the backup's result.

**Tech Stack:** Flask, PlexAPI, pytest, vanilla JS.

**Spec:** `docs/superpowers/specs/2026-12-04-backup-plex-playlists-design.md`

## Global Constraints

- Env: `PLEX_BACKUP_URL` turns the backup on. `PLEX_BACKUP_TOKEN` is optional and falls back to `PLEX_TOKEN`.
- `scrub()` removes **both** tokens. Neither token is ever logged, written to `undo_logs/`, or returned to the browser.
- The backup never blocks the primary. A backup failure is reported in the result; the primary's playlist and undo entries stand.
- No guessing. A movie matches on a shared guid, or else on exact case-insensitive title plus year. An episode needs its show matched the same way, then the same season and episode number. Anything else is "missing".
- Old undo logs (no `server` field) count as primary.
- All 5 gates are green before each commit, with a `Gates:` trailer. Tests use fakes only, with no network.

## Review Focus

1. **Backup unreachable at Create** (connection refused or timeout while building the index). Expect: the primary playlist is created and logged, and `done.backup == {"error": ...}`. Test in Task 2.
2. **Backup unreachable at Undo.** Expect: the primary is undone, the log is rewritten with only the backup entries and is *not* renamed `.undone`, and the next Undo retries just those. Test in Task 2.
3. **An error from the backup that carries the backup token in its text.** Expect: it is scrubbed. Test in Task 1.
4. **A movie with no guids and a different year on the backup.** Expect: missing, not matched by title alone. Test in Task 2.
5. **An approved item already in the primary playlist but not yet on the backup.** Expect: it is still added to the backup, so the backup catches up. Test in Task 2.

---

### Task 1: `plex_client` — second server, identities, backup index

**Files:** Modify `plex_client.py` and `tests/test_plex_client.py`.

**Interfaces (produced):**
- `backup_configured() -> bool`: True when `PLEX_BACKUP_URL` is set and a token is available (`PLEX_BACKUP_TOKEN` or `PLEX_TOKEN`).
- `_server(which: str = "primary")`: cached per server in `_cached_servers: dict[str, PlexServer]`. It replaces `_cached_server`. An unset backup raises `PlexError("The backup Plex server isn't set up: add PLEX_BACKUP_URL to .env.")`.
- `playlist_state`, `add_to_playlist`, `remove_from_playlist` and `delete_playlist_if_empty` each gain the keyword `server: str = "primary"`, and their internal helpers (`_playlist`, `_fetch`, `_playlist_by_key`) take it too.
- `identities(keys: list[str]) -> dict[str, dict]` reads from the primary.
  - Movie: `{"type": "movie", "guids": [...], "title": str, "year": int|None}`.
  - Episode: `{"type": "episode", "show_guids": [...], "show_title": str, "show_year": int|None, "season": int, "episode": int}`. The shows are fetched in one batch.
  - Keys that aren't found are left out.
- `backup_index(movies: bool, episodes: bool) -> dict` reads every movie/show section on the backup, using only the types it needs.
  - It returns `{"movie_guid": {guid: key}, "movie_title": {(title.casefold(), year): key}, "show_guid": {...}, "show_title": {...}, "episode": {(show_key, season, episode): key}}`.
  - All keys are str.

- [ ] **Step 1: Write the failing tests.**
  - `test_backup_configured`: unset → False. URL only, with `PLEX_TOKEN` set → True. URL only, with no token at all → False.
  - `test_server_selection`: monkeypatch `_cached_servers = {"primary": srvA, "backup": srvB}`. Then `add_to_playlist("P", ["11"], server="backup")` creates on srvB only.
  - `test_unconfigured_backup_is_plex_error`: matches `PLEX_BACKUP_URL`.
  - `test_scrub_removes_backup_token`: both tokens are replaced with `***`.
  - `test_identities_movie_and_episode`: guids, title and year for a movie. For an episode, its show's guids, title and year plus season and episode. Unknown keys are dropped.
  - `test_backup_index_maps_guid_title_and_episode`: built from a FakeServer with a movie section and a show section. Only the requested types are searched.
  - Update the existing `server` fixture to `lambda which="primary": srv` and `test_unconfigured_server_is_plex_error` to `_cached_servers`.
- [ ] **Step 2:** Run `pytest tests/test_plex_client.py`. Expected: the new tests fail.
- [ ] **Step 3:** Implement. Episode identities read `parentIndex`, `index` and `grandparentRatingKey`. The shows go through `_fetch` and `_guids`.
- [ ] **Step 4:** Run `pytest tests/test_plex_client.py`. Expected: pass.
- [ ] **Step 5:** All gates, then commit `feat(plex): second (backup) server, item identities, backup index`.

### Task 2: `playlists` — mirror on Create, undo for each server

**Files:** Modify `playlists.py` and `tests/test_playlists.py`.

**Interfaces:**
- Consumes everything in Task 1.
- Produces:
  - `match_backup(ident: dict, index: dict) -> str | None` (pure).
  - The `apply_stream` done event gains `"backup"`:
    - `None` when the backup isn't set up.
    - `{"added": int, "playlists": [{"name", "added", "created"}], "missing": [title, ...]}` on success.
    - `{"error": str}` on failure.
  - Backup log entries carry `"server": "backup"`; primary entries are unchanged.
  - `undo_last()` adds `"backup_error": str` and `"pending": int` when backup entries are left.

- [ ] **Step 1: Write the failing tests.**
  - First, extend the `fake` fixture:
    - `playlist_state`, `add`, `remove` and `delete_if_empty` accept `server="primary"` and keep separate state for each server.
    - Add `backup_configured`, `identities` and `backup_index` fakes.
  - Tests:
    - `test_match_backup_movie_by_guid_then_title_year`
    - `test_match_backup_no_guess_on_title_only` (Review Focus 4)
    - `test_match_backup_episode_via_show`
    - `test_apply_mirrors_to_backup_with_mapped_keys_and_logs_server`
    - `test_apply_backup_skips_items_already_there`
    - `test_apply_backup_gets_items_primary_already_had` (Review Focus 5)
    - `test_apply_reports_missing_on_backup`
    - `test_apply_backup_not_configured_is_none`: existing behaviour and log unchanged.
    - `test_apply_backup_unreachable_keeps_primary` (Review Focus 1)
    - `test_undo_reverses_both_servers`
    - `test_undo_backup_down_keeps_backup_entries_for_retry` (Review Focus 2): the second undo succeeds and renames the log.
    - `test_undo_old_log_without_server_field_is_primary`
- [ ] **Step 2:** Run `pytest tests/test_playlists.py`. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
  - After the primary loop succeeds and if `backup_configured()`:
    1. Fetch the identities of all requested keys.
    2. Build one index (movies and/or episodes, as needed).
    3. For each request, map its keys and drop those already in the backup playlist, then call `add_to_playlist(name, mapped, server="backup")`.
  - Any exception in that block sets `backup={"error": scrubbed}` and keeps the primary entries plus any backup entries already written.
  - The log stays one file per Create.
  - Undo groups by `(server, playlist_key)`, primary first.
    - A `PlexError` on the primary propagates, as today.
    - A `PlexError` on the backup rewrites the log with the backup entries not yet undone and does not rename it.
- [ ] **Step 4:** Run `pytest tests/test_playlists.py`. Expected: pass.
- [ ] **Step 5:** All gates, then commit `feat(playlists): mirror every Create to the backup Plex server`.

### Task 3: UI, docs

**Files:** Modify `static/playlists.js`, `README.md` and `CLAUDE.md` (the Plex cascade row: both servers, both tokens scrubbed).

- [ ] **Step 1:** Apply banner.
  - Success: append `Backup: added N.` plus `Not on the backup: <titles>` (first 10, then "and N more").
  - Error: append `Backup skipped: <error>.`
  - When `backup` is null: unchanged.
  - Build it with `textContent` only.
- [ ] **Step 2:** Undo banner. When `backup_error` is set, append `The backup wasn't undone yet (<error>); click Undo again to retry.`
- [ ] **Step 3:** README `.env` section: add `PLEX_BACKUP_URL` and the optional `PLEX_BACKUP_TOKEN`, and say what the backup does.
- [ ] **Step 4:** Browser check: the playlists page loads with no console errors. Run the banner code against fake final events through `javascript_tool`.
- [ ] **Step 5:** All gates, then commit `feat(playlists): show backup results; docs`.
