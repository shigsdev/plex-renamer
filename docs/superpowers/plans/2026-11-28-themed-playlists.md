# Themed Plex Playlists Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `/playlists` page that finds movies and TV episodes matching a theme (Halloween, Christmas, custom) in owner-chosen Plex libraries and, after review, adds them to separate movie and TV playlists on the owner's Plex server — logged and undoable.

**Architecture:** Pure matching logic (`matching.py`) and theme storage (`themes.py`) have no I/O dependencies beyond JSON files. All Plex access goes through a thin wrapper (`plex_client.py`, over PlexAPI) that returns plain dicts, and TMDB tag lookups extend `metadata.py`. `playlists.py` orchestrates scan and apply as generators that the Flask routes stream as NDJSON, exactly like `/api/music/scan` and `/api/apply`.

**Tech Stack:** Python 3.11+, Flask, PlexAPI, TMDB v3 (existing `metadata._tmdb_get`), pytest + monkeypatch, vanilla JS.

**Spec:** `docs/superpowers/specs/2026-11-28-themed-playlists-design.md`

## Global Constraints

- Config from `.env`: `PLEX_URL` (e.g. `http://127.0.0.1:32400`), `PLEX_TOKEN`, optional `TMDB_API_KEY`.
- The Plex token is never sent to the browser, logged, or written to `undo_logs/`.
- Never remove items from a playlist except to undo the app's own additions. Never reorder existing items. Never edit Plex metadata or libraries.
- A run only reads libraries whose keys the owner ticked for that run.
- Default playlist names: `{Theme} – Movies ({library titles})` and `{Theme} – TV ({library titles})` (en dash, library titles joined with `, `).
- Movie tiers: title/genre/TMDB hit → strong, ticked. Summary-only → possible, unticked.
- TV tiers: episode title/summary hit → ticked. Show-level-only hit (show title, genres, summary, TMDB tag) → "show", unticked. Exclude hit on the show drops all its episodes.
- New playlist order: movies by year then title. TV by show, season, episode. Updates append in that order.
- One Create click = one `undo_logs/playlist-NNNN.json` batch = one undo.
- Built-in themes: Halloween, Christmas, Thanksgiving, Hanukkah, Valentine's Day, Easter, Fourth of July, New Year's.
- No test touches a real Plex server or the network. `ruff check .` and `pytest --cov=. --cov-fail-under=80` must pass.
- App stays bound to `127.0.0.1`. All work on one feature branch, one PR, merged after CI (see `CLAUDE.md`).

## Review Focus

1. **Plex unreachable or token rejected** (server off, wrong token, timeout mid-scan) → the stream ends with an `{"error": ...}` event the page shows, never a hung progress bar or a 500 with a traceback. → Task 6 test `test_scan_reports_plex_error`.
2. **TMDB failing or rate-limited** → tags count as "no matches", the scan finishes on text matching, and the summary says TMDB was unavailable. → Task 6 test `test_scan_survives_tmdb_failure`.
3. **Theme words with punctuation or several words** (`New Year's`, `jack-o'-lantern`, `4th of July`, `Valentine's Day`) must match as whole phrases, case-insensitively, and not inside longer words. → Task 3 test `test_find_words_phrases_and_punctuation`.
4. **Re-run with overlap** (an approved key already in the playlist, or the same key posted twice) → nothing is added twice. → Task 7 test `test_apply_skips_items_already_present`.
5. **Theme names that differ only in case** (`halloween` vs `Halloween`), and a theme with no words and no tags → the first overrides the built-in; the second is rejected with a message. → Task 2 tests `test_save_user_theme_case_insensitive_override` and `test_save_user_theme_rejects_empty`.

---

### Task 1: Renamer undo ignores non-rename logs

`apply.list_undo_logs()` currently returns every `*.json` in `undo_logs/`, so renamer Undo could read a `removed-*.json` (or, later, `playlist-*.json`) as a rename log. This is a pre-existing bug.

