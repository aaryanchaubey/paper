"""
FastAPI application entry point.

Mounts all API routers, WebSocket endpoint, and lifecycle hooks.
"""
import logging
import os

from dotenv import load_dotenv

load_dotenv()

from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Algo Trading Platform",
    description="Paper + live trading with LLM signal analysis",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS — allow frontend origins; tighten ALLOWED_ORIGINS in production .env
_allowed_origins = os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:3000,http://localhost:8000"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Authentication Router (public — no auth required)
# ---------------------------------------------------------------------------
from backend.api.auth import router as auth_router

app.include_router(auth_router, prefix="/api")

# ---------------------------------------------------------------------------
# Webhook routes (PUBLIC — no auth, verified by payload)
# ---------------------------------------------------------------------------
from backend.api.webhooks.dhan_postback import router as dhan_webhook_router

app.include_router(dhan_webhook_router, prefix="/api")

# ---------------------------------------------------------------------------
# Protected API Routers — all require JWT auth via `require_auth` dependency
# In development mode (APP_ENV=development), auth is optional.
# ---------------------------------------------------------------------------
from backend.security.auth import require_auth
from fastapi import Depends

# Agent 2 — Backend Engine
from backend.api.dashboard import router as dashboard_router
from backend.api.trades import router as trades_router
from backend.api.strategies import router as strategies_router
from backend.api.settings import router as settings_router
from backend.api.goals import router as goals_router
from backend.api.analytics import router as analytics_router
from backend.api.backtest import router as backtest_router
from backend.api.allocation import router as allocation_router
from backend.api.research import router as research_router
from backend.api.reports import router as reports_router

# POC modules — F&O, Quant Research
from backend.api.fo import router as fo_router
from backend.api.quant import router as quant_router

# Phase 1 — Broker operations
from backend.api.broker_ops import router as broker_ops_router

# Phase 5 — Advanced orders
from backend.api.advanced_orders import router as advanced_orders_router

# Phase 8 — Portfolio management
from backend.api.portfolio import router as portfolio_router

# Phase 7 — Intelligence engine
from backend.api.intelligence import router as intelligence_router

# Agent 1 — LLM & AI
from backend.api.llm import router as llm_router

app.include_router(dashboard_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(trades_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(strategies_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(settings_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(goals_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(analytics_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(backtest_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(allocation_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(research_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(reports_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(llm_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(fo_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(quant_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(broker_ops_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(advanced_orders_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(intelligence_router, prefix="/api", dependencies=[Depends(require_auth)])
app.include_router(portfolio_router, prefix="/api", dependencies=[Depends(require_auth)])

# ---------------------------------------------------------------------------
# WebSocket endpoint
# ---------------------------------------------------------------------------
from backend.api.websocket import ws_manager


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Client messages can be used for commands in the future
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# ---------------------------------------------------------------------------
# Health check (used by Docker Compose healthcheck and load balancers)
# ---------------------------------------------------------------------------
@app.get("/health", tags=["infra"])
async def health() -> dict:
    return {
        "status": "ok",
        "env": os.getenv("APP_ENV", "development"),
        "ws_connections": ws_manager.connection_count,
    }


# ---------------------------------------------------------------------------
# DB readiness check
# ---------------------------------------------------------------------------
@app.get("/health/db", tags=["infra"])
async def health_db() -> dict:
    from sqlalchemy import text
    from backend.db.factory import get_engine

    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "db": os.getenv("DB_TYPE", "postgresql")}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}


# ---------------------------------------------------------------------------
# Startup / shutdown hooks
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def on_startup() -> None:
    logger.info(
        "Starting up — DB_TYPE=%s  CACHE_BACKEND=%s  APP_ENV=%s",
        os.getenv("DB_TYPE", "postgresql"),
        os.getenv("CACHE_BACKEND", "memory"),
        os.getenv("APP_ENV", "development"),
    )
    # Wire event bus subscribers (WS, Telegram, signal cache)
    from backend.core.events import setup_default_subscribers
    setup_default_subscribers()

    # Start market scheduler (IST cron jobs via APScheduler).
    # Set ENABLE_SCHEDULER=false to disable in tests / CI.
    if os.getenv("ENABLE_SCHEDULER", "true").lower() == "true":
        from backend.core.scheduler import get_scheduler
        get_scheduler().start()
        logger.info("Market scheduler started.")


@app.on_event("shutdown")
async def on_shutdown() -> None:
    # Gracefully stop scheduler before tearing down DB
    if os.getenv("ENABLE_SCHEDULER", "true").lower() == "true":
        from backend.core.scheduler import get_scheduler
        await get_scheduler().shutdown()

    # Close cache connections (Redis, DiskCache, etc.)
    from backend.cache.factory import get_cache
    try:
        await get_cache().close()
    except Exception:
        logger.warning("Cache close failed during shutdown.", exc_info=True)

    from backend.db.factory import dispose_engine
    await dispose_engine()
    logger.info("Shutdown complete — cache and database connections closed.")


# ---------------------------------------------------------------------------
# Serve frontend SPA in production
# In production, the built frontend (frontend/dist/) is served by FastAPI
# so everything runs on a single port (8000). No Vite dev server needed.
# ---------------------------------------------------------------------------
_frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"

if _frontend_dist.exists():
    # Serve static assets (JS, CSS, images)
    app.mount("/assets", StaticFiles(directory=str(_frontend_dist / "assets")), name="static")

    # Serve vite.svg and other root-level static files
    @app.get("/vite.svg", include_in_schema=False)
    async def vite_svg():
        return FileResponse(str(_frontend_dist / "vite.svg"))

    # SPA catch-all: any non-API route serves index.html
    # (React Router handles client-side routing)
    @app.get("/{path:path}", include_in_schema=False)
    async def spa_catch_all(path: str):
        # Don't intercept API, docs, health, or ws routes
        if path.startswith(("api/", "docs", "redoc", "openapi", "health", "ws")):
            return {"detail": "Not Found"}
        file_path = _frontend_dist / path
        if file_path.exists() and file_path.is_file():
            return FileResponse(str(file_path))
        return FileResponse(str(_frontend_dist / "index.html"))

    logger.info("Frontend SPA mounted from %s", _frontend_dist)
else:
    logger.info("No frontend/dist/ found — run 'cd frontend && npm run build' to enable SPA serving")
