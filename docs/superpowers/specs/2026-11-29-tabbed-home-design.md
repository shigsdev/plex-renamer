# Home Media Management: one tabbed front page

Status: draft for owner approval (2026-11-29)

## Intent

The app has grown into five separate tools, each on its own page: renamer,
video dupes, music dupes, themed playlists and activity log. Their link rows
have drifted out of sync. The owner wants one front page with a tab per
tool, where switching tabs does **not** reload anything. A long job (a Plex
scan, a dupe check) must keep running while they look at another tab. The
app's visible name becomes **Home Media Management**.

## Goals

- `/` is a single page with a tab bar: **Renamer · Video dupes · Music dupes ·
  Playlists · Activity log**.
- Switching tabs shows or hides the tools without reloading them. Work in
  progress, scroll position and ticked boxes survive a tab switch.
- The current tab is in the address (`/#playlists`), so refresh, bookmarks
  and the browser's back button land on the right tab.
- The Activity log is up to date whenever its tab is opened.
- The visible name is "Home Media Management" (browser tab, heading, README
  title, start.bat messages).

## Non-goals

- No change to what any tool does or how it looks inside its tab.
- No rename of the folder, the GitHub repo or Python modules (`plex-renamer`
  stays). That is a separate step the owner can take later.
- No "busy" indicators on tabs (could come later).

## Anti-goals

- Breaking a working tool to get the tabs: the tools' own code should barely
  change.
- Five pages hitting slow drives at once just because the front page opened.

## Approaches

1. **Frames (chosen).** The front page holds the tab bar and one frame per
   tool. Each frame loads that tool's existing page once, on first opening
   of its tab, and stays alive while hidden. Low risk, since the tools are
   untouched. Cost: each tool still loads as its own page behind the scenes,
   so the first opening of a tab takes a moment.
2. **Full merge into one document.** Rewrite the five scripts so their
   global names (`$`, `setStatus`, `GROUPS`…) stop clashing, and rename the
   18 duplicated element ids (`scan`, `undo`, `results`…). Same result on
   screen, but it changes about 1,500 working lines. Rejected for risk and
   size.

The owner picked frames.

## Design

- **Routes:**
  - `/` renders the new `home.html` shell.
  - The renamer page moves from `/` to `/renamer`.
  - `/dedupe`, `/music`, `/playlists` and `/logs` are unchanged and still
    work on their own.
- **Shell:**
  - A header with "Home Media Management" and the tab bar (`role="tablist"`
    buttons), then one `<iframe>` per tool.
  - Only the active tab's frame is visible. It fills the window below the
    header and scrolls inside itself.
  - A frame's `src` is set the first time its tab is shown (lazy), then
    never reset.
  - Tab ids: `renamer`, `dedupe`, `music`, `playlists`, `logs`. An unknown
    or empty hash goes to `renamer`.
  - The shell listens to `hashchange`, so back/forward switch tabs.
- **Activity log freshness:** each time the Activity log tab is shown after
  its first load, the shell reloads that frame. The log page is light and
  holds no work in progress.
- **Inside a frame:**
  - A small shared `static/embed.js`, loaded by every tool page, adds an
    `embedded` class to `<html>` when the page is inside a frame.
  - CSS hides the page's own link row (`.nav`) in that case. The tool's
    heading stays.
  - Opened directly (e.g. `/playlists`), a tool page shows a single link
    back to the home page instead of the old hand-typed link row.
- **Name:**
  - The shell `<title>` is "Home Media Management".
  - The tool pages' titles become "Home Media Management — <Tool>".
  - The renamer heading becomes "Renamer".
  - The README title and start.bat messages are updated.
- **Tests (`tests/test_app.py`):**
  - `/` contains the five tabs and the name.
  - `/renamer` renders the renamer page (it has `window.PROVIDER`).
  - Every tool page includes `embed.js`.
  - The tab switching itself is checked in the browser.

## Left to the builder

The tab bar's look, as long as it fits `style.css`'s existing dark theme.
The exact frame height calculation.