**Files:**
- Modify: `apply.py` (`list_undo_logs`)
- Test: `tests/test_apply.py`

**Interfaces:**
- Produces: `apply.list_undo_logs() -> list[str]` returns only `rename-*.json` and `rename-*.json.undone` paths, newest first (unchanged order).

- [ ] **Step 1: Write the failing test** `test_undo_last_ignores_other_batch_logs`: in a redirected `UNDO_DIR`, write `rename-0001.json.undone`, `removed-0001.json` and `playlist-0001.json` (each a valid JSON list with `from`/`to` keys). Assert `apply.undo_last()` returns `([], None)` and that the `removed-` and `playlist-` files are untouched.
- [ ] **Step 2: Run it.** `pytest tests/test_apply.py::test_undo_last_ignores_other_batch_logs -v` → FAIL (it undoes `removed-0001.json`).
- [ ] **Step 3: Filter on `f.startswith("rename-")`** in `list_undo_logs`, keeping `.json` and `.json.undone`.
- [ ] **Step 4: Run the full suite.** `pytest` → all pass.
- [ ] **Step 5: Commit.** `git commit -m "fix(apply): renamer undo only reads rename-* logs"`

---

### Task 2: Theme storage

**Files:**
- Create: `themes.py`, `themes.json`
- Modify: `.gitignore` (add `themes.user.json`)
- Test: `tests/test_themes.py`

**Interfaces:**
- Produces:
  - `@dataclass Theme: name: str; words: list[str]; tmdb_keywords: list[str]; exclude_words: list[str] = []; builtin: bool = False` with `to_dict() -> dict`.
  - `themes.BUILTIN_FILE`, `themes.USER_FILE`: module-level paths (tests monkeypatch them).
  - `load_themes() -> dict[str, Theme]`: keyed by name as stored, sorted by name. A user entry whose name matches a built-in case-insensitively replaces it (`builtin=False`).
  - `get_theme(name: str) -> Theme | None`: case-insensitive.
  - `save_user_theme(theme: Theme) -> None`: raises `ValueError("A theme needs at least one search word or TMDB tag.")` when both `words` and `tmdb_keywords` are empty after stripping, and `ValueError("A theme needs a name.")` for a blank name.
  - `delete_user_theme(name: str) -> bool`: removes the user entry only. A deleted override falls back to the built-in. Returns False if there was no user entry.

`themes.json` holds the eight built-in themes from Global Constraints as a JSON list of `{name, words, tmdb_keywords, exclude_words}`. Write sensible lists, e.g. Halloween words `halloween`, `pumpkin`, `trick or treat`, `jack-o'-lantern`, `haunted house`, `witch`, `costume party`; tags `halloween`. Christmas words `christmas`, `xmas`, `santa`, `santa claus`, `north pole`, `grinch`, `nutcracker`, `mistletoe`; tags `christmas`, `christmas party`, `santa claus`. Keep each list under about 15 entries.

- [ ] **Step 1: Write failing tests:**
  - `test_builtins_load`: eight themes; "Halloween" has `"pumpkin"` in words; all `builtin=True`.
  - `test_save_user_theme_adds_custom`: save "Super Bowl", then `load_themes()` contains it with `builtin=False`.
  - `test_save_user_theme_case_insensitive_override`: save "halloween" with words `["spooky"]`, then `get_theme("Halloween").words == ["spooky"]`; exactly one Halloween-like key.
  - `test_save_user_theme_rejects_empty`: words `[" "]` and no tags → `ValueError`.
  - `test_delete_override_restores_builtin`: after deleting the override, "pumpkin" is back; `delete_user_theme("nope")` is False.
  - `test_missing_user_file_is_fine`: no user file → builtins only, no error.
- [ ] **Step 2: Run them.** `pytest tests/test_themes.py -v` → FAIL (no module).
- [ ] **Step 3: Implement `themes.py` and `themes.json`.** Write `USER_FILE` as UTF-8 JSON with `indent=2`. Strip words, and drop blanks and case-insensitive duplicates on save.
- [ ] **Step 4: Run them.** `pytest tests/test_themes.py -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(playlists): theme storage with built-in and user themes"`

