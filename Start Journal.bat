@echo off
rem Double-click this file to start your journal. Close this window to stop it.
cd /d "%~dp0"
title Trading Journal
py -c "import flask" 2>nul
if errorlevel 1 (
  echo Getting things ready. This only happens the first time...
  py -m pip install -r requirements.txt
)
py app.py --open
if errorlevel 1 (
  echo.
  echo The journal could not start. Is Python installed? Get it from python.org
  pause
)
