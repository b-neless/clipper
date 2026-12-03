@echo off
rem Double-click to open Clipper without a console window.
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw clipper.py
) else (
  start "" python clipper.py
)
