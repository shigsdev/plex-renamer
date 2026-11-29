#!/usr/bin/env bash
# Points git at the repo's .githooks/ so every clone runs the same hooks
# (today: the gitleaks pre-commit secret scan). Safe to re-run.
#   bash scripts/install_git_hooks.sh
# Uninstall: git config --unset core.hooksPath
set -euo pipefail
cd "$(dirname "$0")/.."
for hook in .githooks/*; do [ -f "$hook" ] && chmod +x "$hook"; done
git config core.hooksPath .githooks
echo "git hooks installed (core.hooksPath = $(git config core.hooksPath)):"
ls -1 .githooks/ | sed 's/^/  - /'
