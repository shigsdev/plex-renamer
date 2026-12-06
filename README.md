# Home Media Management

Tools for a home Plex library, on one page with a tab for each: **Renamer**,
**Video dupes**, **Music dupes**, **Playlists** and **Activity log**. Open
http://127.0.0.1:5055 and switch tabs freely: each tool loads the first time
you open its tab and keeps running in the background while you look at
another one (a scan isn't interrupted). Each tool also works on its own page
(`/renamer`, `/dedupe`, `/music`, `/playlists`, `/logs`). The repository and
code are still named `plex-renamer`.

## Renamer (`/renamer`)

The Renamer tab normalizes TV video filenames to Plex's `S##E##` convention, with an
**interactive web UI** to review every change before it happens.

Plex matches an episode to a series by finding a token like `S01E05`
(case-insensitive) in the filename. Files missing that token don't get matched.
This tool scans a directory tree, proposes a fix for every file that lacks one,
lets you approve/edit each rename (or bulk-approve a whole confidence tier), and
only renames when you say so. Every applied batch is **reversible**.

## Quick start

**Windows:** double-click `start.bat`. The first launch creates a virtual
environment in `.venv` and installs the dependencies into it. The app then
runs from a **system-tray icon** (no console window) and opens
http://127.0.0.1:5055 in your browser. Click the tray icon to open the app
again; right-click it to jump to a tab or **Quit**. If it is already running,
`start.bat` just opens the browser. Output goes to `home-media.log`.

**macOS:** double-click `start.command` in Finder. Like `start.bat`, the
first launch creates `.venv` (using Python 3.11+) and installs the
dependencies. The app then runs from a **menu-bar icon** (no Dock icon) and
opens http://127.0.0.1:5055 in your browser; you can close the Terminal
window it opens. Click the menu-bar icon to jump to a tab or **Quit**. If it
is already running, `start.command` just opens the browser. Output goes to
`home-media.log`. (If you downloaded the repo as a zip instead of cloning
it, macOS may block the first launch: right-click `start.command` → **Open**.)

**Start at login (Windows):** run this once (no admin needed). It registers a
"HomeMediaManagement" scheduled task that starts the tray icon each time you
log in:

```powershell
powershell -ExecutionPolicy Bypass -File setup-startup.ps1
```

Remove it with the same command plus `-Remove`.

**Start at login (macOS):** run this once (no admin needed). It registers a
`com.shigsdev.homemediamanagement` LaunchAgent that starts the menu-bar icon
each time you log in, and starts it right away:

```bash
bash setup-startup.sh
```

Remove it (and stop the app) with `bash setup-startup.sh --remove`. If the
server fails to start, launchd retries it after a minute; **Quit** from the
menu-bar icon stops it until the next login. It needs a logged-in desktop
session, so on an always-on Mac (e.g. a Mac mini) turn on automatic login in
System Settings → Users & Groups. The first time it opens a folder on an
external or network drive, macOS may ask whether Python can access it: allow
it.

**From another computer:** the app only listens on 127.0.0.1, so reach it
through an SSH tunnel rather than opening it to the network (it has no login
and can rename files). Turn on Remote Login on the Mac (System Settings →
General → Sharing), then on the other computer (Windows 10/11 has `ssh`
built in) run this, leave it open, and browse to http://localhost:5055:

```bash
ssh -N -L 5055:127.0.0.1:5055 you@your-mac.local
```

Folder paths you type are the Mac's (e.g. `/Volumes/TV Shows`).

**Manually** (any OS):

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (PowerShell: .venv\Scripts\Activate.ps1)
source .venv/bin/activate       # macOS/Linux
pip install -r requirements.txt
python app.py
# open http://127.0.0.1:5055
```

Type a directory (e.g. `P:\TV Shows`), click **Scan**, review, then **Apply**.

Optional — enable real episode-number lookup for daily shows (see below):

```bash
set TMDB_API_KEY=your_key_here     # Windows
export TMDB_API_KEY=your_key_here  # macOS/Linux
```

## How it decides season/episode

Parsing runs as ordered handlers (first match wins); each file gets a
**confidence** so you know how hard to scrutinize it:

| Source in filename | Example | Becomes | Confidence |
|---|---|---|---|
| already has `S##E##` | `Show S01E05` | *skipped* | — |
| episode token in the **folder** | folder `S25E07 - …` | `S25E07` | high |
| `N x NN` | `Prison Break 3x01` | `S03E01` | high |
| `S01.E01` / `S01 E02` / `S01 EP01` | `Gangland S01.E04` | `S01E04` | high |
| `Season 1 Episode 5` | `Ally.McBeal.Season1.Episode.11` | `S01E11` | high |
| `Episode N` / `EP01` (+ season folder) | `Lost S01 EP02` | `S01E02` | high |
| `Episode N` / `EP01` (no season folder) | `A.Perfect.Planet.EP01` | `S01E01` | medium |
| `Part N` | `JFK Declassified - Part 3` | `S01E03` | medium |
| bare 3–4 digit code | `heroes.406` / `murder…210` | `S04E06` | medium |
| `e01` prefix / number-only | `e01-Pilot` | `S01E01` | guess |
| **air date**, no episode # | `Dateline.2016.09.09.Title` | `Dateline NBC - 2016-09-09 - Title` (daily) | high |
| extra / featurette / gag reel | `Gag Reel`, `Season 01 Extra 01` | *left alone* | — |
| nothing recognizable | — | *left alone* | — |

**Danger-zone guards:** before reading a bare 3–4 digit episode code, the parser
strips quality/codec/source tokens (`1080p`, `x264`, `h265`, `DD5.1`, `WEB-DL`)
and 4-digit **years**, so `x264` never becomes `S02E64` and `2007` never becomes
`S20E07`. Season packs (`…S26 1080p…`) and ambiguous junk are left **undetermined**
rather than fabricating an episode number.

**Extras are never numbered** — anything matching extra/featurette/bonus/gag-reel
keywords is left alone so it can't collide with a real `S01E01`. (Exception: if
the *show's own name* contains the keyword, e.g. *The Making of the Mob*, it's
treated as a real episode.)

