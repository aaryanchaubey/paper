@echo off
title Antigravity - PRODUCTION MODE
color 0E

echo ============================================
echo   ANTIGRAVITY - Production Mode (No Docker)
echo ============================================
echo.
echo   PREREQUISITES:
echo     1. PostgreSQL running on localhost:5432
echo     2. Redis running on localhost:6379
echo     3. Python 3.12+ installed
echo     4. Node.js 18+ installed
echo.

:: ---------------------------------------------------------------
:: Step 1: Check prerequisites
:: ---------------------------------------------------------------
echo [1/7] Checking prerequisites...

where python >nul 2>&1
if errorlevel 1 (
    echo   ERROR: Python not found. Install Python 3.12+
    pause & exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo   ERROR: Node.js not found. Install Node.js 18+
    pause & exit /b 1
)

echo   Python: OK
echo   Node:   OK
echo.

:: ---------------------------------------------------------------
:: Step 2: Create production .env if not exists
:: ---------------------------------------------------------------
if not exist ".env.prod" (
    echo [2/7] Creating .env.prod...

    :: Generate keys
    for /f "delims=" %%k in ('python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"') do set ENCKEY=%%k
    for /f "delims=" %%j in ('python -c "import secrets; print(secrets.token_urlsafe(48))"') do set JWTSECRET=%%j

    (
        echo APP_ENV=production
        echo APP_PORT=8000
        echo LOG_LEVEL=INFO
        echo DEBUG=false
        echo ENABLE_SCHEDULER=true
        echo.
        echo # Database - PostgreSQL
        echo DB_TYPE=postgresql
        echo DB_HOST=localhost
        echo DB_PORT=5432
        echo DB_USER=postgres
        echo DB_PASS=changeme
        echo DB_NAME=algo_trading
        echo DB_POOL_SIZE=10
        echo DB_MAX_OVERFLOW=20
        echo.
        echo # Redis
        echo REDIS_URL=redis://localhost:6379/0
        echo.
        echo # Cache
        echo CACHE_BACKEND=redis
        echo CACHE_TTL=300
        echo.
        echo # Security
        echo ENCRYPTION_KEY=%ENCKEY%
        echo JWT_SECRET=%JWTSECRET%
        echo JWT_ALGORITHM=HS256
        echo JWT_EXPIRE_MINUTES=1440
        echo.
        echo # CORS - set your actual frontend URL
        echo ALLOWED_ORIGINS=http://localhost:8000,http://localhost:3000
        echo.
        echo # Admin credentials (change these!)
        echo ADMIN_USERNAME=admin
        echo ADMIN_PASSWORD=changeme123
    ) > .env.prod

    echo   .env.prod created
    echo   IMPORTANT: Edit .env.prod and set your PostgreSQL password!
    echo.
) else (
    echo [2/7] .env.prod exists - skipping
    echo.
)

:: Copy prod env
copy /y .env.prod .env > nul
echo   Using production configuration
echo.

:: ---------------------------------------------------------------
:: Step 3: Install Python dependencies
:: ---------------------------------------------------------------
echo [3/7] Installing Python dependencies...
pip install -r requirements.txt -q
echo   Done
echo.

:: ---------------------------------------------------------------
:: Step 4: Run database migrations
:: ---------------------------------------------------------------
echo [4/7] Running database migrations...
python -m alembic upgrade head 2>&1
if errorlevel 1 (
    echo   Migration failed. Check PostgreSQL connection.
    echo   Falling back to create_all_tables...
    python -c "import asyncio; from backend.db.factory import create_all_tables; asyncio.run(create_all_tables())"
)
echo   Database ready
echo.

:: ---------------------------------------------------------------
:: Step 5: Seed data (idempotent)
:: ---------------------------------------------------------------
echo [5/7] Seeding database...
python -m backend.db.run_seeds 2>&1 | findstr /i "new row\|already\|completed\|created"
echo.

:: ---------------------------------------------------------------
:: Step 6: Build frontend for production
:: ---------------------------------------------------------------
echo [6/7] Building frontend...
cd frontend
if not exist "node_modules" (
    npm install --silent
)
npx vite build 2>&1 | findstr /i "built\|error"
cd ..
echo   Frontend built to frontend/dist/
echo.

:: ---------------------------------------------------------------
:: Step 7: Start production server
:: ---------------------------------------------------------------
echo [7/7] Starting production server...
echo.
echo ============================================
echo   PRODUCTION SERVER
echo.
echo   Backend + Frontend: http://localhost:8000
echo   API docs:           http://localhost:8000/docs
echo   Login:              admin / (your password)
echo.
echo   Features:
echo     - PostgreSQL database
echo     - Redis caching
echo     - Market scheduler ACTIVE
echo     - JWT auth ENFORCED
echo     - Frontend served by backend
echo     - 2 uvicorn workers
echo.
echo   Press Ctrl+C to stop
echo ============================================
echo.

uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 2
