@echo off
title Antigravity Algo Trading Platform
color 0A

echo ============================================
echo   ANTIGRAVITY - Algo Trading Platform
echo   Starting all services...
echo ============================================
echo.

:: Check if .env exists
if not exist ".env" (
    echo [1/5] Creating .env from template...
    copy .env.example .env > nul

    :: Generate encryption key
    for /f "delims=" %%k in ('python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"') do set ENCKEY=%%k

    :: Set defaults for local dev
    powershell -Command "(Get-Content .env) -replace 'DB_TYPE=postgresql', 'DB_TYPE=sqlite' | Set-Content .env"
    powershell -Command "(Get-Content .env) -replace 'ENCRYPTION_KEY=REPLACE_ME_WITH_A_REAL_FERNET_KEY', 'ENCRYPTION_KEY=%ENCKEY%' | Set-Content .env"
    powershell -Command "(Get-Content .env) -replace 'JWT_SECRET=REPLACE_ME_WITH_A_LONG_RANDOM_SECRET', 'JWT_SECRET=antigravity-dev-secret-2024' | Set-Content .env"

    :: Add scheduler setting
    echo ENABLE_SCHEDULER=false>> .env

    echo    .env created with SQLite + auto-generated keys
) else (
    echo [1/5] .env already exists - skipping
)
echo.

:: Install Python deps (skip if already installed)
echo [2/5] Checking Python dependencies...
pip show fastapi >nul 2>&1
if errorlevel 1 (
    echo    Installing Python packages...
    pip install -r requirements.txt -q
) else (
    echo    Python packages already installed
)
echo.

:: Create tables + seed data
echo [3/5] Initializing database...
python -m backend.db.run_seeds 2>&1 | findstr /i "new row\|already\|completed\|created"
echo.

:: Install frontend deps
echo [4/5] Checking frontend dependencies...
if not exist "frontend\node_modules" (
    echo    Installing npm packages...
    cd frontend && npm install --silent && cd ..
) else (
    echo    npm packages already installed
)
echo.

:: Start services
echo [5/5] Starting services...
echo.
echo    Backend:  http://localhost:8000  (Swagger: http://localhost:8000/docs)
echo    Frontend: http://localhost:5173
echo    Login:    admin / admin123
echo.
echo ============================================
echo   Press Ctrl+C to stop all services
echo ============================================
echo.

:: Start backend in background
start "Antigravity-Backend" /min cmd /c "cd /d %~dp0 && uvicorn backend.main:app --reload --port 8000"

:: Wait for backend to be ready
timeout /t 3 /nobreak > nul

:: Start frontend (foreground so Ctrl+C stops everything)
cd frontend && npm run dev
