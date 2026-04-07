@echo off
title Antigravity — Tests
color 0B
cd /d "%~dp0"

echo.
echo  ╔══════════════════════════════════════════════╗
echo  ║   ANTIGRAVITY — Running Test Suite            ║
echo  ╚══════════════════════════════════════════════╝
echo.

python -m pytest tests/ -v --tb=short %*

echo.
echo  ──────────────────────────────────────────────
echo  Frontend build check:
cd frontend && npx vite build 2>&1 | findstr /i "built\|error" && cd ..

echo.
pause
