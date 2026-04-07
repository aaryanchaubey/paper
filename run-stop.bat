@echo off
title Stopping Antigravity
color 0C
cd /d "%~dp0"

echo.
echo  Stopping all Antigravity services...
echo.

:: Kill backend (by window title)
taskkill /fi "WINDOWTITLE eq AG-Backend*" /f >nul 2>&1

:: Kill any process on port 8000
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr ":8000.*LISTENING"') do (
    taskkill /f /pid %%p >nul 2>&1
)
echo  [OK] Backend (port 8000) stopped

:: Kill any process on port 5173 (Vite)
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr ":5173.*LISTENING"') do (
    taskkill /f /pid %%p >nul 2>&1
)
echo  [OK] Frontend (port 5173) stopped

echo.
echo  All services stopped.
echo.
pause