---

### Task 3: Matching logic (pure)

**Files:**
- Create: `matching.py`
- Test: `tests/test_matching.py`

**Interfaces:**
- Consumes: `themes.Theme`.
- Input dicts (the shape `plex_client` produces in Task 5):
  - movie: `{"key": str, "title": str, "year": int | None, "summary": str | None, "genres": list[str], "tmdb_id": int | None}`
  - show: `{"key", "title", "year", "summary", "genres", "tmdb_id"}`
  - episode: `{"key", "title", "summary", "season": int, "episode": int, "show_key": str}`
- Produces:
  - `find_words(text: str | None, words: list[str]) -> list[str]`: the listed words or phrases found, in list order. Case-insensitive and whole-phrase: a phrase may not have a letter or digit immediately before or after it. Inside a phrase, a space matches any run of whitespace, `-` or `.`, and a straight apostrophe also matches `’`.
  - `@dataclass Candidate: key: str; kind: str  # "movie"|"episode"; title: str; year: int | None; show: str | None; season: int | None; episode: int | None; reasons: list[str]; tier: str  # "strong"|"possible"|"episode"|"show"; ticked: bool; in_playlist: bool = False` with `to_dict()`.
  - `match_movie(movie: dict, theme: Theme, tmdb_ids: set[int]) -> Candidate | None`
  - `match_show(show: dict, episodes: list[dict], theme: Theme, tmdb_ids: set[int]) -> list[Candidate]`
  - `order_movies(c: list[Candidate]) -> list[Candidate]`: year (None last), then title, case-insensitive.
  - `order_episodes(c: list[Candidate]) -> list[Candidate]`: show, season, episode.
- Reason strings (exact): `title: "pumpkin"`, `summary: "witch"`, `genre: "Holiday"`, `TMDB: halloween`. Show-level ones are prefixed `show `, e.g. `show genre: "Holiday"`. TMDB reasons name the theme's first `tmdb_keywords` entry.

Rules are in Global Constraints. A genre hit means `find_words` over each genre string. An episode with both an episode-level and a show-level hit is tier "episode", ticked, with both sets of reasons.

- [ ] **Step 1: Write failing tests:**
  - `test_find_words_whole_word`: `find_words("Pumpkinhead returns", ["pumpkin"]) == []`; `find_words("The Great Pumpkin", ["pumpkin"]) == ["pumpkin"]`; `find_words(None, ["x"]) == []`.
  - `test_find_words_phrases_and_punctuation`: `"New Year’s Eve party"` matches `"new year's"`; `"A Jack-O-Lantern tale"` matches `"jack o lantern"`; `"the 4th of July"` matches `"4th of july"`; `"Valentine's  Day"` (two spaces) matches `"valentine's day"`.
  - `test_movie_title_hit_is_strong_ticked`: reasons `['title: "pumpkin"']`, tier strong, ticked.
  - `test_movie_tmdb_hit_is_strong`: `tmdb_id=5` in `{5}` → reason `TMDB: halloween`, ticked.
  - `test_movie_genre_hit_is_strong`: genres `["Holiday"]`, theme words include `"holiday"` → `genre: "Holiday"`.
  - `test_movie_summary_only_is_possible_unticked`.
  - `test_movie_exclude_drops`: summary has `"horror"`, exclude `["horror"]` → None.
  - `test_episode_summary_hit_ticked`: episode summary `"...for Halloween..."` → tier episode, ticked, `summary: "halloween"`.
  - `test_show_level_hit_fans_out_unticked`: show genres `["Holiday"]`, 3 plain episodes → 3 candidates, tier show, unticked, reason `show genre: "Holiday"`.
  - `test_show_exclude_drops_all_episodes`: show genres `["Horror"]`, exclude `["horror"]`, an episode with a title hit → `[]`.
  - `test_episode_exclude_drops_only_that_episode`.
  - `test_ordering`: movies (2001, "b"), (None, "a"), (1990, "z") → 1990, 2001, None; episodes sorted by show, then season, then episode.
