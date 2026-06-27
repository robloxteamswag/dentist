@echo off
REM Double-click this file to start the Team Meeting app.
set PORT=5050
echo Starting Team Meeting on http://localhost:5050 ...
start "" "http://localhost:5050"
py "%~dp0server.py"
pause
