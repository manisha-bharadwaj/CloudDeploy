"""Password hashing, access-token creation, and refresh-token helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"

# Argon2id via pwdlib's recommended hasher.
_password_hasher = PasswordHash.recommended()


class InvalidTokenError(Exception):
    """Raised when a token is malformed, expired, or fails signature validation."""


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored hash."""
    try:
        return _password_hasher.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(
    user_id: UUID, expires_delta: timedelta | None = None
) -> tuple[str, int]:
    """Create a signed access token. Returns the token and its lifetime in seconds."""
    settings = get_settings()
    lifetime = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + lifetime

    payload = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": secrets.token_urlsafe(16),
    }
    token = jwt.encode(payload, settings.auth_secret_key, algorithm=ALGORITHM)
    return token, int(lifetime.total_seconds())


def decode_access_token(token: str) -> UUID:
    """Validate an access token and return the user id it identifies."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.auth_secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError as error:
        raise InvalidTokenError("Access token is invalid or expired") from error

    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise InvalidTokenError("Token is not an access token")

    subject = payload.get("sub")
    if not subject:
        raise InvalidTokenError("Access token is missing a subject")

    try:
        return UUID(subject)
    except ValueError as error:
        raise InvalidTokenError("Access token subject is not a valid identifier") from error


def generate_refresh_token() -> str:
    """Create an opaque, high-entropy refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Hash a refresh token for storage. Raw tokens are never persisted."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
