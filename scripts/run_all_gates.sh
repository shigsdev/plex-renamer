#!/usr/bin/env bash
# scripts/run_all_gates.sh — the full local quality gate. Run before EVERY
# commit (same SOP as shigsdev/taskmanager). Exits 0 only if every gate passes,
# then prints a "Gates:" block to paste at the bottom of the commit message.
#
#   bash scripts/run_all_gates.sh
#
# Gates:
#   1. ruff        lint
#   2. pytest      tests + coverage floor (80%) — same as CI
#   3. bandit      security scan of the app's code (.bandit.yml, LOW/LOW)
#   4. pip-audit   known vulnerabilities in requirements-dev.txt (+ requirements.txt)
#   5. gitleaks    secrets in the working tree (.gitleaks.toml)
#
# CI (.github/workflows/ci.yml) re-runs gates 1–2 on every PR on Python
# 3.11/3.12/3.13; branch protection blocks the merge until they pass.

set -uo pipefail
cd "$(dirname "$0")/.."

if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else PY=python; fi

SUMMARY=()
FAILED=()
banner() { printf '\n── %s %s\n' "$1" "$(printf '─%.0s' $(seq 1 $((60 - ${#1}))))"; }
pass() { SUMMARY+=("  $1: $2"); }
fail() { SUMMARY+=("  $1: FAIL"); FAILED+=("$1"); }

banner "1. ruff"
if "$PY" -m ruff check .; then pass ruff PASS; else fail ruff; fi

banner "2. pytest (+coverage)"
out=$("$PY" -m pytest --cov=. --cov-report=term-missing:skip-covered \
      --cov-fail-under=80 -p no:cacheprovider --basetemp=.pytest-tmp 2>&1); rc=$?
printf '%s\n' "$out" | tail -25
if [ $rc -eq 0 ]; then
    passed=$(printf '%s\n' "$out" | grep -Eo '[0-9]+ passed' | tail -1)
    cov=$(printf '%s\n' "$out" | grep -Eo 'Total coverage: [0-9.]+%' | grep -Eo '[0-9.]+%')
    pass pytest "${passed:-?}, ${cov:-?} coverage"
else fail pytest; fi

banner "3. bandit (security scan)"
if "$PY" -m bandit -r . -c .bandit.yml -q; then pass bandit "PASS (0 issues)"; else fail bandit; fi

banner "4. pip-audit (dependency CVEs)"
if "$PY" -m pip_audit -r requirements-dev.txt; then pass pip-audit "PASS (0 known vulnerabilities)"
else fail pip-audit; fi

banner "5. gitleaks (secrets)"
GITLEAKS=""
if command -v gitleaks >/dev/null 2>&1; then GITLEAKS=gitleaks
elif [ -x ./tools/gitleaks.exe ]; then GITLEAKS=./tools/gitleaks.exe
elif [ -x ./tools/gitleaks ]; then GITLEAKS=./tools/gitleaks; fi
if [ -z "$GITLEAKS" ]; then
    echo "gitleaks is not installed. Windows: winget install Gitleaks.Gitleaks"
    echo "Others: https://github.com/gitleaks/gitleaks/releases (put it on PATH or in ./tools/)"
    fail gitleaks
elif "$GITLEAKS" detect --source . --no-git --no-banner --redact \
        --config .gitleaks.toml --exit-code 1; then
    pass gitleaks "PASS (no secrets)"
else fail gitleaks; fi

echo
if [ ${#FAILED[@]} -gt 0 ]; then
    banner "GATES FAILED: ${FAILED[*]}"
    printf '%s\n' "${SUMMARY[@]}"
    exit 1
fi
banner "ALL GATES GREEN"
echo "Paste into the commit message (after a blank line):"
echo
echo "Gates:"
printf '%s\n' "${SUMMARY[@]}"
