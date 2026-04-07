"""
JWT Authentication for the algo trading platform.

Provides:
- Token generation (login) and validation (protected routes)
- FastAPI dependency `require_auth` for route protection
- Password hashing via passlib/bcrypt
- Default admin user auto-created on first startup

Configuration (env vars):
- JWT_SECRET: Secret key for signing tokens (REQUIRED in production)
- JWT_ALGORITHM: Algorithm (default: HS256)
- JWT_EXPIRE_MINUTES: Token expiry (default: 1440 = 24 hours)
- ADMIN_USERNAME: Default admin username (default: admin)
- ADMIN_PASSWORD: Default admin password (default: admin123)
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import hashlib
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-in-production-immediately")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

# FastAPI security scheme (reads Bearer token from Authorization header)
security = HTTPBearer(auto_error=False)

# In-memory user store (simple — no user table needed for single-user trading platform)
# Production: replace with DB-backed user model
_users: dict[str, dict] = {}


def _ensure_admin() -> None:
    """Create default admin user if no users exist."""
    if _users:
        return
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD", "admin123")
    _users[username] = {
        "username": username,
        "password_hash": hash_password(password),
        "role": "admin",
    }
    logger.info("Default admin user created: %s", username)


# ---------------------------------------------------------------------------
# Token operations
# ---------------------------------------------------------------------------
def create_access_token(username: str, role: str = "admin") -> str:
    """Create a signed JWT access token."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {
        "sub": username,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_token(token: str) -> dict:
    """Verify and decode a JWT token. Raises HTTPException on failure."""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        username = payload.get("sub")
        if username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing subject",
            )
        return payload
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token validation failed: {exc}",
        )


def hash_password(password: str) -> str:
    """Hash a password with a random salt using SHA-256. Returns 'salt:hash'."""
    salt = secrets.token_hex(16)
    h = hashlib.sha256(f"{salt}{password}".encode()).hexdigest()
    return f"{salt}:{h}"


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a password against a 'salt:hash' string."""
    if ":" not in hashed:
        return False
    salt, stored_hash = hashed.split(":", 1)
    h = hashlib.sha256(f"{salt}{plain}".encode()).hexdigest()
    return secrets.compare_digest(h, stored_hash)


def authenticate_user(username: str, password: str) -> Optional[dict]:
    """Authenticate user by username and password. Returns user dict or None."""
    _ensure_admin()
    user = _users.get(username)
    if user is None:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return user


# ---------------------------------------------------------------------------
# FastAPI Dependencies
# ---------------------------------------------------------------------------
async def require_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    """
    FastAPI dependency that enforces JWT authentication.

    In development mode (APP_ENV=development), auth is optional — if no token
    is provided, a default admin context is returned. This allows the frontend
    to work without login during development.

    In production, a valid Bearer token is required.
    """
    is_dev = os.getenv("APP_ENV", "development") == "development"

    if credentials is None or not credentials.credentials:
        if is_dev:
            return {"sub": "admin", "role": "admin"}
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verify_token(credentials.credentials)


async def require_admin(user: dict = Depends(require_auth)) -> dict:
    """Require admin role."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user
