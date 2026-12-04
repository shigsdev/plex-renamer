#!/usr/bin/env bash
# setup-startup.sh — start Home Media Management in the menu bar at login (macOS).
#
# The macOS counterpart of setup-startup.ps1. Registers a per-user
# LaunchAgent (com.shigsdev.homemediamanagement) that runs
#   .venv/bin/python tray.py
# each time you log in: no Terminal window, no browser, just the menu-bar icon.
# If the server fails to start (tray.py exits non-zero), launchd retries it
# after a minute; choosing Quit from the menu-bar icon stops it until the next
# login.
#
#   bash setup-startup.sh            # register (and start it now)
#   bash setup-startup.sh --remove   # unregister (and stop it)
#
# Run start.command once first so the .venv exists with its dependencies.
set -euo pipefail

LABEL="com.shigsdev.homemediamanagement"
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$APP_DIR/.venv/bin/python"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [ "${1:-}" = "--remove" ]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed the '$LABEL' login item (if it existed) and stopped it."
  exit 0
elif [ -n "${1:-}" ]; then
  echo "usage: bash setup-startup.sh [--remove]" >&2
  exit 2
fi

if [ ! -x "$PY" ]; then
  echo "ERROR: $PY not found. Run start.command once to create the .venv." >&2
  exit 1
fi
if ! "$PY" -c "import flask, pystray, PIL" >/dev/null 2>&1; then
  echo "ERROR: the .venv is missing dependencies. Run start.command once, then re-run this." >&2
  exit 1
fi

mkdir -p "$(dirname "$PLIST")"
# plistlib writes valid XML whatever the path holds (spaces, &, <).
"$PY" - "$PLIST" "$LABEL" "$APP_DIR" "$PY" <<'PY'
import plistlib
import sys

plist_path, label, app_dir, python = sys.argv[1:5]
log = f"{app_dir}/home-media.log"
agent = {
    "Label": label,
    "ProgramArguments": [python, f"{app_dir}/tray.py"],
    "WorkingDirectory": app_dir,
    "RunAtLoad": True,
    # Restart only after a failure (tray.py exits 1 if the server can't
    # start); a clean Quit from the menu exits 0 and stays stopped.
    "KeepAlive": {"SuccessfulExit": False},
    "ThrottleInterval": 60,
    # The menu-bar icon needs a logged-in desktop session.
    "LimitLoadToSessionType": "Aqua",
    "ProcessType": "Interactive",
    "StandardOutPath": log,
    "StandardErrorPath": log,
}
with open(plist_path, "wb") as f:
    plistlib.dump(agent, f)
PY

# Reload so a re-run picks up changes, then start it now.
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"

echo "Registered '$LABEL': the menu-bar icon will start each time you log in."
echo "It has been started now too (if the app was already running, that copy keeps running)."
echo
echo "Remove it:"
echo "  bash \"$APP_DIR/setup-startup.sh\" --remove"