- [ ] **Step 2: Run them.** `pytest tests/test_matching.py -v` → FAIL.
- [ ] **Step 3: Implement `matching.py`.** Build one compiled regex per word with `(?<![\w])` … `(?![\w])` boundaries and the separator rules above.
- [ ] **Step 4: Run them.** `pytest tests/test_matching.py -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(playlists): theme matching rules for movies and TV"`

---

### Task 4: TMDB tag helpers

**Files:**
- Modify: `metadata.py` (new section after the TMDB helpers), `.gitignore` (add `cache/`)
- Test: `tests/test_metadata.py`

**Interfaces:**
- Consumes: existing `metadata._tmdb_get(path, **params) -> dict | None` (returns None without a key or on HTTP failure).
- Produces:
  - `tmdb_keyword_ids(names: list[str]) -> tuple[list[int], list[str]]`: `/search/keyword?query=name`; takes the result whose `name` equals the query case-insensitively. Returns (ids, unresolved names). `lru_cache` per name.
  - `tmdb_ids_with_keywords(keyword_ids: list[int], media: str) -> set[int] | None`: `media` is `"movie"` or `"tv"`. Calls `/discover/{media}` with `with_keywords="|".join(ids)` (OR), paging until `total_pages` or page 500. Returns None if the first call fails, so callers can tell "TMDB down" from "no matches".
  - `tmdb_id_from_guids(guids: list[str], media: str) -> int | None`: uses `tmdb://N` directly. Otherwise calls `/find/{id}` with `external_source` `imdb_id` (from `imdb://`) or `tvdb_id` (from `tvdb://`), reading `movie_results` or `tv_results`. Results, including misses, are cached in `metadata.TMDB_FIND_CACHE` (default `cache/tmdb_find.json`), loaded once and written after each new lookup.

- [ ] **Step 1: Write failing tests** with `_tmdb_get` monkeypatched:
  - `test_keyword_ids_exact_match_only`: `"halloween"` resolves; `"spooky stuff"`, with only non-exact results, is reported as unresolved.
  - `test_ids_with_keywords_pages_and_ors`: two pages, union of ids; assert `with_keywords == "1|2"`.
  - `test_ids_with_keywords_none_when_tmdb_down`.
  - `test_tmdb_id_from_guids_direct_and_find_cached`: `tmdb://42` → 42 with no call. `imdb://tt1` → `/find` once; a second call is served from the cache file in `tmp_path`.
- [ ] **Step 2: Run them.** `pytest tests/test_metadata.py -v` → new tests FAIL.
- [ ] **Step 3: Implement the three functions.** Add the cache to the module's `_clear_caches` test fixture if it uses `lru_cache`.
- [ ] **Step 4: Run them.** `pytest tests/test_metadata.py -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(metadata): TMDB keyword tag lookups and ID mapping"`

---

### Task 5: Plex client wrapper

**Files:**
- Create: `plex_client.py`
- Modify: `requirements.txt` (add `PlexAPI>=4.15`), `README.md` (a `PLEX_URL`/`PLEX_TOKEN` paragraph next to the `.env` section, including how to find the token)
- Test: `tests/test_plex_client.py`

