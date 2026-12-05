# CLAUDE.md

Guidance for Claude Code (and other agents) working in this repo. See
`README.md` for what the app does. This repo follows the same SOP as
`shigsdev/taskmanager`, adapted for a local-only app (no deploy step).

## Workflow: branch → PR → merge (mandatory for every change)

Never commit or push directly to `main`; GitHub branch protection enforces
it, for admins too. There is no "just push it" path, even for a typo or a
docs-only edit: each gets its own small branch and PR.

1. **Branch from an up-to-date `main`:**
   ```
   git switch main && git pull --ff-only origin main
   git switch -c feature/<short-name>
   ```
   Kebab-case names: `feature/…`, `fix/…`, `docs/…`, `chore/…`.
2. **Do all the work on the branch.** Commit as often as you like.
3. **Run every quality gate** (`bash scripts/run_all_gates.sh`, below)
   before each commit. Everything must be green.
4. **Push and open a PR** against `main`, ready for review (not a draft):
   ```
   git push -u origin feature/<name>
   gh pr create --base main
   ```
   The PR body says what changed, why, and how it was tested, and carries
   the "Gates:" block.
5. **Merge once CI is green** (`test (3.11)`, `(3.12)`, `(3.13)` are
   required). Never merge red; fix it on the branch.
   ```
   gh pr merge <number> --rebase --delete-branch
   ```
   `--rebase` keeps `main`'s history linear and keeps each commit.
6. **Sync and clean up:**
   ```
   git switch main && git pull --ff-only origin main
   git fetch --prune origin
   ```
7. **Print the SOP Compliance Report** (the `sop-report` skill in
   `.claude/skills/`). A missing report means the change is not done.

Carry this through to the merge without asking for approval at each step.

## Dev setup

The app runs from a project-local virtual environment in `.venv`
(gitignored). On Windows, `start.bat` creates it on first launch.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
bash scripts/install_git_hooks.sh   # gitleaks secret scan before every commit
winget install Gitleaks.Gitleaks     # once per machine (needed by the hook + gate 5)
$env:FLASK_DEBUG = "1"               # optional: auto-reload while developing
python app.py                        # web UI at http://127.0.0.1:5055
```

Flask's debugger is off unless `FLASK_DEBUG=1`; it can run code from the
browser, so never turn it on by default.

## Quality gates (mandatory before every commit)

```
bash scripts/run_all_gates.sh
```

| # | Gate | What it checks |
|---|------|----------------|
| 1 | ruff | lint |
| 2 | pytest | all tests, coverage floor 80% (same as CI) |
| 3 | bandit | security scan of the app's code (`.bandit.yml`) |
| 4 | pip-audit | known vulnerabilities in `requirements-dev.txt` |
| 5 | gitleaks | secrets in the working tree (`.gitleaks.toml`) |

It exits 0 only if all pass, then prints a "Gates:" block. Paste it at the
bottom of the commit message after a blank line:

```
<commit message body>

Gates:
  ruff: PASS
  pytest: 240 passed, 93.94% coverage
  bandit: PASS (0 issues)
  pip-audit: PASS (0 known vulnerabilities)
  gitleaks: PASS (no secrets)
```

A skipped gate in that block needs a one-line reason. Don't skip a gate
because it "can't fail on this change". CI re-runs gates 1–2 on Python
3.11/3.12/3.13 for every PR. Tests redirect `undo_logs/` to a temp dir and
mock all HTTP, so they never touch real media or the network.

Two hooks back the gates up:

- `.githooks/pre-commit` runs gitleaks on the staged diff.
- `.claude/settings.json` auto-fixes safe ruff rules after each Python edit.

## Cascade check: when you change X, also update Y

Walk this after every change and record it in the SOP report (Phase 3).

| If you changed… | Then also update / verify |
|---|---|
| A setting read from `.env` | README `.env` section; never log it, return it, or send it to the browser |
| A new page / tool | A tab in `templates/home.html` + `static/home.js`; `embed.js` in its `<head>`; a "← Home Media Management" link; README; Phase 6 browser check |
| The tray (`tray.py`) or tabs | Keep `tray.TABS` equal to the tabs in `templates/home.html`; `appicon.py` change → re-run `scripts/build_icon.py` |
| Anything that talks to Plex | Only through `plex_client.py` (primary, or `server="backup"`); errors through `PlexError` (both tokens scrubbed); undo logged in `undo_logs/playlist-*.json`, backup entries tagged `"server": "backup"` |
| An outbound HTTP call | Through `metadata._http_json` (https only) or `plex_client`; tests mock it |
| Rename / remove / quarantine logic | Undo log written and tested; never exercised on real media |
| A dependency | `requirements*.txt`; gate 4 (pip-audit) clean; full test suite |
| A new gate or hook | This file's gate table; the `sop-report` skill template |
| This SOP | Mention it in the commit message so future sessions notice |

## Things to keep in mind

- Never rename or delete real media while developing or testing. Exercise
  the rename/undo engine only through the test suite or a throwaway folder.
  A write to the real Plex server (a playlist) needs the owner's OK first
  and must be undone afterwards.
- `undo_logs/` is real runtime data (including the append-only
  `_all_renames.jsonl` audit trail). Never commit it or bulk-delete it.
- `.env` holds the Plex token and API keys (Plex, TMDB, TheTVDB). It is
  gitignored; never commit it, and never type or echo its values.
- The app binds to `127.0.0.1` only. Keep it that way.
