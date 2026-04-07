@echo off
title Antigravity — Production Mode
color 0E
cd /d "%~dp0"

echo.
echo  ╔══════════════════════════════════════════════╗
echo  ║   ANTIGRAVITY — Algo Trading Platform        ║
echo  ║   Production Mode (No Docker)                ║
echo  ╚══════════════════════════════════════════════╝
echo.
echo  Prerequisites: PostgreSQL on :5432, Redis on :6379
echo.

:: ── Step 1: .env.prod ──
if not exist ".env.prod" (
    echo  [1/6] Creating .env.prod ...
    for /f "delims=" %%k in ('python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"') do set ENCKEY=%%k
    for /f "delims=" %%j in ('python -c "import secrets; print(secrets.token_urlsafe(48))"') do set JWTSEC=%%j

    (
        echo APP_ENV=production
        echo APP_PORT=8000
        echo LOG_LEVEL=INFO
        echo ENABLE_SCHEDULER=true
        echo.
        echo DB_TYPE=postgresql
        echo DB_HOST=localhost
        echo DB_PORT=5432
        echo DB_USER=postgres
        echo DB_PASS=changeme
        echo DB_NAME=algo_trading
        echo DB_POOL_SIZE=10
        echo DB_MAX_OVERFLOW=20
        echo.
        echo REDIS_URL=redis://localhost:6379/0
        echo CACHE_BACKEND=redis
        echo CACHE_TTL=300
        echo.
        echo ENCRYPTION_KEY=%ENCKEY%
        echo JWT_SECRET=%JWTSEC%
        echo JWT_ALGORITHM=HS256
        echo JWT_EXPIRE_MINUTES=1440
        echo.
        echo ALLOWED_ORIGINS=http://localhost:8000
        echo ADMIN_USERNAME=admin
        echo ADMIN_PASSWORD=changeme123
    ) > .env.prod

    echo        Created — EDIT .env.prod to set DB_PASS!
    echo.
    pause
) else (
    echo  [1/6] .env.prod exists
)

copy /y .env.prod .env >nul

:: ── Step 2: Python deps ──
echo  [2/6] Python dependencies...
pip show fastapi >nul 2>&1 || pip install -r requirements.txt -q
echo        OK

:: ── Step 3: DB migrations + seeds ──
echo  [3/6] Database...
python -m alembic upgrade head 2>nul
if errorlevel 1 (
    echo        Alembic failed, using create_all_tables...
    python -c "import asyncio; from backend.db.factory import create_all_tables; asyncio.run(create_all_tables())" 2>nul
)
python -m backend.db.run_seeds 2>&1 | findstr /i "new row\|already\|completed"

:: ── Step 4: Frontend build ──
echo  [4/6] Building frontend...
cd frontend
if not exist "node_modules" npm install --silent 2>nul
npx vite build 2>&1 | findstr /i "built"
cd ..

:: ── Step 5: Verify ──
echo  [5/6] Verifying...
python -c "from backend.main import app; print(f'       Routes: {sum(1 for r in app.routes if hasattr(r, \"methods\"))}')" 2>nul

:: ── Step 6: Launch ──
echo  [6/6] Starting production server...
echo.
echo  ┌──────────────────────────────────────────────┐
echo  │  Server:    http://localhost:8000             │
echo  │  Swagger:   http://localhost:8000/docs        │
echo  │  Login:     admin / (your password)           │
echo  │                                              │
echo  │  Mode: PostgreSQL │ Redis │ Scheduler ON     │
echo  │  Auth: JWT Enforced │ 2 Workers              │
echo  │  Frontend: Served by backend (SPA)           │
echo  │                                              │
echo  │  Press Ctrl+C to stop                        │
echo  └──────────────────────────────────────────────┘
echo.

uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 2
