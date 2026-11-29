# Tabbed Home Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/` becomes "Home Media Management", a single page whose tabs show each tool in its own iframe. The tools stay alive across tab switches.

**Architecture:**
- A new `home.html` shell has a tab bar and five lazily loaded iframes, driven by a small `static/home.js`.
- The renamer moves to `/renamer`.
- Every tool page loads `static/embed.js`, which marks the page as embedded so CSS hides its link row.

**Tech Stack:** Flask/Jinja, vanilla JS, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-tabbed-home-design.md`

## Global Constraints

- The visible name is exactly `Home Media Management`.
- Tab ids and order: `renamer`, `dedupe`, `music`, `playlists`, `logs`.
- Tab labels: `Renamer`, `Video dupes`, `Music dupes`, `Playlists`, `Activity log`.
- Frame URLs: `/renamer`, `/dedupe`, `/music`, `/playlists`, `/logs`.
- An unknown or empty hash goes to `renamer`.
- Tool page titles read `Home Media Management — <Tool>`.
- No change to tool behaviour or any `/api/*` route. The app stays bound to 127.0.0.1.
- Checks: `ruff check .` and `pytest --cov=. --cov-fail-under=80`.

## Review Focus

1. Back/forward and a typed hash (`/#logs`) switch tabs. A bad hash (`/#nope`) falls back to Renamer.
2. A frame is created once. Switching away and back must not reload it, except the Activity log.
3. When opened directly, a tool page still works and links home. Inside a frame it shows no link row.
4. The frame fills the window below the tab bar, with no double scrollbar on the shell.
5. The renamer still gets `has_key` and `provider` at `/renamer`.

---

### Task 1: Routes, shell page, embed marker, renames

**Files:**
- Create: `templates/home.html`, `static/embed.js`
- Modify: `app.py` (the `/` route → `home.html`; new `/renamer` route rendering `index.html` with the same arguments `/` passes today)
- Modify: `templates/index.html`, `dedupe.html`, `music.html`, `playlists.html`, `logs.html`:
  - the `<title>`
  - replace the `.nav` link row with `<span class="nav"><a href="/">← Home Media Management</a></span>`
  - add `<script src="{{ url_for('static', filename='embed.js') }}"></script>` in `<head>`
  - the renamer `<h1>` text becomes `Renamer`
- Test: `tests/test_app.py`

**Interfaces:**
- Produces: `home.html` contains one `<button role="tab" data-tab="<id>">` and one `<iframe data-src="<url>" data-tab="<id>" hidden>` per tab, inside `<nav class="tabs" role="tablist">` and `<main class="frames">`. It loads `home.js`. `embed.js` adds the class `embedded` to `document.documentElement` when `window.self !== window.top`.

- [ ] **Step 1: Write the failing tests.** Replace `test_index_renders` with:

```python
TABS = [("renamer", "Renamer", "/renamer"), ("dedupe", "Video dupes", "/dedupe"),
        ("music", "Music dupes", "/music"), ("playlists", "Playlists", "/playlists"),
        ("logs", "Activity log", "/logs")]

def test_home_is_tabbed_shell(client):
    html = client.get("/").get_data(as_text=True)
    assert "<title>Home Media Management</title>" in html
    for tab, label, url in TABS:
        assert f'data-tab="{tab}"' in html and label in html and f'data-src="{url}"' in html
    assert "home.js" in html

def test_renamer_moved(client):
    html = client.get("/renamer").get_data(as_text=True)
    assert "window.PROVIDER" in html and "Home Media Management — Renamer" in html

@pytest.mark.parametrize("url", ["/renamer", "/dedupe", "/music", "/playlists", "/logs"])
def test_tool_pages_embed_and_link_home(client, url):
    html = client.get(url).get_data(as_text=True)
    assert "embed.js" in html and 'href="/"' in html
    assert "Plex Renamer" not in html
```

- [ ] **Step 2:** Run `pytest tests/test_app.py -k "home or renamer or embed"`. Expected: FAIL (no `home.html`, `/renamer` is 404).
- [ ] **Step 3:** Implement the routes and templates above. Mock `quarantine_stats` if the dedupe and music routes need it in tests: check the existing dedupe test first.
- [ ] **Step 4:** Run `pytest`. Expected: all pass.
- [ ] **Step 5:** Commit `feat(home): tabbed Home Media Management shell and /renamer route`.

### Task 2: Tab behaviour and layout

**Files:**
- Create: `static/home.js`
- Modify: `static/style.css` (a `.tabs` bar in the existing theme; `.frames iframe { width:100%; border:0; height: calc(100vh - <header height>) }`; `.embedded .nav { display:none }`; the shell `body` doesn't scroll)

**Behaviour (`home.js`):**
- `show(id)`:
  - Map an unknown `id` to `renamer`.
  - Set `aria-selected` on the tab buttons and toggle `hidden` on the frames.
  - On first show, copy `data-src` into `src`.
  - On a repeat show of `logs`, call `frame.contentWindow.location.reload()`.
- A tab click sets `location.hash = id`.
- `hashchange` and initial load both call `show(location.hash.slice(1))`.

- [ ] **Step 1:** Write `home.js` and the CSS.
- [ ] **Step 2: Browser check** with preview `plex-renamer` at `/`:
  - Renamer shows, with no link row inside the frame.
  - Clicking Playlists changes the hash to `#playlists`, and only then is its frame's `src` set.
  - Switching back to Renamer keeps the same frame (it isn't reloaded).
  - Back returns to `#renamer`.
  - `/#nope` shows Renamer.
  - Opening Activity log twice reloads only that frame.
  - There's one scrollbar, the frame's.
  - `/playlists` opened directly shows "← Home Media Management".
- [ ] **Step 3:** Run `ruff check .` and `pytest`. Expected: clean and all pass.
- [ ] **Step 4:** Commit `feat(home): tab switching with lazy frames`.

### Task 3: Name in docs and launcher

**Files:** `README.md` (title → `# Home Media Management`, one line saying the repo is still `plex-renamer`; describe the tabs and the `/renamer` move), `start.bat` (the two "Plex Renamer" strings), `static/app.js` header comment.

- [ ] **Step 1:** Edit the files.
- [ ] **Step 2:** `grep -rn "Plex Renamer" --include=*.html --include=*.py --include=*.bat --include=*.js --include=README.md .` (excluding `.venv`). Expected: no hits outside `docs/`.
- [ ] **Step 3:** Run `pytest`. Expected: all pass. Then commit `docs: rename to Home Media Management`.
