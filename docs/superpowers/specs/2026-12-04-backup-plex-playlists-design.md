# Playlists on a backup Plex server too

Status: approved by owner (2026-12-04)

## Intent

The owner runs a primary Plex server and a backup. Every themed playlist the
app creates should also exist on the backup, so the backup holds the same
playlists if it's ever needed.

## Goals

- **Always both.** Each Create adds to the primary exactly as today. It then
  adds the same approved items to a playlist with the same name on the backup.
  There is no per-playlist choice.
- **Setup:**
  - `PLEX_BACKUP_URL` in `.env` turns the backup on.
  - `PLEX_BACKUP_TOKEN` is optional. Without it, `PLEX_TOKEN` is used, which
    works when both servers are on the owner's Plex account.
  - Both tokens get the same protection: scrubbed from every error, never
    logged, never sent to the browser.
- **Scan is unchanged.** It runs on the primary only, and the owner approves
  that list.
- **Finding items on the backup.** Plex item IDs (rating keys) differ between
  servers, so each approved item is looked up on the backup:
  - Movie: any shared TMDB, IMDb or TVDB ID. If none matches, the same title
    (case-insensitive) and year.
  - Episode: find its show the same way, then the same season and episode
    number.
  - Searches all of the backup's movie and TV libraries. Library names and
    keys can differ between servers.
  - Each needed backup library is read once per Create, not once per item.
- **Skips:** anything already in the backup's playlist is skipped.
- **Results:** the backup gets its own line. It shows how many items were
  added and lists the titles the backup doesn't have.
- **Backup not set up or unreachable:** the primary still gets its playlist,
  and the results say the backup was skipped and why.
- **Undo:**
  - One click reverses both servers. The primary goes first.
  - If the backup can't be reached, the primary is still undone. The backup's
    entries stay in that undo log, so the next Undo retries just them.
  - Undo logs from before this change have no `server` field and count as
    primary-only.

## Non-goals

- Copying other playlists, or keeping the two servers in sync in general.
- More than one backup.
- Scanning the backup separately.

## Anti-goals

- **The backup must never block the primary.** A backup failure never stops
  or undoes the primary's playlist.
- **A wrong item on the backup.** If an item can't be matched confidently by
  ID, or by exact title and year, it is reported as missing rather than
  guessed.
- **Leaking either token.**

## Approaches

There is one sensible way: copy the approved list across, matching items by
the IDs Plex already stores.

- **Scanning the backup separately** was rejected. It could produce a
  different list from the one the owner approved.
- **Plex's own sync** was rejected. Plex has no server-to-server playlist
  sync.

## Left to the builder

- How the primary and backup are chosen in `plex_client`: an optional
  `server` argument, defaulting to the primary.
- The exact result and banner wording.
