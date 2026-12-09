@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PORT=8000"
set "URL=http://127.0.0.1:%PORT%"

rem 检查 Python 是否可用
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found. Please install Python 3.12+ first:
    echo         https://www.python.org/downloads/
    pause
    exit /b 1
)

rem 已经在运行？直接打开浏览器
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul 2>nul
if not errorlevel 1 (
    echo Gold dashboard is already running. Opening browser...
    start "" "%URL%"
    exit /b 0
)

echo Starting gold dashboard... Keep the minimized window open to stay running.
start "CCB Gold Dashboard" /min python server.py

rem 等待端口就绪后打开浏览器（最多 15 秒）
set /a n=0
:wait
timeout /t 1 /nobreak >nul
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul 2>nul
if not errorlevel 1 goto open
set /a n+=1
if %n% lss 15 goto wait

:open
start "" "%URL%"
endlocal
exit /b 0