## Daily shows + episode lookup (TheTVDB / TMDB)

Shows like Dateline carry an air date but no episode number. By default these
are renamed to Plex's daily format — `Dateline NBC - 2016-09-09 - Title` — which
Plex matches by air date.

To match them to a real `S##E##` instead, add an API key. **Copy `.env.example`
to `.env`** and fill in one of:

- **TheTVDB** (what Plex uses; matches Plex's numbering):
  `METADATA_PROVIDER=tvdb` + `TVDB_API_KEY=...` (+ `TVDB_PIN=...` if it's a
  user-subscription key). Key: https://thetvdb.com/dashboard/account/apikey
- **TMDB** (easiest free key): `TMDB_API_KEY=...`. Key:
  https://www.themoviedb.org/settings/api

`.env` is gitignored, so your key stays local. **Restart the app** after editing it.

TMDB and TheTVDB lookups connect over **IPv4 only**. On this PC, IPv6 connections
to TMDB were reset about half the time (Themed Playlists then said "TMDB
unavailable"), while IPv4 never failed.

`.env` can also set `MUSIC_DIR=C:\path\to\your\Music` to pre-fill the folder box
on the Music Duplicates page.

The **Themed Playlists** page talks to your Plex server, so it needs two more
`.env` lines:

```
PLEX_URL=http://127.0.0.1:32400
PLEX_TOKEN=your_plex_token
```

To find your token, follow Plex's support article "Finding an authentication
token / X-Plex-Token". The token stays on your machine: it's never shown in
the page, logged, or written to `undo_logs/`.

**Backup server (optional).** If you run a second Plex server as a backup,
add its address and every playlist the app creates is made there too:

```
PLEX_BACKUP_URL=http://192.168.1.20:32400
PLEX_BACKUP_TOKEN=backup_token   # optional: only if it's on a different Plex account
```

Without `PLEX_BACKUP_TOKEN` the primary's token is used. That works when both
servers are signed in to the same Plex account.

Use `http://` with your server's name or LAN address (e.g.
`http://mynas:32400`). An `https://` URL with that name fails with
"certificate is not valid for …", because Plex's certificate is issued for a
`*.plex.direct` address, not your server's own name.

Once a key is set, lookups run **automatically after every scan** (no button to
click) and resolve two kinds of file to a real `S##E##`:

- **Daily shows** (Dateline, etc.) — matched by **air date** from the filename.
- **Absolute episode numbers** — an `episode N` / `eNNN` file with no season
  folder (e.g. a DVD rip `…vol3.episode_61…`) is mapped from its **absolute
  number** to the real season/episode (TheTVDB stores absolute numbers).

Each show's episode list is fetched once and cached, so even a big scan is fast.
A **"🔍 Re-look up episode #s"** button re-runs it manually, and there's a per-row
**🔍 ep #** button. With no key set, a banner explains how to enable it.

> Note: an absolute/DVD number may differ from the database's order, so these
> come through at MEDIUM confidence flagged "look up to confirm" — review before
> applying.

## Themed playlists (`/playlists`)

Build seasonal Plex playlists, such as Halloween, Christmas or Thanksgiving, from
the libraries you choose. The page talks to your Plex server, so it needs
`PLEX_URL` and `PLEX_TOKEN` in `.env` (see the `.env` section above).

1. **Pick a theme.** Eight themes are built in. To add your own, or change a
   built-in theme's words, use **edit words** / **+ new theme**. Your changes
   are saved to `themes.user.json`, which is gitignored.
2. **Tick the libraries to search.** Only those are read, so your child's
   libraries and yours stay separate.
3. **Find matches.** The app checks titles, descriptions, genres and, with
   `TMDB_API_KEY` set, TMDB keyword tags. Movies and TV get **separate
   playlists**, and TV is matched episode by episode. Every match shows why it
   matched.
   - **Movies:** title, genre and tag hits start ticked; description-only hits
     start unticked.
   - **TV:** episodes whose own title or description matches start ticked. Whole
     shows matched only at show level start unticked, unless TMDB tags the show
     *and* its own title or description has a theme word (a Christmas series
     like Merry Happy Whatever): then every episode starts ticked.
   - **Maybe words** (Christmas: holiday, December, noel, nativity): a hit on
     one of these alone shows the item as "possible", unticked, so "Homeless
     for the Holidays" turns up without Thanksgiving episodes being added.
   - **Matching:** accents are ignored ("Noël" matches "noel"), and search words
     of 8+ letters also match inside longer words ("Ludachristmas",
     "Christmastime"). Shorter ones must be whole words, so "santa" skips
     "Santana" and "easter" skips "Eastern".
   - **Exclude words:** a theme's exclude words drop a movie, an episode, or a
     whole show.
4. **Create / update.** If a playlist with that name already exists, new
   matches are appended at the end. Nothing already in it is removed or moved.
   **Undo last playlist change** removes exactly what the last click added, and
   deletes a playlist only if that click created it.
5. **Backup server.** With `PLEX_BACKUP_URL` set, every Create also adds the
   same items to a playlist with the same name on the backup. Plex gives each
   item a different ID on each server, so items are found by their TMDB, IMDb
   or TVDB ID, or else by exact title and year. Episodes are found by show,
   season and episode number. Anything the backup doesn't have is listed and
   never guessed. If the backup is offline, the primary still gets its
   playlist and the result says the backup was skipped.
   - **Speed:** each Create reads the backup's movie and show lists, then the
     episodes of only the shows in the playlist. On a library of about 8,000
     movies and 3,000 shows that's roughly 20 seconds, shown as "Copying to
     the backup Plex server…".
   - **Catching up:** the backup's playlist gets everything in the primary's
     playlist of that name, not just the new matches. After a "Backup skipped",
     or for playlists made before the backup was set up, run the search again
     and click **Create / update**. It works even with nothing new ticked.
   - **Undo** reverses both servers. If the backup is down at Undo time, its
     part is kept, and the next Undo click retries it. If that server is gone
     for good, remove `PLEX_BACKUP_URL` from `.env`: Undo then leaves the old
     backup alone and carries on.

## Command line (optional)

The CLI shares the same parser and rename engine as the web UI:

```bash
python rename_plex.py "P:/TV Shows"                 # preview
python rename_plex.py "P:/TV Shows" --apply         # rename (asks y/N)
python rename_plex.py "P:/TV Shows" --min high      # only high-confidence
python rename_plex.py --undo                         # revert the last batch
```

## Safety

- **Nothing is renamed until you approve it.** Scan and preview are read-only.
- **Never clobbers** — a rename whose target already exists is skipped.
- **Live progress** — Apply streams per-file progress to a bar and shows a clear
  "✓ Done. Renamed N file(s)" banner when finished.
- **Reversible** — every applied batch is written to `undo_logs/rename-NNNN.json`;
  the UI's *Undo last batch* button (or `rename_plex.py --undo`) reverses it.
- **Audit trail** — every successful rename is also appended to
  `undo_logs/_all_renames.jsonl` (append-only, never rotated), so undo can be
  reconstructed even if a per-batch log is lost. Don't bulk-delete `undo_logs/`.
- **In-place only** — files are renamed within their folder, never moved.
- Binds to `127.0.0.1` only — it's a local single-user desktop tool.

## Layout

```
scanner.py    parsing + proposal building (pure logic; tested)
metadata.py   optional TMDB air-date -> S##E## lookup
apply.py      rename + undo-log engine (tested)
app.py        Flask web UI (home page `/` = tab shell, home.js + embed.js)
tray.py       system-tray launcher (pythonw); setup-startup.ps1 / .sh = start at login
start.bat     Windows launcher; start.command = macOS launcher (menu-bar icon)
appicon.py    draws the tray icon and browser-tab icons (scripts/build_icon.py)
rename_plex.py thin CLI over the same engine
themes.py     themed-playlist themes (built-ins in themes.json + your themes.user.json)
matching.py   theme matching rules for movies / TV (pure logic; tested)
plex_client.py the only module that talks to the Plex server (PlexAPI wrapper)
playlists.py  themed-playlist scan + create/update + undo
templates/ static/   the web UI
tests/        pytest (parser danger-zones + apply/undo)
```

## Development & testing

With the `.venv` activated (see Quick start):

```bash
pip install -r requirements-dev.txt   # Flask + pytest + ruff + bandit + pip-audit
bash scripts/install_git_hooks.sh     # gitleaks secret scan before every commit
bash scripts/run_all_gates.sh         # the full local gate — run before every commit
```

`scripts/run_all_gates.sh` runs five gates and prints a "Gates:" block for the
commit message:

- **ruff** — lint
- **pytest** — full suite with an **80% coverage floor** (same as CI)
- **bandit** — security scan of the app's code
- **pip-audit** — known vulnerabilities in the dependencies
- **gitleaks** — secrets in the working tree (install once with
  `winget install Gitleaks.Gitleaks`)

Flask's auto-reloading debug mode is off by default; set `FLASK_DEBUG=1` before
`python app.py` while developing. Every change goes branch → PR → merge (see
`CLAUDE.md`).

Tests live in `tests/` and cover the parser danger-zones, the rename/undo engine
(incl. the append-only master log), the metadata provider dispatch (HTTP mocked,
no network), the Flask endpoints (incl. the streamed `/api/apply` progress
protocol), and the CLI. Every test redirects `undo_logs/` to a temp dir, so the
suite never touches real data.

**CI:** GitHub Actions (`.github/workflows/ci.yml`) runs ruff + pytest + coverage
on Python 3.11/3.12/3.13 for every push and pull request to `main`.
