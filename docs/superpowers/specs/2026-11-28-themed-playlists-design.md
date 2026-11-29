# Themed Plex playlists — design

**Status:** approved by owner · **Date:** 2026-11-28

## Intent

The owner wants seasonal playlists on their Plex server (Halloween, Christmas,
Thanksgiving, and any other theme they name), built from the libraries they
choose, without hand-picking titles. There are separate Plex libraries for the
owner and for their child, all on **one Plex account** (the owner's). Today
plex-renamer only works on files on disk; this is its first feature that talks
to the Plex server itself.

## Goals

1. **Any theme.** Built-in themes ship ready to use. The owner can add a new
   theme by giving a name and some search words.
2. **Per-library runs.** Each run uses only the Plex libraries the owner ticks
   for that run, e.g. the child's movie and TV libraries but not the owner's.
3. **Movies and TV get separate playlists.** One run over movie and TV
   libraries produces up to two playlists, e.g. "Halloween – Movies" and
   "Halloween – TV".
4. **TV matches individual episodes,** so a regular show's Halloween episode
   gets in without the rest of the series.
5. **Matching uses titles, descriptions, and web sources:**
   - the item's title
   - its description (Plex "summary")
   - its Plex genres
   - TMDB keyword tags. For movies, the movie's own tags. For TV, the show's
     tags, which catches whole holiday specials and holiday series.
6. **Review before anything changes.** Same model as the renamer and dedupe
   pages: scan (read-only) → review list → explicit Create. Each match shows
   **why** it matched, e.g. `title: "pumpkin"` or `TMDB: halloween`.
7. **Re-running a theme next year updates instead of duplicating.** If a
   playlist with that name already exists, approved new matches are added to
   it. Items already in it are shown as "already in playlist".

## Non-goals (v1)

- Plex collections and smart playlists. (One account, so ordinary playlists
  are visible to everyone who watches. Collections can't hold individual
  episodes in a TV library.)
- Multiple Plex accounts, profiles, or Plex Home users.
- Music or photo libraries.
- Scheduled or automatic re-runs. The owner runs a theme when they want it.
- Calling an AI or LLM to choose words or judge matches.
- Playlist artwork or descriptions.

## Anti-goals (a failure even if it "works")

- **Removing anything the owner put in a playlist by hand.** The app never
  removes items from a playlist except to undo its own additions (see Undo).
- **Touching anything else in Plex.** No metadata edits, no library changes,
  and no changes to playlists the app didn't create or add to.
- **Leaking the Plex token.** It is never sent to the browser, logged, or
  written to `undo_logs/`.
- **Cross-library leakage.** A run must not pull from libraries the owner
  didn't tick, because the owner's and the child's libraries are deliberately
  separate.

## Constraints

- **Configuration in `.env`** (gitignored), alongside the existing TMDB/TVDB
  keys:
  - `PLEX_URL`, e.g. `http://127.0.0.1:32400`
  - `PLEX_TOKEN`
  - optional `TMDB_API_KEY`
  - The page explains what's missing, as the renamer's metadata banner does.
- **TMDB is optional.** Without a key, matching uses title, description, and
  genre only, and the page says so.
- **Large libraries.** The owner's TV library spans thousands of shows, which
  could mean tens of thousands of episodes. Fetching from Plex must page
  through results. The scan must stream progress to the browser, the way
  `/api/music/scan` and `/api/apply` already do.
- **Project conventions:**
  - Flask route plus a template plus a static JS file per page, linked from
    the nav on every page.
  - Pure matching logic in its own module, with tests.
  - All network access mocked in tests.
  - ruff plus pytest with the 80% coverage floor.
  - Work lands through a branch, a PR, and a merge (see `CLAUDE.md`).
- **Local only.** The app keeps binding to `127.0.0.1`.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | **Themes page in the app.** Built-in themes, custom themes from a name and words, TMDB tags as the web source, review then create. | Free and runs any time. Only as smart as its words and tags, so borderline titles land in the review list for the owner to untick. |
| B | **Ask Claude each time** through a small CLI. Claude picks terms, judges borderline titles, then creates the playlist. | Best judgment for odd themes, but only works inside a Claude session. |
| C | **The app calls the Claude API** to generate words and judge matches. | Smart and runs on its own, but needs a paid API key, costs per run, and adds the most moving parts. |

The owner picked **A** because it fits how the rest of the app works: review
first, nothing changes until approved, and it runs whenever they want.

## Design

### Themes

A theme has:

- `name`, e.g. "Halloween"
- `words`: matched as whole words or phrases, case-insensitive, against title,
  summary, and genres
- `tmdb_keywords`: TMDB keyword names, e.g. `halloween`, `haunted house`,
  resolved to TMDB keyword IDs through TMDB's keyword search
- optional `exclude_words`: an item matching one of these is dropped

The built-in themes are Halloween, Christmas, Thanksgiving, Hanukkah,
Valentine's Day, Easter, Fourth of July, and New Year's. They live in a
tracked `themes.json`. *(Builder writes the initial word and tag lists; the
owner tunes them later.)*

Custom themes, and edits to built-in ones, are saved to a gitignored
`themes.user.json`. A user entry with the same name overrides the built-in.
*(My call: this keeps the owner's tweaks out of the repo and safe from
upstream changes.)*

On the page, the owner can pick a theme, see and edit its words, tags, and
exclude words, add a new theme, and delete a custom theme.

### Matching and confidence

Each candidate item collects its **reasons**: every signal that hit, with the
word or tag that hit.

- **Strong:** a title match, a genre match, or a TMDB tag match. Strong items
  are ticked by default.
- **Possible:** a description-only match. These are unticked by default, since
  descriptions cause the most false hits. This applies to movies; TV has its
  own rule below.

*(My call, mirroring the renamer's confidence tiers.)*

**TV works at two levels**, because in Plex genres live on the show, not the
episode:

- **Episode level:** the episode's own title and summary.
- **Show level:** the show's title, genres, summary, and TMDB tags. A
  show-level hit makes **all** of that show's episodes candidates ("whole
  show" matches). They are grouped under the show in the review list, so the
  owner can tick or untick the whole show at once.
- **Exclude words** apply at both levels. An exclude hit on an episode drops
  that episode. An exclude hit on the show (its title, genres, or summary)
  drops every episode of that show, e.g. `Horror` for a kid-safe Halloween.
  *(My call: exclusion is the main guard for the child's libraries, so it
  must reach the whole show.)*

**Default ticks for TV** (owner's decision):

- **Ticked:** episode-level hits, meaning the theme appears in the episode's
  own title or description. That's how a regular show's holiday episode is
  usually found.
- **Unticked:** whole-show matches, so a broadly tagged series can't drop
  hundreds of episodes into a playlist unless the owner chooses to add it.

The movie rule above is unchanged: description-only matches start unticked.

### Plex access

- A thin `plex_client.py` wraps Plex. It lists libraries (movie and show types
  only), pages through a library's items, reads each item's TMDB ID from its
  Plex GUIDs, finds a playlist by name, creates a playlist, and adds items.
- Library is the **PlexAPI** Python package. *(My call: it handles Plex's
  playlist URI and machine-ID details. Everything goes through the wrapper, so
  tests mock the wrapper and never need a real server.)* If PlexAPI proves
  awkward for paging or GUIDs, calling Plex's HTTP API directly through the
  wrapper is an acceptable fallback.
- TMDB tag lookups extend the existing `metadata.py` TMDB helpers. They are
  cached per run, so a big library doesn't fan out into thousands of calls.
  Preferred route: resolve each theme tag to a keyword ID, then collect the set
  of TMDB movie and TV IDs carrying it (TMDB `discover` with
  `with_keywords`), and check library items against that set by TMDB ID.
- **Items without a TMDB ID.** Libraries on older Plex agents (TheTVDB or IMDb)
  may have no `tmdb://` GUID. Fallback: map the item's TVDB or IMDb GUID to a
  TMDB ID with TMDB `/find`. That's one call per show or movie, not per
  episode, cached on disk in a gitignored cache file so later runs are fast.
  Items with no usable ID are matched on text only, and the scan summary
  reports how many there were. *(My call.)*

### Page flow (`/playlists`)

```
Themed Playlists              ← renamer · video dupes · music · activity log
[Theme: Halloween ▾] [edit words] [+ new theme]
Libraries: [x] Movies Matteo  [x] TV Shows Matteo  [ ] Movies  [ ] TV Shows
[Find matches]                     ▓▓▓▓▓▓▓░░░ 6,120 / 9,800 items

Halloween – Movies (Movies Matteo)   [playlist name, editable]   new playlist
  [x] It's the Great Pumpkin...  (1966)  title: "pumpkin" · TMDB: halloween
  [x] Hocus Pocus                (1993)  TMDB: halloween · genre: Holiday
  [ ] Coco                       (2017)  summary: "costume"          possible
Halloween – TV (TV Shows Matteo)     exists · 12 already in playlist
  ▸ Bluey  [x] S02E37 "Bin Night"  summary: "halloween" ...
[Create / update 2 playlists]
```

- **Default playlist names** are `{Theme} – Movies ({library names})` and
  `{Theme} – TV ({library names})`. Both are editable before creating.
- **Order:** a new playlist is created with movies by release year, then
  title, and TV grouped by show in season/episode order. When an existing
  playlist is updated, new items are **appended at the end** in that same
  order. Existing items are never moved, so anything the owner arranged by
  hand stays put. *(My call.)*
- **Create / update** streams progress and ends with a done banner, as Apply
  does on the renamer page.

### Undo and logging

**One Create click is one batch and one undo,** even when it touches both the
movie and the TV playlist. That matches the rest of the app, where one apply
is one undo. The batch is written to `undo_logs/playlist-NNNN.json` as a flat
list of entries, one per added item. Each entry holds:

- the playlist name and Plex playlist ID
- whether the app created that playlist in this batch
- the item's Plex rating key and title
- a timestamp

**Undo last playlist change** removes exactly the items that batch added, from
both playlists. It deletes a playlist only if the app created it in that batch
and it now has nothing else in it. `logs.py` learns a `playlist` batch type,
so these runs show up on the activity log page. *(My call, keeping the app's
"every applied batch is reversible" rule.)*

The renamer's own undo looks for log files in `undo_logs/`. It must ignore
`playlist-*.json` so it never reads a playlist log as a rename log. The same
goes for any other code that scans that folder.

### Testing

- Pure-logic tests for matching:
  - whole-word versus substring matching, e.g. "pumpkin" must not hit
    "pumpkinhead" unless that's a listed word
  - exclude words
  - strong versus possible tiers
  - show-level tags fanning out to episodes
- Theme loading and merging, including a user override of a built-in.
- Endpoint tests with `plex_client` and TMDB mocked:
  - library listing
  - streamed scan progress
  - creating a new playlist
  - updating an existing one with no duplicates
  - undo
  - missing configuration
- No test touches a real Plex server or the network.

## Left to the builder

- The exact built-in word and tag lists.
- Module and function names beyond `plex_client.py`, `themes.json`, and
  `themes.user.json`.
- How scan results reach the Create step: kept server-side per scan, or posted
  back from the page.
- The page styling, within the existing `style.css` look.
- Plex paging size, and how progress is reported.
