@echo off
setlocal EnableExtensions

rem 找到监听 8000 端口的进程并结束
for /f "tokens=5" %%P in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /PID %%P /F >nul 2>nul
)

echo Gold dashboard stopped.
timeout /t 2 /nobreak >nul
endlocal
