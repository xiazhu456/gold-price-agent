@echo off
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python not found. Please install Python 3.12+ first.
    pause
    exit /b 1
)

netstat -ano | findstr ":8000" | findstr "LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo Dashboard already running. Opening browser...
    start "" http://127.0.0.1:8000
    exit /b 0
)

start "CCB Gold Dashboard" /min python server.py
ping -n 4 127.0.0.1 >nul
start "" http://127.0.0.1:8000