**Interfaces:**
- Produces (plain dicts only; no PlexAPI objects leak out):
  - `class PlexError(Exception)`: wraps any PlexAPI or requests failure with a short, token-free message.
  - `configured() -> bool`: both env vars are set.
  - `libraries() -> list[dict]`: `{"key": str, "title": str, "type": "movie"|"show"}`. Other section types are skipped.
  - `count(library_key: str, libtype: str) -> int`: `libtype` is `"movie"`, `"show"` or `"episode"`. Used for progress totals.
  - `iter_items(library_key: str, libtype: str, page_size: int = 500) -> Iterator[dict]`: pages with `container_start`/`container_size`. Movie and show dicts as in Task 3, plus `"guids": list[str]`. Episode dicts as in Task 3, with `show_key` = the episode's `grandparentRatingKey`.
  - `playlist_state(name: str) -> tuple[str | None, set[str]]`: (playlist ratingKey, member keys), or `(None, set())`.
  - `add_to_playlist(name: str, keys: list[str]) -> tuple[str, bool]`: creates the playlist from `keys` if missing, else `addItems`. Returns (playlist key, created).
  - `remove_from_playlist(playlist_key: str, keys: list[str]) -> None`
  - `delete_playlist_if_empty(playlist_key: str) -> bool`
- The server connection is a module-level `_server()` (cached `PlexServer(PLEX_URL, PLEX_TOKEN, timeout=20)`). Tests monkeypatch `_server` to a fake.
- Ask for GUIDs on search (`includeGuids=1`). If a real server returns no GUIDs, verify in Task 9 before working around it.

- [ ] **Step 1: Write failing tests** against a fake server object (simple classes with the attributes used):
  - `test_libraries_filters_types`
  - `test_iter_items_maps_movie_fields_and_pages`: 3 items, `page_size=2` → 2 calls; `tmdb_id` parsed from `tmdb://` and None without it.
  - `test_episode_dict_has_show_key`
  - `test_add_to_playlist_creates_then_adds`
  - `test_errors_are_wrapped_without_token`: the fake raises with the token in its message → `PlexError` whose `str()` doesn't contain the token.
  - `test_configured`
- [ ] **Step 2: Run them.** `pytest tests/test_plex_client.py -v` → FAIL.
- [ ] **Step 3: Implement.** `pip install -r requirements.txt` first, then implement.
- [ ] **Step 4: Run them.** `pytest tests/test_plex_client.py -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(plex): thin Plex client wrapper over PlexAPI"`

---

### Task 6: Scan orchestration

**Files:**
- Create: `playlists.py`
- Test: `tests/test_playlists.py`

**Interfaces:**
- Consumes: Task 2 `get_theme`, Task 3 `match_movie`/`match_show`/`order_*`, Task 4 `tmdb_*`, Task 5 `plex_client.*`.
- Produces:
  - `default_name(theme: str, kind: str, library_titles: list[str]) -> str`: `kind` is `"Movies"` or `"TV"`.
  - `scan_stream(theme_name: str, library_keys: list[str]) -> Iterator[dict]`. It yields:
    - progress events `{"i": int, "total": int}` (at most about every 200 items)
    - then exactly one of `{"error": str}` or `{"done": True, "movies": Group | None, "tv": Group | None, "summary": dict}`
  - `Group`: `{"name": str, "exists": bool, "already": int, "items": [Candidate.to_dict()]}`. Items already in the playlist have `in_playlist=True, ticked=False`.
  - `summary`: `{"theme", "scanned": int, "matches": int, "tmdb": "ok"|"no key"|"unavailable", "unresolved_tags": list[str], "no_tmdb_id": int}`.
- Library keys not in `plex_client.libraries()` produce `{"error": "Unknown library: …"}` before any items are read. A group is None when no ticked library of that type was chosen.
- TV: for each show library, collect all shows, then all episodes, grouping episodes by `show_key`, then call `match_show` per show. One episode pass per library, not one per show.

