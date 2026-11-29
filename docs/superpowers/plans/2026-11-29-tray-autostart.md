# Tray Icon and Autostart Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Home Media Management runs from a system-tray icon, starts at login, and has a favicon.

**Architecture:**
- `appicon.py` draws the icon with Pillow; the tray and `scripts/build_icon.py` (favicon) both use it.
- `tray.py` holds the server thread, the single-instance check, the menu, and the log redirection under `pythonw`. It imports `pystray` lazily, inside `main()`, so tests and Linux CI never need a display.
- `setup-startup.ps1` registers a logon scheduled task.

**Tech Stack:** Flask, pystray, Pillow, PowerShell ScheduledTasks, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-tray-autostart-design.md`

## Global Constraints

- Server: `127.0.0.1:5055` only, and `debug=False`. The tray never runs the reloader.
- Tab ids and labels match `templates/home.html`: renamer/Renamer, dedupe/Video dupes, music/Music dupes, playlists/Playlists, logs/Activity log.
- Task name: `HomeMediaManagement`. Log file: `home-media.log` (gitignored).
- All 5 gates are green before each commit, with a `Gates:` trailer.

## Review Focus

1. A second launch while one is running must not start a second server; with `--open` it opens the browser.
2. Under `pythonw`, `sys.stdout`/`sys.stderr` are `None`, and any write would crash the server thread.
3. The browser should open only after the server answers. A slow start must not show "can't connect".
4. Quit must stop the icon and end the process (the server thread is a daemon).
5. On an existing `.venv` without pystray, `start.bat` must install it rather than fail silently.

---

### Task 1: `appicon.py` + `tray.py`

**Files:** Create `appicon.py`, `tray.py`, `tests/test_tray.py`. Modify `requirements.txt` (`pystray>=0.19`, `Pillow>=10.0`) and `.gitignore` (`home-media.log`).

**Interfaces (produced):**
- `appicon.create_icon(size: int = 64) -> PIL.Image.Image` (RGBA)
- `tray.URL = "http://127.0.0.1:5055/"`
- `tray.TABS: list[tuple[str, str]]`
- `tray.tab_url(tab: str | None = None) -> str`
- `tray.server_running(host="127.0.0.1", port=5055, timeout=0.5) -> bool`
- `tray.wait_until_running(timeout: float = 15) -> bool`
- `tray.ensure_streams(log_path) -> None`: replaces `None` stdout/stderr with the log file
- `tray.build_menu(pystray_mod, open_url, quit_app)`
- `tray.main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write the failing tests** in `tests/test_tray.py`:
  - `create_icon` returns an RGBA image of the requested size, transparent at a corner and opaque at the centre.
  - `tab_url()` returns `URL`, and `tab_url("logs")` returns `URL + "#logs"`.
  - `server_running` is True for a listening socket and False after it closes.
  - `ensure_streams` swaps `None` streams for the log file and leaves real ones alone.
  - With the server already running, `main(["--open"])` opens the browser once and returns 0 without starting a server; `main([])` opens nothing.
  - `build_menu` with a fake pystray module gives the labels in order, the default item opens `URL`, and the tab items open `/#<tab>`.
- [ ] **Step 2:** Run `pytest tests/test_tray.py`. Expected: fail on the import.
- [ ] **Step 3:** Implement. `main` checks whether the server is running and handles that case first. Otherwise it calls `ensure_streams`, starts the server thread (`app.run(host, port, debug=False, use_reloader=False, threaded=True)`, daemon), and with `--open` waits until the server answers and then opens the browser. It then runs `pystray.Icon(...).run()`.
- [ ] **Step 4:** Run the tests and all gates. Expected: green.
- [ ] **Step 5:** Commit `feat(tray): tray icon app with tab menu`.

### Task 2: Favicon, launcher, startup task, docs

**Files:**
- Create: `scripts/build_icon.py`, `static/favicon.ico`, `setup-startup.ps1`
- Modify: `start.bat`, all 6 templates (favicon `<link>`), `README.md`, `CLAUDE.md` (cascade row), `tests/test_app.py`

- [ ] **Step 1: Failing test.** Every page (`/`, `/renamer`, `/dedupe`, `/music`, `/playlists`, `/logs`) has `rel="icon"` pointing at `favicon.ico`, and `/static/favicon.ico` returns 200.
- [ ] **Step 2:** Build `static/favicon.ico` with `scripts/build_icon.py` and add the `<link>` to each template.
- [ ] **Step 3:** `setup-startup.ps1`, with paths taken from `$PSScriptRoot` and a `-Remove` switch.
- [ ] **Step 4:** `start.bat` installs the requirements if `import pystray, PIL` fails, then runs `start "" .venv\Scripts\pythonw.exe tray.py --open`.
- [ ] **Step 5:** Docs (README and the CLAUDE.md cascade row), then all gates and a commit.
- [ ] **Step 6:** Browser check: the favicon shows, and the tray starts and stops.
