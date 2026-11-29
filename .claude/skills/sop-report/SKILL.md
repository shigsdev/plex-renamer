---
name: sop-report
description: Generate the SOP Compliance Report after every merged change to this repo (same SOP as shigsdev/taskmanager, adapted for a local-only app). Use once the PR is merged, CI was green, and local main is synced — never with placeholders.
---

# SOP Compliance Report

CLAUDE.md requires this report at the end of **every** change. A missing
report counts as `[❌]`: the change is not done.

Print it **only after** the PR is merged and local `main` is synced. One
clean report per PR, every row resolved. No `[⏳]` placeholders.

## Status markers

- `[✅]` done and passed
- `[⏭️]` skipped, **with the reason after it**
- `[❌]` failed or not done. The change is not complete; fix it first.

Never mark `[✅]` on a row that didn't actually run. Only include rows that
apply to this change's shape.

## Template

```
SOP Compliance Report — <one-line description>
──────────────────────────────────────────────────
Phase 1  Planning
  [✅] Scoped work                            <what and why>
  [✅] Design / plan                          <docs/superpowers/... or "N/A — small change">
  [✅] Identified affected files              <file list>
Phase 2  Git Workflow
  [✅] Pulled latest main                     <SHA>
  [✅] Branch created                         feature/<name> (or fix/, docs/, chore/)
  [✅] Small logical commits                  <N>: <SHA + one-line summary each>
  [✅] PR opened                              <PR URL>
  [✅] CI green                               test (3.11) / (3.12) / (3.13)
  [✅] Rebase-merged + branch deleted         <merge SHA on main>
  [✅] Local main synced + pruned             git pull --ff-only; git fetch --prune
Phase 3  Coding Standards
  [✅] Code changes                           <one or two sentences>
  [✅] Cascade check                          <rows triggered + what was updated, or "no rows triggered — <why>">
  [✅] Security rules                         <token never logged/sent to browser; 127.0.0.1 only; no secrets committed>
Phase 4  Quality Gates (bash scripts/run_all_gates.sh)
  [✅] ruff                                   PASS
  [✅] pytest                                 <n> passed, <coverage>%
  [✅] bandit                                 PASS (0 issues)
  [✅] pip-audit                              PASS (0 known vulnerabilities)
  [✅] gitleaks                               PASS (no secrets)
Phase 5  Tests
  [✅] Tests added/updated                    <what + count; each watched failing first>
Phase 6  UI check (UI changes only)
  [✅] App run in the browser                 <pages/flows checked, desktop width>
  [✅] Console errors                         0
Phase 7  Documentation
  [✅] README.md                              <what changed, or N/A reason>
  [✅] CLAUDE.md                              <SOP change noted, or N/A>
Phase 8  Live check (when it touches Plex / drives / APIs)
  [⏭️] Real-server check                      N/A — <reason>, or what was run read-only / with the owner's OK
Summary: <N> done, <N> skipped (N/A), <N> not done
```

## Change shapes

- **Docs only:** Phase 5, 6 and 8 are `[⏭️]` with "doc-only change". Gates still run.
- **No UI change:** Phase 6 is `[⏭️] N/A — no UI change`.
- **UI change** (templates/, static/): Phase 6 is mandatory. Run the app
  (`.claude/launch.json` → preview) and check every page you touched.
- **Touches Plex, real media or real drives:** Phase 8 runs read-only first.
  Anything that writes (a playlist, a rename) needs the owner's OK first and
  must be undone afterwards. Never rename or delete real media.

## Output

Render it as a code block so it can be pasted into the session log or PR.
