"""Authentication services: registration, login, and refresh-token rotation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.domain.exceptions import (
    AuthenticationError,
    EmailAlreadyRegisteredError,
    RefreshTokenReuseError,
)
from app.infrastructure.database.models import RefreshToken, User


def register_user(db: Session, email: str, password: str) -> User:
    """Create a user with an Argon2id password hash."""
    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise EmailAlreadyRegisteredError("That email address is already registered") from error
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Return the matching active user or raise AuthenticationError."""
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        # Hash anyway so that missing accounts and wrong passwords take a
        # comparable amount of time.
        verify_password(password, hash_password("not-a-real-password"))
        raise AuthenticationError("Incorrect email or password")
    if not user.is_active:
        raise AuthenticationError("Incorrect email or password")
    if not verify_password(password, user.password_hash):
        raise AuthenticationError("Incorrect email or password")
    return user


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    """Change a user's password and revoke every existing refresh token."""
    if not verify_password(current_password, user.password_hash):
        raise AuthenticationError("Current password is incorrect")
    user.password_hash = hash_password(new_password)
    db.add(user)
    revoke_all_refresh_tokens(db, user.id)
    db.commit()


def issue_session(db: Session, user: User) -> tuple[str, int, str]:
    """Create an access token and a new refresh token for a user."""
    settings = get_settings()
    access_token, expires_in = create_access_token(user.id)
    refresh_token = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    db.commit()
    return access_token, expires_in, refresh_token


def rotate_refresh_token(
    db: Session, presented_token: str
) -> tuple[User, str, int, str]:
    """Validate a refresh token and replace it with a new one.

    Presenting a token that was already rotated is treated as reuse: every
    refresh token of that user is revoked.
    """
    token_hash = hash_refresh_token(presented_token)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))

    if stored is None:
        raise AuthenticationError("Refresh token is invalid")

    if stored.revoked_at is not None:
        revoke_all_refresh_tokens(db, stored.user_id)
        db.commit()
        raise RefreshTokenReuseError("Refresh token reuse detected")

    if stored.expires_at <= datetime.now(timezone.utc):
        stored.revoked_at = datetime.now(timezone.utc)
        db.add(stored)
        db.commit()
        raise AuthenticationError("Refresh token is expired")

    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Refresh token is invalid")

    stored.revoked_at = datetime.now(timezone.utc)
    db.add(stored)

    settings = get_settings()
    access_token, expires_in = create_access_token(user.id)
    new_refresh_token = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(new_refresh_token),
            expires_at=datetime.now(timezone.utc)
            + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    db.commit()
    return user, access_token, expires_in, new_refresh_token


def revoke_refresh_token(db: Session, presented_token: str) -> None:
    """Revoke a single refresh token. Safe to call repeatedly."""
    token_hash = hash_refresh_token(presented_token)
    stored = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if stored is None or stored.revoked_at is not None:
        return
    stored.revoked_at = datetime.now(timezone.utc)
    db.add(stored)
    db.commit()


def revoke_all_refresh_tokens(db: Session, user_id: UUID) -> None:
    """Revoke every active refresh token belonging to a user."""
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    db.commit()
