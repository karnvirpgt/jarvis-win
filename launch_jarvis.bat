@echo off
cd /d "%~dp0"
.\.venv\Scripts\python.exe .\brick9_daily.py %*
if errorlevel 1 pause
