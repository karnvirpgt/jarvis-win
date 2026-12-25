@echo off
cd /d "%~dp0"
.\.venv\Scripts\python.exe .\brick8_workers.py
if errorlevel 1 pause
