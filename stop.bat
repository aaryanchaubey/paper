@echo off
title Stopping Antigravity
color 0C

echo ============================================
echo   Stopping all Antigravity services...
echo ============================================
echo.

:: Kill uvicorn (backend)
tasklist /fi "WINDOWTITLE eq Antigravity-Backend" 2>nul | find "cmd" >nul
if not errorlevel 1 (
    taskkill /fi "WINDOWTITLE eq Antigravity-Backend" /f >nul 2>&1
    echo   [OK] Backend window closed
)

:: Kill any uvicorn processes
taskkill /f /im uvicorn.exe >nul 2>&1
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr ":8000.*LISTENING"') do (
    taskkill /f /pid %%p >nul 2>&1
)
echo   [OK] Backend (port 8000) stopped

:: Kill Vite dev server
for /f "tokens=5" %%p in ('netstat -ano 2^>nul ^| findstr ":5173.*LISTENING"') do (
    taskkill /f /pid %%p >nul 2>&1
)
echo   [OK] Frontend (port 5173) stopped

:: Kill any node processes related to vite
taskkill /f /im node.exe >nul 2>&1

echo.
echo   All services stopped.
echo ============================================
pause
