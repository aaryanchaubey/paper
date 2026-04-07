@echo off
title Antigravity — Dev Mode
color 0A
cd /d "%~dp0"

echo.
echo  ╔══════════════════════════════════════════════╗
echo  ║   ANTIGRAVITY — Algo Trading Platform        ║
echo  ║   Development Mode                           ║
echo  ╚══════════════════════════════════════════════╝
echo.

:: ── Step 1: .env ──
if not exist ".env" (
    echo  [1/6] Creating .env ...
    copy .env.example .env >nul
    for /f "delims=" %%k in ('python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"') do (
        powershell -Command "(Get-Content .env) -replace 'DB_TYPE=postgresql','DB_TYPE=sqlite' -replace 'ENCRYPTION_KEY=REPLACE_ME_WITH_A_REAL_FERNET_KEY','ENCRYPTION_KEY=%%k' -replace 'JWT_SECRET=REPLACE_ME_WITH_A_LONG_RANDOM_SECRET','JWT_SECRET=dev-secret-%%k' | Set-Content .env"
    )
    echo ENABLE_SCHEDULER=false>> .env
    echo        Created with SQLite + auto-generated keys
) else (
    echo  [1/6] .env exists
)

:: ── Step 2: Python deps ──
echo  [2/6] Python dependencies...
pip show fastapi >nul 2>&1 || pip install -r requirements.txt -q
echo        OK

:: ── Step 3: DB + Seeds ──
echo  [3/6] Database + seed data...
python -c "import asyncio; from backend.db.factory import create_all_tables; asyncio.run(create_all_tables())" 2>nul
python -m backend.db.run_seeds 2>&1 | findstr /i "new row\|already\|completed"

:: ── Step 4: Frontend deps ──
echo  [4/6] Frontend dependencies...
if not exist "frontend\node_modules" (
    cd frontend && npm install --silent 2>nul && cd ..
    echo        Installed
) else (
    echo        OK
)

:: ── Step 5: Build frontend (for SPA serving) ──
echo  [5/6] Building frontend...
cd frontend && npx vite build 2>&1 | findstr /i "built" && cd ..

:: ── Step 6: Launch ──
echo  [6/6] Starting services...
echo.
echo  ┌──────────────────────────────────────────────┐
echo  │  Backend:   http://localhost:8000             │
echo  │  Frontend:  http://localhost:5173             │
echo  │  Swagger:   http://localhost:8000/docs        │
echo  │  Login:     admin / admin123                  │
echo  │                                              │
echo  │  Mode: SQLite │ Memory Cache │ No Scheduler  │
echo  │  Auth: Optional (dev bypass)                 │
echo  │                                              │
echo  │  Press Ctrl+C to stop                        │
echo  └──────────────────────────────────────────────┘
echo.

:: Start backend (minimized window)
start "AG-Backend" /min cmd /c "cd /d %~dp0 && uvicorn backend.main:app --reload --port 8000"

:: Wait for backend
timeout /t 3 /nobreak >nul

:: Start frontend (foreground)
cd frontend && npm run dev
