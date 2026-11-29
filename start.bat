@echo off
REM Double-click to launch Home Media Management and open it in your browser.
REM Runs inside a project-local virtual environment (.venv), creating it on
REM first launch so dependencies never touch your global Python.
cd /d "%~dp0"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if exist "%VENV_PY%" goto run

REM --- First run: build .venv ------------------------------------------------
REM Prefer the real Python (the bare "python" on PATH can be a Microsoft Store
REM stub). Fall back to "python" if this exact path isn't present.
set "BASEPY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not exist "%BASEPY%" set "BASEPY=python"

echo First run: creating virtual environment in .venv using %BASEPY%
"%BASEPY%" -m venv .venv
if errorlevel 1 goto venvfail

echo Installing dependencies...
"%VENV_PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto pipfail
echo.

:run
REM A .venv made before the tray existed lacks its libraries: add them.
"%VENV_PY%" -c "import flask, pystray, PIL" >nul 2>&1
if errorlevel 1 (
  echo Installing new dependencies...
  "%VENV_PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
  if errorlevel 1 goto pipfail
)

REM Run from the system tray with no console window (pythonw). If it is
REM already running, tray.py just opens the browser. Right-click the tray
REM icon and choose Quit to stop it. Output goes to home-media.log.
echo Starting Home Media Management in the system tray (http://127.0.0.1:5055)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0tray.py" --open
goto :eof

:venvfail
echo.
echo Could not create the virtual environment. Make sure Python 3.11+ is
echo installed (https://www.python.org/downloads/) and try again.
pause
goto :eof

:pipfail
echo.
echo Dependency install failed. Fix the error above, then delete the .venv
echo folder and run start.bat again.
pause
goto :eof
