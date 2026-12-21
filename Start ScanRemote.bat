@echo off
rem Server only, with a console. The Start menu shortcut "Scan Remote" opens the window instead.
title ScanRemote
cd /d "%~dp0"
python -X utf8 scan_remote.py
pause