- [ ] **Step 1: Write failing tests** with `plex_client`, `themes` and the `metadata` tag functions monkeypatched:
  - `test_default_name`: `default_name("Halloween", "Movies", ["Movies Matteo"]) == "Halloween – Movies (Movies Matteo)"`.
  - `test_scan_only_reads_chosen_libraries`: two movie libraries, one chosen; assert `iter_items` was called only with that key.
  - `test_scan_rejects_unknown_library`.
  - `test_scan_groups_movies_and_tv_separately`: both groups present, with the default names.
  - `test_scan_marks_existing_playlist_items`: `playlist_state` returns a key that also matches → `in_playlist`, unticked, `already == 1`, `exists` True.
  - `test_scan_reports_plex_error`: `iter_items` raises `PlexError("Plex unreachable")` → last event `{"error": "Plex unreachable"}`.
  - `test_scan_survives_tmdb_failure`: `tmdb_ids_with_keywords` returns None → done, `summary["tmdb"] == "unavailable"`, title matches still present.
  - `test_scan_no_tmdb_key`: no key → `summary["tmdb"] == "no key"`, and no `tmdb_*` calls.
- [ ] **Step 2: Run them.** `pytest tests/test_playlists.py -v` → FAIL.
- [ ] **Step 3: Implement `default_name` and `scan_stream`.** Resolve the TMDB tags once per scan, then the movie and TV ID sets once each. Fill missing `tmdb_id`s with `tmdb_id_from_guids` only when TMDB is "ok", and count `no_tmdb_id`.
- [ ] **Step 4: Run them.** `pytest tests/test_playlists.py -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(playlists): scan libraries for theme matches"`

---

### Task 7: Apply, undo, and the activity log

**Files:**
- Modify: `playlists.py`, `logs.py`
- Test: `tests/test_playlists.py`, `tests/test_logs.py`

**Interfaces:**
- Produces:
  - `playlists.UNDO_DIR` (same default as `apply.UNDO_DIR`; tests redirect it).
  - `apply_stream(requests: list[dict]) -> Iterator[dict]`: each request is `{"name": str, "keys": list[str]}`. It yields:
    - `{"i", "total", "name"}` per playlist
    - then `{"done": True, "added": int, "playlists": [{"name", "added", "created"}], "log": str | None}`, or `{"error": str}`
    - Before adding, it drops keys already in the playlist (`playlist_state`) and duplicate keys. It keeps the request's key order, which the page sends in the scan's display order, so updates append in the spec's order.
    - It writes one `playlist-NNNN.json` per call when anything was added. Each entry is `{"playlist": name, "playlist_key", "created": bool, "key", "title", "ts"}`; titles come from the request's optional `"titles": {key: title}`.
  - `undo_last() -> dict | None`: newest active `playlist-*.json`. Removes its keys per playlist, then `delete_playlist_if_empty` for playlists with `created=True`, then renames the log to `.json.undone`. Returns `{"removed": int, "deleted_playlists": [names], "log": fname}`, or None if nothing to undo.
  - `logs._classify`: `playlist-` → kind `"playlist"`, `.json.undone` → status `"undone"`. In `read_logs`, playlist entries map to `{"from": title, "to": playlist, "size": None}`.

- [ ] **Step 1: Write failing tests:**
  - `test_apply_creates_and_logs`: two requests → one log file containing both playlists' entries; done event counts are right.
  - `test_apply_skips_items_already_present`: existing playlist has `k1`; request `["k1", "k2", "k2"]` → `add_to_playlist` called with `["k2"]`, `added == 1`.
  - `test_apply_nothing_new_writes_no_log`.
  - `test_undo_removes_added_and_deletes_created_empty_playlist`: a created playlist that's now empty is deleted. A pre-existing one only has its items removed and is never deleted.
  - `test_undo_last_none_when_nothing`.
  - `test_logs_lists_playlist_batches` (in `tests/test_logs.py`): type `playlist`, `count`, and status after undo is `undone`.
- [ ] **Step 2: Run them.** `pytest tests/test_playlists.py tests/test_logs.py -v` → new tests FAIL.
- [ ] **Step 3: Implement.** The log number is `1 + count of playlist-*.json*` files, as in `apply._write_undo`.
- [ ] **Step 4: Run the full suite.** `pytest` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(playlists): create/update playlists with logged undo"`

---

### Task 8: Flask routes and the Themed Playlists page

