@echo off
title Antigravity Dev Tools
color 0B

echo ============================================
echo   ANTIGRAVITY - Dev Tools
echo ============================================
echo.
echo   1. Start all services     (start.bat)
echo   2. Stop all services      (stop.bat)
echo   3. Run tests              (pytest)
echo   4. Build frontend         (vite build)
echo   5. Seed database          (run_seeds)
echo   6. Open Swagger docs      (browser)
echo   7. Open frontend          (browser)
echo   0. Exit
echo.
echo ============================================

:menu
set /p choice="  Select option: "

if "%choice%"=="1" (
    call start.bat
    goto menu
)
if "%choice%"=="2" (
    call stop.bat
    goto menu
)
if "%choice%"=="3" (
    echo.
    echo   Running tests...
    python -m pytest tests/ --tb=short -q
    echo.
    goto menu
)
if "%choice%"=="4" (
    echo.
    echo   Building frontend...
    cd frontend && npx vite build && cd ..
    echo.
    goto menu
)
if "%choice%"=="5" (
    echo.
    echo   Seeding database...
    python -m backend.db.run_seeds
    echo.
    goto menu
)
if "%choice%"=="6" (
    start http://localhost:8000/docs
    goto menu
)
if "%choice%"=="7" (
    start http://localhost:5173
    goto menu
)
if "%choice%"=="0" (
    exit
)

echo   Invalid option. Try again.
goto menu
