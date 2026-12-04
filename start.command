#!/usr/bin/env bash
# Double-click in Finder to launch Home Media Management and open it in your
# browser (the macOS counterpart of start.bat). Runs inside a project-local
# virtual environment (.venv), creating it on first launch so dependencies
# never touch your global Python.
#
# The app runs from a menu-bar icon (tray.py): click it to open the app,
# choose Quit to stop it. It runs in its own session, so you can close this
# Terminal window. If it is already running, this just opens the browser.
# Output goes to home-media.log.
set -uo pipefail
cd "$(dirname "$0")" || exit 1

VENV_PY=".venv/bin/python"
LOG="home-media.log"

fail() {
  echo
  echo "$1"
  read -r -p "Press Return to close this window." _
  exit 1
}

install_deps() {
  "$VENV_PY" -m pip install --disable-pip-version-check -q -r requirements.txt \
    || fail "Dependency install failed. Fix the error above, then delete the .venv folder and run start.command again."
}

# --- First run: build .venv ---------------------------------------------------
if [ ! -x "$VENV_PY" ]; then
  # Prefer the newest Python the project supports (3.11+), else plain python3.
  BASEPY=""
  for candidate in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 \
       && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      BASEPY="$candidate"
      break
    fi
  done
  [ -n "$BASEPY" ] || fail "Python 3.11+ was not found. Install it (brew install python, or https://www.python.org/downloads/) and try again."

  echo "First run: creating virtual environment in .venv using $BASEPY"
  "$BASEPY" -m venv .venv || fail "Could not create the virtual environment."
  echo "Installing dependencies..."
  install_deps
  echo
fi

# A .venv made before the tray existed lacks its libraries: add them.
if ! "$VENV_PY" -c "import flask, pystray, PIL" >/dev/null 2>&1; then
  echo "Installing new dependencies..."
  install_deps
fi

# --- Launch ------------------------------------------------------------------
# start_new_session detaches the tray from this Terminal window, so closing
# the window neither kills the app nor asks "terminate running processes?".
# tray.py itself opens the browser, or just opens it if the app is already up.
echo "Starting Home Media Management in the menu bar (http://127.0.0.1:5055)"
"$VENV_PY" - "$LOG" <<'PY' || fail "Could not start the app. See $LOG."
import subprocess
import sys

with open(sys.argv[1], "a", encoding="utf-8") as log:
    subprocess.Popen(
        [sys.executable, "tray.py", "--open"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        start_new_session=True,
    )
PY
echo "Running. Look for the icon in the menu bar; you can close this window."