**Files:**
- Modify: `app.py`, `templates/index.html`, `templates/dedupe.html`, `templates/music.html`, `templates/logs.html` (add a `playlists` nav link), `README.md` (feature section and layout lines)
- Create: `templates/playlists.html`, `static/playlists.js`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 2 themes API, Task 5 `plex_client.configured`/`libraries`, Task 6 `scan_stream`, Task 7 `apply_stream`/`undo_last`.
- Routes:
  - `GET /playlists`: renders with `plex_configured: bool` and `tmdb_configured: bool` (never the token or URL).
  - `GET /api/playlists/libraries` → `{"libraries": [...]}`, or `{"error"}` with 503 on `PlexError` or when not configured.
  - `GET /api/playlists/themes` → `{"themes": [Theme.to_dict()]}`.
  - `POST /api/playlists/themes` takes the Theme fields → 200 `{"ok": true}`, or 400 `{"error"}` on `ValueError`.
  - `DELETE /api/playlists/themes/<name>` → `{"deleted": bool}`.
  - `POST /api/playlists/scan` takes `{"theme", "libraries": [keys]}` and streams NDJSON from `scan_stream`. 400 if the theme is unknown or no libraries are given.
  - `POST /api/playlists/apply` takes `{"playlists": [{"name", "keys", "titles"}]}` and streams NDJSON from `apply_stream`.
  - `POST /api/playlists/undo` → the `undo_last()` dict, or 400 `{"error": "Nothing to undo."}`.
- Page, per the spec mockup:
  - theme picker, an edit panel (words, TMDB tags, exclude words, one per line), and "+ new theme"
  - library checkboxes labelled by type
  - "Find matches" with a progress bar
  - one section per group: an editable name, an "exists · N already in playlist" badge, and rows with a checkbox, title, year or SxxExx, reasons and a tier label. TV rows are grouped under a show header with a tick/untick-all box.
  - "Create / update" with a done banner
  - "Undo last playlist change"
  - banners when Plex isn't configured or TMDB is "no key" or "unavailable"
  - Reuse `style.css` classes from the music and dedupe pages. Follow `static/music.js` for reading NDJSON streams.

- [ ] **Step 1: Write failing tests** (modules monkeypatched):
  - `test_playlists_page_renders_without_secrets`: set `PLEX_TOKEN=sekrit` and check `"sekrit"` is not in the HTML.
  - `test_playlists_libraries_503_when_unconfigured`.
  - `test_playlists_theme_save_and_reject`.
  - `test_playlists_scan_streams`: the last NDJSON line has `"done"`.
  - `test_playlists_scan_400_unknown_theme`.
  - `test_playlists_apply_streams_and_undo`.
- [ ] **Step 2: Run them.** `pytest tests/test_app.py -v` → new tests FAIL.
- [ ] **Step 3: Implement the routes, template and JS, plus the nav links and README.**
- [ ] **Step 4: Run the gate.** `ruff check .` and `pytest --cov=. --cov-report=term-missing --cov-fail-under=80` → all pass, coverage ≥ 80%.
- [ ] **Step 5: Commit.** `git commit -m "feat(playlists): Themed Playlists page and API"`

---

### Task 9: Real-server check, then PR

Needs the owner to have put `PLEX_URL` and `PLEX_TOKEN` in `.env`. Claude never types the token.

- [ ] **Step 1: Read-only check.** Start the app and open `/playlists`. Libraries should list. Scan Halloween on one movie library. Matches should look sane, with reasons shown. Check `summary.no_tmdb_id`: if it's nearly every item, GUIDs aren't coming through, so fix that in `plex_client` (Task 5 note) before going on.
- [ ] **Step 2: Write check, with the owner's OK.** Create a small test playlist (2–3 ticked items) and confirm it appears in Plex. Then use Undo, and confirm the playlist is gone and the activity log shows the batch as undone.
- [ ] **Step 3: Open the PR.** Push the branch and open the PR (ready, not draft) with test results and what was checked on the real server. Merge after CI is green, then sync `main` and delete the branch.
