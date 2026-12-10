@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv
    if errorlevel 1 (echo Python 3 not found.& pause & exit /b 1)
)
.venv\Scripts\python.exe launch_studio.py %*
if errorlevel 1 pause
