"""Server-side cookie sessions, login/logout endpoints, and role dependencies."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.config import SESSION_COOKIE_NAME, SESSION_TTL_SECONDS, get_cookie_secure
from app.db import get_connection
from app.permissions import PERMISSION_ROLES, permissions_for_role, role_has_permission
from app.security import hash_pin, verify_pin

router = APIRouter(prefix="/auth", tags=["auth"])

# A dummy hash keeps unknown-user login checks computationally similar to known users.
_DUMMY_PIN_HASH = hash_pin("not-a-real-demo-pin")


class LoginRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    pin: str = Field(min_length=1, max_length=64)


class UserPublic(BaseModel):
    id: int
    name: str
    role: str
    permissions: list[str]


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    name: str
    role: str


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _format_timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_cookie_secure(),
    )


def _user_public(user: AuthenticatedUser) -> UserPublic:
    return UserPublic(
        id=user.id,
        name=user.name,
        role=user.role,
        permissions=permissions_for_role(user.role),
    )


def get_current_user(request: Request) -> AuthenticatedUser:
    """Resolve the authenticated user from the hashed server-side session."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    now = _format_timestamp(_utc_now())
    connection = get_connection()
    try:
        row = connection.execute(
            """
            SELECT u.id, u.name, u.role
            FROM sessions AS s
            JOIN users AS u ON u.id = s.user_id
            WHERE s.token_hash = ?
              AND s.revoked_at IS NULL
              AND s.expires_at > ?
              AND u.active = 1
            """,
            (_hash_session_token(token), now),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )
    return AuthenticatedUser(id=row["id"], name=row["name"], role=row["role"])


def require_permission(permission: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Build a FastAPI dependency enforcing a documented backend permission."""
    if permission not in PERMISSION_ROLES:
        raise ValueError(f"Unknown permission: {permission}")

    def dependency(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if not role_has_permission(user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return dependency


@router.post("/login", response_model=UserPublic)
def login(payload: LoginRequest, response: Response) -> UserPublic:
    """Verify name and PIN, create a server-side session, and set the cookie."""
    name = payload.name.strip()
    connection = get_connection()
    try:
        user_row = connection.execute(
            "SELECT id, name, role, pin_hash, active FROM users WHERE name = ?",
            (name,),
        ).fetchone()

        if user_row is None:
            verify_pin(payload.pin, _DUMMY_PIN_HASH)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid name or PIN",
            )

        if not user_row["active"] or not verify_pin(payload.pin, user_row["pin_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid name or PIN",
            )

        token = secrets.token_urlsafe(32)
        now = _utc_now()
        expires_at = now + timedelta(seconds=SESSION_TTL_SECONDS)
        with connection:
            connection.execute(
                """
                INSERT INTO sessions (token_hash, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    _hash_session_token(token),
                    user_row["id"],
                    _format_timestamp(now),
                    _format_timestamp(expires_at),
                ),
            )
        _set_session_cookie(response, token)
        user = AuthenticatedUser(
            id=user_row["id"], name=user_row["name"], role=user_row["role"]
        )
        return _user_public(user)
    finally:
        connection.close()


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, str]:
    """Revoke the current server-side session if present and clear the cookie."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        connection = get_connection()
        try:
            with connection:
                connection.execute(
                    """
                    UPDATE sessions
                    SET revoked_at = ?
                    WHERE token_hash = ? AND revoked_at IS NULL
                    """,
                    (_format_timestamp(_utc_now()), _hash_session_token(token)),
                )
        finally:
            connection.close()

    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=get_cookie_secure(),
    )
    return {"status": "logged_out"}


@router.get("/me", response_model=UserPublic)
def me(user: AuthenticatedUser = Depends(get_current_user)) -> UserPublic:
    """Return the current authenticated user and granted permissions."""
    return _user_public(user)
