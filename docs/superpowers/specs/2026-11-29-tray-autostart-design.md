# Tray icon and start-at-login

Status: approved by owner (2026-11-29)

## Intent

Run Home Media Management the way `shigsdev/windesktopmgr` runs:

- a system-tray icon instead of a black console window
- started automatically each time the owner logs in
- a matching icon in the browser tab

Also turn on GitHub secret scanning and push protection, so a leaked key
is refused on push from any machine, not only from the one with the
gitleaks hook.

## Goals

- **`tray.py`** runs the Flask app in a background thread under
  `pythonw`, so there is no console window, and shows a tray icon. The
  icon is a play symbol on a rounded blue (`#4f8cff`) square.
  - Click: opens `http://127.0.0.1:5055/`.
  - Menu:
    - Open Home Media Management (the default)
    - Open tab ▸ Renamer / Video dupes / Music dupes / Playlists / Activity log (`/#<tab>`)
    - Quit
- **Single instance:** if port 5055 already answers, `tray.py` opens the
  browser (with `--open`) and exits instead of starting a second server.
- **No console:** `pythonw` gives no stdout/stderr, so output goes to
  `home-media.log` in the project folder (gitignored).
- **`setup-startup.ps1`** registers a per-user scheduled task,
  `HomeMediaManagement`. It runs at logon, with normal rights and no
  time limit, and is restarted up to 3 times if it fails. It runs
  `.venv\Scripts\pythonw.exe tray.py`. `-Remove` unregisters it. It
  opens no browser at login.
- **`start.bat`** makes sure the venv exists and has `pystray` and
  `Pillow`, installing them if missing. It then starts the tray with
  `--open` and closes its own window.
- **`static/favicon.ico`** (16/32/48 px, built by `scripts/build_icon.py`
  from the same drawing as the tray icon) is linked from every page.
- **GitHub:** secret scanning and push protection are on.

## Non-goals

- No health colours or notifications (there is nothing to monitor).
- No start before login (a tray icon needs the user's desktop session).
- `python app.py` stays the developer path.

## Approach

There is one sensible way: mirror windesktopmgr with `pystray` + `Pillow`
and a scheduled task. A Startup-folder shortcut was the alternative. The
scheduled task is what windesktopmgr uses, can restart on failure, and
ignores a second launch.

## Left to the builder

The icon's exact geometry and the log file's rotation (none for now).
