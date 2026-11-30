@echo off
rem Double-click to watch the shared game slot: holder, queue, runs, agents.
rem Read-only: it never starts, stops or touches the game or the queue.
setlocal EnableExtensions
cd /d "%~dp0"
title Kalaga slot board

rem --- Python 3.11 or newer (same finder as Start-Kalaga.bat) -----------------
set "PY="
where py >nul 2>nul && py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.11 or newer was not found.
    echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
    pause
    goto :end
)

rem --- the board, then the browser -------------------------------------------
start "Kalaga slot board server" %PY% scripts\slotboard.py --port 8765
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:8765

:end
endlocal
