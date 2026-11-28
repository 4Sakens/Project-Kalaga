@echo off
rem Double-click after a session has picked your preset (kalaga session --apply).
rem Runs that preset once as it is, once per newer switch turned off, then once more as it is;
rem a switch measurably faster off is turned off in kalaga.toml. About 40 minutes in all.
setlocal EnableExtensions
cd /d "%~dp0"
title Kalaga tune
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
%PY% -m kalaga tune --apply
echo.
echo Send the logs\tune-....\summary.md named above.
explorer "%~dp0logs"
pause
endlocal
