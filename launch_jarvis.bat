@echo off
cd /d C:\jarvis-win
.\.venv\Scripts\python.exe .\brick7_memory.py
if errorlevel 1 pause
