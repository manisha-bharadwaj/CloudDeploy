"""Authentication routes: register, login, refresh, and logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.domain.exceptions import (
    AuthenticationError,
    EmailAlreadyRegisteredError,
    RefreshTokenReuseError,
)
from app.infrastructure.database.session import get_db
from app.modules.audit.service import extract_client_ip, record_audit_event
from app.modules.auth.schemas import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.modules.auth.service import (
    authenticate_user,
    issue_session,
    register_user,
    revoke_refresh_token,
    rotate_refresh_token,
)
from app.modules.auth.throttle import TooManyLoginAttemptsError, get_throttle

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


def _throttle_key(request: Request, email: str) -> str:
    client_host = request.client.host if request.client else "unknown"
    return f"{client_host}:{email}"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Create an account and start a session."""
    settings = get_settings()
    try:
        user = register_user(db, payload.email, payload.password)
    except EmailAlreadyRegisteredError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error

    access_token, expires_in, refresh_token = issue_session(db, user)
    record_audit_event(
        db,
        user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=extract_client_ip(request),
    )
    _set_refresh_cookie(response, refresh_token, settings)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Exchange credentials for an access token and a refresh cookie."""
    settings = get_settings()
    throttle = get_throttle()
    throttle_key = _throttle_key(request, payload.email)

    try:
        throttle.check(throttle_key)
    except TooManyLoginAttemptsError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(error)
        ) from error

    try:
        user = authenticate_user(db, payload.email, payload.password)
    except AuthenticationError as error:
        throttle.record_failure(throttle_key)
        record_audit_event(
            db,
            user_id=None,
            action="auth.login.failed",
            resource_type="user",
            ip_address=extract_client_ip(request),
            detail={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(error)
        ) from error

    throttle.reset(throttle_key)
    access_token, expires_in, refresh_token = issue_session(db, user)
    record_audit_event(
        db,
        user_id=user.id,
        action="auth.login.succeeded",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=extract_client_ip(request),
    )
    _set_refresh_cookie(response, refresh_token, settings)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Rotate the refresh cookie and issue a new access token."""
    settings = get_settings()
    presented_token = request.cookies.get(settings.refresh_cookie_name)
    if not presented_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token is missing"
        )

    try:
        user, access_token, expires_in, new_refresh_token = rotate_refresh_token(
            db, presented_token
        )
    except (RefreshTokenReuseError, AuthenticationError) as error:
        _clear_refresh_cookie(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(error)
        ) from error

    _set_refresh_cookie(response, new_refresh_token, settings)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    """Revoke the presented refresh token and clear the cookie."""
    settings = get_settings()
    presented_token = request.cookies.get(settings.refresh_cookie_name)
    if presented_token:
        revoke_refresh_token(db, presented_token)
        record_audit_event(
            db,
            user_id=None,
            action="auth.logout",
            resource_type="session",
            ip_address=extract_client_ip(request),
        )

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(response, settings)
    return response
