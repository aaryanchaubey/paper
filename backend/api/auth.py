"""
Authentication REST API routes.

POST /api/auth/login  — Login with username/password, returns JWT token
GET  /api/auth/me     — Get current user info from token
POST /api/auth/refresh — Refresh an expiring token
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from backend.security.auth import (
    authenticate_user,
    create_access_token,
    require_auth,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest) -> LoginResponse:
    user = authenticate_user(body.username, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    token = create_access_token(user["username"], user.get("role", "admin"))
    logger.info("User logged in: %s", user["username"])
    return LoginResponse(
        access_token=token,
        username=user["username"],
        role=user.get("role", "admin"),
    )


@router.get("/me")
async def get_current_user(user: dict = Depends(require_auth)) -> dict:
    return {
        "username": user.get("sub", "unknown"),
        "role": user.get("role", "user"),
    }


@router.post("/refresh")
async def refresh_token(user: dict = Depends(require_auth)) -> LoginResponse:
    """Issue a fresh token for an authenticated user."""
    username = user.get("sub", "admin")
    role = user.get("role", "admin")
    token = create_access_token(username, role)
    return LoginResponse(
        access_token=token,
        username=username,
        role=role,
    )
