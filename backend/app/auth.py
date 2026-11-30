"""Password hashing, JWT issuing and optional-auth RBAC dependencies."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import HTTPException, Request, status

from . import db
from .config import settings

ALGORITHM = "HS256"
PBKDF2_ITERATIONS = 240_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
MIN_PASSWORD_LENGTH = 6


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def create_access_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_ttl_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None


def optional_user(request: Request) -> dict[str, Any] | None:
    """Never raises: an absent or invalid token simply means "guest"."""
    header = request.headers.get("authorization", "").strip()
    if not header.lower().startswith("bearer "):
        return None
    payload = decode_token(header[7:].strip())
    if not payload:
        return None
    try:
        user_id = int(payload.get("sub", ""))
    except (TypeError, ValueError):
        return None
    row = db.get_user(user_id)
    return db.user_summary(row) if row else None


def session_id(request: Request) -> str | None:
    raw = (request.headers.get("x-session-id") or "").strip()
    if not raw:
        return None
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


def new_session_id() -> str:
    return str(uuid.uuid4())


def resolve_scope(request: Request) -> dict[str, Any]:
    """Single source of truth for RBAC scoping across every endpoint."""
    user = optional_user(request)
    if user:
        return {
            "role": user["role"],
            "user_id": user["id"],
            "session_id": None,
            "user": user,
        }
    return {
        "role": "guest",
        "user_id": None,
        "session_id": session_id(request),
        "user": None,
    }


def require_user(request: Request) -> dict[str, Any]:
    user = optional_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "Authentication required.", "code": "UNAUTHORIZED"},
        )
    return user


def require_admin(request: Request) -> dict[str, Any]:
    user = require_user(request)
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "Admin role required.", "code": "FORBIDDEN"},
        )
    return user


def validate_registration(name: str, email: str, password: str) -> None:
    if not name.strip():
        raise HTTPException(400, {"error": "Name is required.", "code": "INVALID_INPUT"})
    if not EMAIL_RE.match(email.strip()):
        raise HTTPException(
            400, {"error": "A valid email address is required.", "code": "INVALID_INPUT"}
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            400,
            {
                "error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
                "code": "INVALID_INPUT",
            },
        )
