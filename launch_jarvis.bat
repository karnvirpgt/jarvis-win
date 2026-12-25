@echo off
cd /d C:\jarvis-win
.\.venv\Scripts\python.exe .\brick6_resilient.py
if errorlevel 1 pause
